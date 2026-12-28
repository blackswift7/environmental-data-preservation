import httpx
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from dwd_archive import ARCHIVE_URL, build_archive, make_rows, observation_text

from apps.datasets.models import Dataset
from apps.ingestion.services import ingest_station
from apps.preservation.package import create_package

pytestmark = pytest.mark.django_db


def ingest(days):
    content = build_archive(observation_text(make_rows(days)))
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=content))
    with httpx.Client(transport=transport) as client:
        return ingest_station("01420", url=ARCHIVE_URL, client=client).version


@pytest.fixture
def version():
    return ingest(250)


def get(client, path, status=200, **query):
    response = client.get(f"/api/{path}", query)
    assert response.status_code == status, response.content
    return response.json()


def test_datasets_and_versions(client, version):
    second = ingest(251)
    page = get(client, "datasets/")
    assert page["count"] == 1
    item = page["results"][0]
    assert item["identifier"] == "dwd-daily-kl-01420"
    assert item["latest_version"]["number"] == 2
    assert get(client, f"datasets/{item['id']}/") == item
    versions = get(client, f"datasets/{item['id']}/versions/")["results"]
    assert [found["id"] for found in versions] == [second.pk, version.pk]
    assert versions[1]["sha256"] == version.sha256


def test_metadata(client, version):
    assert get(client, f"datasets/{version.dataset_id}/metadata/") == version.metadata.jsonld


def test_metadata_of_a_dataset_without_version(client):
    dataset = Dataset.objects.create(identifier="empty", title="Empty")
    assert get(client, "datasets/")["results"][0]["latest_version"] is None
    error = get(client, f"datasets/{dataset.pk}/metadata/", status=404)["error"]
    assert error["message"] == "This dataset has no version."


def test_stations(client, version):
    station = get(client, "stations/01420/")
    assert station["station_id"] == "01420"
    assert station["locations"][-1]["latitude"] == "50.0259"
    ingest(251)
    assert get(client, "stations/")["results"] == [station]  # locations are not doubled


def test_observations_are_paginated_and_exact(client, version):
    page = get(client, "observations/", station="01420")
    assert (page["count"], len(page["results"])) == (250, 100)
    assert "page=2" in page["next"]
    stored = version.observations.get(date="2020-01-01")
    first = page["results"][0]
    assert first["date"] == "2020-01-01"
    assert first["pressure"] == str(stored.pressure)
    last = get(client, "observations/", station="01420", page=3, page_size=100)
    assert len(last["results"]) == 50 and last["next"] is None


def test_page_size_is_limited(client, version, monkeypatch):
    monkeypatch.setattr("apps.api.pagination.Pagination.max_page_size", 200)
    assert len(get(client, "observations/", station="01420", page_size=9999)["results"]) == 200


def test_observations_by_date(client, version):
    page = get(
        client, "observations/", station="01420", date_from="2020-02-01", date_to="2020-02-03"
    )
    assert [item["date"] for item in page["results"]] == ["2020-02-01", "2020-02-02", "2020-02-03"]


def test_station_means_latest_version(client, version):
    second = ingest(251)
    assert get(client, "observations/", station="01420")["count"] == 251
    assert get(client, "observations/", version=version.pk)["count"] == 250
    assert get(client, "observations/", version=second.pk, station="01420")["count"] == 251
    assert get(client, "observations/", version=second.pk, station="99999")["count"] == 0


@pytest.mark.parametrize(
    ("query", "field"),
    [
        ({}, "station"),
        ({"station": "1420"}, "station"),
        ({"station": "01420", "date_from": "yesterday"}, "date_from"),
        ({"station": "01420", "date_from": "2020-02-02", "date_to": "2020-02-01"}, "date_to"),
        ({"version": "x"}, "version"),
        ({"version": "9" * 30}, "version"),
        ({"station": "01420", "datefrom": "2020-01-01"}, "datefrom"),
    ],
)
def test_invalid_queries_get_the_same_kind_of_error(client, version, query, field):
    error = get(client, "observations/", status=400, **query)["error"]
    assert error["code"] == "invalid"
    assert list(error["fields"]) == [field]


@pytest.mark.parametrize(
    ("path", "query"),
    [
        ("observations/", {"station": "99999"}),
        ("observations/", {"version": 999999}),
        ("observations/", {"station": "01420", "page": 99}),
        ("datasets/999999/", {}),
        ("packages/999999/download/", {}),
    ],
)
def test_not_found(client, version, path, query):
    error = get(client, path, status=404, **query)["error"]
    assert error["code"] == "not_found" and error["message"]


def test_api_is_read_only(client, version):
    for method in (client.post, client.put, client.patch, client.delete):
        response = method(f"/api/datasets/{version.dataset_id}/")
        assert response.status_code == 405
        assert response.json()["error"]["code"] == "method_not_allowed"


def test_quality_reports(client, version):
    item = get(client, "quality-reports/", version=version.pk)["results"][0]
    assert item["accepted_records"] == 250
    assert item["report"]["period"]["first_day"] == "2020-01-01"
    assert get(client, "quality-reports/", version=999)["count"] == 0


def test_packages_and_download(client, version, settings):
    package, _ = create_package(version)
    item = get(client, "packages/")["results"][0]
    assert item["sha256"] == package.sha256
    response = client.get(item["download"])
    assert response["Content-Type"] == "application/zip"
    assert "dwd-daily-kl-01420-v1.zip" in response["Content-Disposition"]
    assert b"".join(response) == (settings.DATA_DIR / package.path).read_bytes()
    (settings.DATA_DIR / package.path).unlink()
    get(client, f"packages/{package.pk}/download/", status=404)


@pytest.mark.parametrize(
    "path", ["datasets/", "stations/", "observations/?station=01420", "quality-reports/"]
)
def test_number_of_queries_does_not_grow(client, version, path):
    def count():
        with CaptureQueriesContext(
            connection,
        ) as queries:
            assert client.get(f"/api/{path}").status_code == 200
        return len(queries)

    before = count()
    ingest(251)
    ingest(252)
    assert count() == before <= 6


def test_observation_query_uses_the_index(client, version):
    with CaptureQueriesContext(connection) as queries:
        get(client, "observations/", station="01420", date_from="2020-02-01", date_to="2020-02-03")
    selected = [item["sql"] for item in queries if "climateobservation" in item["sql"]]
    assert len(selected) == 2  # count and page
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL enable_seqscan = off")
        cursor.execute(f"EXPLAIN {selected[1]}")
        plan = "\n".join(row[0] for row in cursor.fetchall())
    assert "unique_observation_per_day" in plan or "observation_station_date" in plan


def test_description_lists_every_endpoint(client):
    schema = client.get("/api/schema/?format=json").json()
    assert set(schema["paths"]) == {
        "/api/datasets/",
        "/api/datasets/{id}/",
        "/api/datasets/{id}/metadata/",
        "/api/datasets/{id}/versions/",
        "/api/stations/",
        "/api/stations/{station_id}/",
        "/api/observations/",
        "/api/quality-reports/",
        "/api/quality-reports/{id}/",
        "/api/packages/",
        "/api/packages/{id}/",
        "/api/packages/{id}/download/",
    }
    names = {item["name"] for item in schema["paths"]["/api/observations/"]["get"]["parameters"]}
    assert names == {"date_from", "date_to", "station", "version", "page", "page_size"}
    page = client.get("/api/docs/").content.decode()
    assert "swagger-ui" in page and "cdn" not in page
