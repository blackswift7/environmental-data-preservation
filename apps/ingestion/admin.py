from django.contrib import admin

from apps.datasets.admin import ReadOnlyAdmin
from apps.ingestion.models import IngestionRun


@admin.register(IngestionRun)
class IngestionRunAdmin(ReadOnlyAdmin):
    list_display = [
        "id",
        "station_id",
        "status",
        "version",
        "observations_created",
        "started_at",
        "finished_at",
    ]
    list_filter = ["status"]
    list_select_related = ["version__dataset"]
