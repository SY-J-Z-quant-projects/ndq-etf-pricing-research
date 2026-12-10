"""Conditional beta sensitivity with unchanged costs; no beta estimation."""
import math

from src.spread.core import make_quotes


def _number(value, name):
    if value is None or isinstance(value, bool):
        raise ValueError(f'{name}: missing or boolean')
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'{name}: not numeric') from None
    if not math.isfinite(result):
        raise ValueError(f'{name}: not finite')
    return result


def center_delta(beta_train, stock_usd, etf_units, fx_usd_per_aud, futures_points, reference_points):
    """Return the AUD increment to P2; no fitted alpha or market-price input."""
    beta = _number(beta_train, 'beta_train')
    stock, units, fx, future, reference = (
        _number(v, name) for v, name in zip(
            (stock_usd, etf_units, fx_usd_per_aud, futures_points, reference_points),
            ('stock_usd', 'etf_units', 'fx_usd_per_aud', 'futures_points', 'reference_points')))
    if min(stock, units, fx, future, reference) <= 0:
        raise ValueError('positive economic inputs required')
    return stock / (units * fx) * (beta - 1) * (future / reference - 1)


def shifted_quotes(base_value, delta_aud, one_side_rate, tick_aud):
    """Apply the same cost rate and outward Decimal rounding to both centres."""
    base_value = _number(base_value, 'base_value')
    delta_aud = _number(delta_aud, 'delta_aud')
    base = make_quotes(base_value, one_side_rate, tick_aud)
    alternative = make_quotes(base_value + delta_aud, one_side_rate, tick_aud)
    if not base['quote_valid'] or not alternative['quote_valid']:
        raise ValueError('invalid baseline or exploratory quote')
    return base, alternative
