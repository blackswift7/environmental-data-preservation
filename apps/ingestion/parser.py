"""Turn the text files of a DWD daily KL archive into typed rows.

An unknown file structure stops the ingestion. A problem in one observation record or value is
reported as a finding, together with the source text, and the rest of the file is used.
"""

import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

import pandas as pd

from apps.ingestion.errors import ParseError
from apps.observations.variables import VARIABLES
from apps.validation.findings import Finding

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
PARAMETER_COLUMNS = [
    "Stations_ID",
    "Von_Datum",
    "Bis_Datum",
    "Stationsname",
    "Parameter",
    "Parameterbeschreibung",
    "Einheit",
    "Datenquelle (Strukturversion=SV)",
    "Zusatz-Info",
    "Besonderheiten",
    "Literaturhinweis",
    "eor",
    "",
]
SOURCE_UNITS = {
    "m/sec": "m/s",
    "hpa": "hPa",
    "Stunde": "h",
    "Achtel": "1/8",
    "numerischer Code": "code",
}


@dataclass
class ParsedObservations:
    input_count: int = 0
    duplicate_count: int = 0
    records: list[dict] = field(default_factory=list)  # accepted, sorted by date
    findings: list[Finding] = field(default_factory=list)
    unreadable: set[tuple[date, str]] = field(default_factory=set)  # (date, field)


def parse_observations(content, station_id):
    """Return the usable records and findings about everything that could not be used."""
    header, *lines = content.decode("latin-1").replace("\r\n", "\n").split("\n")
    columns = [name.strip() for name in header.split(";")]
    _check_columns(columns, OBSERVATION_COLUMNS)

    parsed = ParsedObservations()
    by_date = defaultdict(list)
    for number, line in enumerate(lines, start=2):
        if not line.strip():
            continue
        parsed.input_count += 1
        cells = [cell.strip() for cell in line.split(";")]
        source = dict(zip(columns, cells, strict=False))
        if len(cells) != len(columns) or source["eor"] != "eor":
            _reject(parsed, "malformed_record", number, line)
        elif source["STATIONS_ID"].zfill(5) != station_id:
            _reject(parsed, "wrong_station", number, line)
        elif (day := _to_date(source["MESS_DATUM"])) is None:
            _reject(parsed, "invalid_date", number, line)
        else:
            by_date[day].append((number, line, source))
    if not parsed.input_count:
        raise ParseError("The observation file has no records")

    for day, candidates in sorted(by_date.items()):
        first_number, _, first = candidates[0]
        parsed.duplicate_count += len(candidates) - 1
        if any(source != first for _, _, source in candidates):
            # Nothing tells which one is right, so none is used.
            for number, line, _ in candidates:
                _reject(parsed, "conflicting_record", number, line, day)
            continue
        for number, line, _ in candidates[1:]:
            _reject(parsed, "duplicate_record", number, line, day)
        parsed.records.append(_to_record(parsed, day, first_number, first))
    return parsed


def _reject(parsed, rule, number, line, day=None):
    parsed.findings.append(
        Finding(
            rule,
            f"Line {number} was not stored",
            date_from=day,
            date_to=day,
            line=number,
            raw_value=line,
        )
    )


def _to_record(parsed, day, number, source):
    record = {"date": day, "line": number}
    for variable in VARIABLES:
        text = source[variable.column]
        try:
            value = _to_number(text, variable.decimals)
        except ValueError as error:
            record[variable.field] = None
            parsed.unreadable.add((day, variable.field))
            parsed.findings.append(
                Finding(
                    "unreadable_value",
                    f"{variable.field}: {error}",
                    variable=variable.field,
                    date_from=day,
                    date_to=day,
                    line=number,
                    raw_value=text,
                )
            )
            continue
        if value in variable.missing:
            record[variable.field] = None
        else:
            # Codes have no decimals and are stored as integers.
            record[variable.field] = value if variable.decimals else int(value)
    return record


def _to_date(text):
    # strptime alone would also accept shorter texts.
    if len(text) != 8 or not text.isdecimal():
        return None
    try:
        return datetime.strptime(text, "%Y%m%d").date()
    except ValueError:
        return None


def _to_number(text, decimals):
    # Decimal() would also accept forms such as "nan", "1e3" and "1_000".
    if not re.fullmatch(r"[+-]?[0-9]+(\.[0-9]+)?", text):
        raise ValueError(f"not a number: {text!r}")
    number = Decimal(text)
    # PostgreSQL would round extra decimals without an error, so refuse them here.
    if abs(number) >= 10000 or number != round(number, decimals):
        raise ValueError(f"{text!r} does not fit {decimals} decimals")
    return number


