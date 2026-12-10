"""Quote distributions, coverage and venue differences from canonical quotes.

All calculations are in memory. The observations member contains input-level
records for callers that need them; the public command exports aggregates only.
"""
from __future__ import annotations
from typing import Any, Mapping
import numpy as np
import pandas as pd
METRIC_UNITS = {
    "market_mid_aud": "AUD_per_ETF_unit",
    "quoted_spread_aud": "AUD_per_ETF_unit",
    "full_relative_spread_bps": "bps_of_market_mid",
    "bid_size_units": "ETF_units",
    "ask_size_units": "ETF_units",
    "top_depth_units": "ETF_units",
    "top_quantity_imbalance": "dimensionless",
}
STAT_COLUMNS = ["n", "mean", "median", "p05", "p25", "p75", "p95", "p99", "min", "max"]



def _utc_labels(series: pd.Series) -> pd.Series:
    """Require an explicit timezone before converting, including CSV inputs."""
    for value in series.dropna():
        if pd.Timestamp(value).tzinfo is None:
            raise ValueError("label_time_utc contains a timezone-naive timestamp")
    return pd.to_datetime(series, utc=True, errors="raise")


def _booleans(series: pd.Series, name: str) -> pd.Series:
    if series.isna().any() or not series.map(lambda x: isinstance(x, (bool, np.bool_))).all():
        raise ValueError(f"{name} must contain non-missing booleans")
    return series.astype(bool)


def _statistics(values: pd.Series) -> dict[str, Any]:
    numeric = pd.to_numeric(values, errors="raise")
    numeric = numeric[np.isfinite(numeric)]
    result: dict[str, Any] = {"n": int(numeric.size)}
    if numeric.empty:
        result.update({key: np.nan for key in STAT_COLUMNS if key != "n"})
        return result
    result.update(
        mean=float(numeric.mean()),
        median=float(numeric.median()),
        min=float(numeric.min()),
        max=float(numeric.max()),
    )
    result.update({f"p{round(q * 100):02d}": float(numeric.quantile(q)) for q in (0.05, 0.25, 0.75, 0.95, 0.99)})
    return result


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else np.nan


def _session_grid(time_config: Mapping[str, Any]) -> tuple[pd.DatetimeIndex, dict[str, pd.DatetimeIndex]]:
    zone = time_config["session_filter_timezone"]
    day = time_config["target_date_sydney"]
    bar_seconds = int(time_config["bar_seconds"])
    if bar_seconds <= 0:
        raise ValueError("bar_seconds must be positive")

    def grid(start: str, end: str) -> pd.DatetimeIndex:
        left, right = (pd.Timestamp(f"{day} {t}", tz=zone) for t in (start, end))
        if right <= left or (right - left).total_seconds() % bar_seconds:
            raise ValueError("session intervals must contain a positive integer number of bars")
        return pd.date_range(left, right, freq=pd.Timedelta(seconds=bar_seconds), inclusive="left").tz_convert("UTC")

    full = grid(time_config["session_start_inclusive"], time_config["session_end_exclusive"])
    segments = {name: grid(left, right) for name, left, right in time_config["segments"]}
    if len(segments) != len(time_config["segments"]):
        raise ValueError("segment names must be unique")
    combined = [timestamp for labels in segments.values() for timestamp in labels]
    if len(combined) != len(set(combined)) or set(combined) != set(full):
        raise ValueError("segments must partition the research session grid")
    return full, segments


