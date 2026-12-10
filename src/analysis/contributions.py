"""Paired input effects and fixed-fee gap coverage from accepted long tables.

Pricing tables require all T/P0/P1/P2 controls per retained key. Quote tables
require T+Q0/P2+Q0/P2+Q1 at basket_count strings '1', '5' and 'infinity', exact
raw/tick widths, fixed controls and the six cost-rate fields. Each caller must
supply a validated common sample; these functions never repair unmatched keys.
"""
from decimal import Context, Decimal, ROUND_HALF_EVEN, localcontext
import numpy as np
import pandas as pd
TIME = "market_label_time_utc"
GROUP = ["market_ric", "time_scenario_id", "pricing_reference_id"]
MODELS = ("T", "P0", "P1", "P2")
PAIRS = ("T+Q0", "P2+Q0", "P2+Q1")
MARKETS = ("NDQ.AX", "NDQ.CHA")
SEGMENTS = ("all", "open", "middle", "close")
COMPONENTS = ("fixed_creation_rate", "variable_creation_rate", "futures_hedge_rate",
              "fx_hedge_rate", "margin_rate", "basis_rate")



def _equal_values(left, right, label, *, allow_market_representation_noise=False):
    """Fast exact text equality; Decimal-normalise only different encodings."""
    if len(left) != len(right):
        raise ValueError(f"{label}: different row counts")
    l, r = left.astype(str).to_numpy(), right.astype(str).to_numpy()
    differing = np.flatnonzero(l != r)
    for index in differing:
        try:
            a, b = Decimal(l[index]), Decimal(r[index])
            same = a.is_finite() and b.is_finite() and a == b
            if not same and allow_market_representation_noise and a.is_finite() and b.is_finite():
                same = abs(a - b) <= Decimal('1e-10') + Decimal('1e-12') * abs(b)
        except Exception:
            same = False
        if not same:
            raise ValueError(f"{label}: paired controls differ at row {index}: {l[index]!r} vs {r[index]!r}")


def _numeric(frame, fields):
    result = frame.copy()
    for field in fields:
        result[field] = pd.to_numeric(result[field], errors="raise").astype(float)
        if not np.isfinite(result[field]).all():
            raise ValueError(f"nonfinite accepted value in {field}")
    return result


def _segments(frame):
    for segment in SEGMENTS:
        yield segment, frame if segment == "all" else frame[frame["session_segment"] == segment]


def _change_stats(change, mid):
    if len(change) == 0:
        return {key: None for key in ("mean_change_aud", "max_abs_change_aud", "min_change_aud", "max_change_aud",
                                      "mean_change_bps", "max_abs_change_bps", "min_change_bps", "max_change_bps")}
    change, mid = np.asarray(change, dtype=float), np.asarray(mid, dtype=float)
    if (mid <= 0).any() or not np.isfinite(change).all() or not np.isfinite(mid).all():
        raise ValueError("contribution statistics require finite changes and positive market M")
    out = {}
    for unit, values in (("aud", change), ("bps", change / mid * 10000)):
        out.update({f"mean_change_{unit}": float(values.mean()),
                    f"max_abs_change_{unit}": float(np.abs(values).max()),
                    f"min_change_{unit}": float(values.min()), f"max_change_{unit}": float(values.max())})
    return out


