"""Turn a dataset version into files, and files back into database rows.

The files depend only on the content of the version: rows are sorted by their natural key, empty
values are empty, decimals keep the number of digits of the database column, and database
identifiers never appear. Two databases with the same content therefore give the same bytes.
"""

import csv
import io
import json
from datetime import date, datetime
from decimal import Decimal

from apps.datasets.dictionary import dictionary_csv
from apps.datasets.models import Dataset, DatasetMetadata, DatasetVersion
from apps.observations.models import ClimateObservation, StationLocation, WeatherStation
from apps.observations.variables import VARIABLES
from apps.validation.models import QualityReport, ValidationIssue

BATCH_SIZE = 2000

OBSERVATIONS = "data/observations.csv"
STATIONS = "data/stations.csv"
METADATA = "metadata/metadata.json"
DICTIONARY = "metadata/data-dictionary.json"
DICTIONARY_CSV = "metadata/data-dictionary.csv"
QUALITY_REPORT = "metadata/quality-report.json"
QUALITY_ISSUES = "metadata/quality-issues.csv"
CONFIGURATION = "metadata/processing-configuration.json"
VERSION = "metadata/version.json"

VALUE_FIELDS = [variable.field for variable in VARIABLES]
INTEGER_FIELDS = {variable.field for variable in VARIABLES if not variable.decimals}
LOCATION_FIELDS = ["name", "latitude", "longitude", "elevation", "valid_from", "valid_to"]
ISSUE_FIELDS = [
    "rule",
    "category",
    "severity",
    "variable",
    "date_from",
    "date_to",
    "line",
    "raw_value",
    "message",
]
VERSION_FIELDS = [
    "number",
    "sha256",
    "file_name",
    "file_size",
    "source_url",
    "source_last_modified",
    "downloaded_at",
    "observation_file_name",
    "observation_file_sha256",
    "observation_count",
]
TIME_FIELDS = {"source_last_modified", "downloaded_at"}


def observations_csv(version):
    rows = version.observations.order_by("station__station_id", "date").values_list(
        "station__station_id", "date", *VALUE_FIELDS
    )
    return _csv(["station_id", "date", *VALUE_FIELDS], rows.iterator(BATCH_SIZE))


def build_documents(version):
    """Return {path in the package: content} for everything the database knows of a version."""
    locations = version.station_locations.order_by("station__station_id", "valid_from")
    issues = version.validation_issues.values_list(*ISSUE_FIELDS)
    report, metadata = version.quality_report.data, version.metadata
    details = {field: getattr(version, field) for field in VERSION_FIELDS}
    for field in TIME_FIELDS:
        details[field] = details[field].isoformat() if details[field] else None
    return {
        OBSERVATIONS: observations_csv(version),
        STATIONS: _csv(
            ["station_id", *LOCATION_FIELDS],
            locations.values_list("station__station_id", *LOCATION_FIELDS),
        ),
        METADATA: _json(metadata.jsonld),
        DICTIONARY: _json(metadata.data_dictionary),
        DICTIONARY_CSV: dictionary_csv(metadata.data_dictionary).encode(),
        QUALITY_REPORT: _json(report),
        QUALITY_ISSUES: _csv(ISSUE_FIELDS, sorted(issues, key=lambda row: [*map(str, row)])),
        CONFIGURATION: _json(report["rules"]),
        VERSION: _json(
            {
                "dataset": {
                    "identifier": version.dataset.identifier,
                    "title": version.dataset.title,
                },
                "version": details,
            }
        ),
    }


def load_documents(files, raw_path, using):
    """Create the version described by the files in the database `using` and return it."""
    description = json.loads(files[VERSION])
    details = description["version"]
    for field in TIME_FIELDS:
        details[field] = datetime.fromisoformat(details[field]) if details[field] else None
    source = description["dataset"]
    dataset, _ = Dataset.objects.using(using).get_or_create(
        identifier=source["identifier"], defaults={"title": source["title"]}
    )
    version = DatasetVersion.objects.using(using).create(
        dataset=dataset, raw_path=raw_path, **{field: details[field] for field in VERSION_FIELDS}
    )
    stations = {}

    def station(identifier):
        if identifier not in stations:
            stations[identifier], _ = WeatherStation.objects.using(using).get_or_create(
                station_id=identifier
            )
        return stations[identifier]

    StationLocation.objects.using(using).bulk_create(
        StationLocation(
            version=version,
            station=station(row["station_id"]),
            name=row["name"],
            latitude=Decimal(row["latitude"]),
            longitude=Decimal(row["longitude"]),
            elevation=Decimal(row["elevation"]),
            valid_from=date.fromisoformat(row["valid_from"]),
            valid_to=_optional(date.fromisoformat, row["valid_to"]),
        )
        for row in _rows(files[STATIONS])
    )
    ClimateObservation.objects.using(using).bulk_create(
        (
            ClimateObservation(
                version=version,
                station=station(row["station_id"]),
                date=date.fromisoformat(row["date"]),
                **{
                    field: _optional(int if field in INTEGER_FIELDS else Decimal, row[field])
                    for field in VALUE_FIELDS
                },
            )
            for row in _rows(files[OBSERVATIONS])
        ),
        batch_size=BATCH_SIZE,
    )
    ValidationIssue.objects.using(using).bulk_create(
        (
            ValidationIssue(
                version=version,
                **row
                | {
                    "date_from": _optional(date.fromisoformat, row["date_from"]),
                    "date_to": _optional(date.fromisoformat, row["date_to"]),
                    "line": _optional(int, row["line"]),
                },
            )
            for row in _rows(files[QUALITY_ISSUES])
        ),
        batch_size=BATCH_SIZE,
    )
    report = json.loads(files[QUALITY_REPORT])
    records = report["records"]
    QualityReport.objects.using(using).create(
        version=version,
        input_records=records["input"],
        accepted_records=records["accepted"],
        rejected_records=records["rejected"],
        records_with_warnings=records["with_warnings"],
        data=report,
    )
    DatasetMetadata.objects.using(using).create(
        version=version,
        jsonld=json.loads(files[METADATA]),
        data_dictionary=json.loads(files[DICTIONARY]),
    )
    return version


def compare_observations(before, after):
    """Compare two observation files by station and day."""
    first, second = _by_key(before), _by_key(after)
    return {
        "original": len(first),
        "restored": len(second),
        "missing": len(first.keys() - second.keys()),
        "added": len(second.keys() - first.keys()),
        "changed": sum(first[key] != second[key] for key in first.keys() & second.keys()),
    }


def _by_key(content):
    return {(row["station_id"], row["date"]): row for row in _rows(content)}


def _csv(header, rows):
    output = io.StringIO(newline="")
    # Quoting everything keeps line breaks in the source text of a broken record intact.
    writer = csv.writer(output, lineterminator="\n", quoting=csv.QUOTE_ALL)
    if header[0] == "station_id":
        writer = csv.writer(output, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return output.getvalue().encode()


def _rows(content):
    return csv.DictReader(io.StringIO(content.decode(), newline=""))


def _json(value):
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _optional(convert, text):
    return convert(text) if text else None
