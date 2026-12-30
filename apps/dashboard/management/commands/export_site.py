import re
import shutil
from email.message import Message
from html import escape, unescape
from pathlib import Path
from urllib.parse import parse_qsl, urldefrag, urljoin, urlsplit

from django.core.management.base import BaseCommand, CommandError
from django.test import Client

HOST = "http://localhost"
STATIC = "/static/"
LINK = re.compile(r'(\s(?:href|src|value)=")([^"]*)(")')


class Command(BaseCommand):
    help = "Write the web interface as plain files, for a host without Python and a database."

    def add_arguments(self, parser):
        parser.add_argument("folder", type=Path, help="New folder for the files")
        parser.add_argument("--url", required=True, help="Address where the site will be published")

    def handle(self, *args, folder, url, **options):
        if folder.exists():
            raise CommandError(f"{folder} exists already.")
        responses = crawl()
        names = {address: file_name(address, found) for address, (found, _) in responses.items()}
        shutil.copytree(Path(__file__).resolve().parents[2] / "static", folder / "static")
        for address, (response, content) in responses.items():
            path = folder / names[address].lstrip("/")
            if names[address].endswith("/"):
                path /= "index.html"
            path.parent.mkdir(parents=True, exist_ok=True)
            if is_page(response):
                content = rewrite(content.decode(), address, names, url.rstrip("/")).encode()
            path.write_bytes(content)
        self.stdout.write(f"{len(responses)} pages and files written to {folder}")


def crawl():
    """Return the response for every address that can be reached from the overview."""
    client = Client(SERVER_NAME="localhost")
    responses, waiting = {}, ["/"]
    while waiting:
        address = waiting.pop()
        if address in responses:
            continue
        # The templates leave out what needs a server when static_site is set.
        response = client.get(address, static_site=True)
        if response.status_code != 200:
            raise CommandError(f"{address} answered with status {response.status_code}")
        responses[address] = (response, response.getvalue())
        if is_page(response):
            for match in LINK.finditer(response.getvalue().decode()):
                target = resolve(address, unescape(match[2]))
                if target and not target.startswith(STATIC):
                    waiting.append(urldefrag(target).url)
    return responses


def is_page(response):
    return response["Content-Type"].startswith("text/html")


def resolve(address, link):
    """Return the address a link leads to in this application, or None if it leads elsewhere."""
    if link.startswith(HOST + "/"):
        return link.removeprefix(HOST)
    if link.startswith("?#"):  # the same page without its query
        return urlsplit(address).path + link[1:]
    if link.startswith(("/", "?")):
        return urljoin(address, link)
    return None


def file_name(address, response):
    """Return the path in the exported site. A plain file host ignores queries."""
    parts = urlsplit(address)
    if parts.query:
        return f"{parts.path}{'-'.join(value for _, value in parse_qsl(parts.query))}/"
    if parts.path.startswith("/api/packages/"):
        header = Message()
        header["Content-Disposition"] = response["Content-Disposition"]
        return f"/packages/{header.get_filename()}"
    return parts.path


def rewrite(page, address, names, url):
    def replace(match):
        target = resolve(address, unescape(match[2]))
        if target is None:
            return match[0]
        target, fragment = urldefrag(target)
        name = target if target.startswith(STATIC) else names[target]
        # Links for machines are absolute, all others work at any address with the same path.
        start = url if match[2].startswith(HOST) else urlsplit(url).path
        return match[1] + escape(start + name + (f"#{fragment}" if fragment else "")) + match[3]

    return LINK.sub(replace, page)
