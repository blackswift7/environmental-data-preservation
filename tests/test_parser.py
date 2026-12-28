from datetime import date
from decimal import Decimal

import pytest
from dwd_archive import GEOGRAPHY, HEADER, ROWS, observation_text, parameter_text

from apps.ingestion.errors import ParseError
from apps.ingestion.parser import parse_locations, parse_measurement_periods, parse_observations


def parse(rows=ROWS, header=HEADER):
    return parse_observations(observation_text(rows, header), "01420")


def rules_found(parsed):
    return [finding.rule for finding in parsed.findings]


def test_values_are_exact_and_typed():
    parsed = parse()
    first = parsed.records[0]
    assert parsed.input_count == 3
    assert parsed.findings == []
    assert first["date"] == date(2020, 1, 1)
    assert first["line"] == 2
    assert first["humidity"] == Decimal("84.25")
    assert first["sunshine_duration"] == Decimal("1.300")
    assert first["temperature_mean"] == Decimal("-1.2")
    assert first["quality_wind"] == 10
    assert not any(isinstance(value, float) for value in first.values())


def test_missing_marker_becomes_none_and_zero_stays_zero():
    first, second, _ = parse().records
    assert second["wind_gust_max"] is None
    assert second["quality_wind"] is None
    assert second["temperature_ground_min"] is None
    assert second["precipitation"] == Decimal("3.2")
    assert first["precipitation"] == 0


def test_nine_means_missing_only_for_the_precipitation_form():
    row = ROWS[0].replace("0.0;   6;", "9.0;   9;")
    first = parse([row]).records[0]
    assert first["precipitation_form"] is None
    assert first["precipitation"] == 9
    assert first["quality_other"] == 9


@pytest.mark.parametrize(
    ("old", "new", "rule"),
    [
        ("20200101", "20200230", "invalid_date"),
        ("20200101", "2020011", "invalid_date"),
        ("1420;", "1421;", "wrong_station"),
        (";eor", ";", "malformed_record"),
        (";   -9.2;eor", "", "malformed_record"),
        (";eor", ";1;eor", "malformed_record"),
    ],
)
def test_unusable_record_is_rejected_with_its_text(old, new, rule):
    assert old in ROWS[0]
    bad = ROWS[0].replace(old, new, 1)
    parsed = parse([bad, *ROWS[1:]])
    assert rules_found(parsed) == [rule]
    assert parsed.findings[0].line == 2
    assert parsed.findings[0].raw_value == bad
    assert (parsed.input_count, len(parsed.records)) == (3, 2)


@pytest.mark.parametrize(
    "text", ["abc", "", "nan", "1e3", "1_0", "84.255", "10000", "8 4", "84,25", "--1"]
)
def test_unreadable_value_becomes_none_and_is_reported(text):
    parsed = parse([ROWS[0].replace("84.25", text), *ROWS[1:]])
    assert parsed.records[0]["humidity"] is None
    assert parsed.records[0]["temperature_mean"] == Decimal("-1.2")
    finding = parsed.findings[0]
    assert rules_found(parsed) == ["unreadable_value"]
    assert (finding.variable, finding.line, finding.raw_value) == ("humidity", 2, text)
    assert parsed.unreadable == {(date(2020, 1, 1), "humidity")}


def test_identical_duplicate_keeps_the_first_record():
    parsed = parse([ROWS[0], *ROWS])
    assert rules_found(parsed) == ["duplicate_record"]
    assert parsed.findings[0].line == 3
    assert parsed.duplicate_count == 1
    assert [record["line"] for record in parsed.records] == [2, 4, 5]


def test_conflicting_records_are_all_rejected():
    other = ROWS[0].replace("-1.2;", "-1.3;")
    parsed = parse([ROWS[0], ROWS[0], other, *ROWS[1:]])
    assert rules_found(parsed) == ["conflicting_record"] * 3
    assert parsed.duplicate_count == 2
    assert [record["date"].day for record in parsed.records] == [2, 3]


def test_records_are_sorted_by_date():
    parsed = parse(reversed(ROWS))
    assert [record["date"].day for record in parsed.records] == [1, 2, 3]
    assert [record["line"] for record in parsed.records] == [4, 3, 2]


def test_changed_columns_are_rejected():
    with pytest.raises(ParseError, match=r"missing \['TMK'\], unexpected \['TMX'\]"):
        parse(header=HEADER.replace("TMK", "TMX"))


@pytest.mark.parametrize("content", [b"", b"<html>not found</html>"])
def test_other_files_are_rejected(content):
    with pytest.raises(ParseError):
        parse_observations(content, "01420")


def test_file_without_records_is_rejected():
    with pytest.raises(ParseError, match="no records"):
        parse(rows=[])


def test_locations_are_parsed_with_open_end_and_umlaut():
    first, last = parse_locations(GEOGRAPHY, "01420")
    assert first["name"] == "Müsterstadt"
    assert first["valid_to"] == date(2014, 10, 21)
    assert last == {
        "name": "Frankfurt/Main",
        "latitude": Decimal("50.0259"),
        "longitude": Decimal("8.5213"),
        "elevation": Decimal("99.70"),
        "valid_from": date(2014, 10, 22),
        "valid_to": None,
    }


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (b"20141022", b"        ", "Line 3: invalid date"),
        (b"20141021", b"unknown ", "Line 2: invalid date"),
        (b"50.0259", b"50.02591", "Geogr.Breite"),
        (b"Frankfurt/Main", b"", "no station name"),
        (b" 1420;   99", b" 1421;   99", "station is not 01420"),
        (b"bis_datum", b"bis", "Columns changed"),
    ],
)
def test_unexpected_geography_is_rejected(old, new, message):
    assert old in GEOGRAPHY
    with pytest.raises(ParseError, match=message):
        parse_locations(GEOGRAPHY.replace(old, new), "01420")


def test_measurement_periods_are_grouped_by_variable():
    periods = parse_measurement_periods(parameter_text(), "01420")
    assert len(periods) == 14
    assert [(item["from"], item["to"]) for item in periods["TMK"]] == [
        ("1935-07-01", "2001-03-31"),
        ("2001-04-01", "2026-04-18"),
    ]
    assert periods["TMK"][0]["data_source"] == "Quelle 1"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("Einheit", "Unit", "Columns changed"),
        ("TMK;Beschreibung TMK;°C", "TMK;Beschreibung TMK;K", "unit of TMK is 'K', expected '°C'"),
        (";TMK;", ";XYZ;", "line 2: unexpected content"),
        ("19350701", "19350732", "line 2: unexpected content"),
        ("Legende:", "Neu:", "unexpected content"),
        ("1420;1935", "1421;1935", "line 2: unexpected content"),
    ],
)
def test_unexpected_parameter_file_is_rejected(old, new, message):
    text = parameter_text().decode("latin-1")
    assert old in text
    with pytest.raises(ParseError, match=message):
        parse_measurement_periods(text.replace(old, new, 1).encode("latin-1"), "01420")
