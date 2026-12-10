"""Paired-venue descriptive K-means with training-only robust scaling.

The fixed feature allowlist excludes model errors. Inputs are in-memory
canonical quote tables. Random seeds and fitting parameters are explicit.
"""
from __future__ import annotations

from decimal import Decimal, localcontext
import json

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score
from threadpoolctl import threadpool_limits

FEATURES = [
    'ax_log_spread_ticks', 'ax_log_depth', 'ax_imbalance',
    'cha_log_spread_ticks', 'cha_log_depth', 'cha_imbalance',
    'nq_past_5min_return_sd', 'fx_past_5min_return_sd',
]
RAW_FEATURES = ['ax_spread_ticks', 'ax_depth_units', 'ax_imbalance',
                'cha_spread_ticks', 'cha_depth_units', 'cha_imbalance',
                'nq_past_5min_return_sd', 'fx_past_5min_return_sd']
NAMES = dict(zip(FEATURES, RAW_FEATURES))
KWARGS = dict(n_init=20, algorithm='lloyd', max_iter=300, tol=1e-4)
LIMITATIONS = [
    'Post-observation one-day descriptive time migration, not blind out-of-sample evidence.',
    'A0 bar availability (label+5s) remains an unverified source convention.',
    'Contemporaneous ETF quotes describe the same labelled state, not a real-time prediction.',
    'Cluster labels do not identify inventory, informed trading, adverse selection, or causality.',
    'Market spreads and spread errors share an algebraic component; no inference of economic cause.',
    'No rows are deleted from the original sample or frozen ranking, including extreme opening quotes.',
    'Clusters do not change P2/Q0/Q1 and cannot improve their unconditional full-day RMSE.',
]


def iso(ts):
    return pd.Timestamp(ts).isoformat().replace('+00:00', 'Z')


def jsonable(x):
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (tuple, list)):
        return [jsonable(v) for v in x]
    if isinstance(x, np.ndarray):
        return jsonable(x.tolist())
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return float(x) if np.isfinite(x) else None
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, (pd.Timestamp,)):
        return iso(x)
    return x


def exact_ndq_features(raw, tick):
    """The caller supplies validated flags; no alternative cleaning is applied."""
    bid, ask, bs, ass = [Decimal(raw[k]) for k in
                        ('Close Bid', 'Close Ask', 'Close Bid Size', 'Close Ask Size')]
    spread_ticks = (ask - bid) / tick
    if spread_ticks != spread_ticks.to_integral_value():
        raise ValueError('NDQ spread is not an exact source-price tick multiple')
    depth = bs + ass
    if depth <= 0 or min(bs, ass) < 0:
        raise ValueError('Invalid source quantities despite accepted depth validity')
    with localcontext() as c:
        c.prec = 60
        imbalance = (bs - ass) / depth
    return {'bid': str(bid), 'ask': str(ask), 'mid': str((bid + ask) / 2),
            'spread_ticks': int(spread_ticks), 'depth_units': str(depth),
            'imbalance': float(imbalance)}


def hedge_lookup(canonical, ric):
    lookup = {}
    for row in canonical.loc[canonical.ric.eq(ric)].itertuples(index=False):
        raw = json.loads(row.raw_fields)
        mid = None
        if row.quote_valid:
            mid = (Decimal(raw['Close Bid']) + Decimal(raw['Close Ask'])) / 2
        lookup[row.label_time_utc] = {'valid': bool(row.quote_valid), 'mid': mid,
                                    'available': row.assumed_available_time,
                                    'source_row': int(row.source_row)}
    return lookup


