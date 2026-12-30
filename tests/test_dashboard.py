import re
from datetime import date

import httpx
import pytest
from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from dwd_archive import ARCHIVE_URL, build_archive, make_rows, observation_text

from apps.dashboard import series
from apps.ingestion.services import ingest_station
from apps.observations.models import ClimateObservation
from apps.preservation.models import PreservationPackage, RestoreRun
from apps.preservation.package import create_package
from apps.preservation.restore import TARGET

pytestmark = pytest.mark.django_db(databases=["default", TARGET])

PAGE = "/datasets/dwd-daily-kl-01420/v1/"


@pytest.fixture
def version():
    content = build_archive(observation_text(make_rows(800)))
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=content))
    with httpx.Client(transport=transport) as client:
        return ingest_station("01420", url=ARCHIVE_URL, client=client).version


@pytest.fixture
def staff():
    return User.objects.create_user("staff", password="x", is_staff=True)


@pytest.fixture(autouse=True)
def restore_folder(settings, tmp_path):
    settings.RESTORE_DATA_DIR = tmp_path / "restored"


def test_empty_installation_explains_what_to_do(client):
    page = client.get("/").content.decode()
    assert "No data yet" in page and "manage.py demo" in page
    assert client.get("/recovery/").status_code == 200


@pytest.mark.parametrize(
    "path",
    ["/", PAGE, PAGE + "explore/", PAGE + "quality/", PAGE + "packages/", "/recovery/"],
)
def test_pages_open(client, version, path):
    response = client.get(path)
    assert response.status_code == 200
    page = response.content.decode()
    assert "Quelle: Deutscher Wetterdienst" in page
    # Everything is served from here, so the pages work without internet access.
    assert not re.findall(r'(?:src|<link rel="stylesheet" href)="(?:https?:)?//', page)


@pytest.mark.parametrize(
    "path",
    [
        "/datasets/unknown/",
        "/datasets/unknown/v1/",
        "/datasets/dwd-daily-kl-01420/v9/",
        PAGE + "files/secret.txt",
        "/recovery/999/",
    ],
)
def test_unknown_pages(client, version, path):
    assert client.get(path).status_code == 404


def test_dataset_without_number_leads_to_the_latest(client, version):
    assert client.get("/datasets/dwd-daily-kl-01420/").url == PAGE


def parse(header):
    """Return the links of a Link header as (target, attributes)."""
    return [
        (match[1], dict(re.findall(r'(\w+)="([^"]*)"', match[2])))
        for match in re.finditer(r"<([^>]*)>((?:; \w+=\"[^\"]*\")*)", header)
    ]


def test_signposting_of_the_landing_page(client, version):
    package, _ = create_package(version)
    response = client.get(PAGE)
    links = parse(response["Link"])
    assert [(target, item["rel"]) for target, item in links] == [
        ("https://schema.org/Dataset", "type"),
        ("https://schema.org/AboutPage", "type"),
        ("https://spdx.org/licenses/CC-BY-4.0", "license"),
        (f"http://testserver{PAGE}files/metadata.jsonld", "describedby"),
        (f"http://testserver{PAGE}files/data-dictionary.csv", "describedby"),
        (f"http://testserver{PAGE}files/observations.csv", "item"),
        (f"http://testserver/api/packages/{package.pk}/download/", "item"),
    ]
    head = response.content.decode().split("</head>")[0]
    for target, item in links:
        assert f'<link rel="{item["rel"]}" href="{target}"' in head
    assert client.head(PAGE)["Link"] == response["Link"]


def test_signposting_links_resolve_and_point_back(client, version):
    create_package(version)
    for target, item in parse(client.get(PAGE)["Link"]):
        if not target.startswith("http://testserver"):
            continue
        response = client.get(target)
        assert response.status_code == 200
        assert response["Content-Type"].split(";")[0] == item["type"]
        back = "describes" if item["rel"] == "describedby" else "collection"
        assert parse(response["Link"]) == [
            (f"http://testserver{PAGE}", {"rel": back, "type": "text/html"})
        ]


def test_summary_leaves_incomplete_months_empty(version):
    version.observations.filter(date__range=("2020-03-01", "2020-03-10")).delete()
    version.observations.filter(date="2020-04-01").update(precipitation=None)
    data = series.summarize(version, date(2020, 1, 1), date(2021, 12, 31))
    assert data["step"] == "month"
    assert data["labels"][0] == "2020-01" and len(data["labels"]) == 24
    assert data["values"]["temperature_mean"][2] is None
    assert data["available"]["temperature_mean"][2] == round(100 * 21 / 31, 1)
    april = version.observations.filter(date__year=2020, date__month=4)
    total = sum(item.precipitation or 0 for item in april)
    assert data["values"]["precipitation"][3] == round(float(total), 1)
    mean = sum(item.temperature_mean for item in april) / 30
    assert data["values"]["temperature_mean"][3] == round(float(mean), 1)


