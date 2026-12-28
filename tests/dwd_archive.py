"""Build small synthetic archives in the DWD format, including broken ones."""

import io
import zipfile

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


def observation_text(rows=ROWS, header=HEADER):
    return "\r\n".join([header, *rows, ""]).encode("latin-1")


def build_archive(text=None, extra=(("Metadaten_Geographie_01420.txt", b"x"),)):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(OBSERVATION_NAME, observation_text() if text is None else text)
        for name, content in extra:
            archive.writestr(name, content)
    return buffer.getvalue()
