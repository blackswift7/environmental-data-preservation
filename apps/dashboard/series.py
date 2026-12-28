"""Summaries of the daily observations for charts."""

import calendar
from datetime import date, timedelta

from django.db.models import Avg, Count, Sum
from django.db.models.functions import TruncDay, TruncMonth, TruncYear

from apps.observations.variables import VARIABLES

# A month or year with fewer days than this gets no value: a sum or mean of an incomplete
# period would look like a real change in the climate.
MIN_COMPLETE_PERCENT = 90

STEPS = {"day": TruncDay, "month": TruncMonth, "year": TruncYear}
FIELDS = ["temperature_max", "temperature_mean", "temperature_min", "precipitation"]
REFERENCE = (1961, 1990)


def choose_step(first, last):
    days = (last - first).days + 1
    return "day" if days <= 400 else "month" if days <= 366 * 12 else "year"


def summarize(version, first, last):
    """Return means and sums per day, month or year between two dates."""
    step = choose_step(first, last)
    rows = (
        version.observations.filter(date__range=(first, last))
        .annotate(start=STEPS[step]("date"))
        .values("start")
        .order_by("start")
        .annotate(
            **{f"{name}_days": Count(name) for name in FIELDS},
            **{f"{name}_value": Avg(name) for name in FIELDS if name != "precipitation"},
            precipitation_value=Sum("precipitation"),
        )
    )
    found = {row["start"]: row for row in rows}
    labels, values = [], {name: [] for name in FIELDS}
    available = {"temperature_mean": [], "precipitation": []}
    start = _start(first, step)
    while start <= last:
        end = _end(start, step)
        row = found.get(start, {})
        length = (end - start).days + 1
        labels.append(start.isoformat()[: {"day": 10, "month": 7, "year": 4}[step]])
        for name in FIELDS:
            days = row.get(f"{name}_days", 0)
            complete = 100 * days >= MIN_COMPLETE_PERCENT * length
            value = row.get(f"{name}_value")
            values[name].append(round(float(value), 1) if complete and days else None)
            if name in available:
                available[name].append(round(100 * days / length, 1))
        start = end + timedelta(days=1)
    return {"step": step, "labels": labels, "values": values, "available": available}


def yearly_temperature(version, first, last):
    """Return the difference of each year from the mean of the reference period."""
    rows = (
        version.observations.values("date__year")
        .order_by("date__year")
        .annotate(days=Count("temperature_mean"), mean=Avg("temperature_mean"))
    )
    means = {
        row["date__year"]: float(row["mean"])
        for row in rows
        if 100 * row["days"] >= MIN_COMPLETE_PERCENT * _days_in_year(row["date__year"])
    }
    reference = [mean for year, mean in means.items() if REFERENCE[0] <= year <= REFERENCE[1]]
    whole_reference = len(reference) == REFERENCE[1] - REFERENCE[0] + 1
    if not whole_reference:
        reference = list(means.values())
    if not reference:
        return None
    base = sum(reference) / len(reference)
    years = [
        {
            "year": year,
            "mean": means.get(year),
            "difference": means[year] - base if year in means else None,
            "color": _color(means[year] - base) if year in means else None,
            "index": index,
        }
        for index, year in enumerate(range(first.year, last.year + 1))
    ]
    return {
        "years": years,
        "base": base,
        "reference": "1961 to 1990" if whole_reference else "all complete years",
        "warmest": max(years, key=lambda item: item["mean"] or -99),
        "coldest": min(years, key=lambda item: item["mean"] or 99),
    }


# Diverging scale, blue to red with a neutral middle, for -2.5 to +2.5 degrees.
COLORS = [
    "#0f4a96", "#257de0", "#6aabf1", "#b6d5f8", "#efefef", 
    "#f9c6c2", "#f08c89", "#dc3c3d", "#94191f",
]  # fmt: skip


def _color(difference):
    position = round((difference + 2.5) / 5 * (len(COLORS) - 1))
    return COLORS[max(0, min(len(COLORS) - 1, position))]


def completeness(version, first, last):
    """Return for every variable the share of days with a value, per year."""
    rows = (
        version.observations.values("date__year")
        .order_by("date__year")
        .annotate(**{variable.field: Count(variable.field) for variable in VARIABLES})
    )
    found = {row["date__year"]: row for row in rows}
    years = range(first.year, last.year + 1)
    result = []
    for variable in VARIABLES:
        cells, total = [], 0
        for index, year in enumerate(years):
            days = found.get(year, {}).get(variable.field, 0)
            start, end = max(first, date(year, 1, 1)), min(last, date(year, 12, 31))
            percent = 100 * days / ((end - start).days + 1)
            total += days
            cells.append(
                {"index": index, "year": year, "percent": percent, "level": _level(percent)}
            )
        result.append(
            {
                "variable": variable,
                "cells": cells,
                "percent": 100 * total / ((last - first).days + 1),
            }
        )
    return {"years": list(years), "rows": result}


def _level(percent):
    return (
        0
        if percent == 0
        else 1
        if percent < 50
        else 2
        if percent < 90
        else 3
        if percent < 100
        else 4
    )


def _start(day, step):
    return {"day": day, "month": day.replace(day=1), "year": day.replace(month=1, day=1)}[step]


def _end(start, step):
    if step == "day":
        return start
    if step == "month":
        return start.replace(day=calendar.monthrange(start.year, start.month)[1])
    return start.replace(month=12, day=31)


def _days_in_year(year):
    return 366 if calendar.isleap(year) else 365
