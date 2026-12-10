"""Intraday quote validation and exact-time panels.

See docs/DATA.md for CSV fields and availability conventions.

The public function reads only the explicitly supplied CSV paths and never
writes files. ``quotes`` preserves every input row; ``canonical_quotes`` is
the unique, parseable-key subset used by the panel. All duplicate members are
quarantined, including exact repeats. Neither table is globally filtered to
the joint valid sample. Source values remain in ``raw_fields`` as JSON.

Bar availability is an unverified research assumption, not vendor evidence.
No pricing, regression, spread-cost model, or implicit parameter-file loading
is performed here.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from collections.abc import Mapping
from pathlib import Path

import numpy as np
import pandas as pd


CONTRACT_VERSION = "1.0"
NUMERIC_FIELDS = {
    "Close Bid": "bid", "Close Ask": "ask", "Close Mid Price": "source_mid",
    "Close Bid Size": "bid_size", "Close Ask Size": "ask_size",
    "Last": "last", "Volume": "volume", "No. Trades": "trade_count",
    "No. Bids": "bid_event_count", "No. Asks": "ask_event_count",
}
DEFAULT_INSTRUMENTS = {
    "ndq_primary": {"ric": "NDQ.AX", "unit": "AUD_per_ETF_unit"},
    "ndq_supplementary": {"ric": "NDQ.CHA", "unit": "AUD_per_ETF_unit"},
    "nq_intraday": {"ric": "NQc1", "alias_underlying_ric": "NQZ26", "unit": "index_points"},
    "fx": {"ric": "AUD=", "unit": "USD_per_AUD"},
}
# Known export placeholder from the supplied data contract; it is not a price
# threshold. Other negative prices are flagged nonpositive, not guessed to be
# sentinel codes. No source currently contains this sentinel in intraday quotes.
KNOWN_PRICE_SENTINELS = (-9999402.0,)
SENTINEL_TEXT = frozenset({"nan", "null", "n/a", "na", "#n/a", "#value!"})
EXPLICIT_OFFSET = re.compile(r"(?:Z|[+-]\d{2}(?::?\d{2})?)$")
FLAG_REASONS = {
    "flag_missing_bid_ask": "missing_bid_ask",
    "flag_nonnumeric_bid_ask": "nonnumeric_bid_ask",
    "flag_nonfinite": "nonfinite_bid_ask",
    "flag_nonpositive": "nonpositive_bid_ask",
    "flag_crossed": "crossed_quote",
    "flag_duplicate": "duplicate_key",
    "flag_unparseable_time": "unparseable_time",
    "flag_sentinel": "price_sentinel",
}


class ReferenceMismatchError(ValueError):
    """A configured reference could not be confirmed; evidence is retained."""

    def __init__(self, message: str, reference_checks: pd.DataFrame):
        super().__init__(message)
        self.reference_checks = reference_checks


def _utc_iso(value: pd.Timestamp) -> str | None:
    return None if pd.isna(value) else value.isoformat().replace("+00:00", "Z")


def _time_protocol(config: Mapping) -> dict:
    required = (
        "internal_timezone", "target_date_sydney", "bar_seconds",
        "primary_bar_scenario", "primary_bar_convention", "bar_convention_verified",
        "primary_available_delay_seconds", "conservative_hedge_lag_bars",
        "session_start_inclusive", "session_end_exclusive", "segments",
        "primary_join", "forward_fill", "interpolation", "asof_enabled",
    )
    missing = [key for key in required if key not in config]
    if missing:
        raise ValueError(f"Missing time configuration keys: {missing}")
    if config["internal_timezone"] != "UTC" or config["primary_join"] != "exact":
        raise ValueError("Only tz-aware UTC and exact joins are supported")
    if any(config[key] is not False for key in ("forward_fill", "interpolation", "asof_enabled")):
        raise ValueError("Exact timestamp matching is required; forward fill, interpolation and as-of matching are excluded")
    if config["primary_bar_scenario"] != "A0" or config["bar_convention_verified"] is not False:
        raise ValueError("This implementation requires unverified A0 availability")
    if config.get("session_filter_field", "market_label_time_utc") != "market_label_time_utc":
        raise ValueError("The research session must be selected by market label")
    if config.get("join_key", "assumed_available_time") != "assumed_available_time":
        raise ValueError("The join key must be assumed_available_time")
    expected_convention = "assumed_start_label_close_available_plus_5s"
    if config["primary_bar_convention"] != expected_convention:
        raise ValueError("Unsupported bar convention; this study uses the five-second availability rules in Section 2")
    numbers = {}
    for key in ("bar_seconds", "primary_available_delay_seconds", "conservative_hedge_lag_bars"):
        value = config[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not float(value).is_integer():
            raise ValueError(f"{key} must be an integer")
        numbers[key] = int(value)
    if numbers["bar_seconds"] <= 0 or numbers["primary_available_delay_seconds"] < 0:
        raise ValueError("Invalid bar duration or availability delay")
    if numbers["bar_seconds"] != 5:
        raise ValueError("The frozen plus_5s convention requires five-second bars")
    if numbers["primary_available_delay_seconds"] != numbers["bar_seconds"]:
        raise ValueError("A0 requires Close availability one bar after the label")
    if numbers["conservative_hedge_lag_bars"] != 1:
        raise ValueError("A1 requires exactly one prior hedge bar")
    timezone = config.get("session_filter_timezone", "Australia/Sydney")
    if timezone != "Australia/Sydney":
        raise ValueError("The reviewed research session uses Australia/Sydney")
    date = config["target_date_sydney"]

    def boundary(clock: str) -> pd.Timestamp:
        return pd.Timestamp(f"{date} {clock}", tz=timezone).tz_convert("UTC")

    start, end = boundary(config["session_start_inclusive"]), boundary(config["session_end_exclusive"])
    if end <= start:
        raise ValueError("Research session end must follow its start")
    segments = []
    previous = start
    names = set()
    for name, begin, finish in config["segments"]:
        left, right = boundary(begin), boundary(finish)
        if name in names or left != previous or right <= left or right > end:
            raise ValueError("Session segments must uniquely and contiguously partition the window")
        names.add(name)
        segments.append((name, left, right))
        previous = right
    if previous != end:
        raise ValueError("Session segments do not cover the complete research window")
    bar = numbers["bar_seconds"]
    if (end - start).total_seconds() % bar:
        raise ValueError("Research window must contain an integral number of bars")
    return {**numbers, "start": start, "end": end, "segments": segments,
            "convention": config["primary_bar_convention"],
            "grid": pd.date_range(start, end, freq=pd.Timedelta(seconds=bar), inclusive="left")}


def _instrument_protocol(instruments: Mapping | None) -> tuple[dict, dict]:
    config = DEFAULT_INSTRUMENTS if instruments is None else instruments
    roles = ("ndq_primary", "ndq_supplementary", "nq_intraday", "fx")
    if any(role not in config for role in roles):
        raise ValueError(f"Instrument configuration requires {roles}")
    by_ric = {}
    roles_by_source = {"ndq": roles[:2], "nq": ("nq_intraday",), "fx": ("fx",)}
    for role in roles:
        entry = dict(config[role])
        if not entry.get("ric") or not entry.get("unit") or entry["ric"] in by_ric:
            raise ValueError("Instrument RICs must be nonempty and distinct, with explicit units")
        if role == "nq_intraday" and not entry.get("alias_underlying_ric"):
            raise ValueError("The intraday futures alias must be explicitly configured")
        entry["role"] = role
        entry["asset_class"] = "ETF" if role.startswith("ndq_") else "FUTURE" if role == "nq_intraday" else "FX"
        by_ric[entry["ric"]] = entry
    expected = {source: {config[role]["ric"] for role in role_list} for source, role_list in roles_by_source.items()}
    return by_ric, expected


def _load_source(source: str, supplied_path: str | Path, root: Path, expected_rics: set[str],
                 instruments: dict) -> tuple[pd.DataFrame, dict]:
    path = Path(supplied_path)
    path = path if path.is_absolute() else root / path
    contents = path.read_bytes()
    digest = hashlib.sha256(contents).hexdigest()
    try:
        name = str(path.resolve().relative_to(root))
    except ValueError:
        name = str(path.resolve())
    reader = csv.reader(io.StringIO(contents.decode("utf-8-sig"), newline=""))
    try:
        headers = next(reader)
    except StopIteration as exc:
        raise ValueError(f"Empty CSV: {name}") from exc
    if len(set(headers)) != len(headers):
        raise ValueError(f"Duplicate CSV column names: {name}")
    required = {"#RIC", "Alias Underlying RIC", "Date-Time", *NUMERIC_FIELDS}
    if not required.issubset(headers):
        raise ValueError(f"Missing columns in {name}: {sorted(required - set(headers))}")
    records, source_rows, raw_json = [], [], []
    while True:
        physical_start = reader.line_num + 1
        try:
            values = next(reader)
        except StopIteration:
            break
        if len(values) != len(headers):
            raise ValueError(f"Malformed CSV record at {name}:{physical_start}")
        record = dict(zip(headers, values))
        ric = record["#RIC"]
        if ric not in expected_rics:
            raise ValueError(f"Unknown or misplaced RIC {ric!r} at {name}:{physical_start}")
        required_alias = instruments[ric].get("alias_underlying_ric")
        if required_alias is not None and record["Alias Underlying RIC"] != required_alias:
            raise ValueError(f"Alias mismatch for {ric} at {name}:{physical_start}: {record['Alias Underlying RIC']!r}")
        records.append(record)
        source_rows.append(physical_start)
        raw_json.append(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
    if not records:
        raise ValueError(f"No data records in {name}")
    raw = pd.DataFrame.from_records(records, columns=headers)
    data = pd.DataFrame({"source_file": name, "source_sha256": digest, "source_row": source_rows,
                         "raw_fields": raw_json, "ric": raw["#RIC"],
                         "alias_underlying_ric": raw["Alias Underlying RIC"].replace("", pd.NA),
                         "raw_timestamp": raw["Date-Time"]})
    data["asset_class"] = data["ric"].map(lambda ric: instruments[ric]["asset_class"])
    data["price_unit"] = data["ric"].map(lambda ric: instruments[ric]["unit"])
    data["raw_gmt_offset"] = raw["GMT Offset"] if "GMT Offset" in raw else pd.NA
    data["gmt_offset_hours"] = pd.to_numeric(data["raw_gmt_offset"], errors="coerce").astype(float)
    for original, normalized in NUMERIC_FIELDS.items():
        data[normalized] = pd.to_numeric(raw[original], errors="coerce").astype(float)
    bid_raw, ask_raw = raw["Close Bid"], raw["Close Ask"]
    data["flag_missing_bid_ask"] = bid_raw.eq("") | ask_raw.eq("")
    data["flag_nonnumeric_bid_ask"] = ((bid_raw.ne("") & data["bid"].isna()) |
                                         (ask_raw.ne("") & data["ask"].isna()))
    data["flag_sentinel"] = (data["bid"].isin(KNOWN_PRICE_SENTINELS) |
                             data["ask"].isin(KNOWN_PRICE_SENTINELS) |
                             bid_raw.str.strip().str.lower().isin(SENTINEL_TEXT) |
                             ask_raw.str.strip().str.lower().isin(SENTINEL_TEXT))
    return data, {"source_id": source, "source_file": name, "source_sha256": digest,
                  "physical_lines": reader.line_num, "records": len(data), "columns": headers,
                  "observed_rics": sorted(data["ric"].unique().tolist())}


def _standardize(data: pd.DataFrame, protocol: dict) -> pd.DataFrame:
    data = data.copy()
    explicit = data["raw_timestamp"].str.contains(EXPLICIT_OFFSET, na=False)
    data["label_time_utc"] = pd.to_datetime(data["raw_timestamp"], format="mixed", errors="coerce", utc=True).where(explicit)
    data["flag_unparseable_time"] = data["label_time_utc"].isna()
    data["assumed_available_time"] = data["label_time_utc"] + pd.Timedelta(seconds=protocol["primary_available_delay_seconds"])
    data["bar_convention"] = protocol["convention"]
    data["availability_verified"] = False
    data["flag_gmt_offset_conflict"] = (data["raw_timestamp"].str.endswith("Z") &
                                        data["gmt_offset_hours"].notna() & data["gmt_offset_hours"].ne(0))
    finite_bid, finite_ask = np.isfinite(data["bid"]), np.isfinite(data["ask"])
    data["flag_nonfinite"] = ((data["bid"].notna() & ~finite_bid) | (data["ask"].notna() & ~finite_ask))
    data["flag_nonpositive"] = data["bid"].le(0) | data["ask"].le(0)
    data["flag_crossed"] = finite_bid & finite_ask & data["bid"].gt(data["ask"])
    data["flag_locked"] = finite_bid & finite_ask & data["bid"].eq(data["ask"])
    data["flag_duplicate"] = data["label_time_utc"].notna() & data.duplicated(["ric", "label_time_utc"], keep=False)
    data["duplicate_kind"] = pd.Series(pd.NA, index=data.index, dtype="string")
    for _, group in data.loc[data["flag_duplicate"]].groupby(["ric", "label_time_utc"], sort=False):
        kind = "exact" if group["raw_fields"].nunique() == 1 else "conflicting"
        data.loc[group.index, "duplicate_kind"] = kind
    data["quote_valid"] = (finite_bid & finite_ask & data["bid"].gt(0) & data["ask"].gt(0) &
                           data["bid"].le(data["ask"]) & ~data["flag_duplicate"] &
                           ~data["flag_unparseable_time"] & ~data["flag_sentinel"])
    # Dividing first avoids overflow from adding two otherwise finite prices.
    data["mid"] = (data["bid"] / 2.0 + data["ask"] / 2.0).where(data["quote_valid"])
    data["mid_reconstructed_from_bid_ask"] = data["quote_valid"]
    data["source_mid_missing_reconstructed"] = data["quote_valid"] & data["source_mid"].isna()
    data["source_mid_minus_recomputed_mid"] = (data["source_mid"] - data["mid"]).where(np.isfinite(data["source_mid"]))
    data["size_fields_valid"] = (np.isfinite(data["bid_size"]) & np.isfinite(data["ask_size"]) &
                                  data["bid_size"].ge(0) & data["ask_size"].ge(0))
    size_sum = data["bid_size"] + data["ask_size"]
    data["depth_valid"] = data["size_fields_valid"] & np.isfinite(size_sum) & size_sum.gt(0)
    data["imbalance_valid"] = data["depth_valid"]
    data["trade_fields_present"] = data[["last", "volume", "trade_count"]].notna().any(axis=1)
    data["in_research_session"] = (data["label_time_utc"].ge(protocol["start"]) & data["label_time_utc"].lt(protocol["end"]))
    data["session_segment"] = pd.Series(pd.NA, index=data.index, dtype="string")
    for name, start, end in protocol["segments"]:
        data.loc[data["label_time_utc"].ge(start) & data["label_time_utc"].lt(end), "session_segment"] = name
    # Off-grid is diagnostic, not an undisclosed price/sample exclusion.
    data["flag_off_grid"] = (data["label_time_utc"].notna() &
                              data["label_time_utc"].map(lambda x: False if pd.isna(x) else x.value % (protocol["bar_seconds"] * 10**9) != 0))
    reasons = [[] for _ in range(len(data))]
    for flag, reason in FLAG_REASONS.items():
        for position in np.flatnonzero(data[flag].to_numpy(dtype=bool)):
            reasons[position].append(reason)
    data["exclusion_reasons"] = [";".join(sorted(values)) for values in reasons]
    return data.sort_values(["ric", "label_time_utc", "source_file", "source_row"], kind="stable", na_position="last").reset_index(drop=True)


def _align(canonical: pd.DataFrame, protocol: dict, instruments: dict) -> pd.DataFrame:
    role_ric = {entry["role"]: ric for ric, entry in instruments.items()}
    markets = canonical.loc[canonical["asset_class"].eq("ETF") & canonical["in_research_session"]].copy()
    market_columns = {"ric": "market_ric", "label_time_utc": "market_label_time_utc",
                      "assumed_available_time": "decision_time_utc", "bid": "market_bid_aud",
                      "ask": "market_ask_aud", "mid": "market_mid_aud", "quote_valid": "market_quote_valid",
                      "source_row": "market_source_row", "source_file": "market_source_file",
                      "source_sha256": "market_source_sha256", "exclusion_reasons": "market_exclusion_reasons",
                      "session_segment": "session_segment"}
    markets = markets[list(market_columns)].rename(columns=market_columns)
    specifications = (
        ("futures", role_ric["nq_intraday"], "points"),
        ("fx", role_ric["fx"], "usd_per_aud"),
    )
    panels = []
    for scenario, lag in (("A0", 0), ("A1", protocol["bar_seconds"] * protocol["conservative_hedge_lag_bars"])):
        panel = markets.copy()
        panel["time_scenario_id"] = scenario
        panel["target_hedge_available_time_utc"] = panel["decision_time_utc"] - pd.Timedelta(seconds=lag)
        for prefix, ric, unit in specifications:
            columns = {"ric": f"{prefix}_ric", "bid": f"{prefix}_bid_{unit}", "ask": f"{prefix}_ask_{unit}",
                       "mid": f"{prefix}_mid_{unit}", "quote_valid": f"{prefix}_quote_valid",
                       "label_time_utc": f"{prefix}_label_time_utc", "assumed_available_time": f"{prefix}_available_time_utc",
                       "source_row": f"{prefix}_source_row", "source_file": f"{prefix}_source_file",
                       "source_sha256": f"{prefix}_source_sha256", "exclusion_reasons": f"{prefix}_exclusion_reasons"}
            if prefix == "futures":
                columns["alias_underlying_ric"] = "futures_alias"
            hedge = canonical.loc[canonical["ric"].eq(ric), list(columns)].rename(columns=columns)
            panel = panel.merge(hedge, how="left", left_on="target_hedge_available_time_utc",
                                right_on=f"{prefix}_available_time_utc", validate="many_to_one", sort=False)
            valid_column = f"{prefix}_quote_valid"
            panel[valid_column] = panel[valid_column].eq(True)
            panel[f"{prefix}_information_age_seconds"] = (panel["decision_time_utc"] - panel[f"{prefix}_available_time_utc"]).dt.total_seconds()
            if panel[f"{prefix}_information_age_seconds"].dropna().lt(0).any():
                raise AssertionError("Future hedge information entered an exact join")
            if not panel[f"{prefix}_information_age_seconds"].dropna().eq(lag).all():
                raise AssertionError("Hedge information age differs from the requested exact lag")
            panel[f"{prefix}_source_row"] = panel[f"{prefix}_source_row"].astype("Int64")
        panel["joint_quote_valid"] = panel[["market_quote_valid", "futures_quote_valid", "fx_quote_valid"]].all(axis=1)
        reasons = []
        for row in panel.to_dict("records"):
            invalid = []
            for prefix in ("market", "futures", "fx"):
                if prefix != "market" and pd.isna(row[f"{prefix}_available_time_utc"]):
                    invalid.append(f"missing_{prefix}_exact_bar")
                elif not row[f"{prefix}_quote_valid"]:
                    reason = row[f"{prefix}_exclusion_reasons"]
                    invalid.extend(f"{prefix}_{part}" for part in (reason.split(";") if reason else ["invalid_quote"]))
            reasons.append(";".join(sorted(invalid)))
        panel["exclusion_reasons"] = reasons
        panel["availability_verified"] = False
        panel["contract_version"] = CONTRACT_VERSION
        panels.append(panel)
    result = pd.concat(panels, ignore_index=True)
    keys = ["market_ric", "market_label_time_utc", "time_scenario_id"]
    if result.duplicated(keys).any():
        raise AssertionError("The aligned panel contains duplicate keys")
    return result.sort_values(keys, kind="stable").reset_index(drop=True)


def _reference_checks(canonical: pd.DataFrame, reference: Mapping | None, instruments: dict) -> pd.DataFrame:
    columns = ["pricing_reference_id", "instrument_role", "ric", "label_time_utc", "assumed_available_time",
               "bid", "ask", "mid", "config_expected_mid", "difference", "source_file", "source_sha256",
               "source_row", "quote_valid", "check_passed", "status", "availability_verified"]
    if reference is None:
        return pd.DataFrame(columns=columns)
    scenarios = reference.get("scenarios", {})
    if not all(key in scenarios for key in ("R1", "R2")):
        raise ValueError("Explicit pricing_reference must contain both R1 and R2 scenarios")
    roles = {entry["role"]: ric for ric, entry in instruments.items()}
    records = []
    for reference_id in ("R1", "R2"):
        config = scenarios[reference_id]
        raw_label = config.get("source_label_utc", "")
        if not isinstance(raw_label, str) or not EXPLICIT_OFFSET.search(raw_label):
            raise ValueError(f"Reference {reference_id} requires an explicit UTC source label")
        label = pd.to_datetime(raw_label, utc=True, errors="raise")
        for role, expected_key in (("nq_intraday", "F0_points"), ("fx", "X0_usd_per_aud")):
            expected = float(config[expected_key])
            if not math.isfinite(expected) or expected <= 0:
                raise ValueError(f"Invalid configured reference {reference_id}.{expected_key}")
            ric = roles[role]
            rows = canonical.loc[canonical["ric"].eq(ric) & canonical["label_time_utc"].eq(label)]
            record = {"pricing_reference_id": reference_id, "instrument_role": role, "ric": ric,
                      "label_time_utc": label, "assumed_available_time": pd.NaT, "bid": np.nan,
                      "ask": np.nan, "mid": np.nan, "config_expected_mid": expected, "difference": np.nan,
                      "source_file": None, "source_sha256": None, "source_row": None,
                      "quote_valid": False, "check_passed": False, "status": "missing_canonical_reference_bar",
                      "availability_verified": False}
            if len(rows) == 1:
                observed = rows.iloc[0]
                for field in ("assumed_available_time", "bid", "ask", "mid", "source_file", "source_sha256", "source_row", "quote_valid"):
                    record[field] = observed[field]
                record["difference"] = float(observed["mid"] - expected)
                record["check_passed"] = bool(observed["quote_valid"] and math.isclose(float(observed["mid"]), expected, rel_tol=1e-12, abs_tol=1e-12))
                record["status"] = "matched" if record["check_passed"] else "value_mismatch" if observed["quote_valid"] else "invalid_reference_quote"
            records.append(record)
    result = pd.DataFrame.from_records(records, columns=columns)
    result["label_time_utc"] = pd.to_datetime(result["label_time_utc"], utc=True)
    result["assumed_available_time"] = pd.to_datetime(result["assumed_available_time"], utc=True)
    result["source_row"] = result["source_row"].astype("Int64")
    if not result["check_passed"].all():
        raise ReferenceMismatchError("Configured R1/R2 reference check failed; do not replace the reference silently", result)
    return result


def _quality(data: pd.DataFrame, canonical: pd.DataFrame, panel: pd.DataFrame, protocol: dict,
             sources: list[dict], references_checked: bool) -> dict:
    flags = [column for column in data if column.startswith("flag_")]
    by_ric = {}
    for ric, rows in data.groupby("ric", sort=True):
        valid_time = ~rows["flag_unparseable_time"]
        unique = valid_time & ~rows["flag_duplicate"]
        session = rows["in_research_session"]
        active = unique & session
        stages = []
        remaining = len(rows)
        for stage, excluded in (
            ("unparseable_time", int((~valid_time).sum())),
            ("duplicate_key_quarantine", int((valid_time & rows["flag_duplicate"]).sum())),
            ("outside_predeclared_session", int((unique & ~session).sum())),
            ("invalid_quote_in_session", int((active & ~rows["quote_valid"]).sum())),
        ):
            before = remaining
            remaining -= excluded
            stages.append({"stage": stage, "input_rows": before, "newly_excluded_rows": excluded, "remaining_rows": remaining})
        expected = protocol["grid"]
        observed = pd.DatetimeIndex(rows.loc[session & valid_time, "label_time_utc"].unique())
        canonical_observed = pd.DatetimeIndex(canonical.loc[canonical["ric"].eq(ric) & canonical["in_research_session"], "label_time_utc"])
        raw_missing = expected.difference(observed)
        canonical_missing = expected.difference(canonical_observed)
        window = rows.loc[session]
        source_order = rows.sort_values(["source_file", "source_row"], kind="stable")
        by_ric[ric] = {
            "raw_rows": len(rows), "canonical_rows": int(unique.sum()),
            "label_time_min_utc": _utc_iso(rows["label_time_utc"].min()),
            "label_time_max_utc": _utc_iso(rows["label_time_utc"].max()),
            "source_time_order_monotonic": bool(source_order["label_time_utc"].dropna().is_monotonic_increasing),
            "overlapping_flag_counts_all": {flag: int(rows[flag].sum()) for flag in flags},
            "overlapping_flag_counts_research": {flag: int(window[flag].sum()) for flag in flags},
            "quote_valid_all": int(rows["quote_valid"].sum()), "research_rows": len(window),
            "quote_valid_research": int(window["quote_valid"].sum()),
            "depth_valid_research": int(window["depth_valid"].sum()),
            "trade_fields_present_research": int(window["trade_fields_present"].sum()),
            "source_mid_missing_reconstructed_all": int(rows["source_mid_missing_reconstructed"].sum()),
            "source_mid_missing_reconstructed_research": int(window["source_mid_missing_reconstructed"].sum()),
            "mutually_exclusive_sample_flow": stages,
            "research_grid": {"theoretical_labels": len(expected), "observed_distinct_labels": len(observed),
                              "canonical_labels": len(canonical_observed),
                              "missing_raw_label_count": len(raw_missing),
                              "missing_raw_labels_utc": [_utc_iso(x) for x in raw_missing],
                              "missing_canonical_label_count": len(canonical_missing),
                              "missing_canonical_labels_utc": [_utc_iso(x) for x in canonical_missing]},
        }
        if remaining != int(window["quote_valid"].sum()):
            raise AssertionError("Sample-flow losses do not reconcile with valid research quotes")
    panel_groups = []
    for (ric, scenario), rows in panel.groupby(["market_ric", "time_scenario_id"], sort=True):
        panel_groups.append({"market_ric": ric, "time_scenario_id": scenario, "rows": len(rows),
                             "market_quote_valid": int(rows["market_quote_valid"].sum()),
                             "futures_quote_valid": int(rows["futures_quote_valid"].sum()),
                             "fx_quote_valid": int(rows["fx_quote_valid"].sum()),
                             "joint_quote_valid": int(rows["joint_quote_valid"].sum()),
                             "decisions_at_session_end": int(rows["decision_time_utc"].eq(protocol["end"]).sum())})
    return {"contract_version": CONTRACT_VERSION, "sources": sources, "by_ric": by_ric,
            "panel_groups": panel_groups, "reference_checks_status": "R1_R2_matched" if references_checked else "not_requested",
            "rules": {"quotes_layer": "all_source_rows_with_quality_flags",
                      "canonical_quotes_layer": "parseable_time_and_no_duplicate_key_members",
                      "duplicates": "all_exact_and_conflicting_members_quarantined",
                      "mid": "computed_only_from_valid_bid_and_ask",
                      "depth_valid": "both_sizes_finite_nonnegative_and_positive_finite_sum",
                      "trade_fields_present": "any_reported_last_volume_or_trade_count_not_a_quote_prerequisite",
                      "known_numeric_price_sentinels": list(KNOWN_PRICE_SENTINELS),
                      "wide_spread_filter": False, "forward_fill": False, "interpolation": False,
                      "asof": False, "join": "exact_assumed_available_time",
                      "reference_float_tolerance": {"absolute": 1e-12, "relative": 1e-12},
                      "bar_convention": protocol["convention"], "availability_verified": False,
                      "last_session_label_retained": True,
                      "session_start_utc": _utc_iso(protocol["start"]), "session_end_exclusive_utc": _utc_iso(protocol["end"])}}


def build_intraday_tables(source_paths, time_config, *, pricing_reference=None, instruments=None, root=None):
    """Return reproducible intraday tables without writing or changing inputs.

    ``source_paths`` is a mapping containing ``ndq``, ``nq`` and ``fx`` paths.
    Extra entries are not read.
    ``time_config``, ``pricing_reference`` and ``instruments`` accept the
    corresponding sections of the reviewed configuration. Omitting reference
    configuration skips R1/R2 checking explicitly; passing it requires both
    checks to pass. A ReferenceMismatchError carries the failed evidence table.

    All timestamp columns are UTC-aware; NaT is retained in the raw ``quotes``
    layer, and quarantined from ``canonical_quotes``. Consumers must still use
    purpose-specific validity flags. A missing exact hedge bar remains a row
    with invalid hedge fields; no row is forward-filled or jointly deleted.
    """
    if not isinstance(source_paths, Mapping) or not {"ndq", "nq", "fx"}.issubset(source_paths):
        raise ValueError("source_paths must map ndq, nq and fx to explicit CSV files")
    if not isinstance(time_config, Mapping):
        raise ValueError("time_config must be an explicit mapping")
    base = Path.cwd().resolve() if root is None else Path(root).resolve()
    protocol = _time_protocol(time_config)
    instrument_map, expected_rics = _instrument_protocol(instruments)
    frames, source_evidence = [], []
    for source in ("ndq", "nq", "fx"):
        frame, evidence = _load_source(source, source_paths[source], base, expected_rics[source], instrument_map)
        frames.append(frame)
        source_evidence.append(evidence)
    quotes = _standardize(pd.concat(frames, ignore_index=True), protocol)
    canonical = quotes.loc[~quotes["flag_duplicate"] & ~quotes["flag_unparseable_time"]].copy().reset_index(drop=True)
    if canonical.duplicated(["ric", "label_time_utc"]).any():
        raise AssertionError("Canonical quote keys must be unique")
    references = _reference_checks(canonical, pricing_reference, instrument_map)
    panel = _align(canonical, protocol, instrument_map)
    quality = _quality(quotes, canonical, panel, protocol, source_evidence, pricing_reference is not None)
    # Assert public quality evidence can be serialized without NaN/Infinity.
    json.dumps(quality, allow_nan=False)
    return {"quotes": quotes, "canonical_quotes": canonical, "aligned_panel": panel,
            "quality_summary": quality, "reference_checks": references,
            "duplicates_quarantine": quotes.loc[quotes["flag_duplicate"]].copy().reset_index(drop=True),
            "invalid_time_quarantine": quotes.loc[quotes["flag_unparseable_time"]].copy().reset_index(drop=True)}
