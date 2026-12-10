"""Statistical evaluation of supplied valuations and quotes.

Prices, widths, cleaning rules, references, and valid flags are not estimated
here. Every expected model must be present at each observed key. Invalid rows
retain false validity flags; missing model rows cannot silently change samples.
"""
from __future__ import annotations

from collections.abc import Mapping
import math

import numpy as np
import pandas as pd

GROUP = ['market_ric', 'time_scenario_id', 'pricing_reference_id']
TIME = 'market_label_time_utc'
SEGMENTS = ('all', 'open', 'middle', 'close')
THEORETICAL = {'all': 4320, 'open': 360, 'middle': 3600, 'close': 360}
PRICING_MODELS = ('T', 'P0', 'P1', 'P2')
QUOTE_PAIRS = ('T+Q0', 'P2+Q0', 'P2+Q1')


def _boolean(series, name):
    if not series.map(lambda x: isinstance(x, (bool, np.bool_))).all():
        raise ValueError(f'{name}: expected actual booleans, not strings/nulls')
    return series.astype(bool)


def _counts(value):
    result = dict(THEORETICAL if value is None else value)
    if set(result) != set(SEGMENTS):
        raise ValueError('theoretical_counts must specify all/open/middle/close')
    if any(isinstance(n, bool) or not isinstance(n, (int, np.integer)) or n < 0
           for n in result.values()):
        raise ValueError('theoretical counts must be nonnegative integers')
    if result['all'] != sum(result[s] for s in SEGMENTS[1:]):
        raise ValueError('theoretical all count must equal the three segments')
    return result


def _prepare(frame, id_column, model_ids, validity, groups, numeric, theoretical):
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError('nonempty DataFrame required')
    if not model_ids or len(set(model_ids)) != len(model_ids):
        raise ValueError('expected model IDs must be unique and nonempty')
    required = set(groups + [id_column, TIME, 'session_segment', validity,
                             'market_quote_valid', 'market_mid_aud'] + numeric)
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f'missing columns: {missing}')
    data = frame.copy()
    if data[groups + [id_column, TIME, 'session_segment']].isna().any().any():
        raise ValueError('group/key/segment fields must be nonmissing')
    if not data['session_segment'].isin(SEGMENTS[1:]).all():
        raise ValueError('unexpected session segment')
    if not data[id_column].isin(model_ids).all():
        raise ValueError('unexpected model ID')
    # utc=True alone would silently localize naive input, so reject it first.
    for raw in data[TIME].unique():
        stamp = pd.Timestamp(raw)
        if pd.isna(stamp) or stamp.tzinfo is None or stamp.utcoffset().total_seconds() != 0:
            raise ValueError('market timestamps must be aware UTC')
    data[TIME] = pd.to_datetime(data[TIME], utc=True)
    key = groups + [TIME]
    if data.duplicated(key + [id_column]).any():
        raise ValueError('duplicate model/key rows')
    data[validity] = _boolean(data[validity], validity)
    data['market_quote_valid'] = _boolean(data['market_quote_valid'], 'market_quote_valid')
    for name in dict.fromkeys(['market_mid_aud'] + numeric):
        data[name] = pd.to_numeric(data[name], errors='coerce')
    market_ok = data['market_quote_valid']
    if (market_ok & (~np.isfinite(data['market_mid_aud']) | (data['market_mid_aud'] <= 0))).any():
        raise ValueError('valid market requires finite positive midpoint')
    valid = data[validity]
    model_numeric = [name for name in numeric if not name.startswith('market_')]
    if (valid & ~np.isfinite(data[model_numeric]).all(axis=1)).any():
        raise ValueError('valid model requires finite numerical outputs')
    if id_column == 'pricing_model_id' and (valid & (data['value_aud'] < 0)).any():
        raise ValueError('valid price cannot be negative')
    shared = ['session_segment', 'market_quote_valid', 'market_mid_aud']
    if 'market_bid_aud' in numeric:
        shared += ['market_bid_aud', 'market_ask_aud']
        b, a, m = (data[x] for x in ['market_bid_aud', 'market_ask_aud', 'market_mid_aud'])
        good = np.isfinite(b) & np.isfinite(a) & (b > 0) & (a >= b)
        good &= np.isclose((b + a) / 2, m, atol=1e-10, rtol=1e-12)
        if (market_ok & ~good).any():
            raise ValueError('valid market sides/midpoint inconsistent')
    for _, group in data.groupby(groups, dropna=False, sort=True):
        if set(group[id_column]) != set(model_ids):
            raise ValueError('missing expected model in comparison group')
        observations = group.groupby(TIME, dropna=False, sort=False)
        if (observations.size() != len(model_ids)).any():
            raise ValueError('missing model row at observed key; retain an invalid row')
        if (observations[shared].nunique(dropna=False) > 1).any().any():
            raise ValueError('market/segment values inconsistent across model rows')
        base = group.drop_duplicates(TIME)
        observed = {'all': len(base), **{s: int((base['session_segment'] == s).sum())
                                       for s in SEGMENTS[1:]}}
        if any(observed[s] > theoretical[s] for s in SEGMENTS):
            raise ValueError('observed keys exceed declared theoretical count')
    data['_individual_evaluable'] = data[validity] & data['market_quote_valid']
    return data.sort_values(key + [id_column], kind='stable')


