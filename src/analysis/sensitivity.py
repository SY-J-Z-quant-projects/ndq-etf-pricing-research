"""Controlled input effects, hedge costs and quote-update sensitivity.

Original formulas and summary conventions are retained. Input access is through
validated DataFrames, with no source-file paths or individual quote exports.
"""
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, localcontext
import json
import numpy as np
import pandas as pd
BPS = 10000.0


def _close(actual, expected, label, atol=1e-10):
    if not np.allclose(actual, expected, rtol=0, atol=atol):
        raise AssertionError(f"Diagnostic reconciliation failed: {label}")


def _error_stats(error):
    e = np.asarray(error, dtype=float)
    if not len(e) or not np.isfinite(e).all():
        raise ValueError("Diagnostics require a non-empty finite comparison sample")
    bias = float(e.mean())
    mse = float(np.mean(e * e))
    var = float(np.mean((e - bias) ** 2))
    _close(mse, bias * bias + var, "MSE = squared bias + population variance")
    return {"N": int(len(e)), "Bias": bias, "MAE": float(np.mean(np.abs(e))),
            "RMSE": float(np.sqrt(mse)), "MedianAE": float(np.median(np.abs(e))),
            "MSE": mse, "SquaredBias": bias * bias, "Variance": var,
            "DemeanedRMSE": float(np.sqrt(var))}


def _values(panel, config):
    b = config["basket"]
    r = config["pricing_reference"]["scenarios"]["R0"]
    f = panel.futures_mid_points.to_numpy()
    x = panel.fx_mid_usd_per_aud.to_numpy()
    s, c, n = b["S0_usd"], b["C0_usd"], b["D_etf_units"]
    return {"P0": np.full(len(panel), (s + c) / (n * r["X0_usd_per_aud"])),
            "P1": (s * f / r["F0_points"] + c) / (n * r["X0_usd_per_aud"]),
            "FX-only diagnostic": (s + c) / (n * x),
            "P2": (s * f / r["F0_points"] + c) / (n * x)}


def _round_quotes(value, half_rate, tick):
    """Independent Decimal implementation of the unchanged outward grid rule."""
    result = []
    with localcontext() as context:
        context.prec = 60
        t = Decimal(str(tick))
        for v, h in zip(value, half_rate):
            dv, dh = Decimal(str(v)), Decimal(str(h))
            bid = ((dv * (1 - dh)) / t).to_integral_value(rounding=ROUND_FLOOR) * t
            ask = ((dv * (1 + dh)) / t).to_integral_value(rounding=ROUND_CEILING) * t
            result.append((float(bid), float(ask)))
    return np.asarray(result)


def _raw_events(canonical, panel):
    frames = {}
    for ric, group in canonical.groupby('ric', sort=False):
        rows = [json.loads(value) for value in group['raw_fields']]
        frame = pd.DataFrame(rows)
        frame['label'] = pd.to_datetime(frame['Date-Time'], utc=True)
        if frame.label.duplicated().any():
            raise ValueError('Non-unique canonical event keys')
        frames[ric] = frame.set_index('label')
    keys = pd.to_datetime(panel.market_label_time_utc, utc=True)
    records, by_ric = [], {}
    for ric, label in (("NDQ.AX", "ASX"), ("NDQ.CHA", "Cboe"), ("NQc1", "NQ"), ("AUD=", "AUD/USD")):
        d = frames[ric].loc[keys].copy()
        bids = pd.to_numeric(d["No. Bids"], errors="raise")
        asks = pd.to_numeric(d["No. Asks"], errors="raise")
        if bids.isna().any() or asks.isna().any():
            raise AssertionError("Missing event count cannot be silently treated as zero")
        any_update = bids.gt(0) | asks.gt(0)
        by_ric[ric] = any_update.to_numpy()
        records.append({"Series": label, "N": len(d), "Zero bid events": int(bids.eq(0).sum()),
                        "Zero ask events": int(asks.eq(0).sum()), "Zero on both sides": int((bids.eq(0) & asks.eq(0)).sum()),
                        "Any positive quote event": int(any_update.sum()),
                        "Positive trade-count intervals": int(pd.to_numeric(d["No. Trades"], errors="coerce").gt(0).sum())})
    return pd.DataFrame(records), by_ric


