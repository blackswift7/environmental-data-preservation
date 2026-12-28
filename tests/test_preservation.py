import hashlib
import json
import random
import zipfile
from io import BytesIO, StringIO

import httpx
import pytest
from crate_validator import find_issues
from django.core.management import CommandError, call_command
from django.db import connections
from dwd_archive import ARCHIVE_URL, build_archive, make_rows, observation_text

from apps.datasets.models import DatasetVersion
from apps.ingestion.services import ingest_station
from apps.observations.models import ClimateObservation, StationLocation
from apps.preservation import documents, restore
from apps.preservation.errors import PackageError, PreservationError, RestoreError
from apps.preservation.models import PreservationPackage, RestoreRun
from apps.preservation.package import (
    CRATE,
    FORMAT,
    MANIFEST,
    build_package,
    create_package,
    read_package,
    write_zip,
)
from apps.preservation.restore import TARGET, prepare_target, restore_package

pytestmark = pytest.mark.django_db(databases=["default", TARGET])


@pytest.fixture
def version():
    """A small version with missing, impossible and unreadable values and a rejected record."""
    rows = make_rows(40)
    rows[3] = rows[3].replace("1012.10", "-999")
    rows[5] = rows[5].replace("1012.10", "9999")
    rows[7] = rows[7].replace("1012.10", 'x"y,z')
    content = build_archive(observation_text(rows))
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=content))
    with httpx.Client(transport=transport) as client:
        return ingest_station("01420", url=ARCHIVE_URL, client=client).version


@pytest.fixture(autouse=True)
def tolerant_rules(settings, tmp_path):
    text = settings.QUALITY_RULES_FILE.read_text()
    settings.QUALITY_RULES_FILE = tmp_path / "rules.toml"
    settings.QUALITY_RULES_FILE.write_text(text.replace("percent = 1.0 ", "percent = 10.0 "))
    settings.RESTORE_DATA_DIR = tmp_path / "restored"


@pytest.fixture
def path(version, settings):
    package, _ = create_package(version)
    return settings.DATA_DIR / package.path


def unpack(path):
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def repack(tmp_path, files, new_manifest=True):
    if new_manifest:
        files[MANIFEST] = "".join(
            f"{hashlib.sha256(content).hexdigest()}  {name}\n"
            for name, content in files.items()
            if name != MANIFEST
        ).encode()
    path = tmp_path / "changed.zip"
    path.write_bytes(write_zip(files))
    return path


def test_package_contains_everything(path, version):
    files = unpack(path)
    assert set(files) == {
        CRATE,
        "README.md",
        MANIFEST,
        FORMAT,
        f"data/raw/{version.file_name}",
        "data/observations.csv",
        "data/stations.csv",
        "metadata/data-dictionary.csv",
        "metadata/data-dictionary.json",
        "metadata/metadata.json",
        "metadata/processing-configuration.json",
        "metadata/quality-issues.csv",
        "metadata/quality-report.json",
        "metadata/version.json",
    }
    assert hashlib.sha256(files[f"data/raw/{version.file_name}"]).hexdigest() == version.sha256
    assert b"Quelle: Deutscher Wetterdienst" in files["README.md"]


def test_same_content_gives_the_same_package_and_only_one_entry(version):
    first, created = create_package(version)
    again, created_again = create_package(version)
    assert (created, created_again) == (True, False)
    assert first == again
    assert PreservationPackage.objects.count() == 1


def test_stored_package_is_read_only_and_damage_is_noticed(path, version):
    assert path.stat().st_mode & 0o222 == 0
    path.chmod(0o644)
    path.write_bytes(b"damaged")
    with pytest.raises(Exception, match="damaged"):
        create_package(version)
    assert path.read_bytes() == b"damaged"


def test_missing_original_archive_stops_the_export(version, settings):
    (settings.DATA_DIR / version.raw_path).unlink()
    with pytest.raises(PackageError, match="original archive"):
        create_package(version)


