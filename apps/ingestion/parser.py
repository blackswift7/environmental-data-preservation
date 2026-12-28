"""Turn the text of a DWD daily KL observation file into typed rows.

Parsing is strict: anything unexpected stops the ingestion, so no value is silently changed.
"""

import io
from decimal import Decimal, InvalidOperation

import pandas as pd

from apps.ingestion.errors import ParseError
from apps.observations.variables import VARIABLES

MISSING = Decimal(-999)
COLUMNS = ["STATIONS_ID", "MESS_DATUM", *(variable.column for variable in VARIABLES), "eor"]


def parse_observations(content, station_id):
    """Return one dict per record with a date and all ClimateObservation value fields."""
    table = _read_table(content)
    _check_station(table["STATIONS_ID"], station_id)
    data = {"date": _parse_dates(table["MESS_DATUM"])}
    for variable in VARIABLES:
        data[variable.field] = _parse_values(table[variable.column], variable)
    return [dict(zip(data, row, strict=True)) for row in zip(*data.values(), strict=True)]


def _read_table(content):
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
        raise ParseError(f"Not a valid observation table: {error}") from error
    table.columns = table.columns.str.strip()
    if set(table.columns) != set(COLUMNS):
        missing = sorted(set(COLUMNS) - set(table.columns))
        unexpected = sorted(set(table.columns) - set(COLUMNS))
        raise ParseError(f"Columns changed: missing {missing}, unexpected {unexpected}")
    if table.empty:
        raise ParseError("The observation file has no records")
    table = table.fillna("").apply(lambda column: column.str.strip())
    _reject(table["eor"] != "eor", "incomplete record", table["eor"])
    return table


def _check_station(column, station_id):
    _reject(column.str.zfill(5) != station_id, f"station is not {station_id}", column)


def _parse_dates(column):
    dates = pd.to_datetime(column, format="%Y%m%d", errors="coerce")
    _reject(dates.isna() | (column.str.len() != 8), "invalid date", column)
    _reject(dates.duplicated(), "duplicate date", column)
    return list(dates.dt.date)


def _parse_values(column, variable):
    values = []
    for line, text in enumerate(column, start=2):
        try:
            value = Decimal(text)
        except InvalidOperation:
            raise ParseError(f"Line {line}, {variable.column}: not a number: {text!r}") from None
        if value == MISSING:
            values.append(None)
            continue
        # PostgreSQL would round extra decimals without an error, so reject them here.
        if not value.is_finite() or value != round(value, variable.decimals) or abs(value) >= 10000:
            raise ParseError(
                f"Line {line}, {variable.column}: {text!r} does not fit "
                f"{variable.decimals} decimals"
            )
        values.append(value if variable.decimals else int(value))
    return values


def _reject(mask, problem, column):
    if mask.any():
        position = int(mask.to_numpy().argmax())
        raise ParseError(f"Line {position + 2}: {problem}: {column.iloc[position]!r}")
