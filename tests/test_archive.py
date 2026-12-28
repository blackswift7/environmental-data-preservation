import pytest
from dwd_archive import OBSERVATION_NAME, build_archive, observation_text

from apps.ingestion.archive import read_observation_file
from apps.ingestion.errors import ArchiveError


def read(tmp_path, content):
    path = tmp_path / "archive.zip"
    path.write_bytes(content)
    return read_observation_file(path)


def test_observation_file_is_found(tmp_path):
    assert read(tmp_path, build_archive()) == (OBSERVATION_NAME, observation_text())


@pytest.mark.parametrize(
    "name", ["../evil.txt", "/etc/evil.txt", "a/../../evil.txt", "..\\evil.txt", "C:evil.txt"]
)
def test_unsafe_paths_are_rejected(tmp_path, name):
    with pytest.raises(ArchiveError, match="Unsafe path"):
        read(tmp_path, build_archive(extra=[(name, b"x")]))
    assert [path.name for path in tmp_path.iterdir()] == ["archive.zip"]


def test_unpacked_size_is_limited(tmp_path, settings):
    settings.ARCHIVE_MAX_UNPACKED_BYTES = 1_000_000
    bomb = build_archive(extra=[("zeros.txt", bytes(1_000_001))])
    assert len(bomb) < 10_000
    with pytest.raises(ArchiveError, match="Unpacked size"):
        read(tmp_path, bomb)


def test_number_of_files_is_limited(tmp_path, settings):
    settings.ARCHIVE_MAX_FILES = 1
    with pytest.raises(ArchiveError, match="More than 1 files"):
        read(tmp_path, build_archive())


def test_archive_must_have_one_observation_file(tmp_path):
    second = OBSERVATION_NAME.replace("20200103", "20200104")
    with pytest.raises(ArchiveError, match="found 2"):
        read(tmp_path, build_archive(extra=[(second, b"x")]))


def test_truncated_archive_is_rejected(tmp_path):
    content = build_archive()
    with pytest.raises(ArchiveError):
        read(tmp_path, content[: len(content) // 2])


def test_every_flipped_data_byte_is_detected(tmp_path):
    """Damage in the compressed observation data must never pass unnoticed."""
    content = build_archive()
    start = 30 + len(OBSERVATION_NAME)  # length of the local file header
    for position in range(start, start + 100):
        damaged = bytearray(content)
        damaged[position] ^= 0xFF
        with pytest.raises(ArchiveError):
            read(tmp_path, bytes(damaged))