def _contributions(pricing, quotes):
    price_rows, quote_rows = [], []
    pricing = _numeric(pricing, ["value_aud", "market_mid_aud"])
    for identity, group in pricing.groupby(GROUP, sort=True):
        keys = [TIME, "session_segment", "market_mid_aud"]
        wide = group.pivot(index=keys, columns="pricing_model_id", values="value_aud").reset_index()
        if wide[list(MODELS)].isna().any().any():
            raise ValueError("pricing contribution: mismatched common controls")
        for segment, part in _segments(wide):
            for label, after, before in (("futures_P1_minus_P0", "P1", "P0"),
                                         ("FX_P2_minus_P1", "P2", "P1"),
                                         ("cash_separation_P2_minus_T", "P2", "T")):
                price_rows.append({**dict(zip(GROUP, identity)), "segment": segment,
                                   "contribution": label, "N": len(part),
                                   **_change_stats(part[after] - part[before], part["market_mid_aud"])})
    # The cost extension is isolated at identical accepted P2 values and n=1.
    q = quotes[(quotes["basket_count"] == "1") & quotes["quote_pair_id"].isin(["P2+Q0", "P2+Q1"])]
    merge_keys = GROUP + [TIME, "session_segment"]
    pair = q[q["quote_pair_id"] == "P2+Q0"].merge(q[q["quote_pair_id"] == "P2+Q1"],
            on=merge_keys, validate="one_to_one", suffixes=("_Q0", "_Q1"))
    if len(pair) * 2 != len(q):
        raise ValueError("Q1/Q0 contribution: missing paired row")
    for field in ("value_aud", "market_mid_aud", "market_bid_aud", "market_ask_aud", "tick_aud",
                  "fixed_creation_rate", "variable_creation_rate", "margin_rate", "basis_rate"):
        _equal_values(pair[field + "_Q0"], pair[field + "_Q1"], "Q1/Q0 " + field)
    for field in ("cost_reference_id", "pricing_model_id"):
        if (pair[field + "_Q0"] != pair[field + "_Q1"]).any():
            raise ValueError(f"Q1/Q0: mismatched {field}")
    for identity, group in pair.groupby(GROUP, sort=True):
        for segment, part in _segments(group):
            for rounding in ("raw", "tick"):
                before = pd.to_numeric(part[f"spread_{rounding}_aud_Q0"]).astype(float)
                after = pd.to_numeric(part[f"spread_{rounding}_aud_Q1"]).astype(float)
                quote_rows.append({**dict(zip(GROUP, identity)), "segment": segment,
                                   "contribution": "dynamic_hedge_Q1_minus_Q0_full_width", "rounding": rounding,
                                   "basket_count": "1", "N": len(part),
                                   **_change_stats(after - before, pd.to_numeric(part["market_mid_aud_Q0"]))})
    return pd.DataFrame(price_rows), pd.DataFrame(quote_rows)