def parse_locations(content, station_id):
    """Return one dict per period with the StationLocation fields, sorted by start date."""
    table = _read_geography(content)
    _check_station(table["Stations_id"], station_id)
    _stop_if(table["Stationsname"] == "", "no station name", table["Stationsname"])
    rows = _to_rows(
        {
            "name": list(table["Stationsname"]),
            "latitude": _parse_numbers(table["Geogr.Breite"], 4),
            "longitude": _parse_numbers(table["Geogr.Laenge"], 4),
            "elevation": _parse_numbers(table["Stationshoehe"], 2),
            "valid_from": _parse_dates(table["von_datum"]),
            "valid_to": _parse_dates(table["bis_datum"], optional=True),
        }
    )
    return sorted(rows, key=lambda row: row["valid_from"])


def parse_measurement_periods(content, station_id):
    """Return how each variable was measured: DWD column name to a list of periods.

    The unit in the file must be the one we document, so that a changed unit is never missed.
    """
    header, *lines = content.decode("latin-1").replace("\r\n", "\n").split("\n")
    _check_columns([name.strip() for name in header.split(";")], PARAMETER_COLUMNS)
    variables = {variable.column: variable for variable in VARIABLES}
    periods = defaultdict(list)
    for number, line in enumerate(lines, start=2):
        if not line.strip() or line.startswith(("Legende:", "generiert:")):
            continue
        cells = [cell.strip() for cell in line.split(";")]
        source = dict(zip(PARAMETER_COLUMNS, cells, strict=False))
        start, end = _to_date(source.get("Von_Datum", "")), _to_date(source.get("Bis_Datum", ""))
        variable = variables.get(source.get("Parameter"))
        if (
            len(cells) != len(PARAMETER_COLUMNS)
            or cells[0].zfill(5) != station_id
            or not (start and end and variable)
        ):
            raise ParseError(f"Parameter file, line {number}: unexpected content: {line[:200]!r}")
        unit = SOURCE_UNITS.get(source["Einheit"], source["Einheit"])
        if unit != variable.unit:
            raise ParseError(
                f"Parameter file, line {number}: unit of {variable.column} is "
                f"{source['Einheit']!r}, expected {variable.unit!r}"
            )
        periods[variable.column].append(
            {
                "from": start.isoformat(),
                "to": end.isoformat(),
                "description": source["Parameterbeschreibung"],
                "data_source": source["Datenquelle (Strukturversion=SV)"],
                "procedure": source["Zusatz-Info"],
                "remarks": source["Besonderheiten"],
            }
        )
    return dict(periods)


def _read_geography(content):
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
        raise ParseError(f"Not a valid geography table: {error}") from error
    table.columns = table.columns.str.strip()
    _check_columns(list(table.columns), GEOGRAPHY_COLUMNS)
    if table.empty:
        raise ParseError("The geography file has no records")
    return table.fillna("").apply(lambda column: column.str.strip())


def _check_columns(found, expected):
    if sorted(found) != sorted(expected):
        missing = sorted(set(expected) - set(found))
        unexpected = sorted(set(found) - set(expected))
        raise ParseError(f"Columns changed: missing {missing}, unexpected {unexpected}")


def _check_station(column, station_id):
    _stop_if(column.str.zfill(5) != station_id, f"station is not {station_id}", column)


def _parse_dates(column, optional=False):
    """Return dates; with optional=True an empty text becomes None."""
    dates = pd.to_datetime(column, format="%Y%m%d", errors="coerce")
    invalid = dates.isna() | (column.str.len() != 8)
    if optional:
        invalid &= column != ""
    _stop_if(invalid, "invalid date", column)
    return [None if pd.isna(date) else date.date() for date in dates]


def _parse_numbers(column, decimals):
    numbers = []
    for line, text in enumerate(column, start=2):
        try:
            numbers.append(_to_number(text, decimals))
        except ValueError as error:
            raise ParseError(f"Line {line}, {column.name}: {error}") from None
    return numbers


def _to_rows(data):
    return [dict(zip(data, row, strict=True)) for row in zip(*data.values(), strict=True)]


def _stop_if(mask, problem, column):
    if mask.any():
        position = int(mask.to_numpy().argmax())
        raise ParseError(f"Line {position + 2}: {problem}: {column.iloc[position]!r}")
