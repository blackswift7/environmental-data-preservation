"""Checks on parsed records. They only report findings and never change a value.

A record is a dict with "date", "line" and one entry per variable; None means missing.
Records are sorted by date and have unique dates.
"""

from datetime import timedelta
from decimal import Decimal

import pandas as pd

from apps.observations.variables import VARIABLES
from apps.validation.findings import Finding

# For each quality level, the variables that it describes.
QUALITY_FIELDS = {
    level: [
        variable.field
        for variable in VARIABLES
        if variable.quality_field == level and not variable.field.startswith("quality_")
    ]
    for level in ("quality_wind", "quality_other")
}


def run_checks(records, unreadable, rules):
    """Return all findings. unreadable holds (date, field) of values that could not be read."""
    return [
        *check_absent_days(records),
        *check_missing_values(records, unreadable),
        *check_ranges(records, rules["ranges"]),
        *check_codes(records, rules["codes"]),
        *check_order(records, rules["order"]),
        *check_precipitation_form(records),
        *check_unusual_values(records, rules["ranges"], rules["unusual"]),
    ]


def check_absent_days(records):
    for before, after in zip(records, records[1:], strict=False):
        days = (after["date"] - before["date"]).days - 1
        if days:
            yield Finding(
                "absent_day",
                f"{days} day(s) without a record",
                date_from=before["date"] + timedelta(days=1),
                date_to=after["date"] - timedelta(days=1),
            )


def check_missing_values(records, unreadable):
    """Report each unbroken period of missing values once."""
    for variable in VARIABLES:
        field = variable.field
        values = QUALITY_FIELDS.get(field)
        missing = [
            record["date"]
            for record in records
            if record[field] is None
            and (record["date"], field) not in unreadable
            # A quality level without any value to describe is not a gap of its own.
            and (values is None or any(record[name] is not None for name in values))
        ]
        first = first_date(records, field)
        early = [day for day in missing if first is None or day < first]
        later = [day for day in missing if first is not None and day > first]
        for rule, days in (("not_yet_measured", early), ("missing_value", later)):
            for start, end, count in periods(days):
                yield Finding(rule, f"{count} day(s)", variable=field, date_from=start, date_to=end)


def check_ranges(records, ranges):
    for field, limits in ranges.items():
        low, high = exact(limits["min"]), exact(limits["max"])
        for record in records:
            value = record[field]
            if value is not None and not low <= value <= high:
                yield _value_finding("out_of_range", record, field, f"not in {low} to {high}")


def check_codes(records, codes):
    for field, allowed in codes.items():
        for record in records:
            if record[field] is not None and record[field] not in allowed:
                yield _value_finding("unknown_code", record, field, "not a defined code")


def check_order(records, pairs):
    for pair in pairs:
        lower, upper = pair["lower"], pair["upper"]
        for record in records:
            low, high = record[lower], record[upper]
            if low is not None and high is not None and low > high:
                yield _value_finding(
                    "inconsistent_values",
                    record,
                    lower,
                    f"greater than {upper} = {high}",
                    severity=pair["severity"],
                )


def check_precipitation_form(records):
    # The reverse, a form without a measurable amount, is normal: see docs/data-quality.md.
    for record in records:
        if record["precipitation"] and record["precipitation_form"] == 0:
            yield _value_finding(
                "precipitation_without_form", record, "precipitation", "but the form code is 0"
            )


def check_unusual_values(records, ranges, unusual):
    """Tukey's fences per calendar month. Impossible values are left out of the statistics."""
    for field in unusual["variables"]:
        limits = ranges.get(field)
        usable = [
            record
            for record in records
            if record[field] is not None
            and (not limits or exact(limits["min"]) <= record[field] <= exact(limits["max"]))
        ]
        table = pd.DataFrame(
            {
                "value": [float(record[field]) for record in usable],
                "month": [record["date"].month for record in usable],
            }
        )
        for month, values in table.groupby("month")["value"]:
            if len(values) < unusual["min_values_per_month"]:
                continue
            lower_quartile, upper_quartile = values.quantile(0.25), values.quantile(0.75)
            distance = unusual["iqr_factor"] * (upper_quartile - lower_quartile)
            low, high = lower_quartile - distance, upper_quartile + distance
            for position in values.index[(values < low) | (values > high)]:
                yield _value_finding(
                    "unusual_value",
                    usable[position],
                    field,
                    f"usual for month {month}: {low:.1f} to {high:.1f}",
                )


def first_date(records, field):
    """The first day with a value, or None."""
    return next((record["date"] for record in records if record[field] is not None), None)


def periods(days):
    """Group sorted dates into (first, last, count) of consecutive days."""
    result = []
    for day in days:
        if result and day - result[-1][1] == timedelta(days=1):
            start, _, count = result[-1]
            result[-1] = (start, day, count + 1)
        else:
            result.append((day, day, 1))
    return result


def exact(number):
    """Convert a limit from the rules file, so that 99.9 means exactly 99.9."""
    return Decimal(str(number))


def _value_finding(rule, record, field, reason, severity=""):
    return Finding(
        rule,
        f"{field} = {record[field]}: {reason}",
        variable=field,
        date_from=record["date"],
        date_to=record["date"],
        line=record["line"],
        raw_value=str(record[field]),
        severity_override=severity,
    )
