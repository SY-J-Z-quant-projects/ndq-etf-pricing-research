"""Baseline aggregate diagnostics from synthetic or authorised local quotes.

The command recalculates contemporaneous R0/A0 research summaries. It uses
same-label hedges available at label+5 seconds, not the forward decision clock.
Original quotes and individual model outputs stay in memory.
"""
from __future__ import annotations

import csv
from decimal import Decimal, localcontext
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd

from src.intraday.processing import build_intraday_tables
from src.pipeline import _synthetic_inputs
from src.pricing import calculate_values
from src.spread import calculate_costs, make_quotes
from .microstructure import summarize_microstructure
from .errors import diagnose_rows
from .venues import summarize_venues
from .contributions import COMPONENTS, input_contributions, fixed_fee_comparisons
from .sensitivity import core_diagnostics

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / 'config/research_parameters.json'
PAIRS = (('T', 'Q0'), ('P2', 'Q0'), ('P2', 'Q1'))


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _text(value):
    """Recreate the canonical CSV boundary without writing source records."""
    if value is None or pd.isna(value):
        return ''
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat().replace('+00:00', 'Z')
    if isinstance(value, (float, np.floating)):
        return format(float(value), '.17g')
    return str(value)


def _safe(value):
    if isinstance(value, dict):
        return {str(key): _safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(item) for item in value]
    if isinstance(value, np.generic):
        return _safe(value.item())
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat().replace('+00:00', 'Z')
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, Decimal):
        return str(value)
    return value


def _records(frame):
    return _safe(frame.to_dict('records'))


def build_baseline_tables(aligned, decimal_config):
    """Create validated R0/A0 value and quote tables solely in memory.

    Return (pricing, quotes, common_keys), all DataFrames. Model/market keys use
    UTC Z strings and validity fields use explicit CSV-style True/False strings.
    Market and hedge float64 fields preserve 17 significant digits, while each
    pricing float uses its original scalar representation before Decimal quotes.
    Both markets require the complete 4,320-label study session. Quote scenarios
    are T+Q0, P2+Q0 and P2+Q1 at one, five and infinite basket counts.
    """
    cfg = decimal_config
    if (cfg['models']['beta_final'] is not None or cfg['models']['beta_baseline'] != 1
            or tuple(cfg['models']['pricing']) != ('T', 'P0', 'P1', 'P2')):
        raise ValueError('Require the fixed T/P0/P1/P2 unit-beta baseline')
    tc = cfg['time']
    start = pd.Timestamp(tc['target_date_sydney'] + 'T10:00:00', tz='Australia/Sydney').tz_convert('UTC')
    grid = pd.date_range(start, periods=4320, freq='5s')
    markets = ('NDQ.AX', 'NDQ.CHA')
    if (tc['bar_seconds'] != 5 or tc['primary_available_delay_seconds'] != 5
            or tc['session_start_inclusive'] != '10:00:00'
            or tc['session_end_exclusive'] != '16:00:00'
            or tc['bar_convention_verified'] is not False):
        raise ValueError('Require the fixed five-second assumed session clock')
    panel = aligned.loc[aligned.time_scenario_id.eq('A0')].copy()
    keys = list(zip(panel.market_ric, panel.market_label_time_utc))
    expected = {(market, label) for market in markets for label in grid}
    if len(keys) != len(expected) or set(keys) != expected or not panel.joint_quote_valid.all():
        raise ValueError('Require all 4,320 valid paired labels; do not shrink the sample')
    if not (panel.decision_time_utc == panel.market_label_time_utc + pd.Timedelta(seconds=5)).all():
        raise ValueError('A0 target availability must equal label+5 seconds')
    for prefix in ('futures', 'fx'):
        if (not panel[prefix + '_label_time_utc'].eq(panel.market_label_time_utc).all()
                or not panel[prefix + '_available_time_utc'].eq(panel.decision_time_utc).all()):
            raise ValueError('A0 requires exact same-label hedge observations')
    panel = panel.sort_values(['market_ric', 'market_label_time_utc'])
    basket = cfg['basket']
    ref = cfg['pricing_reference']['scenarios']['R0']
    ce = cfg['cost_reference']

    @lru_cache(maxsize=10000)
    def prices(ft, xt):
        return calculate_values(ft, xt, basket, ref)

    @lru_cache(maxsize=20000)
    def costs(n, fb, fa, fm, xb, xa, xm):
        return calculate_costs(ce, n, dict(bid=fb, ask=fa, mid=fm, quote_valid=True),
                               dict(bid=xb, ask=xa, mid=xm, quote_valid=True))

    @lru_cache(maxsize=30000)
    def quote(value, rate):
        return make_quotes(value, rate, ce['tick_aud'])

    pricing_rows, quote_rows, common_rows = [], [], []
    for record in panel.to_dict('records'):
        base = {key: _text(value) for key, value in record.items()}
        base['pricing_reference_id'] = 'R0'
        ft, xt = Decimal(base['futures_mid_points']), Decimal(base['fx_mid_usd_per_aud'])
        priced = prices(ft, xt)
        if not all(packet['model_valid'] for packet in priced.values()):
            raise ValueError('A declared valid baseline has invalid valuation inputs')
        common_rows.append({key: base[key] for key in (
            'market_ric', 'market_label_time_utc', 'session_segment',
            'time_scenario_id', 'pricing_reference_id')})
        for model, packet in priced.items():
            pricing_rows.append({**base, 'pricing_model_id': model,
                                 'value_aud': str(packet['value_aud']), 'model_valid': 'True'})
        hedge = tuple(Decimal(base[f'{prefix}_{field}_{unit}'])
                      for prefix, unit in (('futures', 'points'), ('fx', 'usd_per_aud'))
                      for field in ('bid', 'ask', 'mid'))
        for n, n_text, scenario in ((1, '1', 'n1'), (5, '5', 'n5'), ('infinity', 'infinity', 'no_fixed_fee')):
            rate = costs(n, *hedge)
            for model, qmodel in PAIRS:
                value = Decimal(str(priced[model]['value_aud']))
                cost = rate[qmodel]
                if not cost['valid']:
                    raise ValueError('A declared valid baseline has invalid quote costs')
                quoted = quote(value, cost['total_one_side_rate'])
                if not quoted['quote_valid']:
                    raise ValueError('Invalid quote in the complete baseline sample')
                quote_rows.append({
                    **base, 'pricing_model_id': model, 'quote_model_id': qmodel,
                    'quote_pair_id': model + '+' + qmodel, 'cost_reference_id': ce['id'],
                    'basket_count': n_text, 'fixed_fee_scenario': scenario,
                    'model_valid': 'True', 'cost_valid': 'True', 'quote_valid': 'True',
                    **{key: str(item) if isinstance(item, Decimal) else item for key, item in quoted.items()},
                    'value_aud': str(value), 'center_raw_aud': str(value), 'tick_aud': str(ce['tick_aud']),
                    **{key: str(cost[key]) for key in COMPONENTS},
                    'total_one_side_rate': str(cost['total_one_side_rate']),
                })
    return pd.DataFrame(pricing_rows), pd.DataFrame(quote_rows), pd.DataFrame(common_rows)