def test_crate_describes_relations_and_uses_relative_paths(path, version):
    crate = json.loads(unpack(path)[CRATE])
    entities = {item["@id"]: item for item in crate["@graph"]}
    root = entities["./"]
    raw = f"data/raw/{version.file_name}"
    assert entities[CRATE]["conformsTo"]["@id"] == "https://w3id.org/ro/crate/1.3"
    assert root["license"]["@id"] == "https://creativecommons.org/licenses/by/4.0/"
    assert root["isBasedOn"]["@id"] == raw
    parts = {part["@id"] for part in root["hasPart"]}
    assert parts == set(unpack(path)) - {CRATE}
    conversion = entities["#transformation"]
    assert conversion["object"]["@id"] == raw
    assert conversion["result"]["@id"] == "data/observations.csv"
    assert entities[conversion["instrument"]["@id"]]["@type"] == "SoftwareApplication"
    for part in parts:
        assert not part.startswith(("/", "http", ".."))
    text = json.dumps(crate)
    assert '"#dataset"' not in text and '"#quality-report"' not in text


def test_crate_passes_the_validator(path, tmp_path):
    folder = tmp_path / "crate"
    for name, content in unpack(path).items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    issues = find_issues(folder, "RECOMMENDED")
    assert [issue for issue in issues if issue.startswith("REQUIRED")] == []
    # Recommendations that are not followed; docs/preservation.md gives the reasons.
    assert {issue.split(":")[0].split("_")[-1] for issue in issues} == {
        "56.1",  # publisher
        "64.1",  # size of the manifest inside the manifest
        "88.1",  # places with a Geometry instead of GeoCoordinates
        "89.0",  # ROR identifier of the provider
        "90.1",  # contact point of the provider
    }


def test_restoration_is_equivalent(path, version, settings):
    run = restore_package(path)
    report = run.report
    assert run.status == RestoreRun.Status.SUCCEEDED
    assert run.package.version == version
    assert report["observations"] == {
        "original": 40,
        "restored": 40,
        "missing": 0,
        "added": 0,
        "changed": 0,
    }
    assert set(report["documents"].values()) == {True}
    assert report["same_as_original_database"] is True
    assert report["same_package_when_exported_again"] is True
    restored = DatasetVersion.objects.using(TARGET).get()
    assert documents.build_documents(restored) == documents.build_documents(version)
    assert (settings.RESTORE_DATA_DIR / restored.raw_path).read_bytes() == (
        settings.DATA_DIR / version.raw_path
    ).read_bytes()
    issues = restored.validation_issues
    assert issues.filter(raw_value='x"y,z').exists()
    assert issues.count() == version.validation_issues.count()


def test_restoration_works_without_the_original_and_without_network(path, tmp_path, monkeypatch):
    package = tmp_path / "copy.zip"
    package.write_bytes(path.read_bytes())
    for model in [PreservationPackage, ClimateObservation, StationLocation]:
        model.objects.all().delete()
    monkeypatch.setattr("socket.getaddrinfo", lambda *args, **kwargs: pytest.fail("network"))
    DatasetVersion.objects.update(sha256="0" * 64)
    run = restore_package(package)
    assert run.package is None
    assert run.report["same_as_original_database"] is None
    assert run.report["same_package_when_exported_again"] is True


def test_original_database_is_not_changed(path, version):
    before = documents.build_documents(version)
    restore_package(path)
    version.refresh_from_db()
    assert documents.build_documents(version) == before
    assert DatasetVersion.objects.count() == 1


def test_second_restoration_is_refused_and_recorded(path):
    restore_package(path)
    with pytest.raises(RestoreError, match="already"):
        restore_package(path)
    assert DatasetVersion.objects.using(TARGET).count() == 1
    assert list(RestoreRun.objects.values_list("status", flat=True)) == ["failed", "succeeded"]


