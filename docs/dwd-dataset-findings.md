# DWD dataset findings

Findings from inspecting the real archive before writing any parser.
Archive downloaded on 2026-12-28.

| Property | Value |
|---|---|
| File | `tageswerte_KL_01420_19350701_20251231_hist.zip` |
| Source directory | <https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/historical/> |
| Size | 804,127 bytes, 32 files |
| `Last-Modified` header | Wed, 17 Jun 2026 10:15:06 GMT |
| SHA-256 | `32d9445509b95da8f639ad7a66e3405a7438976a085686ceeed6e31635f6bb11` |
| Dataset ID given by DWD | `urn:wmo:md:de-dwd-cdc:obsgermany-climate-daily-kl` (description version v24.3) |
| License | CC BY 4.0, provider Deutscher Wetterdienst |

Official sources: `DESCRIPTION_obsgermany-climate-daily-kl_en.pdf` in the parent directory of the
dataset, and `Terms_of_use.pdf` in <https://opendata.dwd.de/climate_environment/CDC/>.

## File format

- Observations: `produkt_klima_tag_19350701_20251231_01420.txt`, 31,705 records, 19 columns.
- Metadata: `Metadaten_*` files (geography, names, devices, parameters, missing data).
- Delimiter `;`, CRLF line endings in the observation file, last column is the marker `eor`.
- Column names and values are padded with spaces (`'  FX'`) and must be stripped.
- The observation file is ASCII. Several metadata files are ISO-8859-1, not UTF-8.
- The station is written `1420` in the file but `01420` in DWD file names and the station list.
- Dates are `YYYYMMDD`; the missing-data metadata uses `DD.MM.YYYY`.

## Variables

Descriptions and units come from the DWD description. The other columns were measured.

| Column | Description | Unit | Decimals | `-999` cells | Min | Max |
|---|---|---|---|---|---|---|
| `QN_3` | Quality level of `FX`, `FM` | code | 0 | 10,705 | 3 | 10 |
| `FX` | Daily maximum of wind gust | m/s | 1 | 10,758 | 1.0 | 36.0 |
| `FM` | Daily mean of wind velocity | m/s | 1 | 10,759 | 0.3 | 12.8 |
| `QN_4` | Quality level of the following columns | code | 0 | 0 | 1 | 10 |
| `RSK` | Daily precipitation height | mm | 1 | 8 | 0.0 | 109.7 |
| `RSKF` | Precipitation form | code | 0 | 3 | 0 | 8 |
| `SDK` | Daily sunshine duration | h | 3 | 1,244 | 0.0 | 15.9 |
| `SHK_TAG` | Daily snow depth | cm | 0 | 8 | 0 | 32 |
| `NM` | Daily mean of cloud cover | 1/8 | 1 | 13 | 0.0 | 8.0 |
| `VPM` | Daily mean of vapor pressure | hPa | 1 | 5 | 1.1 | 24.9 |
| `PM` | Daily mean of pressure | hPa | 2 | 5 | 955.9 | 1033.2 |
| `TMK` | Daily mean of temperature | °C | 1 | 0 | -19.4 | 32.0 |
| `UPM` | Daily mean of relative humidity | % | 2 | 5 | 25.0 | 100.0 |
| `TXK` | Daily maximum of temperature at 2 m | °C | 1 | 0 | -15.0 | 40.1 |
| `TNK` | Daily minimum of temperature at 2 m | °C | 1 | 0 | -28.0 | 25.7 |
| `TGK` | Daily minimum of air temperature at 5 cm | °C | 1 | 999 | -29.4 | 23.5 |

## Three kinds of missing data

1. **The row is absent.** 1,352 of 33,057 calendar days have no row: 1936-07-01 to 1936-07-11,
   1944-03-01 to 1944-03-31, and 1945-03-01 to 1948-09-30.
2. **The value is `-999`** in an existing row.
3. **The measurement had not started.** `FX` and `FM` have no values before 1967-01-01, `TGK`
   none before 1938-01-01, `SDK` none before 1936-07-12. These cells are also `-999`.

Absent rows plus `-999` cells after the start of measurement match DWD's own totals in
`Metadaten_Fehldaten` exactly for `TMK`, `TXK`, `TNK`, `TGK`, `PM`, `UPM`, `VPM`, `NM`, `SDK` and
`SHK_TAG`. `FX`, `FM`, `RSK` and `RSKF` differ by one or two. The DWD totals run to 2026-04-18
while the observations end on 2025-12-31, which may explain this; it was not verified.

## Quality

No invalid dates, duplicate dates, negative precipitation, humidity outside 0–100 %, or
inconsistent daily minimum, mean and maximum temperatures were found. The validation rules
therefore need synthetic test data.

On 5,500 days `RSK` is 0 while `RSKF` is not 0. This is not treated as an error.

## Consequences for the design

- **Station identifiers are text**, padded to five digits.
- **A station has a location history.** Its coordinates changed in 1956, 1984 and 2014; the 2014
  move was about 6 km. Long-term comparisons across it need care.
- **Elevation differs between two DWD sources:** 99.7 m in the archive, 100 m in the station list.
- **Values are stored as `NUMERIC`, not floating point**, so a restore can be compared exactly.
- **Versions are identified by checksum**, not by file name or date.

## Open question

- The description of the daily dataset does not define `-999` for the measured variables. The
  official format of the related subdaily data (`formate_kl.html`) lists `-999` as the missing
  value of several of the same variables, but `-99` or `9` for others. In this archive, only
  `-999` occurs, and its counts match `Metadaten_Fehldaten`.

## Precipitation form codes

From DWD's `code_kl.pdf`, in the directory of the
[subdaily standard format](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/subdaily/standard_format/):

| Code | Meaning |
|---|---|
| 0 | No precipitation |
| 1 | Rain only (historical data before 1979) |
| 4 | Precipitation reported, form unknown |
| 6 | Rain only |
| 7 | Snow only |
| 8 | Rain and snow, or sleet |
| 9 | Missing |

Hail, snow grains and graupel count as rain until December 1985 and as snow from January 1986.
