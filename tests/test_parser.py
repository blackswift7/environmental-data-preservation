from datetime import date
from decimal import Decimal

import pytest
from dwd_archive import GEOGRAPHY, HEADER, ROWS, observation_text

from apps.ingestion.errors import ParseError
from apps.ingestion.parser import parse_locations, parse_observations


def parse(rows=ROWS, header=HEADER):
    return parse_observations(observation_text(rows, header), "01420")


def test_values_are_exact_and_typed():
    first = parse()[0]
    assert first["date"] == date(2020, 1, 1)
    assert first["humidity"] == Decimal("84.25")
    assert first["sunshine_duration"] == Decimal("1.300")
    assert first["temperature_mean"] == Decimal("-1.2")
    assert first["quality_wind"] == 10
    assert not any(isinstance(value, float) for value in first.values())


def test_missing_marker_becomes_none_and_zero_stays_zero():
    first, second, _ = parse()
    assert second["wind_gust_max"] is None
    assert second["quality_wind"] is None
    assert second["temperature_ground_min"] is None
    assert second["precipitation"] == Decimal("3.2")
    assert first["precipitation"] == 0


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("20200101", "20200230", "invalid date"),
        ("20200101", "2020011", "invalid date"),
        ("20200101", "20200102", "duplicate date"),
        ("1420;", "1421;", "station is not 01420"),
        ("84.25", "abc", "not a number"),
        ("84.25", "", "not a number"),
        ("84.25", "nan", "does not fit"),
        ("84.25", "84.255", "does not fit"),
        ("84.25", "10000", "does not fit"),
        (";eor", ";", "incomplete record"),
        (";   -9.2;eor", "", "incomplete record"),
    ],
)
def test_unexpected_content_is_rejected(old, new, message):
    assert old in ROWS[0]
    with pytest.raises(ParseError, match=message):
        parse([ROWS[0].replace(old, new, 1), *ROWS[1:]])


def test_error_names_the_line():
    with pytest.raises(ParseError, match="Line 3, UPM"):
        parse([ROWS[0], ROWS[1].replace("74.00", "x"), ROWS[2]])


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