def _demo_inputs(folder, config):
    """Full synthetic session with both active and unchanged hedge intervals."""
    _synthetic_inputs(folder, config, count=4320)
    for key in ('nq', 'fx'):
        path = folder / (key + '.csv')
        with path.open(newline='') as stream:
            reader = csv.DictReader(stream)
            fields, rows = reader.fieldnames, list(reader)
        previous = None
        for index, row in enumerate(rows):
            inactive = index % (7 if key == 'fx' else 11) == 0 and previous is not None
            if inactive:
                row['Close Bid'], row['Close Ask'] = previous
                row['No. Bids'] = row['No. Asks'] = '0'
            previous = row['Close Bid'], row['Close Ask']
        with path.open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)


def _calculate(folder, synthetic):
    ordinary = json.loads(CONFIG.read_text())
    cfg = json.loads(CONFIG.read_text(), parse_float=Decimal)
    paths = {key: folder / (key + '.csv') for key in ('ndq', 'nq', 'fx')}
    before = {key: _sha(path) for key, path in paths.items()}
    config_hash = _sha(CONFIG)
    data = build_intraday_tables(paths, ordinary['time'], root=folder,
                                 instruments=ordinary['instruments'],
                                 pricing_reference=None if synthetic else ordinary['pricing_reference'])
    canonical, aligned = data['canonical_quotes'], data['aligned_panel']
    pricing, quotes, common = build_baseline_tables(aligned, cfg)
    micro = summarize_microstructure(canonical, ordinary['time'])
    price_rows = pricing.loc[pricing.market_ric.eq('NDQ.AX') & pricing.pricing_model_id.eq('P2')].to_dict('records')
    quote_rows = quotes.loc[quotes.market_ric.eq('NDQ.AX') & quotes.pricing_model_id.eq('P2') & quotes.basket_count.eq('1')].to_dict('records')
    errors = diagnose_rows(price_rows, quote_rows, {row['market_label_time_utc'] for row in price_rows})
    observations = [{key: _text(value) for key, value in row.items()}
                    for row in micro['observations'].to_dict('records')]
    venues = summarize_venues(pricing.to_dict('records'), observations,
                              common.to_dict('records'), ordinary, microstructure=micro)
    changes, hedge = input_contributions(pricing, quotes)
    fees = fixed_fee_comparisons(quotes)
    # The sensitivity formulas read floats, as did the original round-trip CSV.
    numeric_prices = pricing.copy()
    numeric_prices['value_aud'] = numeric_prices['value_aud'].map(float)
    numeric_quotes = quotes.copy()
    for field in ('bid_tick_aud', 'ask_tick_aud', 'spread_raw_aud'):
        numeric_quotes[field] = numeric_quotes[field].map(float)
    panel = aligned.copy()
    panel['market_label_time_utc'] = panel['market_label_time_utc'].map(_text)
    sensitivity = core_diagnostics(panel, numeric_prices, numeric_quotes, canonical, ordinary)
    tables = {
        **{'microstructure_' + name: _records(micro[name]) for name in
           ('summary', 'coverage', 'comparisons', 'spread_by_15min', 'spread_frequency')},
        'pricing_bias_decomposition': [errors['pricing_bias_decomposition']],
        'quote_signed_error_decomposition': errors['quote_signed_error_decomposition'],
        'venue_segment_metrics': venues['segment_metrics'],
        'opening_sse': venues['sse_contributions'],
        'venue_paired_identity': [venues['identities']],
        'venue_context': venues['microstructure_context'],
        'pricing_component_contributions': _records(changes),
        'dynamic_hedge_width_contributions': _records(hedge),
        'fixed_fee_comparisons': _records(fees),
        **{name: _records(frame) for name, frame in sensitivity['tables'].items()},
    }
    after = {key: _sha(path) for key, path in paths.items()}
    if before != after or config_hash != _sha(CONFIG):
        raise ValueError('Source data or configuration changed during calculation')
    return _safe({
        'receipt': {'synthetic': synthetic, 'status': 'completed', 'input_sha256': before,
                    'config_sha256': config_hash, 'sources_unchanged': True,
                    'N_target_labels_per_venue': 4320, 'paired_target_observations': 8640,
                    'pricing_records_in_memory': len(pricing), 'quote_records_in_memory': len(quotes),
                    'reference': 'R0', 'timing': 'A0: same-label hedges and target available at label+5 seconds',
                    'availability_verified': False, 'outputs_are_aggregate_only': True,
                    'table_rows': {name: len(rows) for name, rows in tables.items()},
                    'scope': 'Contemporaneous baseline diagnostics; saved historical/learning fits and forward prediction are separate.'},
        'tables': tables,
        'metrics': {'microstructure_definitions': micro['metadata'],
                    'venue_limits': venues['limitations'], 'sensitivity': sensitivity['metrics']},
    })


