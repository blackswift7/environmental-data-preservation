"""PostgreSQL itself must reject broken structure, whatever code writes the data."""

from datetime import date

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.datasets.models import Dataset, DatasetMetadata, DatasetVersion
from apps.ingestion.models import IngestionRun
from apps.observations.models import ClimateObservation, StationLocation, WeatherStation
from apps.preservation.models import PreservationPackage, RestoreRun
from apps.validation.models import QualityReport, ValidationIssue

pytestmark = pytest.mark.django_db

DAY = date(2020, 1, 1)
BEFORE = date(2019, 12, 31)
SHA = "a" * 64


@pytest.fixture
def version():
    return DatasetVersion.objects.create(**version_values(Dataset.objects.create(identifier="d")))


@pytest.fixture
def station():
    return WeatherStation.objects.create(station_id="01420")


def version_values(dataset, **changes):
    values = {
        "dataset": dataset,
        "number": 1,
        "sha256": SHA,
        "file_size": 1,
        "downloaded_at": timezone.now(),
        "observation_file_sha256": SHA,
        "observation_count": 1,
    }
    return values | changes


def location_values(**changes):
    values = {
        "name": "Frankfurt/Main",
        "latitude": 50,
        "longitude": 8,
        "elevation": 100,
        "valid_from": DAY,
    }
    return values | changes


def assert_rejected(constraint, model, **values):
    # bulk_create skips Django's own validation, as the ingestion does.
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        model.objects.bulk_create([model(**values)])


@pytest.mark.parametrize(
    ("constraint", "changes"),
    [
        ("unique_version_number", {"sha256": "b" * 64}),
        ("unique_version_checksum", {"number": 2}),
        ("version_number_positive", {"number": 0, "sha256": "b" * 64}),
        ("version_sha256_valid", {"number": 2, "sha256": "A" * 64}),
        ("version_sha256_valid", {"number": 2, "sha256": "a" * 63}),
        ("version_observation_sha256_valid", {"number": 2, "observation_file_sha256": ""}),
        ("version_file_not_empty", {"number": 2, "sha256": "b" * 64, "file_size": 0}),
        ("version_has_observations", {"number": 2, "sha256": "b" * 64, "observation_count": 0}),
    ],
)
def test_dataset_version(version, constraint, changes):
    assert_rejected(constraint, DatasetVersion, **version_values(version.dataset, **changes))


@pytest.mark.parametrize("station_id", ["1420", "0142a", ""])
def test_station_identifier(station_id):
    assert_rejected("station_id_five_digits", WeatherStation, station_id=station_id)


def test_one_observation_per_version_station_and_day(version, station):
    values = {"version": version, "station": station, "date": DAY}
    ClimateObservation.objects.create(**values)
    assert_rejected("unique_observation_per_day", ClimateObservation, **values)
    second = DatasetVersion.objects.create(
        **version_values(version.dataset, number=2, sha256="b" * 64)
    )
    ClimateObservation.objects.create(**values | {"version": second})


def test_implausible_measurements_are_not_blocked_by_the_database(version, station):
    """Judging measurements is the job of the validation rules, which must be able to see them."""
    ClimateObservation.objects.create(
        version=version, station=station, date=DAY, humidity=150, precipitation=-5
    )


@pytest.mark.parametrize(
    ("constraint", "changes"),
    [
        ("location_coordinates_valid", {"latitude": 91}),
        ("location_coordinates_valid", {"longitude": -181}),
        ("location_period_valid", {"valid_to": BEFORE}),
    ],
)
def test_station_location(version, station, constraint, changes):
    values = location_values(version=version, station=station, **changes)
    assert_rejected(constraint, StationLocation, **values)


def test_one_location_per_start_date(version, station):
    values = location_values(version=version, station=station)
    StationLocation.objects.create(**values)
    assert_rejected("unique_location_start", StationLocation, **values)


@pytest.mark.parametrize(
    ("constraint", "status"),
    [
        ("ingestion_status_known", "done"),
        ("ingestion_success_has_version", "succeeded"),
        ("ingestion_success_has_version", "skipped"),
    ],
)
def test_ingestion_run(constraint, status):
    assert_rejected(constraint, IngestionRun, station_id="01420", status=status)


@pytest.mark.parametrize(
    ("constraint", "changes"),
    [
        ("issue_severity_known", {"severity": "bad"}),
        ("issue_category_known", {"category": "bad"}),
        ("issue_period_valid", {"date_from": DAY, "date_to": BEFORE}),
        ("issue_period_valid", {"date_from": DAY}),
        ("issue_period_valid", {"date_to": DAY}),
    ],
)
def test_validation_issue(version, constraint, changes):
    values = {
        "version": version,
        "rule": "r",
        "category": "invalid",
        "severity": "error",
        "message": "m",
    } | changes
    assert_rejected(constraint, ValidationIssue, **values)


@pytest.mark.parametrize(
    ("constraint", "changes"),
    [("package_sha256_valid", {"sha256": "x"}), ("package_not_empty", {"file_size": 0})],
)
def test_preservation_package(version, constraint, changes):
    values = {"version": version, "sha256": SHA, "file_size": 1, "path": "p.zip"} | changes
    assert_rejected(constraint, PreservationPackage, **values)


def test_a_package_is_restored_successfully_only_once(version):
    success = {
        "package_sha256": SHA,
        "status": "succeeded",
        "version": version,
        "original_count": 1,
        "restored_count": 1,
    }
    RestoreRun.objects.create(package_sha256=SHA, status="failed")
    RestoreRun.objects.create(package_sha256=SHA, status="failed")
    RestoreRun.objects.create(**success)
    assert_rejected("restore_package_once", RestoreRun, **success)
    RestoreRun.objects.create(**success | {"package_sha256": "b" * 64})


@pytest.mark.parametrize(
    ("constraint", "changes"),
    [
        ("restore_success_has_result", {"status": "succeeded"}),
        ("restore_status_known", {"status": "done"}),
        ("restore_sha256_valid", {"package_sha256": "x"}),
    ],
)
def test_restore_run(constraint, changes):
    assert_rejected(constraint, RestoreRun, **{"package_sha256": SHA} | changes)


def test_every_declared_status_is_allowed_by_the_database(version):
    for status in IngestionRun.Status.values:
        IngestionRun.objects.create(station_id="01420", status=status, version=version)
    for severity in ValidationIssue.Severity.values:
        for category in ValidationIssue.Category.values:
            ValidationIssue.objects.create(
                version=version, rule="r", category=category, severity=severity, message="m"
            )
    for status in RestoreRun.Status.values:
        RestoreRun.objects.create(
            package_sha256=SHA, status=status, version=version, original_count=1, restored_count=1
        )


def test_one_metadata_document_per_version(version):
    values = {"version": version, "jsonld": {}, "data_dictionary": {}}
    DatasetMetadata.objects.create(**values)
    assert_rejected("version_id", DatasetMetadata, **values)


def test_quality_report_numbers_must_add_up(version):
    values = {"version": version, "records_with_warnings": 0, "data": {}, "input_records": 3}
    assert_rejected(
        "report_records_add_up", QualityReport, **values, accepted_records=1, rejected_records=1
    )


def test_a_version_with_observations_cannot_be_deleted(version, station):
    ClimateObservation.objects.create(version=version, station=station, date=DAY)
    with pytest.raises(ProtectedError):
        version.delete()


def test_migrations_match_the_models():
    call_command("makemigrations", check=True, dry_run=True, verbosity=0)
