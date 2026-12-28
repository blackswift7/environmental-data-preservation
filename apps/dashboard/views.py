import json
from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe

from apps.dashboard import series, signposting
from apps.dashboard.forms import RangeForm
from apps.datasets.dictionary import dictionary_csv
from apps.datasets.models import Dataset, DatasetVersion
from apps.observations.variables import VARIABLES
from apps.preservation.documents import observations_csv
from apps.preservation.errors import PreservationError
from apps.preservation.models import PreservationPackage, RestoreRun
from apps.preservation.package import DESCRIPTIONS, create_package
from apps.preservation.restore import prepare_target, restore_package
from apps.validation.findings import RULES


@require_safe
def overview(request):
    datasets = [
        {"dataset": dataset, "version": versions[0], "name": _station_name(versions[0])}
        for dataset in Dataset.objects.prefetch_related(
            "versions__metadata", "versions__quality_report", "versions__packages"
        )
        if (versions := dataset.versions.all())
    ]
    shown = request.GET.get("dataset")
    selected = next((item for item in datasets if item["dataset"].identifier == shown), None)
    selected = selected or next(
        (item for item in datasets if item["dataset"].identifier == "dwd-daily-kl-01420"), None
    )
    selected = selected or (datasets[0] if datasets else None)
    stripes = run = None
    if selected:
        stripes = series.yearly_temperature(selected["version"], *_period(selected["version"]))
        run = RestoreRun.objects.filter(
            status=RestoreRun.Status.SUCCEEDED, package__version=selected["version"]
        ).first()
    return render(
        request,
        "dashboard/overview.html",
        {"datasets": datasets, "selected": selected, "stripes": stripes, "run": run},
    )


@require_safe
def latest(request, identifier):
    dataset = get_object_or_404(Dataset, identifier=identifier)
    return redirect("dashboard:dataset", identifier, dataset.versions.first().number)


@require_safe
def dataset(request, identifier, number):
    """The landing page of a version, with links for machines."""
    version = _get_version(identifier, number)
    entities = {item["@id"]: item for item in version.metadata.jsonld["@graph"]}
    root = entities["#dataset"]
    columns = {item["name"]: item for item in version.metadata.data_dictionary["columns"]}
    locations = version.station_locations.order_by("-valid_from")
    links = signposting.landing_page_links(request, version)
    response = render(
        request,
        "dashboard/dataset.html",
        _context(version, "metadata")
        | {
            "links": links,
            "description": root["description"],
            "attribution": root["creditText"],
            "provider": entities[root["creator"]["@id"]],
            "license": entities[root["license"]["@id"]],
            "collection": entities[root["isPartOf"]["@id"]],
            "software": entities["#software"],
            "actions": [
                entities[name]
                | {"started": entities[name].get("startTime", "")[:19]}
                | {"ended": entities[name]["endTime"][:19].replace("T", " ")}
                for name in ("#download", "#transformation", "#quality-control")
            ],
            "variables": [
                (variable, columns[variable.field].get("measurement_periods", []))
                for variable in VARIABLES
            ],
            "locations": locations,
            "moved": len({(place.latitude, place.longitude) for place in locations}) > 1,
        },
    )
    response["Link"] = signposting.header(links)
    return response


@require_safe
def explore(request, identifier, number):
    version = _get_version(identifier, number)
    first, last = _period(version)
    form = RangeForm(request.GET, first, last)
    data = None
    if form.is_valid():
        data = series.summarize(
            version, form.cleaned_data["date_from"], form.cleaned_data["date_to"]
        )
    presets = [("Whole record", first)] + [
        (label, max(first, last - timedelta(days=days)))
        for label, days in (
            ("Last 30 years", 10957),
            ("Last 10 years", 3652),
            ("Last year", 364),
        )
    ]
    shown = form.cleaned_data if data else {}
    context = _context(version, "explore") | {
        "form": form,
        "data": data,
        "presets": [
            {
                "label": label,
                "date_from": start,
                "date_to": last,
                "active": shown.get("date_from") == start and shown.get("date_to") == last,
            }
            for label, start in presets
        ],
        "shown": shown,
        "min_complete": series.MIN_COMPLETE_PERCENT,
        "stations": _stations(),
        "rows": _table(data) if data else [],
    }
    return render(request, "dashboard/explore.html", context)


