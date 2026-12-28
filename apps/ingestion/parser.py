"""Turn the text files of a DWD daily KL archive into typed rows.

Parsing is strict: anything unexpected stops the ingestion, so no value is silently changed.
"""

import io
from decimal import Decimal, InvalidOperation

import pandas as pd

from apps.ingestion.errors import ParseError
from apps.observations.variables import VARIABLES

MISSING = Decimal(-999)
OBSERVATION_COLUMNS = [
    "STATIONS_ID",
    "MESS_DATUM",
    *(variable.column for variable in VARIABLES),
    "eor",
]
GEOGRAPHY_COLUMNS = [
    "Stations_id",
    "Stationshoehe",
    "Geogr.Breite",
    "Geogr.Laenge",
    "von_datum",
    "bis_datum",
    "Stationsname",
]


def parse_observations(content, station_id):
    """Return one dict per record with a date and all ClimateObservation value fields."""
    table = _read_table(content, OBSERVATION_COLUMNS)
    _reject(table["eor"] != "eor", "incomplete record", table["eor"])
    _check_station(table["STATIONS_ID"], station_id)
    dates = _parse_dates(table["MESS_DATUM"])
    _reject(pd.Series(dates).duplicated(), "duplicate date", table["MESS_DATUM"])
    data = {"date": dates}
    for variable in VARIABLES:
        numbers = _parse_numbers(table[variable.column], variable.decimals)
        # Codes have no decimals and are stored as integers.
        data[variable.field] = [
            None if number == MISSING else number if variable.decimals else int(number)
            for number in numbers
        ]
    return _to_rows(data)


def parse_locations(content, station_id):
    """Return one dict per period with the StationLocation fields."""
    table = _read_table(content, GEOGRAPHY_COLUMNS)
    _check_station(table["Stations_id"], station_id)
    _reject(table["Stationsname"] == "", "no station name", table["Stationsname"])
    return _to_rows(
        {
            "name": list(table["Stationsname"]),
            "latitude": _parse_numbers(table["Geogr.Breite"], 4),
            "longitude": _parse_numbers(table["Geogr.Laenge"], 4),
            "elevation": _parse_numbers(table["Stationshoehe"], 2),
            "valid_from": _parse_dates(table["von_datum"]),
            "valid_to": _parse_dates(table["bis_datum"], optional=True),
        }
    )


def _read_table(content, columns):
    try:
        table = pd.read_csv(
            io.BytesIO(content),
            sep=";",
            encoding="latin-1",
            dtype=str,
            keep_default_na=False,
            index_col=False,
        )
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as error:
        raise ParseError(f"Not a valid table: {error}") from error
    table.columns = table.columns.str.strip()
    if set(table.columns) != set(columns):
        missing = sorted(set(columns) - set(table.columns))
        unexpected = sorted(set(table.columns) - set(columns))
        raise ParseError(f"Columns changed: missing {missing}, unexpected {unexpected}")
    if table.empty:
        raise ParseError("The file has no records")
    return table.fillna("").apply(lambda column: column.str.strip())


def _check_station(column, station_id):
    _reject(column.str.zfill(5) != station_id, f"station is not {station_id}", column)


def _parse_dates(column, optional=False):
    """Return dates; with optional=True an empty text becomes None."""
    dates = pd.to_datetime(column, format="%Y%m%d", errors="coerce")
    invalid = dates.isna() | (column.str.len() != 8)
    if optional:
        invalid &= column != ""
    _reject(invalid, "invalid date", column)
    return [None if pd.isna(date) else date.date() for date in dates]


def _parse_numbers(column, decimals):
    numbers = []
    for line, text in enumerate(column, start=2):
        try:
            number = Decimal(text)
        except InvalidOperation:
            raise ParseError(f"Line {line}, {column.name}: not a number: {text!r}") from None
        # PostgreSQL would round extra decimals without an error, so reject them here.
        if not number.is_finite() or number != round(number, decimals) or abs(number) >= 10000:
            raise ParseError(
                f"Line {line}, {column.name}: {text!r} does not fit {decimals} decimals"
            )
        numbers.append(number)
    return numbers


def _to_rows(data):
    return [dict(zip(data, row, strict=True)) for row in zip(*data.values(), strict=True)]


def _reject(mask, problem, column):
    if mask.any():
        position = int(mask.to_numpy().argmax())
        raise ParseError(f"Line {position + 2}: {problem}: {column.iloc[position]!r}")