def _guard_output(path):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise ValueError('Use a regular output directory')
    if path.exists() and any(path.iterdir()):
        raise FileExistsError('Use a new or empty output directory')


def run_diagnostics(data_dir=None, output_dir=None, demo=False):
    """Return receipt/tables/metrics aggregates and optionally save them.

    Select exactly one of demo=True or an authorised data_dir containing
    ndq.csv, nq.csv and fx.csv. Previous outputs are never overwritten.
    No canonical observations or per-label model records are returned or saved.
    """
    if bool(demo) == (data_dir is not None):
        raise ValueError('Choose exactly one of demo=True or data_dir')
    output = None if output_dir is None else Path(output_dir)
    if output is not None:
        _guard_output(output)
        output = output.resolve()
    with localcontext() as context:
        context.prec = 28
        if demo:
            with tempfile.TemporaryDirectory(prefix='ndq-diagnostic-synthetic-') as scratch:
                folder = Path(scratch)
                _demo_inputs(folder, json.loads(CONFIG.read_text()))
                result = _calculate(folder, True)
        else:
            result = _calculate(Path(data_dir).resolve(), False)
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.ndq-diagnostics-stage-', dir=output.parent) as scratch:
            stage = Path(scratch)
            for name, rows in result['tables'].items():
                if not rows:
                    raise ValueError('Empty aggregate output: ' + name)
                with (stage / (name + '.csv')).open('w', encoding='utf-8', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
                    writer.writeheader()
                    writer.writerows(rows)
            (stage / 'metrics.json').write_text(json.dumps(result['metrics'], indent=2, allow_nan=False) + '\n')
            result['receipt']['output_sha256'] = {path.name: _sha(path) for path in sorted(stage.iterdir())}
            (stage / 'receipt.json').write_text(json.dumps(result['receipt'], indent=2, allow_nan=False) + '\n')
            _guard_output(output)
            output.mkdir(parents=True, exist_ok=True)
            for path in stage.iterdir():
                path.replace(output / path.name)
    return result