@require_safe
def quality(request, identifier, number):
    version = _get_version(identifier, number)
    report = version.quality_report.data
    rules = [
        {"name": name, "rule": rule, "count": report["issues"]["by_rule"][name]["count"]}
        for name, rule in RULES.items()
        if report["issues"]["by_rule"].get(name, {}).get("count")
    ]
    chosen = request.GET.get("rule", "")
    issues = version.validation_issues.order_by("date_from", "pk")
    if chosen in RULES:
        issues = issues.filter(rule=chosen)
    page = Paginator(issues, 25).get_page(request.GET.get("page"))
    for issue in page:
        issue.description = RULES[issue.rule].description
    context = _context(version, "quality") | {
        "report": report,
        "rules": rules,
        "chosen": chosen if chosen in RULES else "",
        "page": page,
        "completeness": series.completeness(version, *_period(version)),
    }
    return render(request, "dashboard/quality.html", context)


@require_safe
def packages(request, identifier, number):
    version = _get_version(identifier, number)
    context = _context(version, "packages") | {
        "packages": version.packages.prefetch_related("restore_runs"),
        "contents": [(name, title, text) for name, (title, _, text) in DESCRIPTIONS.items()],
    }
    return render(request, "dashboard/packages.html", context)


@require_safe
def recovery(request):
    runs = Paginator(RestoreRun.objects.select_related("package__version__dataset"), 20)
    return render(
        request, "dashboard/recovery.html", {"page": runs.get_page(request.GET.get("page"))}
    )


@require_safe
def recovery_run(request, pk):
    run = get_object_or_404(RestoreRun.objects.select_related("package__version__dataset"), pk=pk)
    return render(request, "dashboard/recovery_run.html", {"run": run})


@require_safe
def file(request, identifier, number, name):
    """Serve a data or metadata file of a version, with a link back to its landing page."""
    version = _get_version(identifier, number)
    if name == "observations.csv":
        content, media_type = observations_csv(version), "text/csv; charset=utf-8"
    elif name == "data-dictionary.csv":
        content = dictionary_csv(version.metadata.data_dictionary)
        media_type = "text/csv; charset=utf-8"
    elif name == "metadata.jsonld":
        content = json.dumps(version.metadata.jsonld, indent=2, ensure_ascii=False)
        media_type = "application/ld+json"
    else:
        raise Http404
    response = HttpResponse(content, content_type=media_type)
    if name == "observations.csv":
        response["Link"] = signposting.content_header(request, version)
    else:
        response["Link"] = signposting.metadata_header(request, version)
    if media_type.startswith("text/csv"):
        response["Content-Disposition"] = (
            f'attachment; filename="{version.dataset.identifier}-v{version.number}-{name}"'
        )
    return response


@staff_member_required
@require_POST
def package_create(request, identifier, number):
    version = _get_version(identifier, number)
    try:
        _, created = create_package(version)
    except PreservationError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request, "Package created." if created else "An identical package already exists."
        )
    return redirect("dashboard:packages", identifier, number)


@staff_member_required
@require_POST
def package_restore(request, pk):
    """Restore a package into an empty database. The main database is only read."""
    package = get_object_or_404(PreservationPackage, pk=pk)
    try:
        prepare_target(reset=True)
        run = restore_package(settings.DATA_DIR / package.path, package.sha256)
    except PreservationError as error:
        messages.error(request, f"The recovery test failed. {error}")
        return redirect("dashboard:recovery")
    return redirect("dashboard:recovery-run", run.pk)


def _get_version(identifier, number):
    return get_object_or_404(
        DatasetVersion.objects.select_related("dataset", "metadata", "quality_report"),
        dataset__identifier=identifier,
        number=number,
    )


def _context(version, tab):
    first, last = _period(version)
    return {
        "version": version,
        "name": _station_name(version),
        "station_id": version.dataset.identifier.rsplit("-", 1)[-1],
        "first": first,
        "last": last,
        "tab": tab,
    }


def _period(version):
    period = version.quality_report.data["period"]
    return date.fromisoformat(period["first_day"]), date.fromisoformat(period["last_day"])


def _station_name(version):
    entities = {item["@id"]: item for item in version.metadata.jsonld["@graph"]}
    coverage = entities["#dataset"]["spatialCoverage"]
    return entities[coverage[-1]["@id"]]["name"]


def _stations():
    """The latest version of every station, for the selection above the charts."""
    versions = DatasetVersion.objects.order_by("dataset__identifier", "-number").distinct(
        "dataset__identifier"
    )
    return [
        {"identifier": item.dataset.identifier, "number": item.number, "name": _station_name(item)}
        for item in versions.select_related("dataset", "metadata")
    ]


def _table(data):
    values, available = data["values"], data["available"]
    return [
        {
            "label": label,
            "max": values["temperature_max"][index],
            "mean": values["temperature_mean"][index],
            "min": values["temperature_min"][index],
            "precipitation": values["precipitation"][index],
            "temperature_days": available["temperature_mean"][index],
            "precipitation_days": available["precipitation"][index],
        }
        for index, label in enumerate(data["labels"])
    ]