def _statistics(errors, midpoint, timestamps):
    if len(errors) == 0:
        return {f'{field}_{unit}': None for unit in ('aud', 'bps')
                for field in ('bias', 'mae', 'rmse', 'median_error', 'abs_p95',
                              'max_abs_error', 'max_abs_time')}
    error = np.asarray(errors, dtype=float)
    mid = np.asarray(midpoint, dtype=float)
    output = {}
    for unit, values in [('aud', error), ('bps', error / mid * 10000)]:
        absolute = np.abs(values)
        index = int(np.argmax(absolute))  # stable sorted first timestamp on ties
        output.update({
            f'bias_{unit}': float(np.mean(values)),
            f'mae_{unit}': float(np.mean(absolute)),
            f'rmse_{unit}': float(np.sqrt(np.mean(values * values))),
            f'median_error_{unit}': float(np.median(values)),
            f'abs_p95_{unit}': float(np.quantile(absolute, .95, method='linear')),
            f'max_abs_error_{unit}': float(absolute[index]),
            f'max_abs_time_{unit}': pd.Timestamp(timestamps.iloc[index]).isoformat().replace('+00:00', 'Z'),
        })
    return output


def _evaluate(data, groups, id_column, model_ids, validity, theoretical, measures):
    metric_rows, audit_rows, common_key_rows = [], [], []
    for identity, group in data.groupby(groups, sort=True, dropna=False):
        if not isinstance(identity, tuple):
            identity = (identity,)
        context = dict(zip(groups, identity))
        base = group.drop_duplicates(TIME).sort_values(TIME)
        common = group.groupby(TIME)['_individual_evaluable'].all()
        common_times = common.index[common]
        selected_base = base[base[TIME].isin(common_times)]
        common_key_rows.extend({**context, TIME: row[TIME], 'session_segment': row['session_segment']}
                               for _, row in selected_base.iterrows())
        for segment in SEGMENTS:
            segment_data = group if segment == 'all' else group[group['session_segment'] == segment]
            common_segment = selected_base if segment == 'all' else selected_base[selected_base['session_segment'] == segment]
            n_common = len(common_segment)
            for model in model_ids:
                own = segment_data[segment_data[id_column] == model].sort_values(TIME)
                n_observed = len(own)
                own_n = int(own['_individual_evaluable'].sum())
                counts = dict(
                    N=n_common, N_common=n_common, N_individual_evaluable=own_n,
                    N_model_valid=int(own[validity].sum()), N_market_valid=int(own['market_quote_valid'].sum()),
                    N_observed=n_observed, N_theoretical=theoretical[segment],
                    N_unobserved=theoretical[segment] - n_observed,
                    N_invalid_model=int((~own[validity]).sum()),
                    N_valid_model_invalid_market=int((own[validity] & ~own['market_quote_valid']).sum()),
                    N_lost_to_intersection=own_n - n_common,
                    common_coverage=n_common / theoretical[segment] if theoretical[segment] else None,
                )
                identifying = {**context, 'segment': segment, id_column: model}
                audit_rows.append({**identifying, **counts})
                selected = own[own[TIME].isin(common_segment[TIME])]
                for measure, rounding, error_function in measures:
                    metric_rows.append({**identifying, 'measure': measure, 'rounding': rounding,
                                        **counts, **_statistics(error_function(selected),
                                                               selected['market_mid_aud'], selected[TIME])})
    return {'metrics': pd.DataFrame(metric_rows), 'sample_audit': pd.DataFrame(audit_rows),
            'common_keys': pd.DataFrame(common_key_rows, columns=groups + [TIME, 'session_segment'])}


def evaluate_pricing(pricing, *, expected_models=PRICING_MODELS, theoretical_counts=None):
    """Evaluate all four values on the per-market/time/reference common sample.

    Returns metrics/sample_audit/common_keys DataFrames. Error is V minus M;
    bps is computed row by row using that same market midpoint. Empty fixed
    segments remain rows with N=0 and missing metrics (not zero errors).
    """
    counts = _counts(theoretical_counts)
    data = _prepare(pricing, 'pricing_model_id', tuple(expected_models), 'model_valid',
                    GROUP, ['value_aud'], counts)
    return _evaluate(data, GROUP, 'pricing_model_id', expected_models, 'model_valid', counts,
                     [('inav', 'none', lambda g: g['value_aud'] - g['market_mid_aud'])])


def evaluate_quotes(quotes, *, expected_pairs=QUOTE_PAIRS, theoretical_counts=None):
    """Evaluate raw and tick center/full-spread/bid/ask on one common sample.

    Each basket count is an independent comparison group. It must already be
    an explicit '1', '5', or 'infinity' string. Formal model values and quote
    outputs come from the calculation modules; this layer only takes differences.
    """
    counts = _counts(theoretical_counts)
    if 'basket_count' not in quotes or not quotes['basket_count'].isin(['1', '5', 'infinity']).all():
        raise ValueError('basket_count must contain strings 1/5/infinity')
    groups = GROUP + ['basket_count']
    numeric = ['bid_raw_aud', 'ask_raw_aud', 'bid_tick_aud', 'ask_tick_aud',
               'center_raw_aud', 'center_tick_aud', 'spread_raw_aud', 'spread_tick_aud',
               'market_bid_aud', 'market_ask_aud']
    data = _prepare(quotes, 'quote_pair_id', tuple(expected_pairs), 'quote_valid', groups, numeric, counts)
    measures = []
    for rounding in ('raw', 'tick'):
        measures.extend([
            ('center', rounding, lambda g, r=rounding: g[f'center_{r}_aud'] - g['market_mid_aud']),
            ('spread', rounding, lambda g, r=rounding: g[f'spread_{r}_aud'] - (g['market_ask_aud'] - g['market_bid_aud'])),
            ('bid', rounding, lambda g, r=rounding: g[f'bid_{r}_aud'] - g['market_bid_aud']),
            ('ask', rounding, lambda g, r=rounding: g[f'ask_{r}_aud'] - g['market_ask_aud']),
        ])
    return _evaluate(data, groups, 'quote_pair_id', expected_pairs, 'quote_valid', counts, measures)
