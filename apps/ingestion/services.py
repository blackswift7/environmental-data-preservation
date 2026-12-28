"""The ingestion workflow: download, verify, parse, validate, preserve, store."""

import hashlib
import logging
import re
import tempfile
import time
from collections import Counter
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.datasets.dictionary import build_dictionary
from apps.datasets.metadata import build_metadata
from apps.datasets.models import Dataset, DatasetMetadata, DatasetVersion
from apps.ingestion.archive import read_archive
from apps.ingestion.download import (
    check_archive_url,
    download,
    find_archive_url,
    make_client,
)
from apps.ingestion.errors import ArchiveError, IngestionError, QualityError
from apps.ingestion.models import IngestionRun
from apps.ingestion.parser import parse_locations, parse_measurement_periods, parse_observations
from apps.observations.models import ClimateObservation, StationLocation, WeatherStation
from apps.validation.checks import run_checks
from apps.validation.config import load_rules
from apps.validation.models import QualityReport, ValidationIssue
from apps.validation.report import build_report

logger = logging.getLogger(__name__)

BATCH_SIZE = 2000


def ingest_station(station_id, url=None, client=None):
    """Ingest the archive of one station and return the finished IngestionRun.

    A failure is recorded in the run and then raised.
    """
    if not re.fullmatch(r"[0-9]{5}", station_id):
        raise IngestionError(f"A station identifier has five digits, such as 01420: {station_id!r}")
    run = IngestionRun.objects.create(station_id=station_id, source_url=url or "")
    logger.info("ingestion_started run=%d station=%s", run.pk, station_id)
    try:
        if client:
            _ingest(run, url, client)
        else:
            with make_client() as new_client:
                _ingest(run, url, new_client)
    except BaseException as error:  # also Ctrl+C, so that no run stays "running"
        known = isinstance(error, IngestionError)
        run.error = str(error) if known else f"{type(error).__name__}: {error}"
        _finish(run, IngestionRun.Status.FAILED)
        logger.error("ingestion_failed run=%d error=%r", run.pk, run.error)
        raise
    logger.info(
        "ingestion_finished run=%d status=%s version=%s observations_created=%d",
        run.pk,
        run.status,
        run.version,
        run.observations_created,
    )
    return run


def _ingest(run, url, client):
    url = url or find_archive_url(client, run.station_id)
    check_archive_url(url, run.station_id)
    run.source_url = url

    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=settings.DATA_DIR, prefix=".download-") as file:
        result = download(client, url, file)
        run.sha256 = result.sha256
        logger.info(
            "download_finished run=%d url=%s bytes=%d sha256=%s",
            run.pk,
            url,
            result.size,
            result.sha256,
        )
        identifier = f"dwd-daily-kl-{run.station_id}"
        existing = DatasetVersion.objects.filter(
            dataset__identifier=identifier, sha256=result.sha256
        ).first()
        if existing:
            _preserve(file, result.sha256)  # puts the raw file back if it was lost
            _skip(run, existing)
            return
        contents = read_archive(file.name)
        locations = parse_locations(contents.geography, run.station_id)
        periods = parse_measurement_periods(contents.parameters, run.station_id)
        records, findings, report, times = _parse_and_validate(
            contents.observations, run.station_id
        )
        raw_path = _preserve(file, result.sha256)

    with transaction.atomic():
        dataset, _ = Dataset.objects.get_or_create(
            identifier=identifier,
            defaults={"title": f"DWD daily climate observations, station {run.station_id}"},
        )
        # Parallel runs wait here, then see the version that the first one stored.
        Dataset.objects.select_for_update().get(pk=dataset.pk)
        existing = dataset.versions.filter(sha256=result.sha256).first()
        if existing:
            _skip(run, existing)
            return
        last_number = dataset.versions.aggregate(last=Max("number"))["last"] or 0
        version = DatasetVersion.objects.create(
            dataset=dataset,
            number=last_number + 1,
            sha256=result.sha256,
            file_name=url.rsplit("/", 1)[-1],
            file_size=result.size,
            raw_path=raw_path,
            source_url=url,
            source_last_modified=result.last_modified,
            downloaded_at=result.finished_at,
            observation_file_name=contents.observation_file_name,
            observation_file_sha256=hashlib.sha256(contents.observations).hexdigest(),
            observation_count=len(records),
        )
        station, _ = WeatherStation.objects.get_or_create(station_id=run.station_id)
        StationLocation.objects.bulk_create(
            StationLocation(version=version, station=station, **location) for location in locations
        )
        ClimateObservation.objects.bulk_create(
            (_to_observation(version, station, record) for record in records),
            batch_size=BATCH_SIZE,
        )
        _store_quality(version, findings, report)
        DatasetMetadata.objects.create(
            version=version,
            jsonld=build_metadata(version, locations, report, times),
            data_dictionary=build_dictionary(periods),
        )
        run.version = version
        run.observations_created = len(records)
        _finish(run, IngestionRun.Status.SUCCEEDED)


