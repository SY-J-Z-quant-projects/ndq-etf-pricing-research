"""Decimal forecast centres under the fixed information-availability protocol.

Inputs are already validated. No future target is fitted or read. Feature
timestamps describe the NDQ history actually used; the panel supplies hedge
timing separately. Missing eligible history falls back to P2_known.
"""

from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, localcontext
from zoneinfo import ZoneInfo


BAR = timedelta(seconds=5)
ROLLING_BARS = 60
FIXED_BARS = 360
DECIMAL_PRECISION = 80


def _utc(value):
    if not isinstance(value, str):
        raise TypeError("UTC timestamps must be ISO strings")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() != timedelta(0):
        raise ValueError("Timestamp must have an explicit UTC offset")
    return result.astimezone(timezone.utc)


def _decimal(value, field):
    if not isinstance(value, Decimal) or not value.is_finite():
        raise TypeError(f"{field} must be a finite Decimal")
    return value


def _median(values):
    ordered = sorted(values)
    n = len(ordered)
    if not n:
        raise ValueError("Cannot take the median of empty history")
    return ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / Decimal(2)


def _checked_panel(panel):
    """Check timing and numeric interface; gaps remain gaps, not filled rows."""
    if not panel:
        return [], None
    first = _utc(panel[0]["target_label_utc"])
    zone = ZoneInfo("Australia/Sydney")
    day = first.astimezone(zone).date()
    start = datetime.combine(day, time(10), zone).astimezone(timezone.utc)
    end = datetime.combine(day, time(16), zone).astimezone(timezone.utc)
    checked = []
    previous = None
    numeric = ("p2_known_aud", "t_known_aud", "pd_known_aud",
               "same_label_p2_aud", "ax_mid_aud", "cha_mid_aud")
    for row in panel:
        label = _utc(row["target_label_utc"])
        decision = _utc(row["decision_utc"])
        available = _utc(row["target_available_utc"])
        if decision != label or available != label + BAR:
            raise ValueError("Forward timing requires decision=label and target available=label+5s")
        if not start <= label < end or (label - start) % BAR != timedelta(0):
            raise ValueError("All target labels must be on the same Sydney 10:00-16:00 five-second grid")
        if previous is not None and label <= previous:
            raise ValueError("Target labels must be strictly sorted and unique")
        for field in numeric:
            _decimal(row[field], field)
        checked.append((label, available, row))
        previous = label
    return checked, start


def build_predictions(panel):
    """Return 13 long records per target with Decimal AUD/unit predictions.

Nine common model rows have venue='BOTH'; two own-venue persistence models
each have NDQ.AX and NDQ.CHA rows. The function accepts shorter synthetic or
gapped panels, but it never substitutes a different label for missing history.
The caller is responsible for validating the intended observation window.

history_count counts available required history (including incomplete warmup).
feature_last_label_utc and feature_max_available_utc refer to NDQ observations
actually used, so they are None for hedge-only predictions and P2 fallbacks.
"""
    checked, start = _checked_panel(panel)
    if not checked:
        return []
    by_label = {label: (available, row) for label, available, row in checked}
    fixed_labels = [start + k * BAR for k in range(FIXED_BARS)]
    results = []
    fixed_history = None
    fixed_offset = None

    with localcontext() as context:
        context.prec = DECIMAL_PRECISION
        for label, _, row in checked:
            hedge = row["p2_known_aud"]

            def history(labels, boundary=False):
                rows = []
                for wanted in labels:
                    item = by_label.get(wanted)
                    if item is None:
                        continue
                    available, source = item
                    known = available <= label if boundary else available < label
                    if known:
                        rows.append((wanted, available, source))
                return rows

            def emit(model, prediction, feature_rows=(), fallback=False,
                     history_count=None, venue="BOTH"):
                used = () if fallback else feature_rows
                latest = max(used, key=lambda item: item[0]) if used else None
                latest_available = max(used, key=lambda item: item[1]) if used else None
                results.append({
                    "target_label_utc": row["target_label_utc"],
                    "model": model,
                    "venue": venue,
                    "prediction_aud": prediction,
                    "fallback": bool(fallback),
                    "history_count": len(feature_rows) if history_count is None else history_count,
                    "feature_last_label_utc": latest[2]["target_label_utc"] if latest else None,
                    "feature_max_available_utc": latest_available[2]["target_available_utc"] if latest_available else None,
                })

            def gap(source):
                return source["ax_mid_aud"] - source["same_label_p2_aud"]

            for model, field in (("P2_F", "p2_known_aud"),
                                 ("T_F", "t_known_aud"),
                                 ("PD_F", "pd_known_aud")):
                emit(model, row[field])

            # Freeze only after all exact opening-window observations mature.
            if fixed_history is None:
                available_fixed = history(fixed_labels)
                if len(available_fixed) == FIXED_BARS:
                    fixed_history = available_fixed
                    fixed_offset = _median([gap(item[2]) for item in fixed_history])
            else:
                available_fixed = fixed_history
            emit("PM_FIXED", hedge if fixed_history is None else hedge + fixed_offset,
                 available_fixed, fallback=fixed_history is None)

            rolling_labels = [label - k * BAR for k in range(ROLLING_BARS + 1, 1, -1)]
            rolling = history(rolling_labels)
            complete = len(rolling) == ROLLING_BARS
            prediction = hedge + _median([gap(item[2]) for item in rolling]) if complete else hedge
            emit("PM_ROLL", prediction, rolling, fallback=not complete)

            for suffix, lag, boundary in (("STRICT", 2, False), ("BOUNDARY", 1, True)):
                past = history([label - lag * BAR], boundary=boundary)
                source = past[0][2] if past else None
                emit("ASX_LAG_" + suffix, source["ax_mid_aud"] if source else hedge,
                     past, fallback=not past)
                emit("ASX_GAP_" + suffix, hedge + gap(source) if source else hedge,
                     past, fallback=not past)
                for venue, field in (("NDQ.AX", "ax_mid_aud"), ("NDQ.CHA", "cha_mid_aud")):
                    emit("OWN_LAG_" + suffix, source[field] if source else hedge,
                         past, fallback=not past, venue=venue)
    return results
