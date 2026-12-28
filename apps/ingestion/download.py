"""Find and download DWD archives with timeouts, limited retries and a size limit."""

import hashlib
import io
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

import httpx
from django.conf import settings
from django.utils import timezone

from apps.ingestion.errors import DownloadError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Download:
    url: str
    sha256: str
    size: int
    last_modified: datetime | None
    finished_at: datetime


def make_client():
    timeout = httpx.Timeout(settings.DOWNLOAD_TIMEOUT, connect=10)
    return httpx.Client(timeout=timeout, headers={"Accept-Encoding": "identity"})


def archive_name_pattern(station_id):
    return re.compile(rf"tageswerte_KL_{station_id}_[0-9]{{8}}_[0-9]{{8}}_hist\.zip")


def find_archive_url(client, station_id):
    """Look the archive up in the directory listing: its name contains the period covered."""
    listing = io.BytesIO()
    download(client, settings.DWD_BASE_URL, listing)
    text = listing.getvalue().decode("utf-8", errors="replace")
    names = sorted(set(archive_name_pattern(station_id).findall(text)))
    if not names:
        raise DownloadError(f"No archive for station {station_id} in {settings.DWD_BASE_URL}")
    if len(names) > 1:
        raise DownloadError(f"Several archives for station {station_id}, use --url: {names}")
    return urljoin(settings.DWD_BASE_URL, names[0])


def check_archive_url(url, station_id):
    """Keep other DWD products from becoming a version of this station's dataset."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise DownloadError(f"The source URL must use https: {url}")
    if not archive_name_pattern(station_id).fullmatch(parts.path.rsplit("/", 1)[-1]):
        raise DownloadError(f"Not a historical daily KL archive of station {station_id}: {url}")


def download(client, url, target):
    """Download url into a writable, seekable binary file. Retry only temporary problems."""
    attempts = settings.DOWNLOAD_ATTEMPTS
    for attempt in range(1, attempts + 1):
        try:
            return _download_once(client, url, target)
        except httpx.TransportError as error:
            problem = f"{type(error).__name__}: {error}"
        except _TemporaryStatus as error:
            problem = str(error)
        logger.warning(
            "download_retryable url=%s attempt=%d/%d problem=%r", url, attempt, attempts, problem
        )
        if attempt < attempts:
            time.sleep(2 ** (attempt - 1))
    raise DownloadError(f"Download failed after {attempts} attempts: {url} ({problem})")


class _TemporaryStatus(Exception):
    pass


def _download_once(client, url, target):
    target.seek(0)
    target.truncate()
    digest = hashlib.sha256()
    size = 0
    with client.stream("GET", url) as response:
        status = response.status_code
        if status == 429 or status >= 500:
            raise _TemporaryStatus(f"HTTP {status}")
        if status != 200:
            raise DownloadError(f"HTTP {status} for {url}")
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > settings.DOWNLOAD_MAX_BYTES:
                raise DownloadError(f"{url} is larger than {settings.DOWNLOAD_MAX_BYTES} bytes")
            digest.update(chunk)
            target.write(chunk)
        last_modified = _parse_http_date(response.headers.get("Last-Modified"))
    target.flush()
    return Download(url, digest.hexdigest(), size, last_modified, timezone.now())


def _parse_http_date(value):
    try:
        parsed = parsedate_to_datetime(value) if value else None
    except ValueError:
        return None
    return parsed if parsed and timezone.is_aware(parsed) else None
