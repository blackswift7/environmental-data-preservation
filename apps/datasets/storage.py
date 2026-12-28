"""Write-once files, named after their checksum."""

import hashlib
import tempfile
from pathlib import Path


class DamagedFileError(Exception):
    """A stored file does not match its checksum."""


def store(content, root, folder):
    """Store bytes as <folder>/<sha256>.zip below root and return (relative path, sha256).

    An existing file is never overwritten.
    """
    sha256 = hashlib.sha256(content).hexdigest()
    relative = Path(folder) / f"{sha256}.zip"
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".", delete=False) as file:
            partial = Path(file.name)
            try:
                file.write(content)
                file.close()
                partial.chmod(0o444)
                partial.replace(target)
            finally:
                partial.unlink(missing_ok=True)
    read(target, sha256)
    return relative.as_posix(), sha256


def read(path, sha256):
    """Return the content of a stored file after checking it."""
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != sha256:
        raise DamagedFileError(f"The stored file is damaged: {path}")
    return content
