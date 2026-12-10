"""Portable entry point for the frozen valuation and quote comparisons.

Raw inputs are read locally and never copied to the output directory. The demo
uses explicitly synthetic observations. Empirical reproduction requires locally
licensed CSV exports and the configured historical reference observations.
"""
from __future__ import annotations

from collections import defaultdict
import csv
from decimal import Decimal
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import tempfile

import pandas as pd

from src.intraday.processing import build_intraday_tables, NUMERIC_FIELDS
from src.pricing import calculate_values
from src.spread import calculate_costs, make_quotes
from src.integration.evaluation import evaluate_pricing, evaluate_quotes

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'config/research_parameters.json'
PAIRS = (('T', 'Q0'), ('P2', 'Q0'), ('P2', 'Q1'))


def _records(frame):
    """Convert pandas scalars/missing values into strict JSON-compatible records."""
    return json.loads(frame.to_json(orient='records', date_format='iso', double_precision=15))


def _synthetic_inputs(folder, config, count=180):
    """Create a short deterministic example; these are not observed market prices."""
    headers = ['#RIC', 'Alias Underlying RIC', 'Date-Time', 'GMT Offset', *NUMERIC_FIELDS]
    records = defaultdict(list)
    start = pd.Timestamp(config['time']['target_date_sydney'] + 'T10:00:00', tz='Australia/Sydney').tz_convert('UTC')
    ref = config['pricing_reference']['scenarios']['R0']

    def emit(kind, ric, label, midpoint, width, depth):
        record = dict.fromkeys(headers, '')
        record.update({'#RIC': ric, 'Alias Underlying RIC': 'NQZ26' if kind == 'nq' else '',
                       'Date-Time': label.isoformat(), 'GMT Offset': '0',
                       'Close Bid': format(midpoint - width / 2, '.12f'),
                       'Close Ask': format(midpoint + width / 2, '.12f'),
                       'Close Bid Size': str(depth), 'Close Ask Size': str(depth),
                       'No. Bids': '1', 'No. Asks': '1'})
        records[kind].append(record)

    for i in range(-1, count):
        label = start + pd.Timedelta(seconds=5*i)
        futures = ref['F0_points'] * (1 + 0.0008 * math.sin(i/20))
        fx = ref['X0_usd_per_aud'] * (1 + 0.0003 * math.cos(i/25))
        emit('nq', 'NQc1', label, futures, 0.75, 20)
        emit('fx', 'AUD=', label, fx, 0.00005, 0)
        if i >= 0:
            value = calculate_values(futures, fx, config['basket'], ref)['P2']['value_aud']
            emit('ndq', 'NDQ.AX', label, value + 0.03 + 0.002*math.sin(i/7), 0.02, 10000)
            emit('ndq', 'NDQ.CHA', label, value + 0.025 + 0.003*math.cos(i/8), 0.05, 20000)
    for kind, rows in records.items():
        with (folder/f'{kind}.csv').open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)


