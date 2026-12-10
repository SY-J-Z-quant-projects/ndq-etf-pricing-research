"""Recompute forward midpoint and quote comparisons from local input CSVs.

Input records stay in memory; only aggregate comparison metrics are written.
The clock, Decimal arithmetic and error aggregation follow the saved study.
"""
from __future__ import annotations

from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, localcontext
import hashlib
import json
from pathlib import Path
import tempfile
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from src.intraday.processing import build_intraday_tables
from src.pipeline import _synthetic_inputs
from src.pricing import calculate_values
from src.spread import calculate_costs, make_quotes
from src.spread.directional import directional
from src.forecasting.models import build_predictions
from src.forecasting.quotes import build_quotes

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / 'config/research_parameters.json'
BAR = timedelta(seconds=5)
NONHEDGE = ('fixed_creation_rate', 'variable_creation_rate', 'margin_rate', 'basis_rate')
OUTPUT_TABLES = ('pricing_metrics', 'quote_metrics', 'quote_error_decomposition')


def _iso(value):
    return value.isoformat().replace('+00:00', 'Z')


def _number17(value):
    """Retain the original canonical float64-to-Decimal 17-digit boundary."""
    return D(format(float(value), '.17g'))


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_forward_panel(canonical, aligned, config):
    """Construct the complete paired session using the fixed forward clock.

    ``canonical`` and ``aligned`` are the two DataFrames produced by
    build_intraday_tables. The complete 4,320-label, two-venue session is
    required: invalid or missing targets/hedges cause an error, never filling
    or silent sample reduction. Raw NDQ bid/ask strings retain exact Decimal
    values; hedge prices use the validated 17-significant-digit serialization.
    """
    tc = config['time']
    if (tc['bar_seconds'] != 5 or tc['primary_available_delay_seconds'] != 5
            or tc['bar_convention_verified'] is not False
            or tc['session_start_inclusive'] != '10:00:00'
            or tc['session_end_exclusive'] != '16:00:00'):
        raise ValueError('This study requires the unchanged 10:00–16:00 five-second assumed clock')
    zone = ZoneInfo('Australia/Sydney')
    start = datetime.fromisoformat(tc['target_date_sydney'] + 'T10:00:00').replace(tzinfo=zone).astimezone(timezone.utc)
    labels = [start + i * BAR for i in range(4320)]
    venues = ('NDQ.AX', 'NDQ.CHA')
    instrument_names = tuple(config['instruments'][key]['ric'] for key in ('ndq_primary', 'ndq_supplementary', 'nq_intraday', 'fx'))
    if instrument_names != (*venues, 'NQc1', 'AUD='):
        raise ValueError('The configured instrument universe differs from this forward study')
    paired = aligned.loc[aligned['time_scenario_id'].eq('A0')]
    keys = list(zip(paired['market_ric'], paired['market_label_time_utc']))
    expected = {(venue, label) for venue in venues for label in labels}
    if len(keys) != len(expected) or set(keys) != expected or not paired['joint_quote_valid'].all():
        raise ValueError('Require all 4,320 valid paired target labels; do not delete invalid targets')
    if not (paired['decision_time_utc'] == paired['market_label_time_utc'] + BAR).all():
        raise ValueError('Aligned target availability differs from label+5 seconds')
    same_lookup = {(row['market_ric'], row['market_label_time_utc']): row for row in paired.to_dict('records')}
    if canonical.duplicated(['ric', 'label_time_utc']).any():
        raise ValueError('Canonical source keys are not unique')
    canon = {(row['ric'], row['label_time_utc']): row for row in canonical.to_dict('records')}
    # Validate the exact hedge window before calculating any forecast.
    for label in labels:
        for ric in ('NQc1', 'AUD='):
            row = canon.get((ric, label - BAR))
            if row is None or not row['quote_valid'] or row['assumed_available_time'] != label:
                raise ValueError('Missing or invalid exact prior hedge; availability must equal decision')
    basket, ref, ce = config['basket'], config['pricing_reference']['scenarios']['R0'], config['cost_reference']
    result = []
    for index, target in enumerate(labels):
        hedge_label = target - BAR
        f, x = canon['NQc1', hedge_label], canon['AUD=', hedge_label]
        def hedge(row):
            return {name: _number17(row[name]) for name in ('bid', 'ask', 'mid')} | {'quote_valid': True}
        fquote, xquote = hedge(f), hedge(x)
        values = calculate_values(fquote['mid'], xquote['mid'], basket, ref)
        if not all(values[model]['model_valid'] for model in ('P2', 'T')):
            raise ValueError('Known hedge inputs do not yield valid valuation')
        v, tv = D(str(values['P2']['value_aud'])), D(str(values['T']['value_aud']))
        costs = calculate_costs(ce, 1, fquote, xquote)
        if not all(costs[model]['valid'] for model in ('Q0', 'Q1')):
            raise ValueError('Known hedge inputs do not yield valid quote costs')
        with localcontext() as context:
            context.prec = 120
            c = sum((costs['Q1'][name] for name in NONHEDGE), D(0))
            marginal = costs['Q1']['margin_rate'] + costs['Q1']['basis_rate']
            direct = directional(fquote['bid'], fquote['ask'], xquote['bid'], xquote['ask'],
                                 basket, ref, v, c, ce['tick_aud'], make_quotes)
        q0 = make_quotes(v, costs['Q0']['total_one_side_rate'], ce['tick_aud'])
        q1 = make_quotes(v, costs['Q1']['total_one_side_rate'], ce['tick_aud'])
        current = same_lookup['NDQ.AX', target]
        same = calculate_values(_number17(current['futures_mid_points']), _number17(current['fx_mid_usd_per_aud']), basket, ref)
        with localcontext() as context:
            context.prec = 100
            record = {
                'target_label_utc': _iso(target), 'decision_utc': _iso(target),
                'target_available_utc': _iso(target + BAR),
                'hedge_label_utc': _iso(hedge_label), 'hedge_available_utc': _iso(target),
                'session_segment': current['session_segment'],
                'phase': 'train' if index < 1440 else ('validation' if index < 2880 else 'holdout'),
                'p2_known_aud': v, 't_known_aud': tv, 'pd_known_aud': direct['p_d_center_aud'],
                'L_known_aud': direct['lower_proxy_aud'], 'U_known_aud': direct['upper_proxy_aud'],
                'q0_half_aud': (q0['ask_raw_aud'] - q0['bid_raw_aud']) / 2,
                'q1_half_aud': (q1['ask_raw_aud'] - q1['bid_raw_aud']) / 2,
                'nonhedge_rate': c, 'marginal_rate': marginal, 'tick_aud': ce['tick_aud'],
                'same_label_p2_aud': D(str(same['P2']['value_aud'])),
            }
            for venue, prefix in (('NDQ.AX', 'ax'), ('NDQ.CHA', 'cha')):
                source = canon[venue, target]
                raw = json.loads(source['raw_fields'])
                bid, ask = D(raw['Close Bid']), D(raw['Close Ask'])
                if float(bid) != float(source['bid']) or float(ask) != float(source['ask']):
                    raise ValueError('Original NDQ prices differ from their validated numeric identity')
                record.update({prefix + '_bid_aud': bid, prefix + '_ask_aud': ask,
                               prefix + '_mid_aud': (bid + ask) / 2})
            result.append(record)
    return result


