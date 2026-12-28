"""Summarize findings as a machine-readable report and as text."""

from collections import Counter

from apps.observations.variables import VARIABLES
from apps.validation.checks import first_date
from apps.validation.findings import ERROR, RULES, WARNING

REPORT_FORMAT = 1


def build_report(parsed, findings, rules, seconds):
    """Return the report as a JSON-serializable dict. docs/data-quality.md defines each number."""
    records = parsed.records
    accepted_dates = {record["date"] for record in records}
    flagged = set()
    for finding in findings:
        if not finding.rejects and finding.severity in (ERROR, WARNING) and finding.variable:
            flagged |= _dates_between(finding, accepted_dates)
    by_rule = Counter(finding.rule for finding in findings)
    return {
        "report_format": REPORT_FORMAT,
        "period": {
            "first_day": records[0]["date"].isoformat(),
            "last_day": records[-1]["date"].isoformat(),
            "calendar_days": (records[-1]["date"] - records[0]["date"]).days + 1,
            "absent_days": _absent_days(records),
        },
        "records": {
            "input": parsed.input_count,
            "accepted": len(records),
            "rejected": parsed.input_count - len(records),
            "with_warnings": len(flagged),
            "duplicates": parsed.duplicate_count,
        },
        "variables": {variable.field: _describe(variable, parsed) for variable in VARIABLES},
        "issues": {
            "total": len(findings),
            "by_category": _count(finding.category for finding in findings),
            "by_severity": _count(finding.severity for finding in findings),
            "by_rule": {
                name: {
                    "count": by_rule[name],
                    "category": rule.category,
                    "description": rule.description,
                }
                for name, rule in RULES.items()
            },
        },
        "processing_seconds": round(seconds, 3),
        "rules": rules,
    }


def _describe(variable, parsed):
    records, field = parsed.records, variable.field
    first = first_date(records, field)
    unreadable = sum(1 for _, name in parsed.unreadable if name == field)
    empty = sum(record[field] is None for record in records)
    before = sum(first is None or record["date"] < first for record in records)
    return {
        "source_column": variable.column,
        "unit": variable.unit,
        "values": len(records) - empty,
        "missing": empty - unreadable,
        "missing_before_first_value": before
        - sum(
            1 for day, name in parsed.unreadable if name == field and (first is None or day < first)
        ),
        "unreadable": unreadable,
        "first_value": first.isoformat() if first else None,
    }


def _dates_between(finding, dates):
    if finding.date_from == finding.date_to:
        return {finding.date_from} & dates
    return {day for day in dates if finding.date_from <= day <= finding.date_to}


def _absent_days(records):
    return (records[-1]["date"] - records[0]["date"]).days + 1 - len(records)


def _count(items):
    return dict(sorted(Counter(items).items()))


def render_text(report):
    """Return the summary for people."""
    period, records, issues = report["period"], report["records"], report["issues"]
    lines = [
        f"Data quality report: {report['dataset']['identifier']} "
        f"version {report['dataset']['version']}",
        f"Source archive SHA-256: {report['dataset']['source_sha256']}",
        "",
        f"Period             {period['first_day']} to {period['last_day']}",
        f"Calendar days      {period['calendar_days']:>8}",
        f"  without record   {period['absent_days']:>8}",
        "",
        f"Input records      {records['input']:>8}",
        f"  accepted         {records['accepted']:>8}",
        f"    with warnings  {records['with_warnings']:>8}",
        f"  rejected         {records['rejected']:>8}",
        f"    duplicates     {records['duplicates']:>8}",
        "",
        f"{'Variable':<24}{'Unit':>5}{'Values':>9}{'Missing':>9}{'of these':>10}"
        f"{'Unreadable':>12}  First value",
        f"{'':<24}{'':>5}{'':>9}{'':>9}{'at start':>10}",
    ]
    # PostgreSQL does not keep the order of JSON keys, so it comes from the definitions.
    for field in (variable.field for variable in VARIABLES):
        item = report["variables"][field]
        lines.append(
            f"{field:<24}{item['unit']:>5}{item['values']:>9}{item['missing']:>9}"
            f"{item['missing_before_first_value']:>10}{item['unreadable']:>12}  "
            f"{item['first_value'] or 'none'}"
        )
    lines += ["", f"{'Issue':<28}{'Category':<10}{'Count':>6}"]
    for name in RULES:
        item = issues["by_rule"][name]
        if item["count"]:
            lines.append(f"{name:<28}{item['category']:<10}{item['count']:>6}")
    lines += [
        "",
        "Consecutive missing or absent days count as one issue.",
        f"Processing time: {report['processing_seconds']} s",
    ]
    return "\n".join(lines)
