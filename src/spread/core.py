"""Scalar Q0/Q1 cost and quote functions.

The model equations are specified in docs/METHODOLOGY.md.

All rates are dimensionless; all ETF amounts are AUD per unit. Decimal(str(x))
is used at the boundary. Prefer Decimal or decimal strings to avoid an upstream
float calculation having already changed the intended input. No file/network I/O.
"""
from collections.abc import Mapping
from decimal import Context, Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext

ZERO = Decimal(0)
ONE = Decimal(1)
TWO = Decimal(2)
BPS = Decimal(10000)
COMPONENTS = (
    "fixed_creation_rate", "variable_creation_rate", "futures_hedge_rate",
    "fx_hedge_rate", "margin_rate", "basis_rate",
)


def _number(value, label, *, positive=False, nonnegative=False):
    if value is None or isinstance(value, bool):
        raise ValueError(f"{label}:missing_or_boolean")
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}:not_numeric") from None
    if not number.is_finite():
        raise ValueError(f"{label}:not_finite")
    if positive and number <= ZERO:
        raise ValueError(f"{label}:not_positive")
    if nonnegative and number < ZERO:
        raise ValueError(f"{label}:negative")
    return number


def _precision(*numbers):
    # Enough digits for exact additions and products of finite decimal inputs.
    # Quotients (cost rates and reporting ratios) have at least 60 digits.
    return max(60, sum(len(x.as_tuple().digits) + abs(x.as_tuple().exponent)
                       for x in numbers) + 20)


def _bad_cost(reason):
    return {**dict.fromkeys(COMPONENTS), "total_one_side_rate": None,
            "valid": False, "invalid_reason": reason}


def _cost(parts):
    with localcontext(Context(prec=60, rounding=ROUND_HALF_EVEN)) as ctx:
        ctx.prec = _precision(*parts.values())
        total = sum(parts.values(), ZERO)
    if total >= ONE:
        return _bad_cost("total_one_side_rate:not_below_one")
    return {**parts, "total_one_side_rate": total, "valid": True,
            "invalid_reason": ""}


def _ratio(numerator, denominator):
    # All recurring cost quotients have the same deterministic 60-digit policy.
    with localcontext(Context(prec=60, rounding=ROUND_HALF_EVEN)) as ctx:
        ctx.prec = 60
        return numerator / denominator


def _hedge(quote, label):
    if not isinstance(quote, Mapping):
        raise ValueError(f"{label}:missing_quote")
    if quote.get("quote_valid") is not True:
        raise ValueError(f"{label}:quote_not_valid")
    bid = _number(quote.get("bid"), f"{label}.bid", positive=True)
    ask = _number(quote.get("ask"), f"{label}.ask", positive=True)
    supplied_mid = _number(quote.get("mid"), f"{label}.mid", positive=True)
    if bid > ask:
        raise ValueError(f"{label}:crossed")
    with localcontext(Context(prec=60, rounding=ROUND_HALF_EVEN)) as ctx:
        ctx.prec = _precision(bid, ask, supplied_mid)
        mid = (bid + ask) / TWO
        # Permit only representation noise in a numeric producer's mid. Always
        # use the reconstructed midpoint, never its rounded supplied substitute.
        tolerance = max(abs(mid) * Decimal("1e-12"), Decimal("1e-15"))
        if abs(supplied_mid - mid) > tolerance:
            raise ValueError(f"{label}:inconsistent_mid")
        return _ratio(ask - bid, TWO * mid)


