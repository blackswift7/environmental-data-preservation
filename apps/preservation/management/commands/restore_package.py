from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.preservation.errors import PreservationError
from apps.preservation.package import read_package
from apps.preservation.report import render_text
from apps.preservation.restore import prepare_target, restore_package


class Command(BaseCommand):
    help = "Restore a package into a separate database and compare the result with the original."

    def add_arguments(self, parser):
        parser.add_argument("path", type=Path, help="Package file")
        parser.add_argument("--sha256", help="Expected checksum of the package")
        parser.add_argument("--check-only", action="store_true", help="Check without restoring")
        parser.add_argument(
            "--reset", action="store_true", help="Delete the restore database first (not the main)"
        )

    def handle(self, *args, path, sha256, check_only, reset, **options):
        try:
            if check_only:
                package = read_package(path, sha256)
                self.stdout.write(
                    f"The package is complete: {len(package.files)} files\n"
                    f"  SHA-256: {package.sha256}"
                )
                return
            prepare_target(reset)
            run = restore_package(path, sha256)
        except PreservationError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(render_text(run))