def group_masks(panel):
    frame = pd.DataFrame(panel)
    for scope, start in [('all_targets', 0), ('mature_common', 361)]:
        base = np.arange(len(panel)) >= start
        if not base.any():
            continue
        yield scope, 'all', base
        for segment in ('open', 'middle', 'close'):
            mask = base & (frame.session_segment == segment).to_numpy()
            if mask.any():
                yield scope, 'segment:' + segment, mask
        for phase in ('train', 'validation', 'holdout'):
            mask = base & (frame.phase == phase).to_numpy()
            if mask.any():
                yield scope, 'phase:' + phase, mask
            for seg in ('open', 'middle', 'close'):
                both = mask & (frame.session_segment == seg).to_numpy()
                if both.any():
                    yield scope, 'phase:' + phase + '/segment:' + seg, both


def evaluate_forecasts(panel, predictions, quotes):
    labels = [r['target_label_utc'] for r in panel]
    masks = list(group_masks(panel))
    results = [[], []]
    for kind, records, store in [
        ('pricing', predictions, results[0]),
        ('quote', quotes, results[1]),
    ]:
        frame = pd.DataFrame(records)
        if frame.duplicated(['target_label_utc', 'model', 'venue']).any():
            raise ValueError('Duplicate prediction keys')
        for (model, venue), group in frame.groupby(['model', 'venue'], sort=True):
            group = group.set_index('target_label_utc').loc[labels]
            for market in (('NDQ.AX', 'NDQ.CHA') if venue == 'BOTH' else (venue,)):
                prefix = 'ax' if market == 'NDQ.AX' else 'cha'
                mid = np.array([float(r[prefix + '_mid_aud']) for r in panel])
                targets = {
                    'bid': np.array([float(r[prefix + '_bid_aud']) for r in panel]),
                    'ask': np.array([float(r[prefix + '_ask_aud']) for r in panel]),
                    'center': mid,
                }
                targets['spread'] = targets['ask'] - targets['bid']
                measures = (
                    [('none', 'price', 'prediction_aud', mid)] if kind == 'pricing'
                    else [
                        (rnd, measure, measure + '_' + rnd + '_aud', targets[measure])
                        for rnd in ('raw', 'tick')
                        for measure in ('center', 'spread', 'bid', 'ask')
                    ]
                )
                for rounding, measure, column, target in measures:
                    values = np.array([float(v) for v in group[column]])
                    for unit, scale in [('aud', np.ones(len(mid))), ('bps', 10000 / mid)]:
                        errors = (values - target) * scale
                        for scope, name, mask in masks:
                            e = errors[mask]
                            b = float(e.mean())
                            mse = float(np.mean(e * e))
                            store.append({
                                'market_ric': market,
                                'model': model,
                                'scope': scope,
                                'group': name,
                                'rounding': rounding,
                                'measure': measure,
                                'unit': unit,
                                'N': int(mask.sum()),
                                'Bias': b,
                                'MAE': float(np.abs(e).mean()),
                                'RMSE': float(np.sqrt(mse)),
                                'MeanPrediction': float(np.mean(values[mask] * scale[mask])),
                                'MeanTarget': float(np.mean(target[mask] * scale[mask])),
                                'SquaredBiasShare': b * b / mse if mse else 0.0,
                            })

    # Width uses the original Decimal difference before conversion to float.
    # Keep the signed cross term: it separates endpoint error cancellation.
    decomposition = []
    frame = pd.DataFrame(quotes)
    for (model, venue), group in frame.groupby(['model', 'venue'], sort=True):
        group = group.set_index('target_label_utc').loc[labels]
        for market in (('NDQ.AX', 'NDQ.CHA') if venue == 'BOTH' else (venue,)):
            prefix = 'ax' if market == 'NDQ.AX' else 'cha'
            mid = np.array([float(r[prefix + '_mid_aud']) for r in panel])
            width = np.array([
                float(r[prefix + '_ask_aud'] - r[prefix + '_bid_aud'])
                for r in panel
            ])
            for rounding in ('raw', 'tick'):
                ec = np.array([float(v) for v in group['center_' + rounding + '_aud']]) - mid
                ew = np.array([float(v) for v in group['spread_' + rounding + '_aud']]) - width
                for scope, name, mask in masks:
                    if scope != 'all_targets' or name not in ('all', 'phase:holdout'):
                        continue
                    c, w = ec[mask], ew[mask]
                    cross = float(np.mean(c * w))
                    base = float(np.mean(c * c) + np.mean(w * w) / 4)
                    decomposition.append({
                        'market_ric': market,
                        'model': model,
                        'rounding': rounding,
                        'group': name,
                        'unit': 'AUD_squared',
                        'N': int(mask.sum()),
                        'center_mse': float(np.mean(c * c)),
                        'width_mse_quarter': float(np.mean(w * w) / 4),
                        'cross_mean_center_times_width': cross,
                        'bid_mse_identity': base - cross,
                        'ask_mse_identity': base + cross,
                    })
    return {
        'pricing_metrics': results[0],
        'quote_metrics': results[1],
        'quote_error_decomposition': decomposition,
    }