def past_volatility(lookup, decision, bar_seconds=5, return_count=60):
    """61 exact consecutive prices; no previous-valid-row or forward fill."""
    delta = pd.Timedelta(seconds=bar_seconds)
    # An A0 label is available one bar later. Strict < decision excludes label l.
    last_label = decision - 2 * delta
    labels = [last_label - i * delta for i in range(return_count, -1, -1)]
    missing = [iso(t) for t in labels if t not in lookup or not lookup[t]['valid']]
    if missing:
        return np.nan, {'status': 'missing_or_invalid_exact_history',
                        'missing_labels': missing, 'prices_required': return_count + 1}
    rows = [lookup[t] for t in labels]
    if not all(r['available'] < decision for r in rows):
        raise ValueError('Rolling feature includes information at or after decision')
    if not all(r['available'] == t + delta for t, r in zip(labels, rows)):
        raise ValueError('Hedge availability differs from accepted A0 convention')
    with localcontext() as c:
        c.prec = 60
        returns = np.array([float(b['mid'] / a['mid'] - 1)
                            for a, b in zip(rows[:-1], rows[1:])])
    return float(np.std(returns, ddof=1)), {
        'status': 'valid', 'prices_required': return_count + 1,
        'returns_used': len(returns), 'first_label': iso(labels[0]),
        'last_label': iso(labels[-1]), 'last_available': iso(rows[-1]['available']),
        'first_source_row': rows[0]['source_row'], 'last_source_row': rows[-1]['source_row'],
    }


def build_features(canonical, config):
    """Build paired features from canonical quotes; return frame, windows, missing rows."""
    tc = config['time']
    zone = tc['session_filter_timezone']
    day = tc['target_date_sydney']
    start = pd.Timestamp(f"{day} {tc['session_start_inclusive']}", tz=zone).tz_convert('UTC')
    end = pd.Timestamp(f"{day} {tc['session_end_exclusive']}", tz=zone).tz_convert('UTC')
    delta = pd.Timedelta(seconds=int(tc['bar_seconds']))
    labels = pd.date_range(start, end, freq=delta, inclusive='left')
    ndq = canonical.loc[canonical.asset_class.eq('ETF') & canonical.in_research_session]
    rics = [('ax', config['instruments']['ndq_primary']['ric']),
            ('cha', config['instruments']['ndq_supplementary']['ric'])]
    indexed = {}
    for prefix, ric in rics:
        one = ndq.loc[ndq.ric.eq(ric)].set_index('label_time_utc')
        if not one.index.is_unique or set(one.index) != set(labels):
            raise ValueError(f'{ric}: unpaired/duplicate/missing original session labels')
        indexed[prefix] = one
    hedge = {name: hedge_lookup(canonical, config['instruments'][key]['ric'])
             for name, key in [('nq', 'nq_intraday'), ('fx', 'fx')]}
    tick = Decimal(str(config['cost_reference']['tick_aud']))
    features, windows, missing_rows = [], [], []
    for label in labels:
        decision = label + delta
        local = label.tz_convert(zone)
        record = {'label_time_utc': iso(label), 'decision_time_utc': iso(decision),
                  'label_time_sydney': local.isoformat(),
                  'fit_phase': 'train' if local.hour < 14 else 'transfer',
                  'block': '10_12' if local.hour < 12 else '12_14' if local.hour < 14 else '14_16',
                  'availability_verified': False}
        reasons = []
        for prefix, _ in rics:
            row = indexed[prefix].loc[label]
            if not bool(row.quote_valid):
                raise ValueError('Session quote is no longer valid under the original validation rules')
            if row.assumed_available_time != decision:
                raise ValueError('NDQ A0 availability mismatch')
            record['session_segment'] = row.session_segment
            record[prefix + '_source_row'] = int(row.source_row)
            raw = json.loads(row.raw_fields)
            # Price evidence stays available even when a size feature is missing.
            bid, ask = Decimal(raw['Close Bid']), Decimal(raw['Close Ask'])
            spread_ticks = (ask - bid) / tick
            if spread_ticks != spread_ticks.to_integral_value():
                raise ValueError('NDQ spread is not an exact source-price tick multiple')
            record[prefix + '_bid'] = str(bid)
            record[prefix + '_ask'] = str(ask)
            record[prefix + '_mid'] = str((bid + ask) / 2)
            record[prefix + '_spread_ticks'] = int(spread_ticks)
            record[prefix + '_log_spread_ticks'] = float(np.log1p(int(spread_ticks)))
            if not bool(row.depth_valid):
                reasons.append(prefix + '_invalid_depth')
                for feature in ('depth_units', 'log_depth', 'imbalance'):
                    record[prefix + '_' + feature] = np.nan
            else:
                exact = exact_ndq_features(raw, tick)
                for key, value in exact.items():
                    record[prefix + '_' + key] = value
                record[prefix + '_log_spread_ticks'] = float(np.log1p(exact['spread_ticks']))
                record[prefix + '_log_depth'] = float(np.log1p(float(exact['depth_units'])))
        for name, lookup in hedge.items():
            value, audit = past_volatility(lookup, decision, int(tc['bar_seconds']))
            record[name + '_past_5min_return_sd'] = value
            windows.append({'label_time_utc': iso(label), 'hedge': name,
                            'decision_time_utc': iso(decision), **audit})
            if not np.isfinite(value):
                reasons.append(name + '_history_unavailable')
                missing_rows.append({'label_time_utc': iso(label), 'hedge': name, **audit})
        record['feature_valid'] = not reasons
        record['feature_exclusion_reasons'] = ';'.join(reasons)
        features.append(record)
    frame = pd.DataFrame(features)
    for feature in FEATURES:
        if feature not in frame:
            frame[feature] = np.nan
    # This is coverage accounting, never a modified production sample.
    return frame, windows, missing_rows


