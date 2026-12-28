from django.contrib import admin

from apps.datasets.admin import ReadOnlyAdmin
from apps.observations.models import ClimateObservation, StationLocation, WeatherStation


@admin.register(WeatherStation)
class WeatherStationAdmin(ReadOnlyAdmin):
    list_display = ["station_id"]


@admin.register(StationLocation)
class StationLocationAdmin(ReadOnlyAdmin):
    list_display = [
        "station",
        "version",
        "name",
        "latitude",
        "longitude",
        "elevation",
        "valid_from",
        "valid_to",
    ]
    list_select_related = ["station", "version__dataset"]


@admin.register(ClimateObservation)
class ClimateObservationAdmin(ReadOnlyAdmin):
    list_display = ["station", "date", "version", "temperature_mean", "precipitation"]
    list_select_related = ["station", "version__dataset"]
    list_filter = ["version"]
