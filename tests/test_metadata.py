import csv
import hashlib
import json
import re
from io import StringIO

import httpx
import pytest
from django.core.management import CommandError, call_command
from dwd_archive import ARCHIVE_NAME, ARCHIVE_URL, build_archive, make_rows, observation_text
from pyld import jsonld

from apps.datasets.sources import dwd_kl
from apps.ingestion.services import ingest_station
from apps.observations.variables import VARIABLES
from config.version import VERSION

pytestmark = pytest.mark.django_db

CONTENT = build_archive(
    observation_text(
        [row.replace("1012.10", "-999") if i < 2 else row for i, row in enumerate(make_rows(200))]
    )
)


@pytest.fixture
def version():
    response = httpx.Response(
        200, content=CONTENT, headers={"Last-Modified": "Wed, 17 Jun 2026 10:15:06 GMT"}
    )
    with httpx.Client(transport=httpx.MockTransport(lambda request: response)) as client:
        return ingest_station("01420", url=ARCHIVE_URL, client=client).version


@pytest.fixture
def graph(version):
    version.refresh_from_db()
    return {entity["@id"]: entity for entity in version.metadata.jsonld["@graph"]}


def follow(graph, references):
    return [graph[reference["@id"]] for reference in references]


def test_identity_and_description(graph):
    dataset = graph["#dataset"]
    assert dataset["name"] == ("Daily climate observations of DWD station 01420, Frankfurt/Main")
    assert "not affiliated with DWD" in dataset["description"]
    assert (dataset["identifier"], dataset["version"]) == ("dwd-daily-kl-01420", "1")


def test_provider_license_and_attribution(graph):
    dataset = graph["#dataset"]
    assert graph[dataset["creator"]["@id"]]["name"] == "Deutscher Wetterdienst"
    assert dataset["license"]["@id"] == "https://creativecommons.org/licenses/by/4.0/"
    assert "Terms_of_use.pdf" in graph[dataset["license"]["@id"]]["description"]
    assert dataset["creditText"] == "Quelle: Deutscher Wetterdienst"


def test_source_url_and_checksum(graph):
    archive = graph[graph["#dataset"]["isBasedOn"]["@id"]]
    assert archive["contentUrl"] == ARCHIVE_URL
    assert archive["name"] == ARCHIVE_NAME
    assert archive["sha256"] == hashlib.sha256(CONTENT).hexdigest()
    assert archive["contentSize"] == f"{len(CONTENT)} B"
    assert archive["dateModified"] == "2026-06-17T10:15:06+00:00"


def test_temporal_and_geographic_coverage(graph, version):
    dataset = graph["#dataset"]
    assert dataset["temporalCoverage"] == "2020-01-01/2020-07-18"
    places = follow(graph, dataset["spatialCoverage"])
    # The station left its first location in 2014, before the data starts.
    assert version.station_locations.count() == 2
    assert [place["name"] for place in places] == ["Frankfurt/Main"]
    assert places[0]["description"] == "Location of the station from 2014-10-22 onwards"
    coordinates = graph[places[0]["geo"]["@id"]]
    assert (coordinates["latitude"], coordinates["longitude"]) == (50.0259, 8.5213)
    assert coordinates["elevation"] == "99.70 m"


def test_variables_units_and_missing_values(graph):
    described = follow(graph, graph["#dataset"]["variableMeasured"])
    assert [(item["name"], item["alternateName"], item["unitText"]) for item in described] == [
        (variable.field, variable.column, variable.unit) for variable in VARIABLES
    ]
    pressure = graph["#variable-pressure"]["description"]
    assert "Marker for a missing value in the source: -999." in pressure
    assert "Values: 198, without a value: 2." in pressure


