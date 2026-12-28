"""Create and check preservation packages: ZIP files with an RO-Crate description."""

import hashlib
import io
import json
import re
import zipfile
import zlib
from dataclasses import dataclass

from django.conf import settings
from rocrate.model.contextentity import ContextEntity
from rocrate.rocrate import ROCrate

from apps.datasets.sources import dwd_kl
from apps.datasets.storage import DamagedFileError, read, store
from apps.ingestion.archive import check_members
from apps.ingestion.errors import ArchiveError
from apps.preservation import documents
from apps.preservation.errors import PackageError
from apps.preservation.models import PreservationPackage

FORMAT_VERSION = "1.0"
RO_CRATE_VERSION = "1.3"

CRATE = "ro-crate-metadata.json"
MANIFEST = "manifest-sha256.txt"
README = "README.md"
FORMAT = "package-format.txt"
RAW_FOLDER = "data/raw/"

# Name, media type and description of every file except the original archive.
DESCRIPTIONS = {
    documents.OBSERVATIONS: (
        "Processed daily observations",
        "text/csv",
        "One row per station and day. An empty value means that there is no usable value.",
    ),
    documents.STATIONS: (
        "Location history of the station",
        "text/csv",
        "One row per period, in WGS 84. An empty end date means that it is still valid.",
    ),
    documents.METADATA: (
        "Metadata and provenance",
        "application/ld+json",
        "The schema.org description that was stored when the archive was processed.",
    ),
    documents.DICTIONARY: (
        "Data dictionary",
        "application/json",
        "Meaning, unit and codes of each column, and how it was measured in each period.",
    ),
    documents.DICTIONARY_CSV: (
        "Data dictionary as a table",
        "text/csv",
        "Meaning, unit and codes of each column.",
    ),
    documents.QUALITY_REPORT: (
        "Data quality report",
        "application/json",
        "Summary of the automatic quality checks.",
    ),
    documents.QUALITY_ISSUES: (
        "Data quality issues",
        "text/csv",
        "One row for each value, record or period that the quality checks flagged.",
    ),
    documents.CONFIGURATION: (
        "Processing configuration",
        "application/json",
        "The quality rules and limits that were used.",
    ),
    documents.VERSION: (
        "Dataset version",
        "application/json",
        "Identity, source and checksums of this version.",
    ),
    README: ("Guide to this package", "text/markdown", "Introduction for people."),
    FORMAT: ("Package format", "text/plain", "Version of the layout of this package."),
    MANIFEST: (
        "Checksum manifest",
        "text/plain",
        "SHA-256 checksum of every other file, for use with sha256sum.",
    ),
}


@dataclass(frozen=True)
class Package:
    sha256: str
    files: dict[str, bytes]
    raw_name: str


def create_package(version):
    """Export a version and return (PreservationPackage, whether it is new).

    The same content always gives the same file, so exporting twice does not create a copy.
    """
    content = build_package(version, settings.DATA_DIR)
    path, sha256 = store(content, settings.DATA_DIR, "packages")
    return PreservationPackage.objects.get_or_create(
        sha256=sha256,
        defaults={
            "version": version,
            "file_size": len(content),
            "path": path,
            "format_version": FORMAT_VERSION,
        },
    )


def build_package(version, data_dir):
    """Return the package as bytes."""
    try:
        raw = read(data_dir / version.raw_path, version.sha256)
    except (OSError, DamagedFileError) as error:
        raise PackageError(f"The original archive cannot be packaged: {error}") from error
    raw_name = RAW_FOLDER + version.file_name
    files = {raw_name: raw} | documents.build_documents(version)
    files[README] = _readme(version, raw_name).encode()
    files[FORMAT] = f"{FORMAT_VERSION}\n".encode()
    files[CRATE] = _describe(version, files, raw_name)
    files[MANIFEST] = "".join(
        f"{hashlib.sha256(content).hexdigest()}  {name}\n"
        for name, content in sorted(files.items())
    ).encode()
    return write_zip(files)


def write_zip(files):
    """Return a ZIP that depends only on names and contents, not on the current time."""
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, content in sorted(files.items()):
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, content)
    return output.getvalue()


def read_package(path, expected_sha256=None):
    """Check a package completely and return its files. Nothing is written to disk.

    Without expected_sha256, the check shows that the package is consistent, but not that it is
    the one that was exported: whoever changes a file can also write a new manifest.
    """
    try:
        content = path.read_bytes()
    except OSError as error:
        raise PackageError(f"The package cannot be read: {error}") from error
    sha256 = hashlib.sha256(content).hexdigest()
    if expected_sha256 and sha256 != expected_sha256.lower():
        raise PackageError(f"The package has checksum {sha256}, expected {expected_sha256}")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            check_members(archive.infolist())
            files = {name: archive.read(name) for name in archive.namelist()}
    except ArchiveError as error:
        raise PackageError(str(error)) from error
    # A damaged ZIP can fail in many ways, for example with a wrong length or offset.
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, ValueError, RuntimeError) as error:
        raise PackageError(f"Not a readable package: {error}") from error
    _check_manifest(files)
    _check_format(files)
    return Package(sha256, files, _check_content(files))


def _check_manifest(files):
    if MANIFEST not in files:
        raise PackageError(f"{MANIFEST} is missing")
    expected = {}
    for line in files[MANIFEST].decode(errors="replace").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match or match[2] in expected:
            raise PackageError(f"Invalid line in {MANIFEST}: {line[:200]!r}")
        expected[match[2]] = match[1]
    present = files.keys() - {MANIFEST}
    if missing := sorted(expected.keys() - present):
        raise PackageError(f"Files are missing: {', '.join(missing)}")
    if extra := sorted(present - expected.keys()):
        raise PackageError(f"Files are not in the manifest: {', '.join(extra)}")
    for name, checksum in expected.items():
        if hashlib.sha256(files[name]).hexdigest() != checksum:
            raise PackageError(f"Wrong checksum: {name}")


