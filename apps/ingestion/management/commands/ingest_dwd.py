from django.core.management.base import BaseCommand, CommandError

from apps.ingestion.errors import IngestionError
from apps.ingestion.services import ingest_station


class Command(BaseCommand):
    help = "Download a DWD historical daily climate archive and store its observations."

    def add_arguments(self, parser):
        parser.add_argument("--station", required=True, help="Five-digit DWD station, e.g. 01420")
        parser.add_argument("--url", help="Archive URL; by default it is looked up at DWD")

    def handle(self, *args, station, url, **options):
        try:
            run = ingest_station(station, url=url)
        except IngestionError as error:
            raise CommandError(str(error)) from error
        version = run.version
        self.stdout.write(
            f"Run {run.pk}: {run.status}\n"
            f"  Version:              {version}\n"
            f"  SHA-256:              {version.sha256}\n"
            f"  Observations in it:   {version.observation_count}\n"
            f"  Observations created: {run.observations_created}"
        )