def summarize_microstructure(quotes: pd.DataFrame, time_config: Mapping[str, Any]) -> dict[str, Any]:
    """Describe each ETF market separately; return tables without writing files.

    Pass the processing module's ``canonical_quotes`` table: all input market
    label keys must be unique after duplicate/unparseable-key quarantine.
    ``observations`` retains all supplied ETF session rows, including invalid
    quotes. Quote statistics use valid quotes; depth additionally requires both
    finite nonnegative sizes with a positive sum. Missing trade fields remain
    missing and never invalidate an otherwise valid quote. Coverage denominators
    explicitly distinguish the configured grid, observed rows, and valid quotes.
    """
    required = {
        "ric", "asset_class", "label_time_utc", "in_research_session", "session_segment",
        "bid", "ask", "bid_size", "ask_size", "last", "volume", "trade_count",
        "quote_valid", "depth_valid", "trade_fields_present",
    }
    missing = required.difference(quotes.columns)
    if missing:
        raise ValueError(f"missing quote columns: {sorted(missing)}")
    full_grid, segment_grids = _session_grid(time_config)
    all_etf = quotes.loc[quotes["asset_class"].eq("ETF")].copy()
    all_etf["label_time_utc"] = _utc_labels(all_etf["label_time_utc"])
    for column in ("in_research_session", "quote_valid", "depth_valid", "trade_fields_present"):
        all_etf[column] = _booleans(all_etf[column], column)
    inside_bounds = all_etf["label_time_utc"].ge(full_grid[0]) & all_etf["label_time_utc"].lt(
        full_grid[-1] + pd.Timedelta(seconds=int(time_config["bar_seconds"]))
    )
    if not inside_bounds.eq(all_etf["in_research_session"]).all():
        raise ValueError("in_research_session disagrees with configured label window")
    observations = all_etf.loc[all_etf["in_research_session"]].copy()
    if observations.duplicated(["ric", "label_time_utc"]).any():
        raise ValueError("duplicate market/label keys must be resolved or quarantined before statistics")
    if not observations["label_time_utc"].isin(full_grid).all():
        raise ValueError("research observations include an off-grid label")
    segment_by_label = {label: name for name, labels in segment_grids.items() for label in labels}
    expected_segments = observations["label_time_utc"].map(segment_by_label)
    if not observations["session_segment"].eq(expected_segments).all():
        raise ValueError("session_segment disagrees with the configured label intervals")
    for column in ("bid", "ask", "bid_size", "ask_size", "last", "volume", "trade_count"):
        observations[column] = pd.to_numeric(observations[column], errors="raise")

    valid = observations["quote_valid"]
    bid, ask = observations["bid"], observations["ask"]
    eligible_prices = np.isfinite(bid) & np.isfinite(ask) & bid.gt(0) & ask.gt(0) & bid.le(ask)
    if (valid & ~eligible_prices).any():
        raise ValueError("quote_valid is true for invalid bid/ask values")
    observations["market_mid_aud"] = ((bid + ask) / 2).where(valid)
    observations["quoted_spread_aud"] = (ask - bid).where(valid)
    observations["full_relative_spread_bps"] = (
        observations["quoted_spread_aud"] / observations["market_mid_aud"] * 10000
    )
    size_bid, size_ask = observations["bid_size"], observations["ask_size"]
    good_bid_size = np.isfinite(size_bid) & size_bid.ge(0)
    good_ask_size = np.isfinite(size_ask) & size_ask.ge(0)
    positive_depth = good_bid_size & good_ask_size & (size_bid + size_ask).gt(0)
    if (observations["depth_valid"] & ~positive_depth).any():
        raise ValueError("depth_valid is true for invalid or zero-total sizes")
    depth_ok = valid & observations["depth_valid"] & positive_depth
    observations["microstructure_depth_valid"] = depth_ok
    observations["bid_size_units"] = size_bid.where(valid & good_bid_size)
    observations["ask_size_units"] = size_ask.where(valid & good_ask_size)
    observations["top_depth_units"] = (size_bid + size_ask).where(depth_ok)
    observations["top_quantity_imbalance"] = ((size_bid - size_ask) / (size_bid + size_ask)).where(depth_ok)
    raw_trade_presence = observations[["last", "volume", "trade_count"]].notna().any(axis=1)
    if not observations["trade_fields_present"].eq(raw_trade_presence).all():
        raise ValueError("trade_fields_present must mean any nonmissing Last/Volume/No. Trades field")
    observations["positive_trade_count_record"] = (
        np.isfinite(observations["trade_count"]) & observations["trade_count"].gt(0)
    )
    observations = observations.sort_values(["ric", "label_time_utc"], kind="stable").reset_index(drop=True)

    summary_rows, coverage_rows, interval_rows = [], [], []
    rics = sorted(all_etf["ric"].dropna().unique())
    groups = {"all": full_grid, **segment_grids}
    for ric in rics:
        ric_data = observations.loc[observations["ric"].eq(ric)]
        for group, expected_labels in groups.items():
            subset = ric_data.loc[ric_data["label_time_utc"].isin(expected_labels)]
            expected_n, observed_n = len(expected_labels), len(subset)
            quote_n = int(subset["quote_valid"].sum())
            depth_n = int(subset["microstructure_depth_valid"].sum())
            trade_presence_n = int(subset["trade_fields_present"].sum())
            positive_trade_n = int(subset["positive_trade_count_record"].sum())
            coverage_rows.append({
                "ric": ric, "session_segment": group,
                "theoretical_labels": expected_n, "observed_rows": observed_n,
                "observed_unique_labels": subset["label_time_utc"].nunique(),
                "missing_expected_labels": expected_n - observed_n,
                "valid_quote_rows": quote_n,
                "valid_quote_fraction_of_theoretical": _ratio(quote_n, expected_n),
                "valid_quote_fraction_of_observed": _ratio(quote_n, observed_n),
                "valid_depth_rows": depth_n,
                "valid_depth_fraction_of_theoretical": _ratio(depth_n, expected_n),
                "valid_depth_fraction_of_valid_quotes": _ratio(depth_n, quote_n),
                "trade_fields_present_rows": trade_presence_n,
                "trade_fields_present_fraction_of_theoretical": _ratio(trade_presence_n, expected_n),
                "trade_fields_present_fraction_of_observed": _ratio(trade_presence_n, observed_n),
                "last_present_rows": int(subset["last"].notna().sum()),
                "volume_present_rows": int(subset["volume"].notna().sum()),
                "trade_count_present_rows": int(subset["trade_count"].notna().sum()),
                "positive_trade_count_rows": positive_trade_n,
                "positive_trade_count_fraction_of_theoretical": _ratio(positive_trade_n, expected_n),
                "positive_trade_count_fraction_of_observed": _ratio(positive_trade_n, observed_n),
            })
            for metric, unit in METRIC_UNITS.items():
                summary_rows.append({"ric": ric, "session_segment": group, "metric": metric,
                                     "unit": unit, **_statistics(subset[metric])})
        # Fifteen-minute bins describe observed valid quotes, with no filling.
        timed = ric_data.loc[ric_data["quote_valid"]].copy()
        timed["bin_start_utc"] = (
            timed["label_time_utc"].dt.tz_convert(time_config["display_and_log_timezone"])
            .dt.floor("15min").dt.tz_convert("UTC")
        )
        for bin_start, subset in timed.groupby("bin_start_utc", sort=True):
            interval_rows.append({"ric": ric, "bin_start_utc": bin_start,
                                  "metric": "full_relative_spread_bps", "unit": "bps_of_market_mid",
                                  **_statistics(subset["full_relative_spread_bps"])})

    comparison_rows = []
    if {"NDQ.AX", "NDQ.CHA"}.issubset(rics):
        primary = observations.loc[observations["ric"].eq("NDQ.AX")]
        supplementary = observations.loc[observations["ric"].eq("NDQ.CHA")]
        paired = primary.merge(supplementary, on="label_time_utc", how="inner", suffixes=("_ax", "_cha"),
                               validate="one_to_one")
        for group, expected_labels in groups.items():
            subset = paired.loc[paired["label_time_utc"].isin(expected_labels)]
            for metric, unit in METRIC_UNITS.items():
                difference = subset[f"{metric}_cha"] - subset[f"{metric}_ax"]
                statistics = _statistics(difference)
                comparison_rows.append({
                    "comparison": "NDQ.CHA_minus_NDQ.AX", "session_segment": group,
                    "metric": metric, "unit": unit, "theoretical_labels": len(expected_labels),
                    "paired_valid_fraction_of_theoretical": _ratio(statistics["n"], len(expected_labels)),
                    **statistics,
                })

    frequency_rows = []
    # Display a penny-frequency diagnostic without rounding the source prices or
    # the numeric observations used by any other statistic.
    for ric in rics:
        for group, labels in groups.items():
            subset = observations.loc[observations["ric"].eq(ric)
                                      & observations["label_time_utc"].isin(labels)
                                      & observations["quote_valid"]]
            cents = subset["quoted_spread_aud"] * 100
            if not np.allclose(cents, cents.round(), atol=1e-8, rtol=0):
                raise ValueError("Penny frequency cannot silently round a non-cent quote spread")
            for value, count in cents.round().astype(int).value_counts().sort_index().items():
                frequency_rows.append({"ric": ric, "session_segment": group,
                                       "spread_cents": int(value), "observations": int(count),
                                       "fraction_of_valid_quotes": int(count) / len(subset)})
    return {
        "observations": observations,
        "summary": pd.DataFrame(summary_rows, columns=["ric", "session_segment", "metric", "unit", *STAT_COLUMNS]),
        "coverage": pd.DataFrame(coverage_rows),
        "comparisons": pd.DataFrame(comparison_rows),
        "spread_by_15min": pd.DataFrame(interval_rows),
        "spread_frequency": pd.DataFrame(frequency_rows),
        "metadata": {
            "contract_version": "1.0", "observation_weighting": "equal_weight_valid_bars",
            "session_group_all_definition": "configured research label window, not the entire raw CSV day",
            "segment_order": list(segment_grids), "units": dict(METRIC_UNITS),
            "market_mid_aud": "(Close Bid + Close Ask) / 2 for valid quotes",
            "quoted_spread_aud": "Close Ask - Close Bid (full spread)",
            "full_relative_spread_bps": "(Close Ask - Close Bid) / market_mid_aud * 10000",
            "top_depth_units": "Close Bid Size + Close Ask Size, finite nonnegative sizes and positive sum",
            "top_quantity_imbalance": "(Close Bid Size - Close Ask Size) / top_depth_units",
            "trade_fields_present": "any nonmissing Last, Volume, or No. Trades, independent of quote validity",
            "positive_trade_count_record": "finite No. Trades > 0; missing No. Trades is not filled with zero",
            "coverage_denominators": "column names distinguish theoretical labels, observed rows, and valid quote rows",
            "observed_rows_definition": "canonical input rows after duplicate/unparseable-key quarantine; raw-to-canonical losses belong to processing quality_summary",
            "quantiles": "pandas linear interpolation on finite eligible observations",
            "comparison": "exact same label; paired eligible difference NDQ.CHA minus NDQ.AX; no future fills",
            "spread_by_15min_time": "15-minute bins formed in display timezone; bin_start_utc stored as timezone-aware UTC",
            "display_timezone": time_config["display_and_log_timezone"],
            "target_date_sydney": time_config["target_date_sydney"],
            "availability_verified": False,
            "limitations": [
                "Five-second Close fields do not reconstruct events within each bar or actual executable liquidity.",
                "Source bar endpoints and genuine information availability remain unverified.",
                "Equal-weight observed bars are not claimed to be continuous-time weighted statistics.",
                "Trade record coverage measures supplied records; blank fields do not establish absence of trades.",
                "Size describes the supplied Close top-of-book fields; provider aggregation semantics are not independently verified.",
                "No. Bids / No. Asks are not used as share quantities.",
                "Quantity imbalance is not a named market maker's inventory.",
                "Descriptive market comparisons imply neither causality, execution, profits, nor model superiority.",
                "Wide valid spreads are retained; market midpoint is not an independently established fair value.",
            ],
        },
    }
