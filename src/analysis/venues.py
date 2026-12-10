"""Paired-venue error identities and opening concentration aggregates."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, localcontext
import json
from zoneinfo import ZoneInfo
TARGET = {"time_scenario_id": "A0", "pricing_reference_id": "R0"}
LIMITATIONS = [
    "Descriptive one-day diagnostics; no causality, venue efficiency, profit or execution identification.",
    "A0 availability is label plus five seconds, an unverified bar-end assumption.",
    "Market midpoint is an arithmetic quote statistic, not an independently observed fair value.",
    "The first 24-label window and combined post-10:30 summary are additional diagnostics, not new primary samples.",
    "Five-second midpoint changes are not tick-level quote arrival rates or measurements of staleness.",
    "Displayed sizes are at each venue's own quoted prices, not comparable executable depth or private inventory.",
    "Missing trade fields do not prove no trades; observed coverage does not identify the liquidity mechanism.",
    "All effective observations, including very wide opening quotes, remain in the original full-day results.",
]



def _number(x):
    if isinstance(x, bool) or x in (None, ""):
        raise ValueError("Missing or boolean price")
    value = D(str(x))
    if not value.is_finite():
        raise ValueError("Nonfinite price")
    return value


def _utc(x):
    value = datetime.fromisoformat(x.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Timezone-aware time required")
    return value.astimezone(timezone.utc)


def _iso(x):
    return x.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def error_metrics(errors):
    """Equal-bar signed error moments; no intercept removal or recalibration."""
    errors = list(map(_number, errors))
    if not errors:
        raise ValueError("Empty diagnostic sample")
    with localcontext() as ctx:
        ctx.prec = 60
        n = len(errors)
        sse = sum(x * x for x in errors)
        return {"N": n, "bias": float(sum(errors) / n),
                "mae": float(sum(map(abs, errors)) / n),
                "rmse": float((sse / n).sqrt()), "sse": float(sse)}


def midpoint_updates(raw_quotes):
    """Exclude the first observation; use exact source prices, not binary floats."""
    mids = [(_number(q["Close Bid"]) + _number(q["Close Ask"])) / 2 for q in raw_quotes]
    n = len(mids) - 1
    if n <= 0:
        raise ValueError("At least two consecutive observations required")
    changed = sum(a != b for a, b in zip(mids, mids[1:]))
    return {"changed_adjacent_pairs": changed, "eligible_adjacent_pairs": n,
            "fraction": changed / n, "method": "Decimal raw Close Bid/Ask midpoint; first bar excluded"}


def _boundaries(config):
    tc = config["time"]
    zone = ZoneInfo(tc["session_filter_timezone"])
    def boundary(clock):
        return datetime.fromisoformat(tc["target_date_sydney"] + "T" + clock).replace(tzinfo=zone).astimezone(timezone.utc)
    start, end = boundary(tc["session_start_inclusive"]), boundary(tc["session_end_exclusive"])
    segments = [(name, boundary(a), boundary(b), "predeclared_segment") for name, a, b in tc["segments"]]
    return start, end, [("all", start, end, "original_primary_full_session"), *segments,
                        ("post_1030_extra", segments[1][1], end, "additional_combined_summary")]


def pair_records(pricing_rows, observation_rows, common_rows, config):
    """Fail closed on missing/duplicate/misaligned samples, sides or shared values."""
    markets = [config["instruments"][key]["ric"] for key in ("ndq_primary", "ndq_supplementary")]
    start, end, _ = _boundaries(config)
    bar = int(config["time"]["bar_seconds"])
    expected_labels = [_iso(start + timedelta(seconds=i)) for i in range(0, int((end-start).total_seconds()), bar)]
    expected = {(ric, label) for ric in markets for label in expected_labels}
    def unique(rows, ric_field, label_field):
        result = {}
        for row in rows:
            key = (row[ric_field], row[label_field])
            if key in result:
                raise ValueError("Duplicate diagnostic key")
            result[key] = row
        if set(result) != expected:
            raise ValueError("Diagnostic keys differ from full declared common sample")
        return result
    selected = [r for r in pricing_rows if all(r[k] == v for k, v in TARGET.items()) and r["pricing_model_id"] == "P2"]
    prices = unique(selected, "market_ric", "market_label_time_utc")
    common = unique([r for r in common_rows if all(r[k] == v for k, v in TARGET.items())], "market_ric", "market_label_time_utc")
    observations = unique(observation_rows, "ric", "label_time_utc")
    records = {}
    for key, row in prices.items():
        ob = observations[key]
        if any(row.get(k) != "True" for k in ("model_valid", "market_quote_valid")) or ob["quote_valid"] != "True":
            raise ValueError("Invalid quote/model inside common sample")
        if row["session_segment"] != ob["session_segment"] or row["session_segment"] != common[key]["session_segment"]:
            raise ValueError("Segment mismatch")
        if int(row["market_source_row"]) != int(ob["source_row"]):
            raise ValueError("Source row mismatch")
        label = _utc(key[1])
        actual_segment = next((name for name, left, right, status in _boundaries(config)[2] if status == "predeclared_segment" and left <= label < right), None)
        if row["session_segment"] != actual_segment:
            raise ValueError("Segment does not match configured label boundaries")
        if row.get("availability_verified") not in ("False", None) or ob.get("availability_verified") not in ("False", None):
            raise ValueError("Verified availability must not be inferred")
        available = _utc(row["decision_time_utc"])
        if available != label + timedelta(seconds=int(config["time"]["primary_available_delay_seconds"])) or available != _utc(ob["assumed_available_time"]):
            raise ValueError("A0 assumed availability mismatch")
        raw = json.loads(ob["raw_fields"])
        if raw["#RIC"] != key[0] or _utc(raw["Date-Time"]) != label:
            raise ValueError("Raw quote identity mismatch")
        bid, ask, value = map(_number, (raw["Close Bid"], raw["Close Ask"], row["value_aud"]))
        if not 0 < bid <= ask or value <= 0:
            raise ValueError("Invalid sides or value")
        mid = (bid + ask) / 2
        differences = [abs(_number(row[f"market_{name}_aud"]) - x) for name, x in (("bid", bid), ("ask", ask), ("mid", mid))]
        if max(differences) > D("1e-10"):
            raise ValueError("Raw sides/mid disagree with accepted model market inputs")
        error = value - mid
        records[key] = {"ric": key[0], "label": key[1], "available": _iso(available),
                        "segment": row["session_segment"], "value": value, "bid": bid, "ask": ask,
                        "mid": mid, "spread": ask-bid, "error_aud": error, "error_bps": error/mid*10000,
                        "frozen_error_bps": (_number(row["value_aud"])-_number(row["market_mid_aud"]))/ _number(row["market_mid_aud"])*10000,
                        "source_row": int(ob["source_row"]), "source_file": ob["source_file"],
                        "source_sha256": ob["source_sha256"], "raw": raw,
                        "raw_to_processed_max_abs_price_difference_aud": max(differences)}
    for label in expected_labels:
        if records[markets[0], label]["value"] != records[markets[1], label]["value"]:
            raise ValueError("Venues do not share exactly the same independent iNAV")
    return markets, expected_labels, records


def paired_identities(pairs):
    """AUD and properly normalized bps identities, including the MSE cross term."""
    paired = []
    with localcontext() as ctx:
        ctx.prec = 60
        for a, c in pairs:
            v, ma, mc = a["value"], a["mid"], c["mid"]
            if v != c["value"]:
                raise ValueError("Shared iNAV required for identity")
            ea, ec, d = v-ma, v-mc, mc-ma
            eb_a, eb_c = ea/ma*10000, ec/mc*10000
            paired.append({"label_time_utc": a["label"], "common_p2_aud": v,
                           "mid_asx_aud": ma, "mid_cboe_aud": mc, "mid_cboe_minus_asx_aud": d,
                           "error_asx_aud": ea, "error_cboe_aud": ec,
                           "error_asx_bps": eb_a, "error_cboe_bps": eb_c,
                           "aud_identity_residual": ec-ea+d,
                           "bps_identity_residual": eb_c-eb_a-10000*v*(ma-mc)/(ma*mc),
                           "d_squared_aud2": d*d, "minus_two_eax_d_aud2": -2*ea*d,
                           "squared_error_difference_aud2": ec*ec-ea*ea})
        n = len(paired)
        means = {key: sum(r[key] for r in paired)/n for key in ("d_squared_aud2", "minus_two_eax_d_aud2", "squared_error_difference_aud2")}
        summary = {"N": n, "aud_identity": "e_C-e_A=M_A-M_C", "bps_identity": "e_C_bps-e_A_bps=10000*V*(M_A-M_C)/(M_A*M_C)",
                   "mse_identity": "MSE_C-MSE_A=mean(d^2)-2*mean(e_A*d), d=M_C-M_A",
                   "aud_identity_max_abs_residual": float(max(abs(r["aud_identity_residual"]) for r in paired)),
                   "bps_identity_max_abs_residual": float(max(abs(r["bps_identity_residual"]) for r in paired)),
                   **{key: float(value) for key, value in means.items()},
                   "mse_identity_abs_residual_aud2": float(abs(means["squared_error_difference_aud2"]-means["d_squared_aud2"]-means["minus_two_eax_d_aud2"]))}
    return paired, summary


def summarize_venues(pricing_rows, observation_rows, common_rows, config, *, microstructure):
    """Aggregate paired P2/R0/A0 venues and the original opening windows.

    observation_rows are canonical ETF session records with original raw_fields.
    Price/common rows use explicit UTC Z labels and CSV-style validity strings;
    microstructure is summarize_microstructure's in-memory result dictionary.
    Exact raw midpoint changes and source identities are checked in memory.
    Individual quote examples and paired observations are not returned.
    """
    markets, labels, records = pair_records(pricing_rows, observation_rows, common_rows, config)
    start, end, boundaries = _boundaries(config)
    metrics, sse_rows, context = [], [], []
    for ric in markets:
        rows = [records[ric, label] for label in labels]
        for name, left, right, status in boundaries:
            selected = [r for r in rows if left <= _utc(r["label"]) < right]
            aud, bps = error_metrics(r["error_aud"] for r in selected), error_metrics(r["error_bps"] for r in selected)
            metrics.append({"ric": ric, "segment": name, "status": status, "N": len(selected),
                            "label_start_utc_inclusive": _iso(left), "label_end_utc_exclusive": _iso(right),
                            **{f"{k}_aud": aud[k] for k in ("bias", "mae", "rmse")}, "sse_aud2": aud["sse"],
                            **{f"{k}_bps": bps[k] for k in ("bias", "mae", "rmse")}, "sse_bps2": bps["sse"]})
        selections = [("first_21_labels", rows[:21]), ("following_3_labels", rows[21:24]),
                      ("first_24_labels", rows[:24]), ("open_30_minutes", [r for r in rows if r["segment"] == "open"])]
        for name, selected in selections:
            for field, unit in [("error_aud", "AUD2_per_unit2"), ("error_bps", "bps2")]:
                numerator, denominator = error_metrics(r[field] for r in selected)["sse"], error_metrics(r[field] for r in rows)["sse"]
                sse_rows.append({"ric": ric, "window": name, "status": "post_hoc_error_decomposition_not_causal",
                                 "squared_error_unit": unit, "N": len(selected), "full_N": len(rows),
                                 "observation_share": len(selected)/len(rows),
                                 "first_label_utc": selected[0]["label"], "last_label_utc": selected[-1]["label"],
                                 "sse_numerator": numerator, "sse_full_day_denominator": denominator,
                                 "sse_share": numerator/denominator if denominator else None,
                                 "spread_frequency_aud": json.dumps(dict(sorted(Counter(str(r["spread"]) for r in selected).items())))})
        summary_rows = microstructure["summary"].to_dict("records")
        coverage_rows = microstructure["coverage"].to_dict("records")
        full_summary = {r["metric"]: r for r in summary_rows if r["ric"] == ric and r["session_segment"] == "all"}
        coverage = next(r for r in coverage_rows if r["ric"] == ric and r["session_segment"] == "all")
        if int(coverage["valid_quote_rows"]) != len(rows):
            raise ValueError("Descriptive coverage differs from diagnostic common sample")
        spread, depth = full_summary["full_relative_spread_bps"], full_summary["top_depth_units"]
        context.append({"ric": ric, "N": len(rows), "source": "Validated microstructure summary/coverage; updates from retained raw strings",
                        "spread_mean_bps": float(spread["mean"]), "spread_median_bps": float(spread["median"]), "spread_max_bps": float(spread["max"]),
                        "top_displayed_depth_median_units": float(depth["median"]),
                        "positive_trade_count_bars": int(coverage["positive_trade_count_rows"]),
                        "trade_fields_present_bars": int(coverage["trade_fields_present_rows"]),
                        **{f"midpoint_update_{k}": v for k, v in midpoint_updates([r["raw"] for r in rows]).items()}})
    _, identities = paired_identities([(records[markets[0], label], records[markets[1], label]) for label in labels])
    return {"segment_metrics": metrics, "sse_contributions": sse_rows,
            "identities": identities, "microstructure_context": context,
            "sample_count_per_market": len(labels), "limitations": LIMITATIONS}
