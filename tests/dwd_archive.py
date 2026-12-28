"""Build small synthetic archives in the DWD format, including broken ones."""

import io
import zipfile
from datetime import date, timedelta

URL_DIRECTORY = (
    "https://opendata.dwd.de/climate_environment/CDC/observations_germany/"
    "climate/daily/kl/historical/"
)
ARCHIVE_NAME = "tageswerte_KL_01420_20200101_20200103_hist.zip"
ARCHIVE_URL = URL_DIRECTORY + ARCHIVE_NAME
OBSERVATION_NAME = "produkt_klima_tag_20200101_20200103_01420.txt"

HEADER = (
    "STATIONS_ID;MESS_DATUM;QN_3;  FX;  FM;QN_4; RSK;RSKF; SDK;SHK_TAG;  NM; VPM;  PM;"
    " TMK; UPM; TXK; TNK; TGK;eor"
)
ROWS = (
    "       1420;20200101;   10;   9.2;   2.2;    9;   0.0;   6;    1.300;   0;   5.9;   4.8;"
    " 1012.10;   -1.2;   84.25;    2.5;   -6.1;   -9.2;eor",
    "       1420;20200102;-999;-999;-999;    9;   3.2;   8;-999;   5;   2.7;   4.8;"
    " 1014.45;    0.8;   74.00;    4.7;   -6.6;-999;eor",
    "       1420;20200103;   10;   9.1;   3.4;    9;   0.0;   0;    6.200;   0;   6.7;   4.7;"
    " 1012.10;   -1.4;   85.00;    3.2;   -7.3;   -9.8;eor",
)

GEOGRAPHY_NAME = "Metadaten_Geographie_01420.txt"
# The first name has an umlaut, which DWD encodes as ISO-8859-1.
GEOGRAPHY = (
    "Stations_id;Stationshoehe;Geogr.Breite;Geogr.Laenge;von_datum;bis_datum;Stationsname\n"
    "  1420;  112.00; 50.0449;  8.5979;19840701;20141021;Müsterstadt\n"
    "  1420;   99.70; 50.0259;  8.5213;20141022;        ;Frankfurt/Main\n"
).encode("latin-1")


PARAMETER_NAME = "Metadaten_Parameter_klima_tag_01420.txt"


def parameter_text():
    """One period per measured variable, and two for the mean temperature."""
    units = {
        "FX": "m/sec", "FM": "m/sec", "RSK": "mm", "RSKF": "numerischer Code", "SDK": "Stunde",
        "SHK_TAG": "cm", "NM": "Achtel", "VPM": "hpa", "PM": "hpa", "TMK": "°C", "UPM": "%",
        "TXK": "°C", "TNK": "°C", "TGK": "°C",
    }  # fmt: skip
    periods = [("20010401", "20260418", name, unit, "Quelle 2") for name, unit in units.items()]
    periods.insert(0, ("19350701", "20010331", "TMK", "°C", "Quelle 1"))
    lines = [
        f"1420;{start};{end};Frankfurt/Main;{name};Beschreibung {name};{unit};{origin};"
        "Verfahren;;;eor;"
        for start, end, name, unit, origin in periods
    ]
    header = (
        "Stations_ID;Von_Datum;Bis_Datum;Stationsname;Parameter;Parameterbeschreibung;Einheit;"
        "Datenquelle (Strukturversion=SV);Zusatz-Info;Besonderheiten;Literaturhinweis;eor;"
    )
    footer = ["Legende: FT  = Folgetag; GZ = Gesetzliche Zeit", "generiert: 17.06.2026 --"]
    return "\r\n".join([header, *lines, *footer, ""]).encode("latin-1")


def observation_text(rows=ROWS, header=HEADER):
    return "\r\n".join([header, *rows, ""]).encode("latin-1")


def make_rows(count):
    """Return valid rows for consecutive days from 2020-01-01."""
    days = (date(2020, 1, 1) + timedelta(days=number) for number in range(count))
    return [ROWS[0].replace("20200101", f"{day:%Y%m%d}") for day in days]


def build_archive(text=None, geography=GEOGRAPHY, parameters=None, extra=()):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(OBSERVATION_NAME, observation_text() if text is None else text)
        if geography is not None:
            archive.writestr(GEOGRAPHY_NAME, geography)
        archive.writestr(PARAMETER_NAME, parameter_text() if parameters is None else parameters)
        for name, content in extra:
            archive.writestr(name, content)
    return buffer.getvalue()