def _check_format(files):
    found = files.get(FORMAT, b"").decode(errors="replace").strip()
    if found != FORMAT_VERSION:
        raise PackageError(
            f"Package format {found[:20]!r} is not supported, only {FORMAT_VERSION!r}"
        )


def _check_content(files):
    """Check that the parts belong together and return the name of the original archive."""
    if missing := sorted((DESCRIPTIONS.keys() | {CRATE}) - files.keys()):
        raise PackageError(f"Files are missing: {', '.join(missing)}")
    try:
        crate = json.loads(files[CRATE])
        described = {item["@id"] for item in crate["@graph"]}
        version = json.loads(files[documents.VERSION])["version"]
        raw_name = RAW_FOLDER + version["file_name"]
        raw_sha256 = version["sha256"]
    except (ValueError, KeyError, TypeError) as error:
        raise PackageError(f"Invalid metadata in the package: {error!r}") from error
    if undescribed := sorted(files.keys() - described):
        raise PackageError(f"Files are not described in {CRATE}: {', '.join(undescribed)}")
    if hashlib.sha256(files.get(raw_name, b"")).hexdigest() != raw_sha256:
        raise PackageError("The original archive does not belong to this dataset version")
    return raw_name


def _describe(version, files, raw_name):
    """Return the RO-Crate metadata file.

    It repeats the stored metadata of the version, with the files of the package in place of the
    identifiers that are only valid inside that document.
    """
    crate = ROCrate(version=RO_CRATE_VERSION)
    entities = {item["@id"]: dict(item) for item in version.metadata.jsonld["@graph"]}
    renamed = {
        "#dataset": "./",
        "#quality-report": documents.QUALITY_REPORT,
        version.source_url: raw_name,
    }
    # The actions work on files here, not on the dataset as a whole.
    entities["#transformation"]["result"] = {"@id": documents.OBSERVATIONS}
    entities["#quality-control"]["object"] = {"@id": documents.OBSERVATIONS}
    entities = {renamed.get(name, name): _rename(item, renamed) for name, item in entities.items()}

    root = entities.pop("./")
    published = root.pop("dateCreated")
    # The date of the processing. The time of the export would make every package different.
    root["datePublished"] = published
    entities["#identifier"] = {
        "@type": "PropertyValue",
        "name": "Identifier in the software that made this package",
        "value": root["identifier"],
    }
    root["identifier"] = {"@id": "#identifier"}
    root["mainEntity"] = {"@id": documents.OBSERVATIONS}
    root["mentions"] = [
        {"@id": name} for name, item in entities.items() if item["@type"].endswith("Action")
    ]
    crate.root_dataset._jsonld.update(_properties(root))

    collection = root["isPartOf"]["@id"]
    # RO-Crate requires every Dataset entity to be a part of the package, which this is not.
    entities[collection]["@type"] = "CreativeWork"
    raw = _properties(entities.pop(raw_name)) | {"isPartOf": {"@id": collection}}
    del raw["license"]  # The license of the package applies unless a file states another one.
    crate.add_file(io.BytesIO(files[raw_name]), raw_name, properties=raw)
    for name, (title, media_type, description) in DESCRIPTIONS.items():
        details = _properties(entities.pop(name, {})) | {
            "name": title,
            "description": description,
            "encodingFormat": media_type,
        }
        if name in files:
            details["contentSize"] = str(len(files[name]))
            details["sha256"] = hashlib.sha256(files[name]).hexdigest()
        crate.add_file(io.BytesIO(files.get(name, b"")), name, properties=details)
    for name, item in entities.items():
        crate.add(ContextEntity(crate, name, properties={"@type": item["@type"]} | item))
    graph = crate.metadata.generate()
    return (json.dumps(graph, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _rename(value, names):
    if isinstance(value, dict):
        return {
            key: names.get(item, item) if key == "@id" else _rename(item, names)
            for key, item in value.items()
        }
    if isinstance(value, list):
        items = [_rename(item, names) for item in value]
        return items[0] if len(items) == 1 else items  # as RO-Crate 1.3 recommends
    return value


def _properties(entity):
    return {key: value for key, value in entity.items() if key not in ("@id", "@type")}


def _readme(version, raw_name):
    source = dwd_kl()
    names = {raw_name: "Original archive, unchanged"} | {
        name: title for name, (title, *_) in DESCRIPTIONS.items()
    }
    names[CRATE] = f"Description of this package (RO-Crate {RO_CRATE_VERSION})"
    contents = "\n".join(f"| `{name}` | {title} |" for name, title in sorted(names.items()))
    return f"""# {version.dataset.title}, version {version.number}

This package holds one version of a dataset together with everything needed to understand and
restore it. It was made by an independent educational project that is not affiliated with
{source["provider"]["name"]}.

**{source["attribution"]["text"]}**, license: {source["license"]["name"]},
<{source["license"]["url"]}>. Values were not corrected; the file format was converted.

| File | Content |
|---|---|
{contents}

Check the files on Linux or macOS with `sha256sum -c {MANIFEST}`. The checksums show accidental
damage. To be sure that nobody replaced the package, compare its own SHA-256 checksum with one
that you received separately.

Values in `{documents.OBSERVATIONS}` are empty when there is no usable value. Units and codes are
in `{documents.DICTIONARY_CSV}`. Every station has several entries in `{documents.STATIONS}` when
it was moved.
"""
