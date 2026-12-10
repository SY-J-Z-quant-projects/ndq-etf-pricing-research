"""Stateless scalar pricing for the documented model specification (AUD per ETF unit).

S0/C0 are USD per creation basket; D is ETF units in that same basket.
Futures are index points; AUD/USD is USD per AUD. C0 may be signed because
the PCF labels it an accrual adjustment. No market ETF quote is accepted.
"""

from collections.abc import Mapping
from decimal import Decimal
from math import isfinite
from numbers import Real


def _number(value, name, *, positive=False, nonnegative=False):
    if value is None:
        return None, f"missing:{name}"
    if isinstance(value, bool) or not isinstance(value, (Real, Decimal)):
        return None, f"invalid_type:{name}"
    original = value
    try:
        value = float(value)
    except (ValueError, OverflowError):
        return None, f"nonfinite:{name}"
    if not isfinite(value):
        return None, f"nonfinite:{name}"
    if value == 0 and original != 0:
        return None, f"underflow:{name}"
    if positive and value <= 0:
        return None, f"nonpositive:{name}"
    if nonnegative and value < 0:
        return None, f"negative:{name}"
    return value, ""


def _product(a, b):
    value = a * b
    if not isfinite(value) or (value == 0 and a != 0 and b != 0):
        raise FloatingPointError("product outside float range")
    return value


def calculate_values(futures_mid_points, fx_mid_usd_per_aud, basket,
                     pricing_reference, beta=None):
    """Return T/P0/P1/P2 value_aud, model_valid and stable invalid_reason.

    basket: mapping containing S0_usd, C0_usd, D_etf_units.
    pricing_reference: one selected scenario containing F0_points and
    X0_usd_per_aud, e.g. config['pricing_reference']['scenarios']['R0'].
    A missing/invalid scalar affects only models that use it. No mutation,
    file access, implicit broadcasting or accumulated return state occurs.
    This function calculates the unit-beta baseline; conditional beta sensitivity is calculated separately.
    """
    if beta is not None:
        raise ValueError("The baseline valuation requires beta=None; use the separate beta-sensitivity calculation")
    if not isinstance(basket, Mapping) or not isinstance(pricing_reference, Mapping):
        raise TypeError("basket and pricing_reference must be mappings")
    inputs = {
        "S": _number(basket.get("S0_usd"), "S0_usd", nonnegative=True),
        "C": _number(basket.get("C0_usd"), "C0_usd"),
        "D": _number(basket.get("D_etf_units"), "D_etf_units", positive=True),
        "F0": _number(pricing_reference.get("F0_points"), "F0_points", positive=True),
        "X0": _number(pricing_reference.get("X0_usd_per_aud"), "X0_usd_per_aud", positive=True),
        "Ft": _number(futures_mid_points, "futures_mid_points", positive=True),
        "Xt": _number(fx_mid_usd_per_aud, "fx_mid_usd_per_aud", positive=True),
    }
    required = {
        "T": ("S", "C", "D", "F0", "Ft", "Xt"),
        "P0": ("S", "C", "D", "X0"),
        "P1": ("S", "C", "D", "F0", "Ft", "X0"),
        "P2": ("S", "C", "D", "F0", "Ft", "Xt"),
    }
    values = {key: pair[0] for key, pair in inputs.items()}
    S, C, D = (values[key] for key in ("S", "C", "D"))
    F0, X0, Ft, Xt = (values[key] for key in ("F0", "X0", "Ft", "Xt"))
    result = {}
    for model, keys in required.items():
        reason = ";".join(inputs[key][1] for key in keys if inputs[key][1])
        value = None
        if not reason:
            try:
                denominator = _product(D, X0 if model in ("P0", "P1") else Xt)
                if model == "P0":
                    numerator = S + C
                else:
                    ratio = Ft / F0
                    if not isfinite(ratio) or ratio <= 0:
                        raise FloatingPointError("ratio outside float range")
                    numerator = _product(S + C, ratio) if model == "T" else _product(S, ratio) + C
                if not isfinite(numerator):
                    raise FloatingPointError("numerator outside float range")
                value = numerator / denominator
                if not isfinite(value):
                    reason = "nonfinite_result"
                elif value == 0 and numerator != 0:
                    reason = "underflow_result"
                elif value < 0:
                    reason = "negative_value_aud"
            except (FloatingPointError, OverflowError, ZeroDivisionError):
                reason = "numerical_failure"
        result[model] = {"value_aud": None if reason else value,
                         "model_valid": not bool(reason), "invalid_reason": reason}
    return result
