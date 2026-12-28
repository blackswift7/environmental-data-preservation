"""The measured variables of the DWD daily climate dataset (KL).

Descriptions and units follow DESCRIPTION_obsgermany-climate-daily-kl_en.pdf. The number of
decimals is what the real files contain; see docs/dwd-dataset-findings.md. Precipitation form
codes, including 9 for missing, follow code_kl.pdf.
"""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Variable:
    column: str  # name in the DWD file
    field: str  # name in ClimateObservation
    unit: str
    decimals: int
    description: str
    missing: tuple[Decimal, ...] = (Decimal(-999),)  # source values that mean "no value"

    @property
    def quality_field(self):
        """The variable that holds the quality level of this one."""
        return "quality_wind" if self.column in ("FX", "FM") else "quality_other"


VARIABLES = (
    Variable("QN_3", "quality_wind", "code", 0, "Quality level of the wind variables"),
    Variable("FX", "wind_gust_max", "m/s", 1, "Daily maximum of wind gust"),
    Variable("FM", "wind_speed_mean", "m/s", 1, "Daily mean of wind velocity"),
    Variable("QN_4", "quality_other", "code", 0, "Quality level of all other variables"),
    Variable("RSK", "precipitation", "mm", 1, "Daily precipitation height"),
    Variable(
        "RSKF", "precipitation_form", "code", 0, "Precipitation form", (Decimal(-999), Decimal(9))
    ),
    Variable("SDK", "sunshine_duration", "h", 3, "Daily sunshine duration"),
    Variable("SHK_TAG", "snow_depth", "cm", 1, "Daily snow depth"),
    Variable("NM", "cloud_cover", "1/8", 1, "Daily mean of cloud cover"),
    Variable("VPM", "vapor_pressure", "hPa", 1, "Daily mean of vapor pressure"),
    Variable("PM", "pressure", "hPa", 2, "Daily mean of pressure"),
    Variable("TMK", "temperature_mean", "°C", 1, "Daily mean of temperature"),
    Variable("UPM", "humidity", "%", 2, "Daily mean of relative humidity"),
    Variable("TXK", "temperature_max", "°C", 1, "Daily maximum of temperature at 2 m"),
    Variable("TNK", "temperature_min", "°C", 1, "Daily minimum of temperature at 2 m"),
    Variable("TGK", "temperature_ground_min", "°C", 1, "Daily minimum of air temperature at 5 cm"),
)
