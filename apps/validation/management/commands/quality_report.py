import json

from django.core.management.base import BaseCommand, CommandError

from apps.validation.models import QualityReport
from apps.validation.report import render_text


class Command(BaseCommand):
    help = "Print the data quality report of a dataset version."

    def add_arguments(self, parser):
        parser.add_argument("--station", required=True, help="Five-digit DWD station, e.g. 01420")
        parser.add_argument("--number", type=int, help="Dataset version; default: the latest")
        parser.add_argument("--format", choices=["text", "json"], default="text")

    def handle(self, *args, station, number, format, **options):
        reports = QualityReport.objects.filter(
            version__dataset__identifier=f"dwd-daily-kl-{station}"
        )
        if number is not None:
            reports = reports.filter(version__number=number)
        report = reports.order_by("-version__number").first()
        if report is None:
            raise CommandError("No quality report for this station and version. Ingest it first.")
        if format == "json":
            self.stdout.write(json.dumps(report.data, indent=2, ensure_ascii=False))
        else:
            self.stdout.write(render_text(report.data))
