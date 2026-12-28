"""Check a downloaded ZIP and read files from it. Nothing is ever extracted to disk."""

import re
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import PurePosixPath

from django.conf import settings

from apps.ingestion.errors import ArchiveError

OBSERVATION_FILE = re.compile(r"produkt_klima_tag_[0-9]{8}_[0-9]{8}_[0-9]{5}\.txt")
GEOGRAPHY_FILE = re.compile(r"Metadaten_Geographie_[0-9]{5}\.txt")
PARAMETER_FILE = re.compile(r"Metadaten_Parameter_klima_tag_[0-9]{5}\.txt")
SUPPORTED_COMPRESSION = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}


@dataclass(frozen=True)
class ArchiveContents:
    observation_file_name: str
    observations: bytes
    geography: bytes
    parameters: bytes


def read_archive(path):
    """Return the files that are needed, after checking the whole archive."""
    try:
        with zipfile.ZipFile(path) as archive:
            check_members(archive.infolist())
            corrupt = archive.testzip()
            if corrupt:
                raise ArchiveError(f"Checksum error inside the archive: {corrupt}")
            observation_name = _find_one(archive, OBSERVATION_FILE, "observation")
            geography_name = _find_one(archive, GEOGRAPHY_FILE, "geography")
            parameter_name = _find_one(archive, PARAMETER_FILE, "parameter")
            return ArchiveContents(
                observation_name,
                archive.read(observation_name),
                archive.read(geography_name),
                archive.read(parameter_name),
            )
    except (zipfile.BadZipFile, zlib.error, EOFError) as error:
        raise ArchiveError(f"Not a readable ZIP archive: {error}") from error


def _find_one(archive, pattern, label):
    names = [name for name in archive.namelist() if pattern.fullmatch(name)]
    if len(names) != 1:
        raise ArchiveError(f"Expected one {label} file, found {len(names)}")
    return names[0]


def check_members(members):
    """Raise ArchiveError if a ZIP archive is too large or has unsafe or duplicate names."""
    if len(members) > settings.ARCHIVE_MAX_FILES:
        raise ArchiveError(f"More than {settings.ARCHIVE_MAX_FILES} files in the archive")
    # zipfile never returns more than the declared size, so this limit also holds on reading.
    # It applies to the total: real DWD metadata files alone compress about 40:1.
    if sum(member.file_size for member in members) > settings.ARCHIVE_MAX_UNPACKED_BYTES:
        raise ArchiveError(f"Unpacked size over {settings.ARCHIVE_MAX_UNPACKED_BYTES} bytes")
    if len({member.filename for member in members}) != len(members):
        raise ArchiveError("Duplicate file names in the archive")
    for member in members:
        # Not needed for reading in memory, but the raw archive will be passed on to others.
        path = PurePosixPath(member.filename)
        if path.is_absolute() or ".." in path.parts or re.search(r"[\\:]", member.filename):
            raise ArchiveError(f"Unsafe path in the archive: {member.filename!r}")
        if member.flag_bits & 0x1:
            raise ArchiveError(f"Encrypted file in the archive: {member.filename!r}")
        if member.compress_type not in SUPPORTED_COMPRESSION:
            raise ArchiveError(f"Unsupported compression: {member.filename!r}")
