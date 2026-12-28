import json

from django.core.management.base import BaseCommand, CommandError

from apps.datasets.dictionary import dictionary_csv
from apps.datasets.models import DatasetMetadata


class Command(BaseCommand):
    help = "Print the metadata or the data dictionary of a dataset version."

    def add_arguments(self, parser):
        parser.add_argument("--station", required=True, help="Five-digit DWD station, e.g. 01420")
        parser.add_argument("--number", type=int, help="Dataset version; default: the latest")
        parser.add_argument(
            "--show",
            choices=["metadata", "dictionary", "dictionary-csv"],
            default="metadata",
            help="JSON-LD metadata, or the data dictionary as JSON or CSV",
        )

    def handle(self, *args, station, number, show, **options):
        found = DatasetMetadata.objects.filter(
            version__dataset__identifier=f"dwd-daily-kl-{station}"
        )
        if number is not None:
            found = found.filter(version__number=number)
        metadata = found.order_by("-version__number").first()
        if metadata is None:
            raise CommandError("No metadata for this station and version. Ingest it first.")
        if show == "dictionary-csv":
            self.stdout.write(dictionary_csv(metadata.data_dictionary), ending="")
        else:
            data = metadata.jsonld if show == "metadata" else metadata.data_dictionary
            self.stdout.write(json.dumps(data, indent=2, ensure_ascii=False))
