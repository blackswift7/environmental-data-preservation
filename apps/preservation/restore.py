"""Restore a package into a separate database and prove that nothing was lost."""

import hashlib
import logging
import time

from django.conf import settings
from django.core.management import call_command
from django.db import DatabaseError, connection, connections, transaction
from django.utils import timezone
from psycopg import sql

from apps.datasets.models import DatasetVersion
from apps.datasets.storage import store
from apps.preservation import documents
from apps.preservation.errors import PreservationError, RestoreError
from apps.preservation.models import PreservationPackage, RestoreRun
from apps.preservation.package import build_package, read_package

logger = logging.getLogger(__name__)

TARGET = "restored"


def prepare_target(reset=False):
    """Create the target database if needed. With reset, delete it first."""
    name = connections[TARGET].settings_dict["NAME"]
    if name == connection.settings_dict["NAME"]:
        raise RestoreError("RESTORE_DB must not be the main database")
    connections[TARGET].close()
    with connection.cursor() as cursor:
        if reset:
            cursor.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )
        cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name])
        if not cursor.fetchone():
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    call_command("migrate", database=TARGET, verbosity=0, interactive=False)


def restore_package(path, expected_sha256=None):
    """Restore a package into the target database and return the finished RestoreRun.

    A failure leaves the target unchanged. It is recorded in the run and then raised.
    """
    run = RestoreRun.objects.create(
        file_name=path.name, target_database=connections[TARGET].settings_dict["NAME"]
    )
    try:
        report = _restore(run, path, expected_sha256)
    except BaseException as error:  # also Ctrl+C, so that no run stays "running"
        known = isinstance(error, PreservationError)
        run.error = str(error) if known else f"{type(error).__name__}: {error}"
        run.status = RestoreRun.Status.FAILED
        run.finished_at = timezone.now()
        run.save()
        logger.error("restore_failed run=%d error=%r", run.pk, run.error)
        raise
    run.report = report
    run.original_count = report["observations"]["original"]
    run.restored_count = report["observations"]["restored"]
    run.status = RestoreRun.Status.SUCCEEDED
    run.finished_at = timezone.now()
    run.save()
    logger.info("restore_finished run=%d observations=%d", run.pk, run.restored_count)
    return run


def _restore(run, path, expected_sha256):
    clock = time.perf_counter()
    seconds = {}

    def lap(name):
        nonlocal clock
        now = time.perf_counter()
        seconds[name] = round(now - clock, 3)
        clock = now

    package = read_package(path, expected_sha256)
    run.package_sha256 = package.sha256
    run.package = PreservationPackage.objects.filter(sha256=package.sha256).first()
    lap("verify")

    raw_path, raw_sha256 = store(package.files[package.raw_name], settings.RESTORE_DATA_DIR, "raw")
    if DatasetVersion.objects.using(TARGET).filter(sha256=raw_sha256).exists():
        raise RestoreError("This dataset version is already in the target database")
    try:
        with transaction.atomic(using=TARGET):
            version = documents.load_documents(package.files, raw_path, TARGET)
            lap("restore")
            report = _compare(package, version)
            lap("compare")
    except (DatabaseError, ValueError, KeyError, TypeError, ArithmeticError) as error:
        raise RestoreError(f"The content could not be restored: {error}") from error
    return report | {"seconds": seconds}


def _compare(package, version):
    """Read everything back from the target database and compare it with the package."""
    restored = documents.build_documents(version)
    identical = {name: package.files[name] == content for name, content in restored.items()}
    observations = documents.compare_observations(
        package.files[documents.OBSERVATIONS], restored[documents.OBSERVATIONS]
    )
    if not all(identical.values()):
        different = ", ".join(name for name, same in identical.items() if not same)
        raise RestoreError(f"The restored data differs: {different}; {observations}")

    # The source database is optional: a restoration has to work without it.
    original = DatasetVersion.objects.filter(
        dataset__identifier=version.dataset.identifier, sha256=version.sha256
    ).first()
    exported_again = hashlib.sha256(build_package(version, settings.RESTORE_DATA_DIR)).hexdigest()
    return {
        "observations": observations,
        "documents": identical,
        "same_as_original_database": (
            documents.build_documents(original) == restored if original else None
        ),
        "same_package_when_exported_again": exported_again == package.sha256,
    }
