"""Independent contract tests using hand-checkable synthetic CSV fixtures.

Run from the repository root:
    python -m unittest discover -s tests/intraday -p 'test_*.py' -v

Synthetic records never enter empirical research outputs.
"""

import copy
import csv
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from src.intraday.processing import build_intraday_tables


ROOT = Path(__file__).resolve().parents[2]
CONFIG = json.loads((ROOT / "config/research_parameters.json").read_text())
FIELDS = [
    "#RIC", "Alias Underlying RIC", "Domain", "Date-Time", "GMT Offset", "Type",
    "Open", "High", "Low", "Last", "Volume", "No. Trades", "Open Bid", "High Bid",
    "Low Bid", "Close Bid", "No. Bids", "Open Ask", "High Ask", "Low Ask",
    "Close Ask", "No. Asks", "Open Bid Size", "High Bid Size", "Low Bid Size",
    "Close Bid Size", "Open Ask Size", "High Ask Size", "Low Ask Size", "Close Ask Size",
    "Open Mid Price", "High Mid Price", "Low Mid Price", "Close Mid Price",
]


def record(ric, stamp, bid="100", ask="102", **changes):
    """A deliberately simple synthetic bar, with trade fields absent by default."""
    row = dict.fromkeys(FIELDS, "")
    row.update({"#RIC": ric, "Date-Time": stamp, "Domain": "Market Price",
                "Type": "Intraday 5Sec", "Close Bid": str(bid), "Close Ask": str(ask),
                "Close Bid Size": "6", "Close Ask Size": "4", "No. Bids": "0", "No. Asks": "0"})
    if ric == "NQc1":
        row.update({"Alias Underlying RIC": "NQZ26", "GMT Offset": "-5"})
    if ric == "AUD=":
        row.update({"GMT Offset": "+0", "Close Bid Size": "", "Close Ask Size": ""})
    row.update(changes)
    return row


