import hashlib
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

import httpx
import pytest
from django.core.management import CommandError, call_command
from django.db.models import QuerySet
from dwd_archive import ARCHIVE_URL, GEOGRAPHY, ROWS, build_archive, observation_text

from apps.datasets.models import Dataset, DatasetVersion
from apps.ingestion.errors import ArchiveError, IngestionError
from apps.ingestion.models import IngestionRun
from apps.ingestion.services import ingest_station
from apps.observations.models import ClimateObservation, StationLocation, WeatherStation

pytestmark = pytest.mark.django_db


def ingest(content):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=content))
    with httpx.Client(transport=transport) as client:
        return ingest_station("01420", url=ARCHIVE_URL, client=client)


def changed_archive():
    return build_archive(observation_text([ROWS[0].replace("-1.2;", "-1.3;"), *ROWS[1:]]))


def test_first_ingestion_stores_everything(settings):
    content = build_archive()
    run = ingest(content)

    assert run.status == "succeeded"
    assert run.observations_created == 3
    assert run.finished_at >= run.started_at
    version = run.version
    assert version.number == 1
    assert version.sha256 == hashlib.sha256(content).hexdigest()
    assert version.file_size == len(content)
    assert version.source_url == ARCHIVE_URL
    assert (settings.DATA_DIR / version.raw_path).read_bytes() == content
    assert WeatherStation.objects.get().station_id == "01420"
    assert version.station_locations.count() == 2
    observation = ClimateObservation.objects.get(date="2020-01-02")
    assert observation.pressure == Decimal("1014.45")
    assert observation.wind_gust_max is None


def test_same_archive_again_is_skipped():
    first = ingest(build_archive())
    second = ingest(build_archive())
    assert second.status == "skipped"
    assert second.version == first.version
    assert second.observations_created == 0
    assert DatasetVersion.objects.count() == 1
    assert ClimateObservation.objects.count() == 3


def test_changed_archive_becomes_a_new_version(settings):
    first = ingest(build_archive()).version
    second = ingest(changed_archive()).version
    assert (first.number, second.number) == (1, 2)
    assert Dataset.objects.count() == 1
    day = {"date": "2020-01-01"}
    assert first.observations.get(**day).temperature_mean == Decimal("-1.2")
    assert second.observations.get(**day).temperature_mean == Decimal("-1.3")
    assert len(list((settings.DATA_DIR / "raw").iterdir())) == 2


def test_new_archive_with_the_same_observations_is_recognizable():
    first = ingest(build_archive()).version
    second = ingest(build_archive(geography=GEOGRAPHY.replace(b"99.70", b"99.80"))).version
    assert first.sha256 != second.sha256
    assert first.observation_file_sha256 == second.observation_file_sha256
    # The corrected history does not change what the earlier version says.
    assert first.station_locations.get(valid_to=None).elevation == Decimal("99.70")
    assert second.station_locations.get(valid_to=None).elevation == Decimal("99.80")


def test_failure_while_storing_leaves_no_partial_version():
    original = QuerySet.bulk_create

    def fail_after_observations(queryset, *args, **kwargs):
        result = original(queryset, *args, **kwargs)
        if queryset.model is ClimateObservation:
            raise RuntimeError("connection lost")
        return result

    with patch.object(QuerySet, "bulk_create", fail_after_observations):
        with pytest.raises(RuntimeError):
            ingest(build_archive())
    assert ClimateObservation.objects.count() == 0
    assert StationLocation.objects.count() == 0
    assert DatasetVersion.objects.count() == 0
    run = IngestionRun.objects.get()
    assert (run.status, run.error) == ("failed", "RuntimeError: connection lost")
    assert run.version is None
    # The same archive can be ingested once the problem is gone.
    assert ingest(build_archive()).status == "succeeded"


def test_bad_archive_is_recorded_and_not_preserved(settings):
    with pytest.raises(ArchiveError):
        ingest(b"not a zip file")
    run = IngestionRun.objects.get()
    assert run.status == "failed"
    assert "ZIP" in run.error
    assert run.sha256 == hashlib.sha256(b"not a zip file").hexdigest()
    assert list(settings.DATA_DIR.iterdir()) == []


def test_damaged_preserved_file_is_reported_not_overwritten(settings):
    path = settings.DATA_DIR / ingest(build_archive()).version.raw_path
    path.chmod(0o644)
    path.write_bytes(b"damaged")
    with pytest.raises(ArchiveError, match="damaged"):
        ingest(build_archive())
    assert path.read_bytes() == b"damaged"


def test_lost_preserved_file_is_restored(settings):
    path = settings.DATA_DIR / ingest(build_archive()).version.raw_path
    path.unlink()
    assert ingest(build_archive()).status == "skipped"
    assert path.read_bytes() == build_archive()


@pytest.mark.parametrize("station_id", ["1420", "014200", "abcde", "../..", "01420\n"])
def test_invalid_station_is_rejected(station_id):
    with pytest.raises(IngestionError, match="five digits"):
        ingest_station(station_id)
    assert IngestionRun.objects.count() == 0


def test_command_reports_the_result():
    content = build_archive()
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=content))
    output = StringIO()
    with patch("apps.ingestion.services.make_client", lambda: httpx.Client(transport=transport)):
        call_command("ingest_dwd", station="01420", url=ARCHIVE_URL, stdout=output)
    assert "succeeded" in output.getvalue()
    assert "dwd-daily-kl-01420 v1" in output.getvalue()


def test_command_fails_with_a_clear_message():
    with pytest.raises(CommandError, match="https"):
        call_command("ingest_dwd", station="01420", url="http://example.org/x.zip")