def calculate_costs(cost_reference, basket_count=1, futures_quote=None, fx_quote=None):
    """Return Q0/Q1 six-component rates and explicit validity.

    cost_reference is config['cost_reference'], not pricing_reference. Basket
    count is 1, 5 or the literal 'infinity'. Invalid hedge inputs affect Q1 only.
    The half-spread proxy uses total ETF value; no contract sizing is implied.
    """
    if not isinstance(cost_reference, Mapping):
        return {model: _bad_cost("cost_reference:not_mapping") for model in ("Q0", "Q1")}
    try:
        n = None if basket_count == "infinity" else _number(basket_count, "basket_count", positive=True)
        if n is not None and n not in (ONE, Decimal(5)):
            raise ValueError("basket_count:expected_1_5_or_infinity")
        def read(key, **kwargs):
            return _number(cost_reference.get(key), key, **kwargs)
        fee = read("fixed_creation_fee_aud", nonnegative=True)
        capital = read("K_E_aud", positive=True)
        variable = read("variable_creation_rate", nonnegative=True)
        margin = read("margin_one_side_rate", nonnegative=True)
        basis = read("basis_full_rate", nonnegative=True)
    except ValueError as exc:
        return {model: _bad_cost(str(exc)) for model in ("Q0", "Q1")}
    with localcontext(Context(prec=60, rounding=ROUND_HALF_EVEN)) as ctx:
        ctx.prec = _precision(fee, capital, variable, margin, basis)
        common = {"fixed_creation_rate": ZERO if n is None else _ratio(fee, n * capital),
                  "variable_creation_rate": variable, "margin_rate": margin,
                  "basis_rate": basis / TWO}
        result = {}
        try:
            future_spread = read("futures_full_spread_points", nonnegative=True)
            future_mid = read("F_E_points", positive=True)
            fx_spread = read("fx_full_spread_usd_per_aud", nonnegative=True)
            fx_mid = read("X_E_usd_per_aud", positive=True)
            ctx.prec = max(ctx.prec, _precision(future_spread, future_mid, fx_spread, fx_mid))
            result["Q0"] = _cost({**common, "futures_hedge_rate": _ratio(future_spread, TWO * future_mid),
                                  "fx_hedge_rate": _ratio(fx_spread, TWO * fx_mid)})
        except ValueError as exc:
            result["Q0"] = _bad_cost(str(exc))
        try:
            future_rate = _hedge(futures_quote, "futures_quote")
            fx_rate = _hedge(fx_quote, "fx_quote")
            ctx.prec = max(ctx.prec, _precision(future_rate, fx_rate, *common.values()))
            result["Q1"] = _cost({**common, "futures_hedge_rate": future_rate,
                                  "fx_hedge_rate": fx_rate})
        except ValueError as exc:
            result["Q1"] = _bad_cost(str(exc))
        return result


QUOTE_FIELDS = (
    "value_aud", "tick_aud", "bid_raw_aud", "ask_raw_aud", "bid_tick_aud", "ask_tick_aud",
    "center_tick_aud", "spread_raw_aud", "spread_tick_aud",
    "center_rounding_shift_aud", "rounding_extra_width_aud",
    "spread_raw_relative_to_value_rate", "spread_tick_relative_to_center_rate",
    "spread_raw_bps_value", "spread_tick_bps_value",
)