def _fixed_fee(quotes):
    """Statistics of actual output differences, with exact Decimal gap signs.

    This does not call a pricing/cost/quote formula. The two widths and their
    unchanged controls come entirely from the previously accepted quote table.
    """
    controls = ["value_aud", "market_mid_aud", "market_bid_aud", "market_ask_aud", "tick_aud", *COMPONENTS[1:]]
    merge_keys = GROUP + [TIME, "session_segment", "quote_pair_id"]
    base = quotes[quotes["basket_count"] == "1"]
    compare = quotes[quotes["basket_count"].isin(["5", "infinity"])]
    joined = compare.merge(base, on=merge_keys, how="inner", validate="many_to_one", suffixes=("_scenario", "_base"))
    if len(joined) != len(compare) or len(joined) != 2 * len(base):
        raise ValueError("fixed-fee scenarios: missing pair or mismatched sample")
    for field in controls:
        _equal_values(joined[field + "_scenario"], joined[field + "_base"], "fixed-fee " + field)
    for field in ("cost_reference_id", "pricing_model_id", "quote_model_id"):
        if (joined[field + "_scenario"] != joined[field + "_base"]).any():
            raise ValueError(f"fixed-fee comparison changes {field}")
    rows = []
    grouping = GROUP + ["quote_pair_id", "basket_count_scenario"]
    for identity, group in joined.groupby(grouping, sort=True):
        context = dict(zip(grouping, identity))
        context["basket_count"] = context.pop("basket_count_scenario")
        context["comparison"] = "1_to_" + context["basket_count"]
        context["interpretation"] = ("fixed_fee_zero_limit_other_costs_unchanged" if context["basket_count"] == "infinity"
                                      else "five_basket_fixed_fee_dilution_other_costs_unchanged")
        fixed_before = [Decimal(str(x)) for x in group["fixed_creation_rate_base"]]
        fixed_after = [Decimal(str(x)) for x in group["fixed_creation_rate_scenario"]]
        if any(a < 0 or a > b or (context["basket_count"] == "infinity" and a != 0)
               for a, b in zip(fixed_after, fixed_before)):
            raise ValueError("fixed-fee scenario fails nonnegative dilution/zero-limit controls")
        # All accepted Decimal strings are shorter than 600 significant digits.
        with localcontext(Context(prec=600, rounding=ROUND_HALF_EVEN)):
            for rounding in ("raw", "tick"):
                records = []
                columns = ["session_segment", f"spread_{rounding}_aud_base", f"spread_{rounding}_aud_scenario",
                           "market_mid_aud_base", "market_bid_aud_base", "market_ask_aud_base"]
                for segment, raw_base, raw_scenario, raw_mid, raw_bid, raw_ask in group[columns].itertuples(index=False, name=None):
                    w0, wn, mid, bid, ask = (Decimal(str(x)) for x in (raw_base, raw_scenario, raw_mid, raw_bid, raw_ask))
                    if not all(x.is_finite() for x in (w0, wn, mid, bid, ask)) or mid <= 0 or bid <= 0 or ask < bid:
                        raise ValueError("invalid accepted fixed-fee comparison value")
                    if any(len(x.as_tuple().digits) > 250 for x in (w0, wn, mid, bid, ask)):
                        raise ValueError("fixed-fee exact gap precision guard exceeded")
                    if abs((bid + ask) / 2 - mid) > Decimal('1e-10') + Decimal('1e-12') * abs(mid):
                        raise ValueError("fixed-fee market midpoint differs from source sides beyond existing interface tolerance")
                    market_width = ask - bid
                    reduction, gap, residual = w0 - wn, w0 - market_width, wn - market_width
                    if reduction < 0:
                        raise ValueError("fixed-fee-only change increased an actual quoted width")
                    positive = gap > 0
                    covered = min(reduction, gap) if positive else Decimal(0)
                    factor = Decimal(10000) / mid
                    records.append({"session_segment": segment, "base_width_aud": float(w0), "scenario_width_aud": float(wn),
                                    "base_width_bps": float(w0 * factor), "scenario_width_bps": float(wn * factor),
                                    "reduction_aud": float(reduction), "reduction_bps": float(reduction * factor),
                                    "base_gap_aud": float(gap), "base_gap_bps": float(gap * factor),
                                    "residual_gap_aud": float(residual), "residual_gap_bps": float(residual * factor),
                                    "positive_base_gap": positive, "width_reduced": reduction > 0,
                                    "base_gap_near_zero": abs(gap) <= Decimal('1e-10'),
                                    "positive_base_gap_outside_zero_band": gap > Decimal('1e-10'),
                                    "residual_gap_near_zero": abs(residual) <= Decimal('1e-10'),
                                    "residual_positive": residual > 0, "residual_zero": residual == 0, "residual_negative": residual < 0,
                                    "positive_gap_aud": float(gap) if positive else 0.0,
                                    "positive_gap_bps": float(gap * factor) if positive else 0.0,
                                    "covered_positive_gap_aud": float(covered), "covered_positive_gap_bps": float(covered * factor),
                                    "positive_gap_coverage_fraction": float(covered / gap) if positive else np.nan})
                details = pd.DataFrame(records)
                for segment, part in _segments(details):
                    n = len(part)
                    positive_n = int(part["positive_base_gap"].sum())
                    row = {**context, "rounding": rounding, "segment": segment, "N": n,
                           "N_positive_base_gap": positive_n, "N_nonpositive_base_gap": n - positive_n,
                           "N_base_gap_near_zero": int(part["base_gap_near_zero"].sum()),
                           "N_positive_base_gap_outside_zero_band": int(part["positive_base_gap_outside_zero_band"].sum()),
                           "N_residual_gap_near_zero": int(part["residual_gap_near_zero"].sum()),
                           "numeric_zero_display_band_aud": 1e-10,
                           "N_width_reduced": int(part["width_reduced"].sum()),
                           "N_residual_positive": int(part["residual_positive"].sum()),
                           "N_residual_zero": int(part["residual_zero"].sum()),
                           "N_residual_negative": int(part["residual_negative"].sum())}
                    for field in ("base_width", "scenario_width", "reduction", "base_gap", "residual_gap"):
                        for unit in ("aud", "bps"):
                            col = part[f"{field}_{unit}"]
                            row[f"mean_{field}_{unit}"] = float(col.mean()) if n else None
                            row[f"min_{field}_{unit}"] = float(col.min()) if n else None
                            row[f"max_{field}_{unit}"] = float(col.max()) if n else None
                    row["positive_gap_coverage_mean_of_defined_rows"] = float(part["positive_gap_coverage_fraction"].mean()) if positive_n else None
                    for unit in ("aud", "bps"):
                        denominator = part[f"positive_gap_{unit}"].sum()
                        row[f"positive_gap_coverage_ratio_of_sums_{unit}"] = (float(part[f"covered_positive_gap_{unit}"].sum() / denominator)
                                                                                 if denominator > 0 else None)
                    row["width_reduced_fraction"] = row["N_width_reduced"] / n if n else None
                    rows.append(row)
    return pd.DataFrame(rows)


def input_contributions(pricing_df, quotes_df):
    """Return pricing-component and dynamic-hedge-width aggregate DataFrames."""
    return _contributions(pricing_df, quotes_df)


def fixed_fee_comparisons(quotes_df):
    """Return paired 1-to-5/infinity aggregates with strict Decimal gap signs."""
    return _fixed_fee(quotes_df)
