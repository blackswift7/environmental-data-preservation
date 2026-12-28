import json
from io import StringIO

import httpx
import pytest
from django.core.management import CommandError, call_command
from dwd_archive import ARCHIVE_URL, build_archive, make_rows, observation_text

from apps.datasets.models import DatasetVersion
from apps.ingestion.errors import QualityError
from apps.ingestion.models import IngestionRun
from apps.ingestion.services import ingest_station
from apps.observations.models import ClimateObservation
from apps.validation.models import QualityReport, ValidationIssue

pytestmark = pytest.mark.django_db


def ingest(rows):
    content = build_archive(observation_text(rows))
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=content))
    with httpx.Client(transport=transport) as client:
        return ingest_station("01420", url=ARCHIVE_URL, client=client).version


@pytest.fixture
def flawed_version():
    """300 input lines with one example of each kind of problem."""
    rows = make_rows(300)
    rows[10] = rows[10].replace("84.25", "150.00")  # impossible, kept
    rows[20] = rows[20].replace("84.25", "abc")  # unreadable
    rows[30] = rows[30].replace("1012.10", "-999")  # missing
    rows[31] = rows[31].replace("1012.10", "-999")  # missing
    rows[40] = rows[40].replace("20200210", "20200230")  # not a date, so the day is absent
    rows[50] = rows[49]  # duplicate, so its own day is absent
    return ingest(rows)


def test_records_and_variables_are_counted(flawed_version):
    report = flawed_version.quality_report
    data = report.data
    assert data["records"] == {
        "input": 300,
        "accepted": 298,
        "rejected": 2,
        "with_warnings": 4,
        "duplicates": 1,
    }
    assert data["period"]["calendar_days"] == 300
    assert data["period"]["absent_days"] == 2
    assert (data["variables"]["pressure"]["missing"], data["variables"]["pressure"]["values"]) == (
        2,
        296,
    )
    humidity = data["variables"]["humidity"]
    assert (humidity["unreadable"], humidity["missing"], humidity["values"]) == (1, 0, 297)
    counts = {name: item["count"] for name, item in data["issues"]["by_rule"].items()}
    assert {name: count for name, count in counts.items() if count} == {
        "invalid_date": 1,
        "duplicate_record": 1,
        "unreadable_value": 1,
        "out_of_range": 1,
        "missing_value": 1,
        "absent_day": 2,
    }
    assert data["dataset"]["source_sha256"] == flawed_version.sha256
    assert data["rules"]["ranges"]["humidity"] == {"min": 0, "max": 100}
    assert (report.input_records, report.accepted_records, report.rejected_records) == (300, 298, 2)


def test_database_agrees_with_the_report(flawed_version):
    data = flawed_version.quality_report.data
    assert flawed_version.observation_count == flawed_version.observations.count() == 298
    assert flawed_version.validation_issues.count() == data["issues"]["total"]
    for name, item in data["variables"].items():
        filled = flawed_version.observations.exclude(**{f"{name}__isnull": True}).count()
        assert filled == item["values"], name


def test_impossible_value_is_kept_and_unreadable_text_is_preserved(flawed_version):
    assert flawed_version.observations.get(date="2020-01-11").humidity == 150
    assert flawed_version.observations.get(date="2020-01-21").humidity is None
    issue = ValidationIssue.objects.get(rule="unreadable_value")
    assert (issue.raw_value, issue.line, issue.category) == ("abc", 22, "invalid")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (";eor", ";", "4 of 300 records are unusable: {'malformed_record': 4}"),
        ("84.25", "84,25", "4 of 300 values of humidity are unreadable"),
    ],
)
def test_too_many_problems_stop_the_ingestion(old, new, message):
    rows = make_rows(300)
    ingest([*(row.replace(old, new) for row in rows[:3]), *rows[3:]])
    ClimateObservation.objects.all().delete()
    ValidationIssue.objects.all().delete()
    before = DatasetVersion.objects.count()
    with pytest.raises(QualityError) as error:
        ingest([*(row.replace(old, new) for row in rows[:4]), *rows[4:]])
    assert str(error.value) == message
    assert DatasetVersion.objects.count() == before
    assert ClimateObservation.objects.count() == ValidationIssue.objects.count() == 0
    assert IngestionRun.objects.first().error == message


def test_file_without_any_usable_record_stops_the_ingestion():
    with pytest.raises(QualityError, match="wrong_station"):
        ingest([row.replace("1420;", "1421;") for row in make_rows(3)])


def test_rejected_line_with_a_nul_character_can_be_stored():
    rows = make_rows(200)
    rows[5] = "broken \x00 line"
    ingest(rows)
    assert ValidationIssue.objects.get(rule="malformed_record").raw_value == "broken \\x00 line"


def test_command_prints_json_and_text(flawed_version):
    output = StringIO()
    call_command("quality_report", station="01420", format="json", stdout=output)
    assert json.loads(output.getvalue()) == QualityReport.objects.get().data
    output = StringIO()
    call_command("quality_report", station="01420", number=1, stdout=output)
    text = output.getvalue()
    assert "dwd-daily-kl-01420 version 1" in text
    assert "out_of_range" in text
    assert "unusual_value" not in text
    assert text.index("quality_wind") < text.index("wind_gust_max") < text.index("humidity")


def test_command_without_a_report_fails():
    with pytest.raises(CommandError, match="No quality report"):
        call_command("quality_report", station="01420")
