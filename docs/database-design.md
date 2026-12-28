# Database design

PostgreSQL 17, managed with Django migrations. The goal is that a dataset version, once stored,
says the same thing forever, and that broken structure cannot be stored at all.

## Entities

```mermaid
erDiagram
  Dataset ||--o{ DatasetVersion : has
  DatasetVersion ||--o{ ClimateObservation : contains
  WeatherStation ||--o{ ClimateObservation : measures
  DatasetVersion ||--o{ StationLocation : describes
  WeatherStation ||--o{ StationLocation : "was located at"
  DatasetVersion |o--o{ IngestionRun : "result of"
  DatasetVersion ||--o| DatasetMetadata : "described by"
  DatasetVersion ||--o| QualityReport : has
  DatasetVersion ||--o{ ValidationIssue : has
  DatasetVersion ||--o{ PreservationPackage : "exported as"
  PreservationPackage |o--o{ RestoreRun : "restored by"

  Dataset {
    bigint id PK
    slug identifier UK
    text title
  }
  DatasetVersion {
    bigint id PK
    bigint dataset_id FK
    int number "unique per dataset"
    char64 sha256 "unique per dataset"
    text source_url
    timestamptz downloaded_at
    char64 observation_file_sha256
    int observation_count
  }
  WeatherStation {
    bigint id PK
    char5 station_id UK "text, leading zeros"
  }
  StationLocation {
    bigint id PK
    bigint version_id FK
    bigint station_id FK
    numeric latitude
    numeric longitude
    numeric elevation
    date valid_from "unique per version and station"
    date valid_to "empty: still valid"
  }
  ClimateObservation {
    bigint id PK
    bigint version_id FK
    bigint station_id FK
    date date "unique per version and station"
    numeric temperature_mean "and 15 other values"
  }
  IngestionRun {
    bigint id PK
    bigint version_id FK "empty when failed"
    text status
    text error
  }
  DatasetMetadata {
    bigint id PK
    bigint version_id FK, UK
    json jsonld
    json data_dictionary
  }
  QualityReport {
    bigint id PK
    bigint version_id FK, UK
    int input_records
    int accepted_records
    int rejected_records
    json data
  }
  ValidationIssue {
    bigint id PK
    bigint version_id FK
    text rule
    text category
    text severity
    date date_from
    date date_to
    int line
  }
  PreservationPackage {
    bigint id PK
    bigint version_id FK
    char64 sha256 UK
    text format_version
  }
  RestoreRun {
    bigint id PK
    char64 package_sha256 "empty if unreadable"
    bigint package_id FK "optional"
    text status
    text target_database
    int original_count
    int restored_count
    json report
    text error
  }
```

## Decisions

**Observations belong to a version.** Every version stores all its observations, even those that
did not change. This costs about 32,000 rows per version for Frankfurt/Main. In return, reading,
exporting and comparing a version needs no reconstruction.

**One column per variable.** The variables are fixed by the DWD format, and each has its own unit
and precision. A table with one row per value would accept new variables without a migration, but
would lose the column types and need 16 times as many rows.

**`NUMERIC`, not floating point.** Values are stored exactly as DWD published them, so a restored
database can be compared exactly.

**Locations belong to a version too.** The history comes from the same archive, and DWD can
correct it. Otherwise, a new version would change what an earlier one says.

**Issues point at dates and lines, not at observations.** A rejected record or an absent day has
no observation row.

**Restores go into a separate database, but their history stays in the main one.** The restored
database can be deleted and created again, and failed attempts are recorded as well. A package from
another installation is not known here, so its checksum is stored and the foreign key is optional.

**Surrogate and natural keys.** Foreign keys use a small generated `id`. The natural key is a
unique constraint. An `id` has no meaning in another database, so preservation packages must use
only natural keys.

**`PROTECT` on every foreign key.** Deleting a version that has observations or history fails.

**One value is stored twice on purpose.** `DatasetVersion.observation_count` can be counted, but
as a stored value it also shows whether rows were lost.

## What the database checks

Django does not run model validation in `bulk_create`, so these rules are database constraints and
apply to all code. `tests/test_constraints.py` breaks every named constraint on purpose.

| Table | Rules |
|---|---|
| `DatasetVersion` | Unique number and checksum per dataset; valid SHA-256; positive number, size and count |
| `WeatherStation` | Unique identifier of five digits |
| `StationLocation` | One entry per start date; possible coordinates; end not before start |
| `ClimateObservation` | One row per version, station and day |
| `IngestionRun` | Known status; `succeeded` and `skipped` need a version |
| `DatasetMetadata` | One per version |
| `QualityReport` | One per version; accepted and rejected records add up to the input |
| `ValidationIssue` | Known category and severity; complete period, end not before start |
| `PreservationPackage` | Unique, valid SHA-256; not empty |
| `RestoreRun` | Known status; valid SHA-256; success needs as many restored as original records |

Implausible measurements, such as 150 % humidity, are **not** blocked. They are a question of data
quality, and the validation rules must be able to see and report them.

Not checked: overlapping location periods. The four stations tried have none. PostgreSQL could
enforce this with an exclusion constraint and the `btree_gist` extension.

## Indexes on observations

Django creates an index for every foreign key. Measurements showed a better set:

| Index | Decision |
|---|---|
| `(version, station, date)`, unique | Kept. Its first column also serves queries by version. |
| `(version)` | Removed as redundant. |
| `(station)` | Replaced by `(station, date)`. |

Median execution time from `EXPLAIN (ANALYZE, BUFFERS)`:

| Query | Django's indexes | Chosen indexes |
|---|---|---|
| One version and station, one year | 0.08 ms | 0.07 ms |
| One version and station, all days, by date | 14.56 ms | 3.82 ms |
| Count the rows of one version | 2.90 ms | 3.60 ms |
| One station, one year, all versions | 26.16 ms | 1.13 ms |
| One month, all stations and versions | 43.21 ms | 3.70 ms |
| Size of all indexes, freshly built | 92 MB | 88 MB |

Counting a version became slightly slower, because the wider index is larger. All other queries
are as fast or faster.

**Method.** Measured on 2026-12-28 with PostgreSQL 17.12 in Docker, default settings, on a Linux
container with 4 CPUs and 15 GiB of memory. The table had 1,264,000 rows: real data of stations
01420, 05792, 01048 and 00044, each copied to 10 versions. Each query ran 7 times; the first run
was discarded, so the data was in memory. Results on other machines will differ.
