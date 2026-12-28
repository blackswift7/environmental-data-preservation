from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.datasets.models import DatasetVersion
from apps.preservation.errors import PreservationError
from apps.preservation.package import create_package


class Command(BaseCommand):
    help = "Export a dataset version as a preservation package (RO-Crate in a ZIP file)."

    def add_arguments(self, parser):
        parser.add_argument("--station", required=True, help="Five-digit DWD station, e.g. 01420")
        parser.add_argument("--number", type=int, help="Dataset version; default: the latest")

    def handle(self, *args, station, number, **options):
        versions = DatasetVersion.objects.filter(dataset__identifier=f"dwd-daily-kl-{station}")
        if number is not None:
            versions = versions.filter(number=number)
        version = versions.order_by("-number").first()
        if version is None:
            raise CommandError("No such station or version. Ingest it first.")
        try:
            package, created = create_package(version)
        except PreservationError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            f"{'Created' if created else 'Already exists'}: {settings.DATA_DIR / package.path}\n"
            f"  Version: {version}\n"
            f"  Size:    {package.file_size} bytes\n"
            f"  SHA-256: {package.sha256}"
        )
