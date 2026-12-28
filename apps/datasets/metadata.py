"""Describe a dataset version as JSON-LD with the schema.org vocabulary.

The document is a flat list of entities that refer to each other by "@id", the form that
RO-Crate uses as well. docs/metadata.md explains each part.
"""

import platform
from importlib.metadata import version as library_version

from apps.datasets.sources import dwd_kl
from apps.observations.variables import VARIABLES
from config.version import NAME, REPOSITORY, VERSION

LIBRARIES = ["Django", "pandas", "httpx", "psycopg"]

TRANSFORMATIONS = [
    "Decoded the text from ISO-8859-1.",
    "Removed padding spaces from column names and values.",
    "Renamed the columns; the data dictionary lists the original names.",
    "Wrote station identifiers with five digits, for example 01420 instead of 1420.",
    "Converted dates from YYYYMMDD text to calendar dates.",
    "Converted measurements from text to exact decimal numbers without rounding or unit "
    "conversion, and codes to integers.",
    "Replaced markers for missing values by empty values; the data dictionary lists the markers.",
    "Replaced unreadable values by empty values and recorded the original text as an issue.",
    "Left out records that could not be used and recorded their original text as an issue.",
    "Sorted the records by date.",
]


def build_metadata(version, locations, report, times):
    """Return the JSON-LD document of a stored version.

    locations are all StationLocation values sorted by start date, report is the quality report, and
    times holds the start and end of the processing.
    """
    source = dwd_kl()
    station_id = version.dataset.identifier.rsplit("-", 1)[-1]
    name = locations[-1]["name"]
    period = report["period"]
    # The history of a station can start long before its data.
    locations = [item for item in locations if _overlaps(item, period)]
    places = [_place(number, item) for number, item in enumerate(locations, start=1)]
    variables = [_variable(variable, report) for variable in VARIABLES]
    numbers = _quality_numbers(report)
    provider, license_, collection = source["provider"], source["license"], source["collection"]

    dataset = {
        "@id": "#dataset",
        "@type": "Dataset",
        "name": source["title"].format(station_id=station_id, station_name=name),
        "description": source["description"].format(
            station_name=name, collection=collection["name"]
        ),
        "keywords": source["keywords"],
        "identifier": version.dataset.identifier,
        "version": str(version.number),
        "dateCreated": times["finished"].isoformat(),
        "creator": _ref(provider["url"]),
        "license": _ref(license_["url"]),
        "creditText": source["attribution"]["text"],
        "temporalCoverage": f"{period['first_day']}/{period['last_day']}",
        "spatialCoverage": _refs(places),
        "variableMeasured": _refs(variables),
        "isPartOf": _ref(collection["url"]),
        "isBasedOn": _ref(version.source_url),
        "subjectOf": _ref("#quality-report"),
    }
    archive = {
        "@id": version.source_url,
        "@type": "DataDownload",
        "name": version.file_name,
        "description": "Original archive as published by the provider. It is kept unchanged.",
        "contentUrl": version.source_url,
        "encodingFormat": "application/zip",
        "contentSize": f"{version.file_size} B",
        "sha256": version.sha256,
        "creator": _ref(provider["url"]),
        "license": _ref(license_["url"]),
    }
    if version.source_last_modified:
        archive["dateModified"] = version.source_last_modified.isoformat()
    entities = [
        dataset,
        archive,
        {
            "@id": collection["url"],
            "@type": "Dataset",
            "name": collection["name"],
            "description": "The collection this station belongs to. Coordinates refer to "
            f"{collection['coordinate_system']}.",
            "identifier": collection["identifier"],
            "version": collection["version"],
            "publisher": _ref(provider["url"]),
            "license": _ref(license_["url"]),
            "subjectOf": _ref(collection["description_document"]),
        },
        {
            "@id": collection["description_document"],
            "@type": "CreativeWork",
            "name": "Description of the collection by the provider",
        },
        {
            "@id": provider["url"],
            "@type": "Organization",
            "name": provider["name"],
            "alternateName": provider["abbreviation"],
            "url": provider["url"],
        },
        {
            "@id": license_["url"],
            "@type": "CreativeWork",
            "name": license_["name"],
            "url": license_["url"],
            "description": f"Stated by the provider in {license_['stated_in']}. "
            f"Wording of the attribution: {source['attribution']['stated_in']}",
        },
        _software(),
        *_actions(version, report, times),
        {
            "@id": "#quality-report",
            "@type": "CreativeWork",
            "name": "Data quality report",
            "description": "Summary of the automatic quality checks. An issue covers one value, "
            "one record or one period.",
            "about": _ref("#dataset"),
            "mentions": _refs(numbers),
        },
        *numbers,
        *places,
        *(_coordinates(number, item) for number, item in enumerate(locations, start=1)),
        *variables,
    ]
    return {"@context": "https://schema.org/", "@graph": entities}