def fit_scaler(frame, columns):
    array = frame[columns].to_numpy(dtype=float)
    median = np.median(array, axis=0)
    lower, upper = np.quantile(array, [1/4, 3/4], axis=0, method='linear')
    iqr = upper - lower
    keep = iqr > 0
    if not keep.any():
        raise ValueError('Every feature has zero training IQR')
    return {'columns': columns, 'median': median, 'iqr': iqr,
            'keep': keep, 'removed_zero_iqr': [c for c, use in zip(columns, keep) if not use]}


def transform(frame, scaler):
    array = frame[scaler['columns']].to_numpy(dtype=float)
    keep = scaler['keep']
    return (array[:, keep] - scaler['median'][keep]) / scaler['iqr'][keep]


def fit_variant(frame, name, columns, k=3, seed=3666, train_block=None):
    valid = frame.feature_valid.to_numpy(dtype=bool)
    fit = valid & (frame.fit_phase.eq('train').to_numpy() if train_block is None
                   else frame.block.eq(train_block).to_numpy())
    scaler = fit_scaler(frame.loc[fit], columns)
    model = KMeans(n_clusters=k, random_state=seed, **KWARGS)
    with threadpool_limits(limits=1):
        model.fit(transform(frame.loc[fit], scaler))
        labels = np.full(len(frame), -1, dtype=int)
        labels[valid] = model.predict(transform(frame.loc[valid], scaler))
    keep = scaler['keep']
    restored = np.tile(scaler['median'], (k, 1))
    restored[:, keep] = model.cluster_centers_ * scaler['iqr'][keep] + scaler['median'][keep]
    center_rows = []
    for cluster, values in enumerate(restored):
        row = {'variant': name, 'cluster': cluster}
        for feature, value in zip(columns, values):
            # Removed columns are median anchors, not coordinates used by K-means.
            row[NAMES[feature]] = float(np.expm1(value)) if '_log_' in feature else float(value)
        center_rows.append(row)
    metadata = {'variant': name, 'features': columns, 'k': k, 'seed': seed, **KWARGS,
                'train_block': train_block or '10_14', 'fit_n': int(fit.sum()),
                'assign_n': int(valid.sum()), 'train_inertia': float(model.inertia_),
                'iterations': int(model.n_iter_), 'scaler': scaler,
                'centers_scaled': model.cluster_centers_,
                'removed_center_columns_are_median_anchors': True}
    return labels, metadata, center_rows


def build_rules(frame):
    rules = pd.DataFrame({'session': frame.session_segment})
    cut_records = []
    train = frame.fit_phase.eq('train') & frame.feature_valid
    for feature in ['ax_spread_ticks', 'cha_spread_ticks', 'ax_depth_units', 'cha_depth_units']:
        values = frame[feature].astype(float)
        original = np.quantile(values.loc[train], [1/3, 2/3], method='linear')
        cuts = np.unique(original)
        # Lower group includes the boundary: <= q1, (q1,q2], > q2.
        groups = np.searchsorted(cuts, values, side='left')
        rules[feature + '_tertile'] = ['bin' + str(g) if np.isfinite(v) else 'missing'
                                      for g, v in zip(groups, values)]
        cut_records.append({'rule': feature + '_tertile', 'original_cuts': original,
                            'unique_cuts': cuts, 'duplicates_removed': len(original) - len(cuts),
                            'boundary': 'lower group includes equality',
                            'fit_n': int(train.sum())})
    for feature in ['ax_imbalance', 'cha_imbalance']:
        values = frame[feature].astype(float)
        rules[feature + '_fixed'] = pd.cut(values, [-np.inf, -1/3, 1/3, np.inf],
                                          labels=['low', 'balanced', 'high'], right=True).astype(str)
        cut_records.append({'rule': feature + '_fixed', 'cuts': [-1/3, 1/3],
                            'boundary': 'low<=-1/3; -1/3<balanced<=1/3; high>1/3'})
    rules['joint_spread_bins'] = rules.ax_spread_ticks_tertile + '|' + rules.cha_spread_ticks_tertile
    return rules, cut_records


