from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q

from apps.datasets.models import DatasetVersion


class WeatherStation(models.Model):
    # Text, because DWD station identifiers have leading zeros.
    station_id = models.CharField(
        max_length=5, unique=True, validators=[RegexValidator(r"^[0-9]{5}$")]
    )

    class Meta:
        ordering = ["station_id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(station_id__regex=r"^[0-9]{5}$"), name="station_id_five_digits"
            ),
        ]

    def __str__(self):
        return self.station_id


class StationLocation(models.Model):
    """Where a station was during a period, according to one dataset version.

    It belongs to a version because DWD can correct the history in a later archive.
    """

    version = models.ForeignKey(
        DatasetVersion, on_delete=models.PROTECT, related_name="station_locations", db_index=False
    )
    station = models.ForeignKey(WeatherStation, on_delete=models.PROTECT, related_name="locations")
    name = models.CharField(max_length=200)
    latitude = models.DecimalField(max_digits=6, decimal_places=4, help_text="Degrees north")
    longitude = models.DecimalField(max_digits=7, decimal_places=4, help_text="Degrees east")
    elevation = models.DecimalField(max_digits=6, decimal_places=2, help_text="Metres")
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True, help_text="Empty: still valid")

    class Meta:
        ordering = ["version", "station", "valid_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["version", "station", "valid_from"], name="unique_location_start"
            ),
            models.CheckConstraint(
                condition=Q(latitude__range=(-90, 90), longitude__range=(-180, 180)),
                name="location_coordinates_valid",
            ),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_to__gte=F("valid_from")),
                name="location_period_valid",
            ),
        ]

    def __str__(self):
        return f"{self.name} from {self.valid_from}"


def code_field():
    return models.SmallIntegerField(null=True, blank=True)


def value_field(decimals):
    """An exact decimal with four digits before the point, as in the DWD format 9990.0."""
    return models.DecimalField(
        max_digits=4 + decimals, decimal_places=decimals, null=True, blank=True
    )


class ClimateObservation(models.Model):
    """One day at one station in one dataset version. NULL means the source had no value."""

    # Both foreign keys are the first column of an index below, so Django's own indexes on them
    # would be redundant. Measurements: docs/database-design.md
    version = models.ForeignKey(
        DatasetVersion, on_delete=models.PROTECT, related_name="observations", db_index=False
    )
    station = models.ForeignKey(
        WeatherStation, on_delete=models.PROTECT, related_name="observations", db_index=False
    )
    date = models.DateField()

    # Units and descriptions: apps/observations/variables.py
    quality_wind = code_field()
    wind_gust_max = value_field(1)
    wind_speed_mean = value_field(1)
    quality_other = code_field()
    precipitation = value_field(1)
    precipitation_form = code_field()
    sunshine_duration = value_field(3)
    snow_depth = value_field(1)
    cloud_cover = value_field(1)
    vapor_pressure = value_field(1)
    pressure = value_field(2)
    temperature_mean = value_field(1)
    humidity = value_field(2)
    temperature_max = value_field(1)
    temperature_min = value_field(1)
    temperature_ground_min = value_field(1)

    class Meta:
        ordering = ["version", "station", "date"]
        indexes = [models.Index(fields=["station", "date"], name="observation_station_date")]
        constraints = [
            models.UniqueConstraint(
                fields=["version", "station", "date"], name="unique_observation_per_day"
            ),
        ]

    def __str__(self):
        return f"{self.station_id} {self.date}"
