"""Load the quality rules and refuse a file that contains mistakes."""

import tomllib

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from apps.observations.variables import VARIABLES

SECTIONS = {
    "max_rejected_percent",
    "max_unreadable_percent",
    "ranges",
    "codes",
    "order",
    "unusual",
}


def load_rules():
    """Return the rules as a plain dict, which is also stored in the quality report."""
    path = settings.QUALITY_RULES_FILE
    try:
        with open(path, "rb") as file:
            rules = tomllib.load(file)
        _check(rules)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ImproperlyConfigured(
            f"Quality rules in {path}: {type(error).__name__}: {error}"
        ) from error
    return rules


def _check(rules):
    if set(rules) != SECTIONS:
        raise ValueError(f"sections differ from the expected ones: {set(rules) ^ SECTIONS}")
    for name in ("max_rejected_percent", "max_unreadable_percent"):
        if not 0 <= rules[name] <= 100:
            raise ValueError(f"{name} must be between 0 and 100")
    names = {*rules["ranges"], *rules["codes"], *rules["unusual"]["variables"]}
    for limits in rules["ranges"].values():
        if limits["min"] > limits["max"]:
            raise ValueError(f"min is greater than max: {limits}")
    for pair in rules["order"]:
        names |= {pair["lower"], pair["upper"]}
        if pair["severity"] not in ("error", "warning"):
            raise ValueError(f"unknown severity: {pair['severity']}")
    if rules["unusual"]["iqr_factor"] <= 0 or rules["unusual"]["min_values_per_month"] < 4:
        raise ValueError("[unusual] needs a positive iqr_factor and at least 4 values per month")
    unknown = names - {variable.field for variable in VARIABLES}
    if unknown:
        raise ValueError(f"unknown variables: {sorted(unknown)}")