def core_diagnostics(aligned, pricing, quotes, canonical, config):
    """Calculate input, hedge-cost and update-condition aggregates in memory.

    aligned contains validated A0/A1 rows; pricing and quotes are produced long
    tables with the original model identifiers and values. The ASX/R0/A0
    subset must retain its complete valid comparison sample. Event counters
    come from canonical.raw_fields and are never replaced by zeros if missing.
    """
    panel = aligned.loc[aligned.market_ric.eq('NDQ.AX') & aligned.time_scenario_id.eq('A0')].copy()
    panel = panel.sort_values('market_label_time_utc').reset_index(drop=True)
    if panel.market_label_time_utc.duplicated().any() or not panel.joint_quote_valid.all():
        raise ValueError('Require a unique, jointly valid ASX A0 panel')
    values = _values(panel, config)
    market = panel.market_mid_aud.to_numpy()
    spread = (panel.market_ask_aud - panel.market_bid_aud).to_numpy()
    frozen = pricing.copy()
    frozen = frozen.loc[frozen.market_ric.eq("NDQ.AX") & frozen.time_scenario_id.eq("A0") & frozen.pricing_reference_id.eq("R0")]
    for name in ("P0", "P1", "P2"):
        part = frozen.loc[frozen.pricing_model_id.eq(name)].sort_values("market_label_time_utc")
        if list(part.market_label_time_utc) != list(panel.market_label_time_utc):
            raise AssertionError("Pricing diagnostics changed the original comparison keys")
        _close(values[name], part.value_aud, f"{name} independent arithmetic vs frozen values")
    stats = {name: _error_stats((v - market) / market * BPS) for name, v in values.items()}
    labels = {"P0": ("Fixed", "Fixed"), "P1": ("Observed", "Fixed"),
              "FX-only diagnostic": ("Fixed", "Observed"), "P2": ("Observed", "Observed")}
    ablation = pd.DataFrame([{"Valuation": name, "Futures": labels[name][0], "FX": labels[name][1],
                             "N": s["N"], "Bias (bps)": s["Bias"], "RMSE (bps)": s["RMSE"],
                             "Demeaned RMSE (bps)": s["DemeanedRMSE"]} for name, s in stats.items()])
    change_rows = []
    for old, new in (("P0", "P1"), ("P1", "P2")):
        gain = stats[old]["MSE"] - stats[new]["MSE"]
        bias_gain = stats[old]["SquaredBias"] - stats[new]["SquaredBias"]
        variance_gain = stats[old]["Variance"] - stats[new]["Variance"]
        _close(gain, bias_gain + variance_gain, "MSE change decomposition")
        change_rows.append({"Comparison": old + " to " + new, "MSE decrease (bps squared)": gain,
                            "Squared-bias decrease (%)": bias_gain / gain * 100,
                            "Variance decrease (%)": variance_gain / gain * 100})
    v = values["P2"]
    error = v - market
    tick = config["cost_reference"]["tick_aud"]
    economic = {"N": len(panel), "mean_error_aud": float(error.mean()), "mean_error_cents": float(error.mean() * 100),
                "mean_error_ticks": float(error.mean() / tick), "mean_market_spread_aud": float(spread.mean()),
                "mean_market_spread_bps": float(np.mean(spread / market * BPS)),
                "mean_market_spread_ticks": float(spread.mean() / tick),
                "below_bid_count": int((v < panel.market_bid_aud).sum()),
                "gap_to_average_spread_ratio": float(abs(error.mean()) / spread.mean()),
                "demeaned_error_rmse_bps": stats["P2"]["DemeanedRMSE"],
                "squared_bias_share_percent": 100 * stats["P2"]["SquaredBias"] / stats["P2"]["MSE"]}
    scale = pd.DataFrame([
        {"Measure": "P2 mean error", "Value": economic["mean_error_cents"], "Unit": "AUD cents per ETF unit"},
        {"Measure": "P2 mean error", "Value": economic["mean_error_ticks"], "Unit": "ticks (AUD 0.01 each)"},
        {"Measure": "Mean market full spread", "Value": 100 * spread.mean(), "Unit": "AUD cents per ETF unit"},
        {"Measure": "P2 below the observed bid", "Value": economic["below_bid_count"], "Unit": f"of {len(panel):,} intervals"},
        {"Measure": "Demeaned error RMSE", "Value": economic["demeaned_error_rmse_bps"], "Unit": "bps of market midpoint"}])
    c = config["cost_reference"]
    fixed_f = c["futures_full_spread_points"] / c["F_E_points"]
    fixed_x = c["fx_full_spread_usd_per_aud"] / c["X_E_usd_per_aud"]
    observed_f = ((panel.futures_ask_points - panel.futures_bid_points) / panel.futures_mid_points).to_numpy()
    observed_x = ((panel.fx_ask_usd_per_aud - panel.fx_bid_usd_per_aud) / panel.fx_mid_usd_per_aud).to_numpy()
    df, dx = observed_f - fixed_f, observed_x - fixed_x
    rate_gain = float(np.mean(df + dx) * BPS)
    market_gain = float(np.mean(v / market * (df + dx)) * BPS)
    increments = []
    for label, fixed, observed, delta in (("NQ", fixed_f, observed_f, df), ("FX", fixed_x, observed_x, dx)):
        increments.append({"Hedge input": label, "Fixed full rate (bps)": fixed * BPS,
                           "Mean observed full rate (bps)": float(observed.mean() * BPS),
                           "Rate increase (bps)": float(delta.mean() * BPS),
                           "Raw-width increase (market bps)": float(np.mean(v / market * delta) * BPS),
                           "Share of rate increase (%)": float(delta.mean() * BPS / rate_gain * 100),
                           "Share of raw-width increase (%)": float(np.mean(v / market * delta) * BPS / market_gain * 100)})
    nonhedge = c["fixed_creation_fee_aud"] / c["K_E_aud"] + c["variable_creation_rate"] + c["margin_one_side_rate"] + c["basis_full_rate"] / 2
    cost_rows = []
    q = quotes.loc[quotes.market_ric.eq("NDQ.AX") & quotes.time_scenario_id.eq("A0") & quotes.pricing_reference_id.eq("R0") & quotes.pricing_model_id.eq("P2") & quotes.fixed_fee_scenario.eq("n1")]
    for f_name, f_rate in (("Fixed", fixed_f), ("Observed", observed_f)):
        for x_name, x_rate in (("Fixed", fixed_x), ("Observed", observed_x)):
            h = np.broadcast_to(nonhedge + (f_rate + x_rate) / 2, len(panel))
            raw_width = 2 * v * h
            rounded = _round_quotes(v, h, tick)
            width = rounded[:, 1] - rounded[:, 0]
            identifier = "Q0" if f_name == x_name == "Fixed" else ("Q1" if f_name == x_name == "Observed" else "Input diagnostic")
            if identifier in ("Q0", "Q1"):
                existing = q.loc[q.quote_model_id.eq(identifier)].sort_values("market_label_time_utc")
                _close(rounded[:, 0], existing.bid_tick_aud, identifier + " bid grid")
                _close(rounded[:, 1], existing.ask_tick_aud, identifier + " ask grid")
                _close(raw_width, existing.spread_raw_aud, identifier + " raw width")
            cost_rows.append({"Cost scenario": identifier, "NQ spread": f_name, "FX spread": x_name, "N": len(panel),
                              "Mean raw width (bps)": float(np.mean(raw_width / market * BPS)),
                              "Mean tick width (bps)": float(np.mean(width / market * BPS)),
                              "Tick spread RMSE (bps)": _error_stats((width - spread) / market * BPS)["RMSE"]})
    coverage, updates = _raw_events(canonical, panel)
    masks = {"All original intervals": np.ones(len(panel), dtype=bool),
             "NQ and FX: at least one side updates in each": updates["NQc1"] & updates["AUD="],
             "FX: at least one side updates": updates["AUD="],
             "FX: neither side updates": ~updates["AUD="]}
    sensitivity = []
    for label, mask in masks.items():
        stat = _error_stats(error[mask] / market[mask] * BPS)
        sensitivity.append({"Event-count condition": label, "N": stat["N"], "Bias (bps)": stat["Bias"], "RMSE (bps)": stat["RMSE"]})
    return {"tables": {"pricing_ablation": ablation, "pricing_mse_change": pd.DataFrame(change_rows),
                       "pricing_economic_scale": scale, "hedge_increment": pd.DataFrame(increments),
                       "hedge_four_way": pd.DataFrame(cost_rows), "quote_update_coverage": coverage,
                       "quote_update_sensitivity": pd.DataFrame(sensitivity)},
            "metrics": {"scope": "ASX R0/A0 configured session; input provenance is declared in the pipeline receipt",
                        "pricing": stats, "economic_scale": economic, "raw_hedge_rate_gain_bps": rate_gain,
                        "raw_quote_width_gain_market_bps": market_gain,
                        "limits": ["Input ablation and MSE decomposition are descriptive, order-dependent diagnostics; no causal additive attribution.",
                                   "Centred errors use the complete sample and are not a tradable or forward calibrated estimate.",
                                   "Event conditions do not replace the main sample, establish exact quote age, or justify deleting valid quotes.",
                                   "Hedge full rates use their own instrument midpoint; raw model widths in market bps also multiply by V/M.",
                                   "Outward rounding is unchanged; raw contributions do not add after rounding or decompose spread RMSE."]}}
