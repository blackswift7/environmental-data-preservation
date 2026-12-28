"""Typed links for machines, following Level 1 of https://signposting.org/FAIR/.

A "cite-as" link needs a persistent identifier. This project has none, so the link is missing
and the profile is only followed in part. See docs/signposting.md.
"""

from dataclasses import dataclass

from django.urls import reverse

LICENSE = "https://spdx.org/licenses/CC-BY-4.0"
SCHEMA_ORG = "https://schema.org/"


@dataclass(frozen=True)
class Link:
    href: str
    rel: str
    type: str = ""
    profile: str = ""


def landing_page_links(request, version):
    """Return the links of the page that describes a version."""

    def url(name):
        return request.build_absolute_uri(
            reverse("dashboard:file", args=[version.dataset.identifier, version.number, name])
        )

    links = [
        Link("https://schema.org/Dataset", "type"),
        Link("https://schema.org/AboutPage", "type"),
        Link(LICENSE, "license"),
        Link(url("metadata.jsonld"), "describedby", "application/ld+json", SCHEMA_ORG),
        Link(url("data-dictionary.csv"), "describedby", "text/csv"),
        Link(url("observations.csv"), "item", "text/csv"),
    ]
    for package in version.packages.all():
        path = reverse("api:package-download", args=[package.pk])
        links.append(
            Link(
                request.build_absolute_uri(path),
                "item",
                "application/zip",
                "https://w3id.org/ro/crate/1.3",
            )
        )
    return links


def landing_page_url(request, version):
    path = reverse("dashboard:dataset", args=[version.dataset.identifier, version.number])
    return request.build_absolute_uri(path)


def content_header(request, version):
    """Return the Link header of a data file: it belongs to the landing page."""
    return header([Link(landing_page_url(request, version), "collection", "text/html")])


def metadata_header(request, version):
    """Return the Link header of a metadata file: it describes the landing page."""
    return header([Link(landing_page_url(request, version), "describes", "text/html")])


def header(links):
    """Format links as an HTTP Link header (RFC 8288)."""
    return ", ".join(
        f'<{link.href}>; rel="{link.rel}"'
        + (f'; type="{link.type}"' if link.type else "")
        + (f'; profile="{link.profile}"' if link.profile else "")
        for link in links
    )
