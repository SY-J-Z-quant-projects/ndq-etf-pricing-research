"""Decimal bias and quote-error identities on explicit common samples.

Input pricing rows are ASX/R0/A0 P2. Quote rows contain the matching one-basket
P2+Q0 and P2+Q1 values and sides. expected_keys is the exact target-label set.
No data files are read and no record-level results are written.
"""
from decimal import Decimal, localcontext
TARGET = {'market_ric': 'NDQ.AX', 'time_scenario_id': 'A0', 'pricing_reference_id': 'R0'}
PAIRS = ('P2+Q0', 'P2+Q1')


def _number(value):
    if isinstance(value, bool) or value in (None, ''):
        raise ValueError('missing/boolean numeric input')
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('nonfinite diagnostic input')
    return result


def _true(value):
    return value is True or value == 'True'


def _matches(row):
    return all(row[key] == value for key, value in TARGET.items())


def diagnose_rows(pricing_rows, quote_rows, expected_keys):
    """Pure diagnostics on an explicitly supplied, already accepted common set.

    Narrow input rows must be ASX/R0/A0 P2 and n1 P2+Q0/P2+Q1. Missing,
    duplicate, invalid or cross-model inconsistent rows raise; no resampling,
    trimming, demeaning for a replacement model, intercept fit or price shift.
    Numeric input is converted to Decimal and only final statistics to float.
    """
    expected_keys = set(expected_keys)
    if not expected_keys:
        raise ValueError('empty common sample')
    prices = {}
    for row in pricing_rows:
        if not _matches(row) or row['pricing_model_id'] != 'P2':
            raise ValueError('unexpected pricing comparison member')
        label = row['market_label_time_utc']
        if label in prices:
            raise ValueError('duplicate pricing key')
        if not _true(row['model_valid']) or not _true(row['market_quote_valid']):
            raise ValueError('invalid row inside declared common sample')
        value, mid, bid, ask = map(_number, [row['value_aud'], row['market_mid_aud'],
                                           row['market_bid_aud'], row['market_ask_aud']])
        if min(mid, bid, ask) <= 0 or ask < bid or value < 0:
            raise ValueError('invalid price/market sides')
        if abs(mid - (bid + ask) / 2) > Decimal('1e-10'):
            raise ValueError('market midpoint inconsistent with sides')
        prices[label] = (value, mid, bid, ask)
    if set(prices) != expected_keys:
        raise ValueError('pricing keys differ from declared common sample')
    with localcontext() as ctx:
        ctx.prec = 80
        errors_aud = [value - mid for value, mid, _, _ in prices.values()]
        errors_bps = [(value - mid) / mid * 10000 for value, mid, _, _ in prices.values()]
        n = len(prices)
        bias_aud = sum(errors_aud) / n
        bias = sum(errors_bps) / n
        mse = sum(error * error for error in errors_bps) / n
        variance = sum((error - bias) ** 2 for error in errors_bps) / n
        below_bid = sum(value < bid for value, _, bid, _ in prices.values())
        pricing = {
            **TARGET, 'pricing_model_id': 'P2', 'N': n,
            'bias_aud': float(bias_aud), 'bias_bps': float(bias),
            'std_population_bps': float(variance.sqrt()), 'std_ddof': 0,
            'variance_population_bps2': float(variance), 'mse_bps2': float(mse),
            'rmse_bps': float(mse.sqrt()), 'bias_squared_bps2': float(bias * bias),
            'bias_squared_share_of_mse': float(bias * bias / mse) if mse else None,
            'mse_identity_abs_residual_bps2': float(abs(mse - variance - bias * bias)),
            'value_below_market_bid_count': below_bid,
            'value_below_market_bid_fraction': below_bid / n,
            'comparison': 'strict V < observed market Bid; no epsilon or execution claim',
            'market_denominator': 'row-specific market_mid_aud',
        }
        quotes = {pair: {} for pair in PAIRS}
        for row in quote_rows:
            if not _matches(row) or row['basket_count'] != '1' or row['quote_pair_id'] not in PAIRS:
                raise ValueError('unexpected quote comparison member')
            pair, label = row['quote_pair_id'], row['market_label_time_utc']
            if label in quotes[pair]:
                raise ValueError('duplicate quote key')
            if label not in prices or not _true(row['quote_valid']) or not _true(row['market_quote_valid']):
                raise ValueError('quote invalid or outside common sample')
            value, mid, bid_market, ask_market = prices[label]
            linked = tuple(map(_number, [row['value_aud'], row['market_mid_aud'],
                                         row['market_bid_aud'], row['market_ask_aud']]))
            if linked != prices[label] or _number(row['center_raw_aud']) != value:
                raise ValueError('quote/pricing value or market input mismatch')
            center, spread, bid, ask = map(_number, [row['center_tick_aud'], row['spread_tick_aud'],
                                                    row['bid_tick_aud'], row['ask_tick_aud']])
            if spread < 0 or bid <= 0 or ask < bid:
                raise ValueError('invalid tick quote')
            if center != (bid + ask) / 2 or spread != ask - bid:
                raise ValueError('tick center/spread inconsistent with tick sides')
            dq, ds = center - mid, spread - (ask_market - bid_market)
            db, da = bid - bid_market, ask - ask_market
            errors = {'center': dq, 'spread': ds, 'bid': db, 'ask': da}
            residual_bid = db - (dq - ds / 2)
            residual_ask = da - (dq + ds / 2)
            quotes[pair][label] = {
                **{name + '_bps': error / mid * 10000 for name, error in errors.items()},
                'bid_residual_aud': abs(residual_bid), 'ask_residual_aud': abs(residual_ask),
                'bid_residual_bps': abs(residual_bid / mid * 10000),
                'ask_residual_bps': abs(residual_ask / mid * 10000),
            }
        quote_summary = []
        for pair, observations in quotes.items():
            if set(observations) != expected_keys:
                raise ValueError('quote keys differ from declared common sample')
            summary = {**TARGET, 'quote_pair_id': pair, 'basket_count': '1', 'rounding': 'tick', 'N': n}
            for measure in ('center', 'spread', 'bid', 'ask'):
                summary[measure + '_bias_bps'] = float(sum(row[measure + '_bps'] for row in observations.values()) / n)
            for side in ('bid', 'ask'):
                for unit in ('aud', 'bps'):
                    field = side + '_residual_' + unit
                    label = max(observations, key=lambda time: observations[time][field])
                    summary[f'{side}_decomposition_max_abs_residual_{unit}'] = float(observations[label][field])
                    summary[f'{side}_decomposition_max_time_{unit}'] = label
            summary['market_denominator'] = 'row-specific market_mid_aud'
            quote_summary.append(summary)
    return {'pricing_bias_decomposition': pricing, 'quote_signed_error_decomposition': quote_summary}