def _parse_and_validate(content, station_id):
    times = {"started": timezone.now()}
    clock = time.perf_counter()
    rules = load_rules()
    parsed = parse_observations(content, station_id)
    times["parsed"] = timezone.now()
    _stop_if_unusable(parsed, rules)
    findings = [*parsed.findings, *run_checks(parsed.records, parsed.unreadable, rules)]
    report = build_report(parsed, findings, rules, time.perf_counter() - clock)
    times["finished"] = timezone.now()
    return parsed.records, findings, report, times


def _stop_if_unusable(parsed, rules):
    accepted = len(parsed.records)
    rejected = parsed.input_count - accepted
    if not accepted or 100 * rejected / parsed.input_count > rules["max_rejected_percent"]:
        reasons = Counter(finding.rule for finding in parsed.findings if finding.rejects)
        raise QualityError(
            f"{rejected} of {parsed.input_count} records are unusable: {dict(reasons)}"
        )
    for name, count in Counter(name for _, name in parsed.unreadable).items():
        if 100 * count / accepted > rules["max_unreadable_percent"]:
            raise QualityError(f"{count} of {accepted} values of {name} are unreadable")


def _to_observation(version, station, record):
    values = {name: value for name, value in record.items() if name != "line"}
    return ClimateObservation(version=version, station=station, **values)


def _store_quality(version, findings, report):
    report["dataset"] = {
        "identifier": version.dataset.identifier,
        "version": version.number,
        "source_sha256": version.sha256,
        "observation_file": version.observation_file_name,
        "observation_file_sha256": version.observation_file_sha256,
    }
    records = report["records"]
    QualityReport.objects.create(
        version=version,
        input_records=records["input"],
        accepted_records=records["accepted"],
        rejected_records=records["rejected"],
        records_with_warnings=records["with_warnings"],
        data=report,
    )
    ValidationIssue.objects.bulk_create(
        (
            ValidationIssue(
                version=version,
                rule=finding.rule,
                category=finding.category,
                severity=finding.severity,
                variable=finding.variable,
                date_from=finding.date_from,
                date_to=finding.date_to,
                line=finding.line,
                raw_value=finding.raw_value.replace("\x00", "\\x00"),  # not storable as text
                message=finding.message,
            )
            for finding in findings
        ),
        batch_size=BATCH_SIZE,
    )


def _skip(run, version):
    run.version = version
    _finish(run, IngestionRun.Status.SKIPPED)


def _finish(run, status):
    if status == IngestionRun.Status.FAILED:
        # The transaction that created them was rolled back.
        run.version = None
        run.observations_created = 0
    run.status = status
    run.finished_at = timezone.now()
    run.save()


def _preserve(file, sha256):
    """Store the archive under its checksum and return its path relative to DATA_DIR.

    An existing file is never overwritten.
    """
    relative = Path("raw") / f"{sha256}.zip"
    target = settings.DATA_DIR / relative
    target.parent.mkdir(exist_ok=True)
    if not target.exists():
        file.seek(0)
        partial = target.with_name(f".{sha256}.{Path(file.name).name}")
        try:
            partial.write_bytes(file.read())
            partial.chmod(0o444)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
    with target.open("rb") as stored:
        if hashlib.file_digest(stored, "sha256").hexdigest() != sha256:
            raise ArchiveError(f"The preserved file is damaged: {target}")
    return relative.as_posix()
