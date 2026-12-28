from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.ingestion.errors import IngestionError
from apps.ingestion.services import ingest_station
from apps.preservation.errors import PreservationError
from apps.preservation.package import create_package
from apps.preservation.report import render_text
from apps.preservation.restore import prepare_target, restore_package


class Command(BaseCommand):
    help = "Run the whole cycle: download, check, describe, package, restore and compare."

    def add_arguments(self, parser):
        parser.add_argument("--station", default="01420", help="Five-digit DWD station")

    def handle(self, *args, station, **options):
        try:
            self.stdout.write(f"1/3 Ingesting station {station} from DWD Open Data ...")
            version = ingest_station(station).version
            self.stdout.write(f"    {version}: {version.observation_count} daily observations")
            self.stdout.write("2/3 Creating the preservation package ...")
            package, _ = create_package(version)
            self.stdout.write(f"    {package.file_size} bytes, SHA-256 {package.sha256}")
            self.stdout.write("3/3 Restoring it into a new, empty database ...")
            prepare_target(reset=True)
            run = restore_package(settings.DATA_DIR / package.path, package.sha256)
        except (IngestionError, PreservationError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(render_text(run))
        self.stdout.write(self.style.SUCCESS("Done. Open the web interface to see the results."))
