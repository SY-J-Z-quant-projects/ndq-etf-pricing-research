"""Pure conditional historical-return admission helpers.

Records must carry ric, date_valid, trade_date, source_row, Universal Close
Price, Universal Close Price_raw and Universal Close Price_state. parse_number
produces the last numeric/state pair from the original supplied text.

build_intervals pairs identical start/end dates for both legs, retains excluded
calendar candidates, and always leaves formal_use_valid/availability_verified
false. It neither reads an EOD file nor fits beta or establishes data conventions.
Returned interval records are in-memory research inputs, not public data exports.
"""
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
CODES = {Decimal("-9999402"): "market_holiday", Decimal("-9999401"): "no_trade"}
BLOCKERS = ["qqq_adjustment_policy_unverified", "continuous_contract_mapping_unverified",
            "close_time_mapping_unverified", "point_in_time_availability_unverified"]


def parse_number(raw):
    """Return JSON-safe numeric value and explicit state; zero volume stays zero."""
    if not raw.strip():
        return None, "missing"
    try:
        value = Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None, "unparseable"
    if not value.is_finite():
        return None, "nonfinite"
    if value in CODES:
        return None, CODES[value]
    return float(value), "numeric"


def positive_close(row):
    return bool(row and row["Universal Close Price"] is not None and row["Universal Close Price"] > 0)


def build_intervals(records, qqq_ric, nq_ric, exclude_date):
    """Same start/end dates on both legs; never pair each leg's own pct_change.

    Bridge weekends and source-coded common holidays. An absent/invalid weekday
    or one-sided holiday is retained as a candidate with calendar_valid=False.
    No such gap is quietly treated as an ordinary single joint trading period.
    """
    lookup = {}
    for row in records:
        if row["ric"] not in (qqq_ric, nq_ric) or not row["date_valid"]:
            continue
        key = (row["ric"], row["trade_date"])
        if key in lookup:
            raise ValueError(f"Duplicate candidate key: {key}; resolve before pairing")
        lookup[key] = row
    dates = sorted({d for r, d in lookup if d < exclude_date
                    and positive_close(lookup.get((qqq_ric, d)))
                    and positive_close(lookup.get((nq_ric, d)))})
    intervals = []
    for start, end in zip(dates, dates[1:]):
        start_d, end_d = date.fromisoformat(start), date.fromisoformat(end)
        reasons, common_holidays, weekends = [], [], []
        for offset in range(1, (end_d - start_d).days):
            d = start_d + timedelta(days=offset)
            if d.weekday() >= 5:
                weekends.append(d.isoformat())
                continue
            a, b = lookup.get((qqq_ric, d.isoformat())), lookup.get((nq_ric, d.isoformat()))
            states = [(x or {}).get("Universal Close Price_state") for x in (a, b)]
            if states == ["market_holiday", "market_holiday"]:
                common_holidays.append(d.isoformat())
            elif "market_holiday" in states and any(positive_close(x) for x in (a, b)):
                reasons.append("noncommon_market_closure_requires_policy")
            else:
                reasons.append("unexplained_missing_or_invalid_weekday")
        row = {"start_trade_date": start, "end_trade_date": end, "qqq_ric": qqq_ric,
               "nq_ric": nq_ric, "calendar_days": (end_d - start_d).days,
               "common_holiday_dates": ";".join(common_holidays),
               "weekend_dates": ";".join(weekends), "calendar_valid": not reasons,
               "calendar_exclusion_reasons": ";".join(sorted(set(reasons))),
               "numeric_pair_valid": True, "formal_use_valid": False,
               "formal_exclusion_reasons": ";".join(BLOCKERS),
               "availability_verified": False}
        for label, ric in (("qqq", qqq_ric), ("nq", nq_ric)):
            a, b = lookup[(ric, start)], lookup[(ric, end)]
            row[label + "_start_price"] = a["Universal Close Price"]
            row[label + "_end_price"] = b["Universal Close Price"]
            row[label + "_start_source_row"] = a["source_row"]
            row[label + "_end_source_row"] = b["source_row"]
            # Raw Decimal strings preserve precision before the final JSON float.
            aa = Decimal(a["Universal Close Price_raw"].replace(",", ""))
            bb = Decimal(b["Universal Close Price_raw"].replace(",", ""))
            row[label + "_simple_return"] = float(bb / aa - 1)
        intervals.append(row)
    return intervals
