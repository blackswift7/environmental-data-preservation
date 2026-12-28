"""What a data quality check can find."""

from dataclasses import dataclass
from datetime import date

MISSING = "missing"
INVALID = "invalid"
UNUSUAL = "unusual"

ERROR = "error"
WARNING = "warning"
INFO = "info"


@dataclass(frozen=True)
class Rule:
    category: str
    severity: str
    description: str
    rejects: bool = False


RULES = {
    # The record cannot be stored; its source line is kept in the issue.
    "malformed_record": Rule(INVALID, ERROR, "Wrong number of fields or no end marker", True),
    "wrong_station": Rule(INVALID, ERROR, "Station identifier of another station", True),
    "invalid_date": Rule(INVALID, ERROR, "Not a calendar date", True),
    "duplicate_record": Rule(INVALID, WARNING, "Repeats an earlier, identical record", True),
    "conflicting_record": Rule(INVALID, ERROR, "Same date as a different record", True),
    # The value becomes NULL; its source text is kept in the issue.
    "unreadable_value": Rule(INVALID, ERROR, "Not a number of the expected form"),
    # The value is stored unchanged.
    "out_of_range": Rule(INVALID, ERROR, "Outside the possible range"),
    "unknown_code": Rule(INVALID, ERROR, "Code that DWD does not define"),
    "inconsistent_values": Rule(INVALID, ERROR, "Two values of one day contradict each other"),
    "precipitation_without_form": Rule(
        INVALID, WARNING, "Precipitation measured, but the form says there was none"
    ),
    "unusual_value": Rule(UNUSUAL, WARNING, "Possible, but rare for the month"),
    # There is no value.
    "missing_value": Rule(MISSING, WARNING, "The source marks the value as missing"),
    "not_yet_measured": Rule(MISSING, INFO, "Before the first value of this variable"),
    "absent_day": Rule(MISSING, WARNING, "The source has no record for the day"),
}


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str
    variable: str = ""
    date_from: date | None = None
    date_to: date | None = None
    line: int | None = None
    raw_value: str = ""
    severity_override: str = ""

    @property
    def category(self):
        return RULES[self.rule].category

    @property
    def severity(self):
        return self.severity_override or RULES[self.rule].severity

    @property
    def rejects(self):
        return RULES[self.rule].rejects
