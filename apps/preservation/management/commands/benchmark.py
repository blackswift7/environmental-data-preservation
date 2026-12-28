import hashlib
import json
import os
import platform
import random
import statistics
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, connections, transaction
from django.utils import timezone
from psycopg import sql

from apps.datasets.models import DatasetVersion
from apps.observations.models import ClimateObservation, WeatherStation
from apps.preservation import documents
from apps.preservation.errors import PackageError
from apps.preservation.package import MANIFEST, build_package, read_package, write_zip

DATABASE = "benchmark"
COPIES = 40
INDEXES = [
    ("CONSTRAINT", "unique_observation_per_day"),
    ("INDEX", "observation_station_date"),
]
MEASURED_YEAR = ("2000-01-01", "2000-12-31")


class Command(BaseCommand):
    help = "Measure inserting, querying, preserving and restoring a dataset version."

    def add_arguments(self, parser):
        parser.add_argument("--station", default="01420")
        parser.add_argument("--repeat", type=int, default=5)
        parser.add_argument("--damaged", type=int, default=1000, help="Packages with one wrong bit")
        parser.add_argument("--output", type=Path, help="Write the results to this JSON file")

    def handle(self, *args, station, repeat, damaged, output, **options):
        version = (
            DatasetVersion.objects.filter(dataset__identifier=f"dwd-daily-kl-{station}")
            .order_by("-number")
            .first()
        )
        if version is None:
            raise CommandError("Ingest this station first.")
        self.repeat = repeat
        name = f"{connection.settings_dict['NAME']}_benchmark"
        create_database(name)
        try:
            results = {
                "measured_at": timezone.now().isoformat(timespec="seconds"),
                "environment": describe_environment(),
                "dataset": {
                    "version": str(version),
                    "observations": version.observation_count,
                    "source_sha256": version.sha256,
                },
                "repetitions": repeat,
                "preservation": self.preservation(version),
                "damaged_packages": self.damaged_packages(version, damaged),
                "insert": self.insert(version),
                "query": self.query(version),
            }
        finally:
            connections[DATABASE].close()
            with connection.cursor() as cursor:
                cursor.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
                )
        text = json.dumps(results, indent=2)
        if output:
            output.write_text(text + "\n", encoding="utf-8")
        self.stdout.write(text)

    def measure(self, action, repeat=None):
        """Return statistics in milliseconds. action returns the seconds to count, or None."""
        times = []
        for _ in range(repeat or self.repeat):
            start = time.perf_counter()
            counted = action()
            times.append(1000 * (counted or time.perf_counter() - start))
        return {
            "median_ms": round(statistics.median(times), 2),
            "min_ms": round(min(times), 2),
            "max_ms": round(max(times), 2),
            "runs": len(times),
        }

    def preservation(self, version):
        self.stderr.write("Export, check and restore ...")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "package.zip"
            path.write_bytes(build_package(version, settings.DATA_DIR))
            package = read_package(path)

            def restore(compare):
                with transaction.atomic(using=DATABASE):
                    start = time.perf_counter()
                    restored = documents.load_documents(package.files, "raw/x.zip", DATABASE)
                    middle = time.perf_counter()
                    found = documents.build_documents(restored)
                    different = [name for name in found if found[name] != package.files[name]]
                    end = time.perf_counter()
                    transaction.set_rollback(True, using=DATABASE)
                if different:
                    raise CommandError(f"The restored data differs: {different}")
                return end - middle if compare else middle - start

            return {
                "package_bytes": path.stat().st_size,
                "unpacked_bytes": sum(map(len, package.files.values())),
                "export": self.measure(lambda: build_package(version, settings.DATA_DIR) and None),
                "check": self.measure(lambda: read_package(path) and None),
                "restore": self.measure(lambda: restore(compare=False)),
                "compare": self.measure(lambda: restore(compare=True)),
                "differences": 0,
            }

    def damaged_packages(self, version, count):
        self.stderr.write("Damaged packages ...")
        generator = random.Random(1)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "package.zip"
            content = build_package(version, settings.DATA_DIR)
            path.write_bytes(content)
            package = read_package(path)
            refused = harmless = undetected = 0
            for _ in range(count):
                damaged = bytearray(content)
                damaged[generator.randrange(len(content))] ^= 1 << generator.randrange(8)
                path.write_bytes(damaged)
                try:
                    found = read_package(path)
                except PackageError:
                    refused += 1
                else:
                    if found.files == package.files:
                        harmless += 1
                    else:
                        undetected += 1

            cases = {"unchanged": content, "second half missing": content[: len(content) // 2]}
            files = dict(package.files)
            del files[documents.OBSERVATIONS]
            cases["file removed"] = write_zip(files)
            cases["file added"] = write_zip(package.files | {"extra.txt": b"x"})
            changed = package.files[documents.OBSERVATIONS].replace(b"1", b"2", 1)
            cases["value changed"] = write_zip(package.files | {documents.OBSERVATIONS: changed})
            cases["value and manifest changed"] = write_zip(
                with_new_manifest(package.files | {documents.OBSERVATIONS: changed})
            )
            results = {}
            for name, data in cases.items():
                path.write_bytes(data)
                results[name] = {
                    "without_known_checksum": outcome(path),
                    "with_known_checksum": outcome(path, package.sha256),
                }
        return {
            "one_wrong_bit": {
                "packages": count,
                "refused": refused,
                "accepted_with_identical_content": harmless,
                "accepted_with_wrong_content": undetected,
            },
            "cases": results,
        }

    def insert(self, version):
        self.stderr.write("Row by row and bulk insert ...")
        fields = [field.name for field in ClimateObservation._meta.fields if field.name != "id"]
        fields = [name for name in fields if name not in ("version", "station")]
        rows = list(version.observations.values(*fields))
        target = documents.load_documents(documents.build_documents(version), "raw/x.zip", DATABASE)
        target.observations.all().delete()
        station = WeatherStation.objects.using(DATABASE).get()

        def run(store):
            objects = [ClimateObservation(version=target, station=station, **row) for row in rows]
            with transaction.atomic(using=DATABASE):
                start = time.perf_counter()
                store(objects)
                seconds = time.perf_counter() - start
                transaction.set_rollback(True, using=DATABASE)
            return seconds

        def one_by_one(objects):
            for item in objects:
                item.save(using=DATABASE, force_insert=True)

        def in_bulk(objects):
            ClimateObservation.objects.using(DATABASE).bulk_create(
                objects, batch_size=documents.BATCH_SIZE
            )

        return {
            "rows": len(rows),
            "row_by_row": self.measure(lambda: run(one_by_one)),
            "bulk": self.measure(lambda: run(in_bulk)),
        }

    def query(self, version):
        """Read one year of one version from a table with many versions."""
        self.stderr.write("Query with and without index ...")
        target = DatasetVersion.objects.using(DATABASE).get()
        station = WeatherStation.objects.using(DATABASE).get()
        ClimateObservation.objects.using(DATABASE).bulk_create(
            (
                ClimateObservation(
                    version=target,
                    station=station,
                    **{
                        name: value
                        for name, value in row.items()
                        if name not in ("id", "version_id", "station_id")
                    },
                )
                for row in version.observations.values()
            ),
            batch_size=documents.BATCH_SIZE,
        )
        columns = [
            field.column
            for field in ClimateObservation._meta.fields
            if field.column not in ("id", "version_id")
        ]
        cursor = connections[DATABASE].cursor()
        for number in range(2, COPIES + 1):
            other = DatasetVersion.objects.using(DATABASE).get(pk=target.pk)
            other.pk, other.number, other.sha256 = None, number, f"{number:064x}"
            other.save(using=DATABASE, force_insert=True)
            cursor.execute(
                f"INSERT INTO {ClimateObservation._meta.db_table} "
                f"(version_id, {', '.join(columns)}) SELECT %s, {', '.join(columns)} "
                f"FROM {ClimateObservation._meta.db_table} WHERE version_id = %s",
                [other.pk, target.pk],
            )
        table = ClimateObservation._meta.db_table
        cursor.execute(f"VACUUM ANALYZE {table}")

        expected = version.observations.filter(date__range=MEASURED_YEAR).count()

        def read():
            found = ClimateObservation.objects.using(DATABASE).filter(
                version=target, station=station, date__range=MEASURED_YEAR
            )
            if len(found.order_by("date").values_list("date", "temperature_mean")) != expected:
                raise CommandError("Unexpected number of rows")

        repeat = 20
        read()
        with_index = self.measure(read, repeat)
        for kind, name in INDEXES:
            cursor.execute(
                f"ALTER TABLE {table} DROP CONSTRAINT {name}"
                if kind == "CONSTRAINT"
                else f"DROP INDEX {name}"
            )
        read()
        return {
            "rows_in_table": COPIES * version.observation_count,
            "rows_read": expected,
            "with_index": with_index,
            "without_index": self.measure(read, repeat),
        }


def create_database(name):
    with connection.cursor() as cursor:
        cursor.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )
        cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    connections.databases[DATABASE] = connection.settings_dict | {"NAME": name}
    call_command("migrate", database=DATABASE, verbosity=0, interactive=False)


def with_new_manifest(files):
    lines = [
        f"{hashlib.sha256(content).hexdigest()}  {name}\n"
        for name, content in sorted(files.items())
        if name != MANIFEST
    ]
    return files | {MANIFEST: "".join(lines).encode()}


def outcome(path, sha256=None):
    try:
        read_package(path, sha256)
    except PackageError:
        return "refused"
    return "accepted"


def describe_environment():
    cpu = "unknown"
    info = Path("/proc/cpuinfo")
    if info.exists():
        names = [line for line in info.read_text().splitlines() if line.startswith("model name")]
        cpu = names[0].split(":")[1].strip() if names else platform.machine()
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    with connection.cursor() as cursor:
        cursor.execute("SHOW server_version")
        postgresql = cursor.fetchone()[0]
    return {
        "cpu": cpu,
        "cores": os.cpu_count(),
        "memory_gib": round(memory / 2**30, 1),
        "system": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "postgresql": postgresql,
    }