def _tick_units(amount, tick, *, up):
    # Integer quotient of exact Decimal fractions: no division rounding or epsilon
    # can move an exact grid point, or swallow a real just-outside-grid input.
    an, ad = amount.as_integer_ratio()
    tn, td = tick.as_integer_ratio()
    numerator, denominator = an * td, ad * tn
    return -(-numerator // denominator) if up else numerator // denominator


def make_quotes(value_aud, one_side_rate, tick_aud):
    """Quote around an externally supplied V. Does not price assets or use M."""
    try:
        value = _number(value_aud, "value_aud", positive=True)
        rate = _number(one_side_rate, "one_side_rate", nonnegative=True)
        tick = _number(tick_aud, "tick_aud", positive=True)
        if rate >= ONE:
            raise ValueError("one_side_rate:not_below_one")
    except ValueError as exc:
        return {**dict.fromkeys(QUOTE_FIELDS), "quote_valid": False, "invalid_reason": str(exc)}
    with localcontext(Context(prec=60, rounding=ROUND_HALF_EVEN)) as ctx:
        ctx.prec = _precision(value, rate, tick)
        bid_raw, ask_raw = value * (ONE - rate), value * (ONE + rate)
        bid = _tick_units(bid_raw, tick, up=False) * tick
        ask = _tick_units(ask_raw, tick, up=True) * tick
        center, width = (bid + ask) / TWO, ask - bid
        raw_width = ask_raw - bid_raw
        valid = bid > ZERO
        return {
            "value_aud": value, "tick_aud": tick, "bid_raw_aud": bid_raw, "ask_raw_aud": ask_raw,
            "bid_tick_aud": bid, "ask_tick_aud": ask, "center_tick_aud": center,
            "spread_raw_aud": raw_width, "spread_tick_aud": width,
            "center_rounding_shift_aud": center - value,
            "rounding_extra_width_aud": width - raw_width,
            "spread_raw_relative_to_value_rate": _ratio(raw_width, value),
            "spread_tick_relative_to_center_rate": _ratio(width, center),
            "spread_raw_bps_value": _ratio(raw_width * BPS, value),
            "spread_tick_bps_value": _ratio(width * BPS, value),
            "quote_valid": valid,
            "invalid_reason": "" if valid else "bid_tick_aud:not_positive",
        }


def cost_decomposition(value_aud, costs, tick_aud):
    """Per-component AUD/bps/share and leave-one-out tick effects.

    Leave-one-out rounded changes are counterfactuals, NOT additive attribution.
    Raises ValueError for an invalid cost packet or a sum inconsistent with it.
    """
    if not isinstance(costs, Mapping) or costs.get("valid") is not True:
        raise ValueError("costs:not_valid")
    rates = {key: _number(costs.get(key), key, nonnegative=True) for key in COMPONENTS}
    total = _number(costs.get("total_one_side_rate"), "total_one_side_rate", nonnegative=True)
    value = _number(value_aud, "value_aud", positive=True)
    with localcontext(Context(prec=60, rounding=ROUND_HALF_EVEN)) as ctx:
        ctx.prec = _precision(value, total, *rates.values())
        if sum(rates.values(), ZERO) != total:
            raise ValueError("costs:component_sum_mismatch")
        base = make_quotes(value, total, tick_aud)
        if not base["quote_valid"]:
            raise ValueError(base["invalid_reason"])
        rows = []
        for key, rate in rates.items():
            without = make_quotes(value, total - rate, tick_aud)
            rows.append({
                "component": key, "one_side_rate": rate,
                "one_side_bps_value": rate * BPS, "one_side_percent": rate * Decimal(100),
                "one_side_aud_per_etf": value * rate, "full_width_aud_per_etf": TWO * value * rate,
                "share_of_total_cost": _ratio(rate, total) if total else None,
                "bid_without_component_aud": without["bid_tick_aud"],
                "ask_without_component_aud": without["ask_tick_aud"],
                "bid_increase_if_removed_aud": without["bid_tick_aud"] - base["bid_tick_aud"],
                "ask_decrease_if_removed_aud": base["ask_tick_aud"] - without["ask_tick_aud"],
                "rounded_width_reduction_if_removed_aud": base["spread_tick_aud"] - without["spread_tick_aud"],
            })
        return rows


def fixed_fee_scenarios(value_aud, cost_reference, futures_quote=None, fx_quote=None):
    """Same V and hedge input for all Q0/Q1 n=1,5,infinity scenarios."""
    rows = []
    for n, scenario in ((1, "n1"), (5, "n5"), ("infinity", "no_fixed_fee")):
        for model, costs in calculate_costs(cost_reference, n, futures_quote, fx_quote).items():
            tick = cost_reference.get("tick_aud") if isinstance(cost_reference, Mapping) else None
            quote = make_quotes(value_aud, costs["total_one_side_rate"], tick)
            if not costs["valid"]:
                quote["invalid_reason"] = costs["invalid_reason"]
            rows.append({"fixed_fee_scenario": scenario, "quote_model_id": model,
                         "cost_reference_id": cost_reference.get("id") if isinstance(cost_reference, Mapping) else None,
                         **costs, **quote})
    return rows


def fixed_fee_gap_bound(base_quote, no_fee_quote, market_mid_aud, market_spread_aud):
    """Conditional fixed-fee-only width bound at ONE common V and market M.

    Inputs must be n1/no_fixed_fee packets from fixed_fee_scenarios, with unchanged
    other costs. A plain make_quotes return does not carry this provenance.
    A positive original excess width is needed for an explanation fraction.
    Both signed residual and capped positive-gap coverage are returned; a negative
    residual does not imply profits. No market input is inferred or calibrated.
    """
    for quote in (base_quote, no_fee_quote):
        if not isinstance(quote, Mapping) or quote.get("quote_valid") is not True:
            raise ValueError("quote:not_valid")
        if quote.get("valid") is not True:
            raise ValueError("costs:not_valid")
        rates = [_number(quote.get(key), key, nonnegative=True) for key in COMPONENTS]
        total = _number(quote.get("total_one_side_rate"), "total_one_side_rate", nonnegative=True)
        with localcontext(Context(prec=60, rounding=ROUND_HALF_EVEN)) as ctx:
            ctx.prec = _precision(total, *rates)
            if sum(rates, ZERO) != total:
                raise ValueError("costs:component_sum_mismatch")
        rebuilt = make_quotes(quote.get("value_aud"), total, quote.get("tick_aud"))
        if not rebuilt["quote_valid"] or any(quote.get(key) != rebuilt[key] for key in QUOTE_FIELDS):
            raise ValueError("quotes:inconsistent_cost_quote_fields")
    if base_quote["value_aud"] != no_fee_quote["value_aud"]:
        raise ValueError("quotes:different_value")
    for key in ("tick_aud", "quote_model_id", "cost_reference_id"):
        if key not in base_quote or base_quote[key] != no_fee_quote.get(key):
            raise ValueError(f"quotes:different_or_missing_{key}")
    if base_quote.get("fixed_fee_scenario") != "n1" or no_fee_quote.get("fixed_fee_scenario") != "no_fixed_fee":
        raise ValueError("quotes:expected_n1_and_no_fixed_fee")
    if no_fee_quote.get("fixed_creation_rate") != ZERO:
        raise ValueError("quotes:fixed_fee_not_removed")
    for key in COMPONENTS[1:]:
        if base_quote.get(key) is None or base_quote[key] != no_fee_quote.get(key):
            raise ValueError(f"quotes:changed_or_missing_{key}")
    market = _number(market_mid_aud, "market_mid_aud", positive=True)
    market_width = _number(market_spread_aud, "market_spread_aud", nonnegative=True)
    numbers = [market, market_width] + [q[field] for q in (base_quote, no_fee_quote)
                                        for field in ("spread_raw_aud", "spread_tick_aud")]
    with localcontext(Context(prec=60, rounding=ROUND_HALF_EVEN)) as ctx:
        ctx.prec = _precision(*numbers)
        if market_width >= TWO * market:
            raise ValueError("market_spread_aud:nonpositive_market_bid")
        result = {"market_mid_aud": market, "market_spread_aud": market_width}
        for kind in ("raw", "tick"):
            base = base_quote[f"spread_{kind}_aud"]
            no_fee = no_fee_quote[f"spread_{kind}_aud"]
            reduction, gap = base - no_fee, base - market_width
            if reduction < ZERO:
                raise ValueError("quotes:no_fee_width_increased")
            residual = no_fee - market_width
            result.update({
                f"{kind}_reduction_aud": reduction,
                f"{kind}_reduction_bps_market": _ratio(reduction * BPS, market),
                f"{kind}_base_width_bps_market": _ratio(base * BPS, market),
                f"{kind}_no_fee_width_bps_market": _ratio(no_fee * BPS, market),
                f"{kind}_original_gap_aud": gap,
                f"{kind}_residual_gap_aud": residual,
                f"{kind}_residual_gap_bps_market": _ratio(residual * BPS, market),
                f"{kind}_positive_gap_coverage_fraction": _ratio(min(reduction, gap), gap) if gap > ZERO else None,
                f"{kind}_coverage_status": "defined" if gap > ZERO else "not_applicable_nonpositive_original_gap",
            })
        return result
