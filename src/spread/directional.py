"""Directional hedge endpoint mapping and exact outward rounding."""
from decimal import Decimal, localcontext

D = Decimal
ZERO, ONE, TWO, BPS = D(0), D(1), D(2), D(10000)

def number(value):
    result = value if isinstance(value, D) else D(str(value))
    if not result.is_finite():
        raise ValueError('Nonfinite number')
    return result


def proxy_value(future, fx, basket, reference):
    """g in AUD/unit: not the price of acquiring a futures contract's notional."""
    f, x = number(future), number(fx)
    s, cash, units, f0 = (number(basket['S0_usd']), number(basket['C0_usd']),
                         number(basket['D_etf_units']), number(reference['F0_points']))
    if f <= 0 or x <= 0 or units <= 0 or f0 <= 0 or s < 0:
        raise ValueError('Invalid proxy inputs')
    return (s * f / f0 + cash) / (units * x)


def round_endpoints(bid, ask, tick, make_quotes):
    """Use exact floor/ceil endpoint rounding without deriving a rounded cost rate."""
    if not ZERO < bid <= ask:
        raise ValueError('Invalid directional endpoints')
    bid_packet = make_quotes(bid, ZERO, tick)
    ask_packet = make_quotes(ask, ZERO, tick)
    if not bid_packet['quote_valid'] or not ask_packet['quote_valid']:
        raise ValueError('Endpoint rounding rejected input')
    return bid_packet['bid_tick_aud'], ask_packet['ask_tick_aud']


def directional(fb, fa, xb, xa, basket, reference, frozen_value, c, tick, make_quotes):
    """One engine: P-D interval/center; Q-D endpoints plus fixed nonhedge costs.

    g uses the validated serialized bid/ask values. The float production P2 V is kept
    exactly as emitted. g_mid minus V is exposed, never a fitted adjustment.
    """
    with localcontext() as ctx:
        ctx.prec = 100
        fb, fa, xb, xa, v, c, tick = map(number, (fb, fa, xb, xa, frozen_value, c, tick))
        if not ZERO < fb <= fa or not ZERO < xb <= xa or c < 0:
            raise ValueError('Crossed/invalid hedge or negative nonhedge cost')
        fm, xm = (fb + fa) / TWO, (xb + xa) / TWO
        a, b = (fa - fb) / (TWO * fm), (xa - xb) / (TWO * xm)
        gmid = proxy_value(fm, xm, basket, reference)
        lo = proxy_value(fb, xa, basket, reference)
        hi = proxy_value(fa, xb, basket, reference)
        if gmid <= 0 or not lo <= gmid <= hi:
            raise ValueError('Proxy positivity/order failure')
        s = number(basket['S0_usd']) * fm / number(reference['F0_points'])
        w = s / (s + number(basket['C0_usd']))
        bid, ask = lo - v * c, hi + v * c
        bt, at = round_endpoints(bid, ask, tick, make_quotes)
        center, width = (bid + ask) / TWO, ask - bid
        # Exact identities use g_mid; replacing it with float P2 has separately
        # measured representation error, not an economic specification change.
        expected_center = gmid * (ONE + w * a * b) / (ONE - b*b)
        expected_width = TWO * gmid * (b + w*a) / (ONE - b*b) + TWO * v*c
        q1_linear_width = TWO * v * (a+b+c)
        expected_delta = TWO * gmid * ((w-ONE)*a + (a+b)*b*b) / (ONE-b*b) + TWO*(gmid-v)*(a+b)
        residuals = {
            'center_identity_aud': abs(center-expected_center),
            'width_identity_aud': abs(width-expected_width),
            'delta_width_identity_aud': abs((width-q1_linear_width)-expected_delta),
            'lower_identity_aud': abs(lo-gmid*(ONE-w*a)/(ONE+b)),
            'upper_identity_aud': abs(hi-gmid*(ONE+w*a)/(ONE-b)),
        }
        if max(residuals.values()) > D('1e-90'):
            raise AssertionError(f'Directional algebra failure: {residuals}')
        if bt > bid or at < ask or bt % tick or at % tick:
            raise AssertionError('Outward Decimal rounding failure')
        return {
            'lower_proxy_aud': lo, 'upper_proxy_aud': hi, 'g_mid_aud': gmid,
            'g_mid_minus_frozen_p2_aud': gmid-v, 'p_d_center_aud': center,
            'p2_value_aud': v, 'a_futures_half_rate': a, 'b_fx_half_rate': b,
            'equity_weight_w': w, 'nonhedge_one_side_rate': c,
            'bid_raw_aud': bid, 'ask_raw_aud': ask, 'center_raw_aud': center,
            'spread_raw_aud': width, 'bid_tick_aud': bt, 'ask_tick_aud': at,
            'center_tick_aud': (bt+at)/TWO, 'spread_tick_aud': at-bt,
            'lower_cost_relative_v_aud': v-bid, 'upper_cost_relative_v_aud': ask-v,
            'center_shift_from_p2_aud': center-v,
            **{f'check_{k}': x for k, x in residuals.items()},
        }

