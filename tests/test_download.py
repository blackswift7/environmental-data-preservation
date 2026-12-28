import hashlib
import io

import httpx
import pytest
from dwd_archive import ARCHIVE_NAME, ARCHIVE_URL, URL_DIRECTORY

from apps.ingestion.download import check_archive_url, download, find_archive_url
from apps.ingestion.errors import DownloadError


def client_with(*responses):
    """A client that gives these responses in turn and counts the requests."""
    remaining = list(responses)
    requests = []

    def handler(request):
        requests.append(request)
        response = remaining.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    client = httpx.Client(transport=httpx.MockTransport(handler))
    client.requests = requests
    return client


def test_download_records_checksum_size_and_date():
    client = client_with(
        httpx.Response(
            200, content=b"data", headers={"Last-Modified": "Wed, 17 Jun 2026 10:15:06 GMT"}
        )
    )
    target = io.BytesIO()
    result = download(client, ARCHIVE_URL, target)
    assert target.getvalue() == b"data"
    assert result.size == 4
    assert result.sha256 == hashlib.sha256(b"data").hexdigest()
    assert result.last_modified.isoformat() == "2026-06-17T10:15:06+00:00"


def test_invalid_last_modified_is_ignored():
    client = client_with(httpx.Response(200, content=b"x", headers={"Last-Modified": "unknown"}))
    assert download(client, ARCHIVE_URL, io.BytesIO()).last_modified is None


def test_temporary_problems_are_retried():
    client = client_with(
        httpx.Response(503), httpx.ConnectTimeout("slow"), httpx.Response(200, content=b"data")
    )
    target = io.BytesIO(b"left over from an earlier attempt")
    download(client, ARCHIVE_URL, target)
    assert target.getvalue() == b"data"
    assert len(client.requests) == 3


def test_retries_are_limited(settings):
    settings.DOWNLOAD_ATTEMPTS = 2
    client = client_with(*[httpx.Response(500) for _ in range(5)])
    with pytest.raises(DownloadError, match="2 attempts"):
        download(client, ARCHIVE_URL, io.BytesIO())
    assert len(client.requests) == 2


@pytest.mark.parametrize("status", [302, 403, 404])
def test_permanent_problems_are_not_retried(status):
    client = client_with(httpx.Response(status, headers={"Location": "https://example.org/"}))
    with pytest.raises(DownloadError, match=str(status)):
        download(client, ARCHIVE_URL, io.BytesIO())
    assert len(client.requests) == 1


def test_download_size_is_limited(settings):
    settings.DOWNLOAD_MAX_BYTES = 3
    with pytest.raises(DownloadError, match="larger than 3"):
        download(client_with(httpx.Response(200, content=b"data")), ARCHIVE_URL, io.BytesIO())


def test_archive_is_found_in_the_directory_listing():
    other = ARCHIVE_NAME.replace("01420", "01421")
    html = f'<a href="{other}">{other}</a> <a href="{ARCHIVE_NAME}">{ARCHIVE_NAME}</a>'
    assert find_archive_url(client_with(httpx.Response(200, text=html)), "01420") == ARCHIVE_URL


def test_station_without_archive_is_an_error():
    with pytest.raises(DownloadError, match="No archive for station 99999"):
        find_archive_url(client_with(httpx.Response(200, text="<html></html>")), "99999")


@pytest.mark.parametrize(
    "url",
    [
        ARCHIVE_URL.replace("https:", "http:"),
        ARCHIVE_URL.replace("01420", "01421"),
        URL_DIRECTORY + "tageswerte_KL_01420_akt.zip",
    ],
)
def test_other_urls_are_rejected(url):
    with pytest.raises(DownloadError):
        check_archive_url(url, "01420")
