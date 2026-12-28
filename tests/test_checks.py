"""Each rule must find what it is meant to find, and nothing in good data."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from apps.observations.variables import VARIABLES
from apps.validation.checks import run_checks
from apps.validation.config import load_rules

GOOD = {
    "quality_wind": 10,
    "wind_gust_max": Decimal("9.2"),
    "wind_speed_mean": Decimal("2.2"),
    "quality_other": 10,
    "precipitation": Decimal("1.0"),
    "precipitation_form": 6,
    "sunshine_duration": Decimal("1.3"),
    "snow_depth": Decimal(0),
    "cloud_cover": Decimal("5.9"),
    "vapor_pressure": Decimal("4.8"),
    "pressure": Decimal("1012.1"),
    "temperature_mean": Decimal("5.0"),
    "humidity": Decimal("84.0"),
    "temperature_max": Decimal("9.0"),
    "temperature_min": Decimal("1.0"),
    "temperature_ground_min": Decimal("0.0"),
}
START = date(2020, 1, 1)


def make_records(count, changes=None):
    """Good records on consecutive days; changes maps a day number to other values."""
    changes = changes or {}
    return [
        {"date": START + timedelta(days=number), "line": number + 2}
        | GOOD
        | changes.get(number, {})
        for number in range(count)
    ]


def check(records, unreadable=()):
    return run_checks(records, set(unreadable), load_rules())


def test_fixture_covers_all_variables():
    assert set(GOOD) == {variable.field for variable in VARIABLES}


def test_good_data_has_no_findings():
    assert check(make_records(400)) == []


@pytest.mark.parametrize(
    ("changes", "rule", "category", "severity"),
    [
        ({"humidity": Decimal("100.01")}, "out_of_range", "invalid", "error"),
        ({"humidity": Decimal("-0.01")}, "out_of_range", "invalid", "error"),
        ({"precipitation": Decimal("-0.1")}, "out_of_range", "invalid", "error"),
        ({"cloud_cover": Decimal("8.1")}, "out_of_range", "invalid", "error"),
        ({"temperature_max": Decimal("50.1")}, "out_of_range", "invalid", "error"),
        ({"precipitation_form": 5}, "unknown_code", "invalid", "error"),
        ({"quality_wind": 4}, "unknown_code", "invalid", "error"),
        ({"wind_speed_mean": Decimal("9.3")}, "inconsistent_values", "invalid", "error"),
        ({"temperature_mean": Decimal("9.1")}, "inconsistent_values", "invalid", "warning"),
        ({"temperature_mean": Decimal("0.9")}, "inconsistent_values", "invalid", "warning"),
        ({"precipitation_form": 0}, "precipitation_without_form", "invalid", "warning"),
        ({"snow_depth": None}, "missing_value", "missing", "warning"),
    ],
)
def test_one_problem_gives_one_finding(changes, rule, category, severity):
    findings = check(make_records(5, {2: changes}))
    assert [(f.rule, f.category, f.severity) for f in findings] == [(rule, category, severity)]
    assert findings[0].date_from == findings[0].date_to == date(2020, 1, 3)


def test_minimum_above_maximum_is_an_error():
    findings = check(
        make_records(5, {2: {"temperature_min": Decimal(9), "temperature_max": Decimal(1)}})
    )
    errors = [f for f in findings if f.severity == "error"]
    assert [(f.rule, f.variable) for f in errors] == [("inconsistent_values", "temperature_min")]
    assert "temperature_max = 1" in errors[0].message


@pytest.mark.parametrize(
    "changes",
    [
        {"humidity": Decimal(100)},
        {"humidity": Decimal(0)},
        {"cloud_cover": Decimal(8), "precipitation": Decimal(0)},
        # Trace precipitation: a form, but no measurable amount.
        {"precipitation": Decimal(0), "precipitation_form": 7},
        # The ground can stay warmer than the air at 2 m.
        {"temperature_ground_min": Decimal("4.0")},
        {"temperature_min": Decimal(5), "temperature_max": Decimal(5)},
    ],
)
def test_valid_special_cases_are_not_reported(changes):
    assert check(make_records(5, {2: changes})) == []


def test_consecutive_missing_days_are_one_finding():
    gap = {"pressure": None}
    findings = check(make_records(10, {3: gap, 4: gap, 5: gap, 8: gap}))
    assert [(f.rule, f.date_from.day, f.date_to.day) for f in findings] == [
        ("missing_value", 4, 6),
        ("missing_value", 9, 9),
    ]


def test_time_before_the_first_value_is_not_a_warning():
    findings = check(make_records(5, {0: {"pressure": None}, 1: {"pressure": None}}))
    assert [(f.rule, f.severity) for f in findings] == [("not_yet_measured", "info")]


def test_quality_level_is_only_missing_where_there_is_something_to_describe():
    no_wind = {"wind_gust_max": None, "wind_speed_mean": None, "quality_wind": None}
    findings = check(make_records(5, {2: no_wind}))
    assert {f.variable for f in findings} == {"wind_gust_max", "wind_speed_mean"}
    findings = check(make_records(5, {2: {"quality_wind": None}}))
    assert {f.variable for f in findings} == {"quality_wind"}


def test_unreadable_value_is_not_also_reported_as_missing():
    records = make_records(5, {2: {"pressure": None}})
    assert check(records, [(records[2]["date"], "pressure")]) == []


def test_absent_days_are_reported():
    records = make_records(10)
    del records[4:7]
    findings = check(records)
    assert [(f.rule, f.date_from.day, f.date_to.day) for f in findings] == [("absent_day", 5, 7)]


def test_rare_value_is_unusual_but_not_invalid():
    # Five years: temperatures alternate between 4.0 and 6.0 degrees, with one cold day.
    changes = {
        number: {"temperature_mean": Decimal(4 + 2 * (number % 2))} for number in range(1826)
    }
    changes[31] = {"temperature_mean": Decimal("-9.0"), "temperature_min": Decimal("-9.0")}
    findings = [f for f in check(make_records(1826, changes)) if f.variable == "temperature_mean"]
    assert [(f.rule, f.category, f.date_from) for f in findings] == [
        ("unusual_value", "unusual", date(2020, 2, 1))
    ]


def test_impossible_value_is_not_also_unusual():
    changes = {n: {"humidity": Decimal(80 + n % 10)} for n in range(1826)}
    changes[40] = {"humidity": Decimal(900)}
    findings = [f for f in check(make_records(1826, changes)) if f.variable == "humidity"]
    assert [f.rule for f in findings] == ["out_of_range"]


def test_short_series_is_not_searched_for_unusual_values():
    changes = {10: {"temperature_mean": Decimal("-9.0"), "temperature_min": Decimal("-9.0")}}
    assert check(make_records(60, changes)) == []
