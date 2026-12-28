from django.core.validators import RegexValidator
from django.db import models

from apps.datasets.models import DatasetVersion


class WeatherStation(models.Model):
    # Text, because DWD station identifiers have leading zeros.
    station_id = models.CharField(
        max_length=5, unique=True, validators=[RegexValidator(r"^[0-9]{5}$")]
    )

    class Meta:
        ordering = ["station_id"]

    def __str__(self):
        return self.station_id


def code_field():
    return models.SmallIntegerField(null=True, blank=True)


def value_field(decimals):
    """An exact decimal with four digits before the point, as in the DWD format 9990.0."""
    return models.DecimalField(
        max_digits=4 + decimals, decimal_places=decimals, null=True, blank=True
    )


class ClimateObservation(models.Model):
    """One day at one station in one dataset version. NULL means the source had no value."""

    version = models.ForeignKey(
        DatasetVersion, on_delete=models.PROTECT, related_name="observations"
    )
    station = models.ForeignKey(
        WeatherStation, on_delete=models.PROTECT, related_name="observations"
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
        constraints = [
            models.UniqueConstraint(
                fields=["version", "station", "date"], name="unique_observation_per_day"
            ),
        ]

    def __str__(self):
        return f"{self.station_id} {self.date}"