def phases(frame):
    return [('all', np.ones(len(frame), dtype=bool)),
            ('train_10_14', frame.fit_phase.eq('train').to_numpy()),
            ('transfer_14_16', frame.fit_phase.eq('transfer').to_numpy())] + [
                (str(segment), frame.session_segment.eq(segment).to_numpy())
                for segment in ['open', 'middle', 'close']]


def group_metrics(frame, groups, errors):
    records = []
    for method in groups:
        group = groups[method].astype(str).to_numpy()
        for phase, use in phases(frame):
            for label in sorted(set(group[use])):
                keep = use & (group == label)
                for market, units in errors.items():
                    for unit, array in units.items():
                        a = array[keep]
                        sse = float(np.dot(a, a))
                        phase_sse = float(np.dot(array[use], array[use]))
                        full_sse = float(np.dot(array, array))
                        records.append({'grouping': method, 'phase': phase, 'group': label,
                          'market': market, 'error_unit': unit, 'n': int(keep.sum()),
                          'phase_n': int(use.sum()), 'full_day_n': len(frame),
                          'bias': float(a.mean()), 'mae': float(np.abs(a).mean()),
                          'rmse': float(np.sqrt(np.mean(a*a))), 'sse': sse,
                          'phase_sse_denominator': phase_sse, 'sse_fraction_of_phase': sse/phase_sse,
                          'full_day_sse_denominator': full_sse, 'sse_fraction_of_full_day': sse/full_sse})
    return pd.DataFrame(records)


def agreement_tables(frame, assignments, rules):
    summary, crosstabs = [], []
    primary = assignments.main_k3.to_numpy()
    comparators = {**{name: assignments[name].to_numpy() for name in assignments if name != 'main_k3'},
                   **{name: rules[name].astype(str).to_numpy() for name in rules}}
    for name, other in comparators.items():
        for phase, mask in phases(frame):
            keep = mask & frame.feature_valid.to_numpy()
            aa, bb = primary[keep].astype(str), other[keep].astype(str)
            if len(aa) < 2:
                continue
            table = pd.crosstab(pd.Series(aa, name='cluster'), pd.Series(bb, name='comparison_group'))
            summary.append({'comparator': name, 'phase': phase, 'n': len(aa),
                            'adjusted_rand_index': float(adjusted_rand_score(aa, bb)),
                            'normalized_mutual_information': float(normalized_mutual_info_score(aa, bb)),
                            'cluster_to_rule_purity': float(table.max(axis=1).sum()/len(aa)),
                            'rule_to_cluster_purity': float(table.max(axis=0).sum()/len(aa))})
            for cluster in table.index:
                for label in table.columns:
                    crosstabs.append({'comparator': name, 'phase': phase, 'main_cluster': str(cluster),
                                      'comparison_group': str(label), 'n': int(table.loc[cluster, label])})
    return pd.DataFrame(summary), pd.DataFrame(crosstabs)


def state_profiles(frame, assignments):
    records = []
    raw = frame[RAW_FEATURES].astype(float)
    for method in assignments:
        group = assignments[method].to_numpy()
        for phase, use in phases(frame):
            for label in sorted(set(group[use])):
                keep = use & (group == label)
                for feature in RAW_FEATURES:
                    v = raw.loc[keep, feature].dropna()
                    records.append({'variant': method, 'phase': phase, 'cluster': int(label),
                                    'feature': feature, 'n': int(keep.sum()), 'valid_feature_n': len(v),
                                    'fraction_of_phase': float(keep.sum()/use.sum()),
                                    'mean': float(v.mean()), 'median': float(v.median()),
                                    'minimum': float(v.min()), 'maximum': float(v.max())})
    return pd.DataFrame(records)