def _overlaps(location, period):
    start, end = location["valid_from"], location["valid_to"]
    return start.isoformat() <= period["last_day"] and (
        end is None or end.isoformat() >= period["first_day"]
    )


def _place(number, location):
    end = location["valid_to"]
    period = f"from {location['valid_from']} " + (f"to {end}" if end else "onwards")
    return {
        "@id": f"#location-{number}",
        "@type": "Place",
        "name": location["name"],
        "description": f"Location of the station {period}",
        "geo": _ref(f"#coordinates-{number}"),
    }


def _coordinates(number, location):
    return {
        "@id": f"#coordinates-{number}",
        "@type": "GeoCoordinates",
        "name": f"Coordinates of location {number}",
        "latitude": float(location["latitude"]),
        "longitude": float(location["longitude"]),
        "elevation": f"{location['elevation']} m",
    }


def _variable(variable, report):
    counts = report["variables"][variable.field]
    markers = ", ".join(str(marker) for marker in variable.missing)
    return {
        "@id": f"#variable-{variable.field}",
        "@type": "PropertyValue",
        "name": variable.field,
        "alternateName": variable.column,
        "description": f"{variable.description}. Marker for a missing value in the source: "
        f"{markers}. Values: {counts['values']}, without a value: "
        f"{counts['missing'] + counts['unreadable']}.",
        "unitText": variable.unit,
    }


def _software():
    return {
        "@id": "#software",
        "@type": "SoftwareApplication",
        "name": NAME,
        "url": REPOSITORY,
        "version": VERSION,
        "softwareVersion": VERSION,
        "softwareRequirements": [
            f"Python {platform.python_version()}",
            *(f"{name} {library_version(name)}" for name in LIBRARIES),
        ],
    }


def _actions(version, report, times):
    records = report["records"]
    return [
        {
            "@id": "#download",
            "@type": "DownloadAction",
            "name": "Download of the original archive",
            "description": "The SHA-256 checksum was calculated during the download. It shows "
            "later changes, but does not prove who created the file.",
            "endTime": version.downloaded_at.isoformat(),
            "object": _ref(version.source_url),
            "instrument": _ref("#software"),
        },
        {
            "@id": "#transformation",
            "@type": "CreateAction",
            "name": "Conversion of the observations",
            "description": TRANSFORMATIONS,
            "startTime": times["started"].isoformat(),
            "endTime": times["parsed"].isoformat(),
            "object": _ref(version.source_url),
            "result": _ref("#dataset"),
            "instrument": _ref("#software"),
        },
        {
            "@id": "#quality-control",
            "@type": "CreateAction",
            "name": "Automatic quality checks",
            "description": f"Checked {records['accepted']} accepted records of "
            f"{records['input']} input records. The checks changed no value.",
            "startTime": times["parsed"].isoformat(),
            "endTime": times["finished"].isoformat(),
            "object": _ref("#dataset"),
            "result": _ref("#quality-report"),
            "instrument": _ref("#software"),
        },
    ]


def _quality_numbers(report):
    records, categories = report["records"], report["issues"]["by_category"]
    values = {
        "input_records": records["input"],
        "accepted_records": records["accepted"],
        "rejected_records": records["rejected"],
        "records_with_warnings": records["with_warnings"],
        "duplicate_records": records["duplicates"],
        "absent_days": report["period"]["absent_days"],
        "missing_issues": categories.get("missing", 0),
        "invalid_issues": categories.get("invalid", 0),
        "unusual_issues": categories.get("unusual", 0),
    }
    return [
        {"@id": f"#quality-{name}", "@type": "PropertyValue", "name": name, "value": value}
        for name, value in values.items()
    ]


def _ref(identifier):
    return {"@id": identifier}


def _refs(entities):
    return [_ref(entity["@id"]) for entity in entities]