@pytest.mark.parametrize(
    ("first", "last", "step"),
    [
        (date(2020, 1, 1), date(2020, 12, 31), "day"),
        (date(2010, 1, 1), date(2020, 12, 31), "month"),
        (date(1950, 1, 1), date(2020, 12, 31), "year"),
    ],
)
def test_step_follows_the_length_of_the_period(first, last, step):
    assert series.choose_step(first, last) == step


def test_yearly_temperature_compares_complete_years(version):
    ClimateObservation.objects.filter(date__year=2020).update(temperature_mean="8.0")
    ClimateObservation.objects.filter(date__year=2021).update(temperature_mean="10.0")
    result = series.yearly_temperature(version, date(2020, 1, 1), date(2022, 3, 10))
    assert result["reference"] == "all complete years"
    assert result["base"] == 9
    assert [item["difference"] for item in result["years"]] == [-1, 1, None]
    assert (result["coldest"]["year"], result["warmest"]["year"]) == (2020, 2021)


def test_completeness(version):
    version.observations.filter(date__year=2020).update(pressure=None)
    rows = series.completeness(version, date(2020, 1, 1), date(2022, 3, 10))["rows"]
    pressure = next(row for row in rows if row["variable"].field == "pressure")
    assert [cell["percent"] for cell in pressure["cells"]] == [0, 100, 100]
    assert [cell["level"] for cell in pressure["cells"]] == [0, 4, 4]


@pytest.mark.parametrize(
    ("query", "text"),
    [
        ("date_from=nonsense", "Enter a valid date"),
        ("date_from=2021-01-01&date_to=2020-01-01", "There is no data in this range"),
        ("date_from=1900-01-01&date_to=1900-02-01", "There is no data in this range"),
    ],
)
def test_wrong_range_is_explained(client, version, query, text):
    assert text in client.get(f"{PAGE}explore/?{query}").content.decode()


def test_issues_can_be_filtered(client, version):
    version.validation_issues.create(
        rule="absent_day", category="missing", severity="warning", message="first"
    )
    version.validation_issues.create(
        rule="unknown_code", category="invalid", severity="error", message="second"
    )
    page = client.get(f"{PAGE}quality/?rule=absent_day")
    assert {issue.rule for issue in page.context["page"]} == {"absent_day"}
    assert client.get(f"{PAGE}quality/?rule=unknown_rule&page=abc").status_code == 200


def test_administrative_actions_need_an_administrator(client, version):
    package, _ = create_package(version)
    for path in (PAGE + "packages/create/", f"/packages/{package.pk}/restore/"):
        response = client.post(path)
        assert response.status_code == 302 and "/admin/login/" in response.url
    assert not RestoreRun.objects.exists()
    page = client.get(PAGE + "packages/").content.decode()
    assert "Run recovery test" not in page


def test_administrative_actions_only_accept_post(client, version, staff):
    client.force_login(staff)
    assert client.get(PAGE + "packages/create/").status_code == 405


def test_administrator_creates_a_package_and_tests_it(client, version, staff, monkeypatch):
    # The target exists already in tests, and a database cannot be created in a transaction.
    monkeypatch.setattr("apps.dashboard.views.prepare_target", lambda reset: None)
    client.force_login(staff)
    page = client.post(PAGE + "packages/create/", follow=True).content.decode()
    assert "Package created." in page
    package = PreservationPackage.objects.get()
    page = client.post(f"/packages/{package.pk}/restore/", follow=True).content.decode()
    assert "800 of 800 records restored, nothing changed" in page
    assert "Yes: 800 of 800" in client.get("/").content.decode()
    page = client.post(f"/packages/{package.pk}/restore/", follow=True).content.decode()
    assert "already in the target database" in page and "Failed" in page


def test_failed_run_shows_its_reason(client, version):
    run = RestoreRun.objects.create(file_name="x.zip", status="failed", error="Wrong checksum: a")
    assert "Wrong checksum: a" in client.get(f"/recovery/{run.pk}/").content.decode()


def test_exported_site_is_complete(client, version, tmp_path):
    package, _ = create_package(version)
    RestoreRun.objects.create(
        file_name="x.zip", package=package, status="failed", error="Wrong checksum"
    )
    site = tmp_path / "site"
    call_command("export_site", site, url="https://example.org/project/")
    pages = sorted(site.rglob("*.html"))
    assert len(pages) > 8
    for page in pages:
        text = page.read_text()
        assert "localhost" not in text and "Sign in" not in text and "<form" not in text
        for link in re.findall(r'\s(?:href|src|value)="([^"#]+)', text):
            link = link.removeprefix("https://example.org")
            if link.startswith("https://"):
                continue
            assert link.startswith("/project/"), link
            target = site / link.removeprefix("/project/")
            assert (target / "index.html" if link.endswith("/") else target).is_file(), link
    assert (site / "packages/dwd-daily-kl-01420-v1.zip").stat().st_size == package.file_size
    served = client.get(PAGE + "files/observations.csv").content
    assert (site / PAGE[1:] / "files/observations.csv").read_bytes() == served
    with pytest.raises(CommandError, match="exists already"):
        call_command("export_site", site, url="https://example.org/project/")
