"""Run roc-validator without network access.

The only remote document it needs is the official RO-Crate context, which the rocrate library
contains.
"""

from importlib.resources import files
from unittest import mock

import requests
from rocrate_validator import models, services
from rocrate_validator.utils.http import HttpRequester

CONTEXT_URL = "https://w3id.org/ro/crate/1.3/context"


def _get(self, url, **options):
    assert url == CONTEXT_URL, f"unexpected remote document: {url}"
    response = requests.Response()
    response.status_code = 200
    response.headers["Content-Type"] = "application/ld+json"
    response._content = files("rocrate").joinpath("data/ro-crate.jsonld").read_bytes()
    return response


def find_issues(folder, severity):
    """Return the violations of requirements of the given severity or a higher one."""
    with mock.patch.object(HttpRequester, "get", _get, create=True):
        result = services.validate(
            services.ValidationSettings(
                rocrate_uri=str(folder),
                profile_identifier="ro-crate-1.3",
                requirement_severity=models.Severity[severity],
                cache_path=folder.parent / "http-cache",
                offline=True,
            )
        )
    assert result.executed_checks
    return [
        f"{issue.severity.name} {issue.check.identifier}: {issue.message} [{issue.violatingEntity}]"
        for issue in result.get_issues()
    ]