def test_provenance_forms_a_chain_with_times_and_software(graph, version):
    download, conversion, checks = follow(
        graph, [{"@id": "#download"}, {"@id": "#transformation"}, {"@id": "#quality-control"}]
    )
    assert download["object"] == conversion["object"] == {"@id": ARCHIVE_URL}
    assert conversion["result"] == checks["object"] == {"@id": "#dataset"}
    assert checks["result"] == {"@id": "#quality-report"}
    assert len(conversion["description"]) == 10
    times = [
        download["endTime"],
        conversion["startTime"],
        conversion["endTime"],
        checks["startTime"],
        checks["endTime"],
    ]
    assert times == sorted(times)
    assert times[0] == version.downloaded_at.isoformat()
    for action in (download, conversion, checks):
        assert action["instrument"] == {"@id": "#software"}
    software = graph["#software"]
    assert software["softwareVersion"] == VERSION
    assert any(re.match(r"Django 5\.2\.", item) for item in software["softwareRequirements"])


def test_quality_summary_agrees_with_the_quality_report(graph, version):
    numbers = {
        item["name"]: item["value"] for item in follow(graph, graph["#quality-report"]["mentions"])
    }
    report = version.quality_report
    assert numbers["input_records"] == report.input_records == 200
    assert numbers["accepted_records"] == report.accepted_records
    issues = numbers["missing_issues"] + numbers["invalid_issues"] + numbers["unusual_issues"]
    assert issues == version.validation_issues.count()


def test_document_is_flat_and_every_reference_resolves(version):
    entities = version.metadata.jsonld["@graph"]
    identifiers = [entity["@id"] for entity in entities]
    assert len(identifiers) == len(set(identifiers))
    for entity in entities:
        for name, value in entity.items():
            for item in value if isinstance(value, list) else [value]:
                if isinstance(item, dict):
                    assert list(item) == ["@id"], name
                    assert item["@id"] in identifiers, name


def test_document_is_processed_as_json_ld_without_network(version):
    def load(url, options):
        assert url == "https://schema.org/"
        context = {"@context": {"@vocab": "http://schema.org/"}}
        return {"document": context, "documentUrl": url, "contextUrl": None}

    expanded = jsonld.expand(
        version.metadata.jsonld, {"documentLoader": load, "base": "https://example.org/data"}
    )
    datasets = [item for item in expanded if item["@id"] == "https://example.org/data#dataset"]
    assert datasets[0]["@type"] == ["http://schema.org/Dataset"]
    assert len(datasets[0]["http://schema.org/variableMeasured"]) == len(VARIABLES)


def test_data_dictionary_describes_every_stored_column(version):
    columns = {item["name"]: item for item in version.metadata.data_dictionary["columns"]}
    assert set(columns) == {"station_id", "date", *(variable.field for variable in VARIABLES)}
    for variable in VARIABLES:
        column = columns[variable.field]
        assert column["description"] and column["unit"] and column["missing_source_values"]
        assert variable.field.startswith("quality_") or column["measurement_periods"]
    assert columns["precipitation_form"]["missing_source_values"] == ["-999", "9"]
    assert columns["precipitation_form"]["codes"]["8"] == "Rain and snow, or sleet"
    assert columns["wind_gust_max"]["quality_level_column"] == "quality_wind"
    assert len(columns["temperature_mean"]["measurement_periods"]) == 2


def test_documented_codes_are_the_ones_the_quality_rules_allow(version):
    allowed = version.quality_report.data["rules"]["codes"]
    documented = dwd_kl()["codes"]
    for field, name in [
        ("precipitation_form", "precipitation_form"),
        ("quality_wind", "quality"),
        ("quality_other", "quality"),
    ]:
        assert allowed[field] == [int(code) for code in documented[name]["meanings"]]


def test_command_prints_each_document(version):
    def run(show):
        output = StringIO()
        call_command("dataset_metadata", station="01420", show=show, stdout=output)
        return output.getvalue()

    assert json.loads(run("metadata")) == version.metadata.jsonld
    assert json.loads(run("dictionary")) == version.metadata.data_dictionary
    rows = list(csv.DictReader(StringIO(run("dictionary-csv"))))
    assert len(rows) == 18
    form = next(row for row in rows if row["name"] == "precipitation_form")
    assert form["codes"].startswith("0 = No precipitation; 1 = ")
    assert form["missing_source_values"] == "-999 9"


def test_command_without_metadata_fails():
    with pytest.raises(CommandError, match="No metadata"):
        call_command("dataset_metadata", station="01420")
