from django.contrib import admin

from apps.datasets.admin import ReadOnlyAdmin
from apps.preservation.models import PreservationPackage, RestoreRun


@admin.register(PreservationPackage)
class PreservationPackageAdmin(ReadOnlyAdmin):
    list_display = ["version", "sha256", "file_size", "format_version", "created_at"]
    list_select_related = ["version__dataset"]


@admin.register(RestoreRun)
class RestoreRunAdmin(ReadOnlyAdmin):
    list_display = ["id", "status", "version", "original_count", "restored_count", "started_at"]
    list_filter = ["status"]
    list_select_related = ["version__dataset"]
