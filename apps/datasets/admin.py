from django.contrib import admin

from apps.datasets.models import Dataset, DatasetMetadata, DatasetVersion


class ReadOnlyAdmin(admin.ModelAdmin):
    """Ingested data and its history can be inspected but not edited by hand."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Dataset)
class DatasetAdmin(ReadOnlyAdmin):
    list_display = ["identifier", "title", "created_at"]


@admin.register(DatasetVersion)
class DatasetVersionAdmin(ReadOnlyAdmin):
    list_display = ["dataset", "number", "observation_count", "sha256", "downloaded_at"]
    list_select_related = ["dataset"]


@admin.register(DatasetMetadata)
class DatasetMetadataAdmin(ReadOnlyAdmin):
    list_display = ["version", "created_at"]
    list_select_related = ["version__dataset"]