def raw_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class SyntheticProcessingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ndq-synthetic-")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)

    def build(self, ndq=None, nq=None, fx=None, pricing_reference=None):
        default_ndq = [record("NDQ.AX", "2026-10-09T10:00:00+11:00")]
        default_nq = [record("NQc1", "2026-10-08T23:00:00Z", "30000", "30002")]
        default_fx = [record("AUD=", "2026-10-08T23:00:00Z", "0.7000", "0.7002")]
        fixtures = {"ndq": default_ndq if ndq is None else ndq,
                    "nq": default_nq if nq is None else nq,
                    "fx": default_fx if fx is None else fx}
        paths = {}
        for key, rows in fixtures.items():
            path = self.directory / f"synthetic_{key}.csv"
            with path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS)
                writer.writeheader()
                writer.writerows(rows)
            paths[key] = str(path)
        before = {key: raw_hash(path) for key, path in paths.items()}
        try:
            return build_intraday_tables(paths, copy.deepcopy(CONFIG["time"]),
                                         pricing_reference=pricing_reference,
                                         instruments=copy.deepcopy(CONFIG["instruments"]),
                                         root=self.directory)
        finally:
            self.assertEqual(before, {key: raw_hash(path) for key, path in paths.items()},
                             "The builder must never mutate source CSV bytes")

    @staticmethod
    def one_quote(result, ric, raw_timestamp=None):
        quotes = result["quotes"]
        selected = quotes.loc[quotes["ric"].eq(ric)]
        if raw_timestamp is not None:
            selected = selected.loc[selected["raw_timestamp"].eq(raw_timestamp)]
        if len(selected) != 1:
            raise AssertionError(f"Expected exactly one {ric} quote, found {len(selected)}")
        return selected.iloc[0]

    def test_explicit_z_is_not_shifted_by_conflicting_gmt_offset(self):
        result = self.build()
        market = self.one_quote(result, "NDQ.AX")
        futures = self.one_quote(result, "NQc1")
        expected = pd.Timestamp("2026-10-08T23:00:00Z")
        self.assertEqual(market["label_time_utc"], expected)
        self.assertEqual(futures["label_time_utc"], expected)
        self.assertEqual(futures["assumed_available_time"], expected + pd.Timedelta(seconds=5))
        self.assertEqual(str(result["quotes"]["label_time_utc"].dt.tz), "UTC")
        self.assertFalse(bool(futures["availability_verified"]))
        a0 = result["aligned_panel"].loc[lambda frame: frame["time_scenario_id"].eq("A0")].iloc[0]
        self.assertTrue(bool(a0["joint_quote_valid"]))
        self.assertEqual(a0["futures_information_age_seconds"], 0)

    def test_naive_timestamp_is_flagged_and_not_silently_localized(self):
        result = self.build(ndq=[record("NDQ.AX", "2026-10-09T10:00:00")])
        row = self.one_quote(result, "NDQ.AX")
        self.assertTrue(bool(row["flag_unparseable_time"]))
        self.assertFalse(bool(row["quote_valid"]))
        self.assertTrue(pd.isna(row["label_time_utc"]))
        self.assertTrue(pd.isna(row["assumed_available_time"]))
        self.assertFalse(bool(row["in_research_session"]))
        self.assertTrue(bool(row["exclusion_reasons"]))

    def test_session_uses_label_and_keeps_last_bar_available_at_1600(self):
        stamps = ["2026-10-09T09:59:55+11:00", "2026-10-09T10:00:00+11:00",
                  "2026-10-09T15:59:55+11:00", "2026-10-09T16:00:00+11:00"]
        result = self.build(ndq=[record("NDQ.AX", stamp) for stamp in stamps])
        quotes = result["quotes"].loc[lambda frame: frame["ric"].eq("NDQ.AX")]
        actual = dict(zip(quotes["raw_timestamp"], quotes["in_research_session"].astype(bool)))
        self.assertEqual(actual, dict(zip(stamps, [False, True, True, False])))
        last = self.one_quote(result, "NDQ.AX", stamps[2])
        self.assertEqual(last["assumed_available_time"], pd.Timestamp("2026-10-09T05:00:00Z"))
        self.assertEqual(last["session_segment"], "close")
        panel = result["aligned_panel"]
        self.assertEqual(set(panel["market_label_time_utc"]),
                         {pd.Timestamp("2026-10-08T23:00:00Z"), pd.Timestamp("2026-10-09T04:59:55Z")})
        self.assertEqual(len(panel), 4)

    def test_missing_mid_trade_and_fx_size_do_not_destroy_valid_quotes(self):
        result = self.build()
        market = self.one_quote(result, "NDQ.AX")
        fx = self.one_quote(result, "AUD=")
        self.assertTrue(bool(market["quote_valid"]))
        self.assertEqual(market["mid"], 101)
        self.assertTrue(pd.isna(market["source_mid"]))
        self.assertTrue(pd.isna(market["last"]))
        self.assertTrue(pd.isna(market["volume"]))
        self.assertFalse(bool(market["trade_fields_present"]))
        self.assertTrue(bool(market["depth_valid"]))
        self.assertEqual(market["bid_size"], 6)
        self.assertEqual(market["ask_size"], 4)
        self.assertTrue(bool(fx["quote_valid"]))
        self.assertAlmostEqual(fx["mid"], 0.7001, places=12)
        self.assertFalse(bool(fx["depth_valid"]))
        self.assertTrue(pd.isna(fx["bid_size"]))
        self.assertTrue(pd.isna(fx["ask_size"]))
        self.assertFalse(bool(fx["trade_fields_present"]))

    def test_source_mid_never_overrides_valid_two_sided_midpoint(self):
        result = self.build(ndq=[record("NDQ.AX", "2026-10-09T10:00:00+11:00",
                                        **{"Close Mid Price": "999"})])
        row = self.one_quote(result, "NDQ.AX")
        self.assertEqual(row["source_mid"], 999)
        self.assertEqual(row["mid"], 101)
        self.assertTrue(bool(row["quote_valid"]))

    def test_invalid_prices_locked_and_extremely_wide_quotes(self):
        pairs = [("102", "101"), ("0", "1"), ("-9999402", "1"),
                 ("100", "100"), ("1", "1000")]
        stamps = [f"2026-10-09T10:00:{second:02d}+11:00" for second in (0, 5, 10, 15, 20)]
        result = self.build(ndq=[record("NDQ.AX", stamp, bid, ask)
                                 for stamp, (bid, ask) in zip(stamps, pairs)])
        rows = [self.one_quote(result, "NDQ.AX", stamp) for stamp in stamps]
        self.assertEqual([bool(row["quote_valid"]) for row in rows], [False, False, False, True, True])
        self.assertTrue(bool(rows[0]["flag_crossed"]))
        self.assertEqual(rows[0]["bid"], 102, "Crossed sides must never be swapped")
        self.assertEqual(rows[0]["ask"], 101)
        self.assertTrue(bool(rows[1]["flag_nonpositive"]))
        self.assertTrue(bool(rows[2]["flag_sentinel"]))
        self.assertTrue(bool(rows[3]["flag_locked"]))
        self.assertEqual(rows[3]["mid"], 100)
        self.assertEqual(rows[4]["mid"], 500.5)
        for row in rows[:3]:
            self.assertTrue(pd.isna(row["mid"]), "Invalid bid/ask must not produce a model midpoint")

    def test_invalid_or_zero_depth_is_separate_from_quote_validity(self):
        stamps = [f"2026-10-09T10:00:{second:02d}+11:00" for second in (0, 5, 10)]
        ndq = [record("NDQ.AX", stamps[0], **{"Close Bid Size": "", "Close Ask Size": "4"}),
               record("NDQ.AX", stamps[1], **{"Close Bid Size": "-1", "Close Ask Size": "4"}),
               record("NDQ.AX", stamps[2], **{"Close Bid Size": "0", "Close Ask Size": "0"})]
        result = self.build(ndq=ndq)
        for stamp in stamps:
            row = self.one_quote(result, "NDQ.AX", stamp)
            self.assertTrue(bool(row["quote_valid"]))
            self.assertFalse(bool(row["depth_valid"]))

    def test_duplicate_groups_are_quarantined_and_venues_are_distinct(self):
        exact = record("NDQ.AX", "2026-10-09T10:00:00+11:00")
        conflict_a = record("NDQ.AX", "2026-10-09T10:00:05+11:00")
        conflict_b = record("NDQ.AX", "2026-10-09T10:00:05+11:00", ask="103")
        ndq = [exact, dict(exact), conflict_a, conflict_b,
               record("NDQ.AX", "2026-10-09T10:00:10+11:00"),
               record("NDQ.CHA", "2026-10-09T10:00:10+11:00")]
        result = self.build(ndq=ndq)
        quarantine = result["duplicates_quarantine"]
        self.assertEqual(set(quarantine["source_row"].astype(int)), {2, 3, 4, 5})
        self.assertEqual(quarantine["duplicate_kind"].value_counts().to_dict(), {"exact": 2, "conflicting": 2})
        self.assertTrue(quarantine["flag_duplicate"].all())
        quotes = result["quotes"]
        all_market = quotes.loc[quotes["ric"].isin(["NDQ.AX", "NDQ.CHA"])]
        self.assertEqual(len(all_market), 6, "Raw standardized quotes must retain every source record")
        self.assertEqual(int(all_market["flag_duplicate"].sum()), 4)
        self.assertFalse(all_market.loc[all_market["flag_duplicate"], "quote_valid"].any())
        canonical = result["canonical_quotes"]
        self.assertFalse(canonical.duplicated(["ric", "label_time_utc"]).any())
        market = canonical.loc[canonical["ric"].isin(["NDQ.AX", "NDQ.CHA"])]
        self.assertEqual(len(market), 2)
        self.assertEqual(set(market["ric"]), {"NDQ.AX", "NDQ.CHA"})
        self.assertTrue(market["quote_valid"].all())
        self.assertFalse(market["flag_duplicate"].any())
        panel = result["aligned_panel"]
        self.assertFalse(panel.duplicated(["market_ric", "market_label_time_utc", "time_scenario_id"]).any())

    def test_a1_requires_exact_previous_bar_and_never_crosses_gap(self):
        result = self.build(
            ndq=[record("NDQ.AX", "2026-10-09T10:00:05+11:00"),
                 record("NDQ.AX", "2026-10-09T10:00:10+11:00")],
            nq=[record("NQc1", "2026-10-08T23:00:00Z", "30000", "30002"),
                record("NQc1", "2026-10-08T23:00:10Z", "30010", "30012")],
            fx=[record("AUD=", f"2026-10-08T23:00:{second:02d}Z", "0.7000", "0.7002")
                for second in (0, 5, 10)])
        panel = result["aligned_panel"]
        later = panel.loc[panel["market_label_time_utc"].eq(pd.Timestamp("2026-10-08T23:00:10Z"))]
        a0 = later.loc[later["time_scenario_id"].eq("A0")].iloc[0]
        a1 = later.loc[later["time_scenario_id"].eq("A1")].iloc[0]
        self.assertTrue(bool(a0["futures_quote_valid"]))
        self.assertEqual(a0["futures_mid_points"], 30011)
        self.assertFalse(bool(a1["futures_quote_valid"]))
        self.assertTrue(pd.isna(a1["futures_mid_points"]))
        self.assertTrue(pd.isna(a1["futures_source_row"]))
        self.assertFalse(bool(a1["joint_quote_valid"]))
        earlier_a1 = panel.loc[panel["market_label_time_utc"].eq(pd.Timestamp("2026-10-08T23:00:05Z")) & panel["time_scenario_id"].eq("A1")].iloc[0]
        self.assertEqual(earlier_a1["futures_mid_points"], 30001)
        self.assertEqual(earlier_a1["futures_information_age_seconds"], 5)
        for asset in ("futures", "fx"):
            ages = panel[f"{asset}_information_age_seconds"].dropna()
            self.assertTrue(ages.ge(0).all())
            for scenario, expected_age in (("A0", 0), ("A1", 5)):
                matched = panel.loc[panel["time_scenario_id"].eq(scenario), f"{asset}_information_age_seconds"].dropna()
                self.assertTrue(matched.eq(expected_age).all())

    def test_source_row_tracks_physical_lines_with_quoted_newline(self):
        result = self.build(ndq=[
            record("NDQ.AX", "2026-10-09T10:00:00+11:00", **{"Domain": "Market\nPrice"}),
            record("NDQ.AX", "2026-10-09T10:00:05+11:00")])
        quotes = result["quotes"].loc[lambda frame: frame["ric"].eq("NDQ.AX")].sort_values("label_time_utc")
        self.assertEqual(quotes["source_row"].astype(int).tolist(), [2, 4])

    def test_reference_mismatch_raises_with_actual_record_evidence(self):
        nq = [record("NQc1", "2026-10-08T19:59:55Z", "30975", "30976.5"),
              record("NQc1", "2026-10-08T20:00:00Z", "30984.75", "30985")]
        fx = [record("AUD=", stamp, "0.6960", "0.6961")
              for stamp in ("2026-10-08T19:59:55Z", "2026-10-08T20:00:00Z")]
        with self.assertRaises(ValueError) as caught:
            self.build(nq=nq, fx=fx, pricing_reference=copy.deepcopy(CONFIG["pricing_reference"]))
        self.assertTrue(hasattr(caught.exception, "reference_checks"))
        evidence = caught.exception.reference_checks
        self.assertIsInstance(evidence, pd.DataFrame)
        self.assertFalse(evidence.empty)




if __name__ == "__main__":
    unittest.main()
