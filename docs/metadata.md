# Metadata and provenance

Each dataset version has one metadata document and one data dictionary. Both are created when the
version is stored and are not changed later, so they describe the software and times that were
really used.

## Format

The document is [JSON-LD](https://www.w3.org/TR/json-ld11/) with the schema.org vocabulary. It is
a flat list of entities that refer to each other by `@id`, as in
[RO-Crate](https://www.researchobject.org/ro-crate/).

DataCite was not used because it is made for registering identifiers, which this project does not
do. ISO 19115 describes geographic data in more detail, but is much larger and is not what
RO-Crate builds on.

## Fields

| Information | Where in the document | Origin |
|---|---|---|
| Title, description | `#dataset`: `name`, `description` | Template in `dwd_kl.toml`, station name from the archive |
| Provider | `creator` | DWD documents |
| Source URL, checksum | `isBasedOn`: `contentUrl`, `sha256` | Recorded during the download |
| Geographic coverage | `spatialCoverage` | `Metadaten_Geographie` in the archive |
| Temporal coverage | `temporalCoverage` | First and last stored record |
| License | `license` | `Terms_of_use.pdf` |
| Attribution | `creditText` | DWD's templates for source references |
| Variables, units | `variableMeasured` | DWD's description of the dataset |
| Missing-value markers | `variableMeasured`, data dictionary | See [dwd-dataset-findings.md](dwd-dataset-findings.md) |
| Processing times | `startTime`, `endTime` of the actions | Recorded during the ingestion |
| Software version | `#software` | `config/version.py` and the installed libraries |
| Transformation history | `#download`, `#transformation`, `#quality-control` | See below |
| Quality summary | `#quality-report` | The quality report |

Facts about the source are kept in
[`dwd_kl.toml`](../apps/datasets/sources/dwd_kl.toml), next to links to the documents that state
them.

## Provenance

```mermaid
flowchart LR
  A[Archive at DWD] --> B[DownloadAction] --> C[Raw archive, SHA-256]
  C --> D[CreateAction: conversion] --> E[Observations]
  E --> F[CreateAction: quality checks] --> G[Quality report]
```

This follows the idea of [W3C PROV](https://www.w3.org/TR/prov-overview/): things (entities),
what was done with them (activities), and who or what did it (agents). Here, the agent is the
software. The person who started it is not recorded.

## Data dictionary

For each column: original name, meaning, data type, unit, decimals, missing-value markers, codes
and the column with its quality level.

`measurement_periods` quotes how DWD measured the variable in each period. This matters for
long-term comparisons. The daily mean temperature of Frankfurt/Main, for example, was calculated
from three readings with `(TT1+TT2+(TT3*2))/4` until March 2001, and from at least 21 hourly
values after that. The texts are quoted in German, because a translation could change their
meaning.

The unit in the archive is compared with the documented one. If DWD changes a unit, the ingestion
stops.

## Limits

- **No DOI or other persistent identifier.** `dwd-daily-kl-01420` is only unique in this software.
  DWD's identifier `urn:wmo:md:de-dwd-cdc:obsgermany-climate-daily-kl` belongs to the whole
  collection and is only given there.
- **Several coordinates.** A station can move, so each location has its own entry with its period.
  Locations from before the data are left out here, but stay in the table `StationLocation`.
- **Software version.** The version number is maintained by hand. The exact Git commit is not
  recorded.
- **Periods can end after the data**, because DWD's metadata file is newer than the observations.
  A variable that the archive does not describe has an empty list.
- **Undefined codes** are not interpreted, such as precipitation form 5 at station 01048.
- **Vocabulary check.** All types and properties used exist in the schema.org terms that the
  RO-Crate 1.3 context lists. The document was not checked against a formal profile.

## Results with real data

Checked with stations 01420, 05792, 01048 and 00044: the temporal coverage and the record counts
in the metadata agree with the stored observations, and all linked DWD documents could be opened
on 2026-12-28.
