"""Forecast timing tests with synthetic observations."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal, getcontext, localcontext
import unittest

from src.forecasting.models import build_predictions


D = Decimal
BAR = timedelta(seconds=5)
START = datetime(2026, 10, 8, 23, tzinfo=timezone.utc)


def stamp(value):
    return value.isoformat().replace("+00:00", "Z")


def panel(n=500):
    rows = []
    for i in range(n):
        label = START + i * BAR
        same = D(60) + D(i) / D(100)
        known = same - D("0.01")
        gap = D(i) / D(1000)
        ax, cha = same + gap, same - D("0.2") + gap / D(2)
        rows.append({"target_label_utc": stamp(label), "decision_utc": stamp(label),
                     "target_available_utc": stamp(label + BAR),
                     "session_segment": "open" if i < 360 else "middle", "phase": "train",
                     "p2_known_aud": known, "t_known_aud": known + D("0.1"),
                     "pd_known_aud": known + D("0.00001"), "same_label_p2_aud": same,
                     "ax_bid_aud": ax - D("0.01"), "ax_ask_aud": ax + D("0.01"), "ax_mid_aud": ax,
                     "cha_bid_aud": cha - D("0.02"), "cha_ask_aud": cha + D("0.02"), "cha_mid_aud": cha})
    return rows


def indexed(rows):
    return {(r["target_label_utc"], r["model"], r["venue"]): r for r in rows}


def get(result, i, model, venue="BOTH"):
    return result[(stamp(START + i * BAR), model, venue)]


class ForecastProtocolTests(unittest.TestCase):
    def test_shape_decimal_types_and_no_mutation(self):
        source = panel(70)
        before = deepcopy(source)
        out = build_predictions(source)
        self.assertEqual(source, before)
        self.assertEqual(len(out), 13 * 70)
        self.assertEqual(len(indexed(out)), len(out))
        self.assertTrue(all(isinstance(r["prediction_aud"], D) for r in out))
        self.assertEqual({r["venue"] for r in out}, {"BOTH", "NDQ.AX", "NDQ.CHA"})

    def test_exact_cold_starts_and_decimal_even_medians(self):
        source = panel()
        out = indexed(build_predictions(source))
        self.assertTrue(all(get(out, i, "PM_ROLL")["fallback"] for i in range(61)))
        self.assertFalse(get(out, 61, "PM_ROLL")["fallback"])
        self.assertEqual(get(out, 61, "PM_ROLL")["history_count"], 60)
        self.assertEqual(get(out, 61, "PM_ROLL")["prediction_aud"], source[61]["p2_known_aud"] + D("0.0295"))
        self.assertTrue(all(get(out, i, "PM_FIXED")["fallback"] for i in range(361)))
        self.assertFalse(get(out, 361, "PM_FIXED")["fallback"])
        self.assertEqual(get(out, 361, "PM_FIXED")["prediction_aud"], source[361]["p2_known_aud"] + D("0.1795"))
        self.assertEqual(get(out, 360, "PM_FIXED")["history_count"], 359)

    def test_current_and_future_targets_cannot_change_current_prediction(self):
        source = panel(90)
        original = indexed(build_predictions(source))
        changed = deepcopy(source)
        for row in changed[61:]:
            for field in ("ax_bid_aud", "ax_ask_aud", "ax_mid_aud", "cha_bid_aud", "cha_ask_aud", "cha_mid_aud", "same_label_p2_aud"):
                row[field] += D(999)
        newer = indexed(build_predictions(changed))
        label = source[61]["target_label_utc"]
        self.assertEqual([r for k, r in original.items() if k[0] == label],
                         [r for k, r in newer.items() if k[0] == label])

    def test_fixed_offset_frozen_while_rolling_receives_revealed_history(self):
        source = panel()
        original = indexed(build_predictions(source))
        changed = deepcopy(source)
        for row in changed[400:460]:
            row["ax_mid_aud"] += D(1000)
        newer = indexed(build_predictions(changed))
        self.assertEqual(get(original, 461, "PM_FIXED"), get(newer, 461, "PM_FIXED"))
        self.assertEqual(get(newer, 461, "PM_ROLL")["prediction_aud"] - get(original, 461, "PM_ROLL")["prediction_aud"], D(1000))

    def test_missing_exact_window_does_not_skip_or_fill(self):
        source = panel(100)
        del source[20]
        out = indexed(build_predictions(source))
        self.assertTrue(get(out, 80, "PM_ROLL")["fallback"])
        self.assertEqual(get(out, 80, "PM_ROLL")["history_count"], 59)
        self.assertIsNone(get(out, 80, "PM_ROLL")["feature_last_label_utc"])
        self.assertFalse(get(out, 82, "PM_ROLL")["fallback"])
        self.assertTrue(get(out, 22, "ASX_LAG_STRICT")["fallback"])
        self.assertFalse(get(out, 22, "ASX_LAG_BOUNDARY")["fallback"])

    def test_missing_opening_observation_never_replaced_by_later_row(self):
        source = panel()
        del source[20]
        out = indexed(build_predictions(source))
        self.assertTrue(get(out, 499, "PM_FIXED")["fallback"])
        self.assertEqual(get(out, 499, "PM_FIXED")["history_count"], 359)

    def test_strict_and_boundary_baselines_have_distinct_legal_information(self):
        source = panel(5)
        out = indexed(build_predictions(source))
        self.assertTrue(get(out, 1, "ASX_LAG_STRICT")["fallback"])
        self.assertFalse(get(out, 1, "ASX_LAG_BOUNDARY")["fallback"])
        strict = get(out, 2, "ASX_LAG_STRICT")
        boundary = get(out, 2, "ASX_LAG_BOUNDARY")
        self.assertEqual(strict["prediction_aud"], source[0]["ax_mid_aud"])
        self.assertEqual(boundary["prediction_aud"], source[1]["ax_mid_aud"])
        self.assertLess(strict["feature_max_available_utc"], source[2]["decision_utc"])
        self.assertEqual(boundary["feature_max_available_utc"], source[2]["decision_utc"])
        own = get(out, 2, "OWN_LAG_BOUNDARY", "NDQ.CHA")
        self.assertEqual(own["prediction_aud"], source[1]["cha_mid_aud"])

    def test_gap_transport_uses_same_label_p2_not_historical_forecast_residual(self):
        source = panel(5)
        source[0]["same_label_p2_aud"] = D(20)
        source[0]["p2_known_aud"] = D(2)
        out = indexed(build_predictions(source))
        expected = source[2]["p2_known_aud"] + source[0]["ax_mid_aud"] - D(20)
        self.assertEqual(get(out, 2, "ASX_GAP_STRICT")["prediction_aud"], expected)

    def test_time_contract_and_unordered_duplicates_rejected(self):
        for transform in (
            lambda x: x[1].update(decision_utc=stamp(START)),
            lambda x: x[1].update(target_available_utc=stamp(START + 3 * BAR)),
            lambda x: x.reverse(),
            lambda x: x.append(deepcopy(x[-1])),
        ):
            source = panel(3)
            transform(source)
            with self.assertRaises(ValueError):
                build_predictions(source)

    def test_no_session_prehistory_and_decimal_context_is_local(self):
        source = panel(70)
        result = indexed(build_predictions(source))
        for model in ("PM_FIXED", "PM_ROLL", "ASX_LAG_STRICT", "ASX_LAG_BOUNDARY"):
            self.assertTrue(get(result, 0, model)["fallback"])
            self.assertEqual(get(result, 0, model)["prediction_aud"], source[0]["p2_known_aud"])
        with localcontext() as context:
            context.prec = 12
            build_predictions(source)
            self.assertEqual(getcontext().prec, 12)
        self.assertEqual(build_predictions([]), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
