"""The data dictionary: what each column of the processed observations means."""

import csv
import io

from apps.datasets.sources import dwd_kl
from apps.observations.variables import VARIABLES

KEY_COLUMNS = [
    {
        "name": "station_id",
        "source_column": "STATIONS_ID",
        "description": "DWD station identifier, text of five digits with leading zeros",
        "data_type": "string",
    },
    {
        "name": "date",
        "source_column": "MESS_DATUM",
        "description": "Reference date. The hours that make up a day depend on the variable and "
        "changed over time; see measurement_periods.",
        "data_type": "date",
    },
]

CSV_COLUMNS = [
    "name",
    "source_column",
    "description",
    "data_type",
    "unit",
    "decimals",
    "missing_source_values",
    "quality_level_column",
    "codes",
    "note",
]


def build_dictionary(measurement_periods):
    """Return the dictionary of one dataset version as a JSON-serializable dict.

    measurement_periods maps a DWD column name to the periods described in the archive.
    """
    return {
        "missing_values": "An empty value (null) means that there is no usable value. "
        "missing_source_values lists the markers used in the original file.",
        "measurement_periods_language": "de",
        "columns": KEY_COLUMNS
        + [
            _describe(variable, measurement_periods.get(variable.column, []))
            for variable in VARIABLES
        ],
    }


def _describe(variable, periods):
    entry = {
        "name": variable.field,
        "source_column": variable.column,
        "description": variable.description,
        "data_type": "decimal" if variable.decimals else "integer",
        "unit": variable.unit,
        "decimals": variable.decimals,
        "missing_source_values": [str(marker) for marker in variable.missing],
    }
    is_quality_level = variable.field.startswith("quality_")
    if not is_quality_level:
        entry["quality_level_column"] = variable.quality_field
        # Quoted from the archive, in German, because a translation could change the meaning.
        entry["measurement_periods"] = periods
    codes = dwd_kl()["codes"].get("quality" if is_quality_level else variable.field)
    if codes:
        entry |= {
            "codes": codes["meanings"],
            "codes_stated_in": codes["stated_in"],
            "note": codes["note"],
        }
    return entry


def dictionary_csv(dictionary):
    """Return the dictionary as CSV, without the measurement periods."""
    output = io.StringIO()
    writer = csv.DictWriter(output, CSV_COLUMNS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for column in dictionary["columns"]:
        # JSON from PostgreSQL has text keys in no particular order.
        codes = sorted(column.get("codes", {}).items(), key=lambda item: int(item[0]))
        writer.writerow(
            column
            | {
                "missing_source_values": " ".join(column.get("missing_source_values", [])),
                "codes": "; ".join(f"{code} = {meaning}" for code, meaning in codes),
            }
        )
    return output.getvalue()