def _guard_output(output):
    if output.is_symlink() or (output.exists() and not output.is_dir()):
        raise ValueError('Use a regular output directory')
    if output.exists() and any(output.iterdir()):
        raise FileExistsError('Use an empty output directory to preserve previous results')


def _run_local(folder, synthetic):
    ordinary = json.loads(CONFIG.read_text())
    cfg = json.loads(CONFIG.read_text(), parse_float=D)
    paths = {key: folder / (key + '.csv') for key in ('ndq', 'nq', 'fx')}
    before = {key: _sha(path) for key, path in paths.items()}
    config_sha = _sha(CONFIG)
    tables = build_intraday_tables(paths, ordinary['time'], root=folder,
                                   instruments=ordinary['instruments'],
                                   pricing_reference=None if synthetic else ordinary['pricing_reference'])
    panel = build_forward_panel(tables['canonical_quotes'], tables['aligned_panel'], cfg)
    predictions = build_predictions(panel)
    quotes = build_quotes(panel, predictions)
    if len(predictions) != 4320 * 13 or len(quotes) != 4320 * 20:
        raise AssertionError('Unexpected forecast model coverage')
    aggregate = evaluate_forecasts(panel, predictions, quotes)
    if before != {key: _sha(path) for key, path in paths.items()} or config_sha != _sha(CONFIG):
        raise ValueError('Inputs changed during calculation')
    receipt = {
        'synthetic': synthetic, 'status': 'completed', 'input_sha256': before,
        'config_sha256': config_sha, 'sources_unchanged': True,
        'N_target_labels': len(panel), 'paired_target_observations': 2 * len(panel),
        'pricing_predictions': len(predictions), 'quote_predictions': len(quotes),
        'phases': dict(Counter(row['phase'] for row in panel)),
        'segments': dict(Counter(row['session_segment'] for row in panel)),
        'mature_common_labels': len(panel) - 361,
        'availability_verified': False,
        'timing': 'Decision t; target revealed t+5s; hedge t-5 available t; strict market history ends t-10; boundary baseline ends t-5.',
        'numeric_convention': 'Canonical hedge float64 values serialized with 17 significant digits; original NDQ bid/ask strings use Decimal; no stored empirical outputs are inputs.',
        'scope': 'Forward midpoint and quote comparisons; a market-prediction task, not same-label NAV evaluation or trading profitability.',
        'outputs_are_aggregate_only': True,
    }
    return {'receipt': receipt, **aggregate}