def assert_refused(path, message, **options):
    with pytest.raises(PreservationError, match=message):
        restore_package(path, **options)
    run = RestoreRun.objects.latest("pk")
    assert run.status == RestoreRun.Status.FAILED and run.error
    assert not DatasetVersion.objects.using(TARGET).exists()


def test_damaged_files_are_refused(path, tmp_path):
    content = path.read_bytes()
    broken = tmp_path / "broken.zip"
    for damaged in (content[:-100], content[: len(content) // 2], b"", b"not a zip"):
        broken.write_bytes(damaged)
        assert_refused(broken, "Not a readable package")
    assert_refused(tmp_path / "absent.zip", "cannot be read")


def test_every_flipped_bit_is_noticed_or_harmless(path, tmp_path):
    """Some ZIP header fields have no influence on the content, such as the file times."""
    content = path.read_bytes()
    checksum = hashlib.sha256(content).hexdigest()
    files = read_package(path).files
    broken = tmp_path / "broken.zip"
    generator = random.Random(1)
    for _ in range(150):
        damaged = bytearray(content)
        damaged[generator.randrange(len(content))] ^= 1 << generator.randrange(8)
        broken.write_bytes(damaged)
        with pytest.raises(PackageError, match="checksum"):
            read_package(broken, checksum)
        try:
            assert read_package(broken).files == files
        except PackageError:
            pass


@pytest.mark.parametrize(
    ("name", "change", "message"),
    [
        ("data/observations.csv", None, "Files are missing: data/observations.csv"),
        (CRATE, None, "Files are missing: ro-crate-metadata.json"),
        (MANIFEST, None, "manifest-sha256.txt is missing"),
        ("data/observations.csv", b"x", "Wrong checksum: data/observations.csv"),
        ("extra.txt", b"x", "not in the manifest: extra.txt"),
        (MANIFEST, b"nonsense\n", "Invalid line"),
        ("../evil.txt", b"x", "Unsafe path"),
        ("/etc/evil", b"x", "Unsafe path"),
    ],
)
def test_changed_package_is_refused(path, tmp_path, name, change, message):
    files = unpack(path)
    if change is None:
        del files[name]
    else:
        files[name] = change
    assert_refused(repack(tmp_path, files, new_manifest=False), message)


@pytest.mark.parametrize(
    ("name", "change", "message"),
    [
        (FORMAT, b"9.0\n", "format '9.0' is not supported"),
        (CRATE, b"{", "Invalid metadata"),
        (CRATE, b'{"@graph": []}', "not described"),
        ("metadata/version.json", b"[]", "Invalid metadata"),
        ("metadata/quality-report.json", b"{}", "could not be restored"),
        ("data/observations.csv", b"station_id,date\n01420,nonsense\n", "could not be restored"),
        ("data/observations.csv", b"\xff\xfe", "could not be restored"),
    ],
)
def test_wrong_content_with_a_correct_manifest_is_refused(path, tmp_path, name, change, message):
    files = unpack(path)
    files[name] = change
    assert_refused(repack(tmp_path, files), message)


def test_replaced_package_is_only_noticed_with_a_known_checksum(path, tmp_path):
    """The manifest shows integrity, not authenticity."""
    files = unpack(path)
    files["data/observations.csv"] = files["data/observations.csv"].replace(b"1012.10", b"1000.00")
    changed = repack(tmp_path, files)
    read_package(changed)
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    assert_refused(changed, "expected", expected_sha256=checksum)


def test_failure_in_the_middle_leaves_no_rows(path, monkeypatch):
    monkeypatch.setattr(
        restore, "_compare", lambda package, version: (_ for _ in ()).throw(RestoreError("no"))
    )
    assert_refused(path, "no")
    assert not ClimateObservation.objects.using(TARGET).exists()


def test_comparison_finds_missing_added_and_changed_rows():
    before = b"station_id,date,value\n1,a,1\n1,b,2\n1,c,\n"
    after = b"station_id,date,value\n1,b,3\n1,c,\n1,d,4\n"
    assert documents.compare_observations(before, after) == {
        "original": 3,
        "restored": 3,
        "missing": 1,
        "added": 1,
        "changed": 1,
    }


def test_altered_database_row_is_detected(path, monkeypatch):
    load = documents.load_documents

    def load_and_alter(files, raw_path, using):
        version = load(files, raw_path, using)
        version.observations.filter(date="2020-01-05").update(pressure=None)
        return version

    monkeypatch.setattr(documents, "load_documents", load_and_alter)
    assert_refused(path, "'changed': 1")


def test_main_database_is_never_the_target(settings, monkeypatch):
    name = connections["default"].settings_dict["NAME"]
    monkeypatch.setitem(connections[TARGET].settings_dict, "NAME", name)
    with pytest.raises(RestoreError, match="must not be the main database"):
        prepare_target(reset=True)


def test_commands(path, version):
    def run(*args, **options):
        output = StringIO()
        call_command(*args, stdout=output, **options)
        return output.getvalue()

    assert "Already exists" in run("create_package", station="01420")
    assert "14 files" in run("restore_package", path, check_only=True)
    with pytest.raises(CommandError, match="Ingest it first"):
        run("create_package", station="99999")
    with pytest.raises(CommandError, match="expected"):
        run("restore_package", path, check_only=True, sha256="0" * 64)


def test_zip_is_deterministic():
    assert write_zip({"b": b"1", "a": b"2"}) == write_zip({"a": b"2", "b": b"1"})
    assert zipfile.ZipFile(BytesIO(write_zip({"b": b"1", "a": b"2"}))).namelist() == ["a", "b"]


def test_build_package_does_not_write(version, settings):
    before = sorted(settings.DATA_DIR.rglob("*"))
    build_package(version, settings.DATA_DIR)
    assert sorted(settings.DATA_DIR.rglob("*")) == before


@pytest.fixture
def other_target(monkeypatch):
    """Point the target to a database that does not exist yet."""
    connection = connections[TARGET]
    connection.close()
    name = f"{connections['default'].settings_dict['NAME']}_target"
    monkeypatch.setitem(connection.settings_dict, "NAME", name)
    yield name
    connection.close()
    with connections["default"].cursor() as cursor:
        cursor.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.mark.django_db(databases=["default", TARGET], transaction=True)
def test_target_is_created_and_emptied_on_request(version, settings, other_target):
    package, _ = create_package(version)
    path = settings.DATA_DIR / package.path
    prepare_target()
    assert restore_package(path).target_database == other_target
    prepare_target()
    with pytest.raises(RestoreError, match="already"):
        restore_package(path)
    prepare_target(reset=True)
    assert restore_package(path).restored_count == 40
    assert version.observations.count() == 40


@pytest.mark.django_db(databases=["default", TARGET], transaction=True)
def test_benchmark(version, tmp_path, monkeypatch, other_target):
    module = "apps.preservation.management.commands.benchmark"
    monkeypatch.setattr(f"{module}.COPIES", 2)
    # pytest-django only allows databases that are known before the test starts.
    monkeypatch.setattr(f"{module}.DATABASE", TARGET)
    monkeypatch.setattr(f"{module}.create_database", lambda name: prepare_target(reset=True))
    output = tmp_path / "results.json"
    call_command("benchmark", repeat=1, damaged=20, output=output, stdout=StringIO())
    results = json.loads(output.read_text())
    assert results["query"]["rows_in_table"] == 80
    assert results["damaged_packages"]["one_wrong_bit"]["accepted_with_wrong_content"] == 0
    changed = results["damaged_packages"]["cases"]["value and manifest changed"]
    assert changed == {"without_known_checksum": "accepted", "with_known_checksum": "refused"}
    assert version.observations.count() == 40