def _analyse(folder, config, synthetic):
    decimal_config = json.loads(CONFIG.read_text(), parse_float=Decimal)
    costs_config = decimal_config['cost_reference']
    paths = {key: folder/f'{key}.csv' for key in ('ndq', 'nq', 'fx')}
    tables = build_intraday_tables(paths, config['time'], root=folder,
                                  instruments=config['instruments'],
                                  pricing_reference=None if synthetic else config['pricing_reference'])
    panel = tables['aligned_panel']
    if panel.empty:
        raise ValueError('No ETF observations fall in the configured research window')
    pricing_metrics, quote_metrics, pricing_audit, quote_audit = [], [], [], []

    @lru_cache(maxsize=16384)
    def price_packet(reference_id, ft, xt):
        return calculate_values(ft, xt, config['basket'], config['pricing_reference']['scenarios'][reference_id])

    @lru_cache(maxsize=16384)
    def costs_packet(n, fb, fa, fm, fv, xb, xa, xm, xv):
        return calculate_costs(costs_config, n,
                               dict(bid=fb, ask=fa, mid=fm, quote_valid=fv),
                               dict(bid=xb, ask=xa, mid=xm, quote_valid=xv))

    @lru_cache(maxsize=16384)
    def quote_packet(value, rate):
        return make_quotes(value, rate, costs_config['tick_aud'])

    for _, group in panel.groupby(['market_ric', 'time_scenario_id'], sort=True):
        rows = group.to_dict('records')
        for reference_id in ('R0', 'R1', 'R2'):
            prices, quotes = [], []
            for row in rows:
                base = {key: row[key] for key in ['market_ric', 'market_label_time_utc', 'time_scenario_id',
                        'market_quote_valid', 'market_bid_aud', 'market_ask_aud', 'market_mid_aud', 'session_segment']}
                base['pricing_reference_id'] = reference_id
                ft = float(row['futures_mid_points']) if row['futures_quote_valid'] else None
                xt = float(row['fx_mid_usd_per_aud']) if row['fx_quote_valid'] else None
                priced = price_packet(reference_id, ft, xt)
                for model, packet in priced.items():
                    prices.append({**base, 'pricing_model_id': model, **packet})
                hedge_key = tuple(row[f'{prefix}_{field}_{unit}'] for prefix,unit in [('futures','points'),('fx','usd_per_aud')] for field in ['bid','ask','mid'])
                fb, fa, fm, xb, xa, xm = hedge_key
                for n in (1, 5, 'infinity'):
                    costs = costs_packet(n, fb, fa, fm, bool(row['futures_quote_valid']), xb, xa, xm, bool(row['fx_quote_valid']))
                    for model, qmodel in PAIRS:
                        value = Decimal(str(priced[model]['value_aud'])) if priced[model]['model_valid'] else None
                        cost = costs[qmodel]
                        quoted = quote_packet(value, cost['total_one_side_rate'])
                        valid = bool(priced[model]['model_valid'] and cost['valid'] and quoted['quote_valid'])
                        quotes.append({**base, **quoted, 'quote_valid': valid, 'center_raw_aud': value,
                                       'basket_count': str(n), 'quote_pair_id': model+'+'+qmodel})
            p = evaluate_pricing(pd.DataFrame(prices))
            q = evaluate_quotes(pd.DataFrame(quotes))
            pricing_metrics.extend(_records(p['metrics']))
            quote_metrics.extend(_records(q['metrics']))
            pricing_audit.extend(_records(p['sample_audit']))
            quote_audit.extend(_records(q['sample_audit']))
    market_metrics = []
    selected = tables['canonical_quotes']
    selected = selected.loc[selected['asset_class'].eq('ETF') & selected['in_research_session'] & selected['quote_valid']]
    for ric, group in selected.groupby('ric', sort=True):
        spread = (group['ask']-group['bid'])/group['mid']*10000
        depth = group.loc[group['depth_valid'], 'bid_size']+group.loc[group['depth_valid'], 'ask_size']
        market_metrics.append({'market_ric':ric,'N':len(group),'mean_spread_bps':float(spread.mean()),
                               'median_combined_depth_units':None if depth.empty else float(depth.median())})
    panel_summary = {'rows':len(panel), 'joint_valid_rows':int(panel['joint_quote_valid'].sum()),
                     'rows_per_venue_scenario':_records(panel.groupby(['market_ric','time_scenario_id'],as_index=False).agg(N=('joint_quote_valid','size'),valid=('joint_quote_valid','sum'))),
                     'raw_rows':len(tables['quotes']), 'duplicate_rows_quarantined':len(tables['duplicates_quarantine']),
                     'invalid_time_rows_quarantined':len(tables['invalid_time_quarantine']),
                     'reference_checks':'not_applicable_synthetic' if synthetic else 'passed',
                     'availability_verified':False,'internal_timezone':'UTC','session_timezone':'Australia/Sydney'}
    return {'synthetic':synthetic,'pricing_metrics':pricing_metrics,'quote_metrics':quote_metrics,
            'market_metrics':market_metrics,'pricing_sample_audit':pricing_audit,'quote_sample_audit':quote_audit,
            'panel_summary':panel_summary,
            'input_hashes':{key:hashlib.sha256(path.read_bytes()).hexdigest() for key,path in paths.items()},
            'config_sha256':hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
            'scope':'Core valuation and symmetric cost quotes; forecasting and diagnostic functions are separate experiments.'}


def run_analysis(data_dir=None, output_dir=None, demo=False):
    """Run all core scenarios; return aggregate tables, never raw market records.

    Use exactly one of ``demo=True`` and ``data_dir``. The demo is deliberately
    shorter than the full session; sample-audit coverage uses the full-session
    denominator. An output directory must not already contain any files.
    """
    if bool(demo) == (data_dir is not None):
        raise ValueError('Choose exactly one of demo=True or data_dir')
    output = None if output_dir is None else Path(output_dir).resolve()
    if output is not None and output.exists() and any(output.iterdir()):
        raise FileExistsError('Use an empty output directory to preserve previous results')
    config = json.loads(CONFIG.read_text())
    if demo:
        with tempfile.TemporaryDirectory(prefix='ndq-synthetic-') as scratch:
            folder = Path(scratch)
            _synthetic_inputs(folder,config)
            result = _analyse(folder,config,True)
    else:
        folder = Path(data_dir).resolve()
        result = _analyse(folder,config,False)
    if output is not None:
        output.mkdir(parents=True, exist_ok=True)
        (output/'analysis.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
        for field in ('pricing_metrics','quote_metrics','market_metrics','pricing_sample_audit','quote_sample_audit'):
            pd.DataFrame(result[field]).to_csv(output/(field+'.csv'),index=False)
    return result