def run_forecast(data_dir=None, output_dir=None, demo=False):
    """Run the full-session forecast comparison and write aggregate tables only.

    Choose exactly one of demo=True or data_dir. The deterministic demo uses
    synthetic quotes and does not reproduce the saved empirical findings.
    A new or empty destination is required; raw inputs and per-label model
    outputs are never written by this entry point.
    """
    if bool(demo) == (data_dir is not None):
        raise ValueError('Choose exactly one of demo=True or data_dir')
    output = None if output_dir is None else Path(output_dir).resolve()
    # Reject the supplied path itself before resolving a possible symlink.
    if output_dir is not None and Path(output_dir).is_symlink():
        raise ValueError('Use a regular output directory')
    if output is not None:
        _guard_output(output)
    with localcontext() as context:
        context.prec = 28
        if demo:
            with tempfile.TemporaryDirectory(prefix='ndq-forward-synthetic-') as scratch:
                folder = Path(scratch)
                _synthetic_inputs(folder, json.loads(CONFIG.read_text()), count=4320)
                result = _run_local(folder, True)
        else:
            result = _run_local(Path(data_dir).resolve(), False)
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.ndq-forward-stage-', dir=output.parent) as scratch:
            stage = Path(scratch)
            for field in OUTPUT_TABLES:
                records = result[field]
                with (stage / (field + '.csv')).open('w', encoding='utf-8', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator='\n')
                    writer.writeheader(); writer.writerows(records)
            result['receipt']['output_sha256'] = {field + '.csv': _sha(stage / (field + '.csv')) for field in OUTPUT_TABLES}
            (stage / 'receipt.json').write_text(json.dumps(result['receipt'], indent=2, allow_nan=False) + '\n')
            _guard_output(output)
            output.mkdir(parents=True, exist_ok=True)
            for path in stage.iterdir():
                path.replace(output / path.name)
    return result
