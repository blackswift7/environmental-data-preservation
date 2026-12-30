# Environmental Research Data Preservation Platform

**English** | [فارسی](README.fa.md)

[![CI](https://github.com/blackswift7/environmental-data-preservation/actions/workflows/ci.yml/badge.svg)](https://github.com/blackswift7/environmental-data-preservation/actions/workflows/ci.yml)

**[Open the live demo](https://blackswift7.github.io/environmental-data-preservation/)**: a read-only copy with real data. Nothing to install.

> Can an environmental dataset be transferred to a new environment and restored without losing its
> scientific data, metadata, provenance, or integrity?

**For the data tested here: yes.** This application downloads real daily weather records, checks
and describes them, packs them into one file and restores that file into an empty database. It
then compares every value with the original. For four German weather stations, all 126,400 records
came back unchanged, together with their metadata, provenance and quality reports.

![Overview page with a stripe for every year from 1935 to 2025, and the result of the latest recovery test](docs/images/overview.png)

> This is an independent educational portfolio project. It is inspired by research data
> infrastructure initiatives but is not affiliated with Senckenberg, NFDI4Earth, SEND Earth Data
> or Deutscher Wetterdienst.

## Summary

| | |
|---|---|
| **Problem** | A database backup can be restored, but it does not explain what the values mean, where they came from or whether they are complete. A CSV file loses even more. |
| **Goal** | Show, with measurements, that a dataset can move to another database together with everything needed to understand and check it. |
| **Data** | Daily climate observations of Deutscher Wetterdienst (DWD), for example Frankfurt/Main since 1935 |
| **Method** | Versioned ingestion, quality checks, schema.org metadata, an RO-Crate package with checksums, and restoration into a separate database with a full comparison |
| **Built with** | Python 3.12, Django 5.2 LTS, Django REST Framework, PostgreSQL 17, Pandas, Bootstrap, Chart.js, Docker, pytest, GitHub Actions |
| **State** | A complete prototype: every step from download to verified restoration works |

## Results

Measured with real data on 28 December 2026. [docs/evaluation.md](docs/evaluation.md) describes
the method, the hardware and the limits.

**Is anything lost?**

| Station | Records | Package | Missing, added or changed | Identical documents |
|---|---:|---:|---:|---:|
| 00044 Großenkneten | 20,808 | 0.87 MB | 0 | 9 of 9 |
| 01048 Dresden-Klotzsche | 28,184 | 1.38 MB | 0 | 9 of 9 |
| 01420 Frankfurt/Main | 31,705 | 1.52 MB | 0 | 9 of 9 |
| 05792 Zugspitze | 45,703 | 2.06 MB | 0 | 9 of 9 |

Exporting the restored version again gives a package with the same SHA-256 checksum.

**Is damage noticed?** 1,000 packages with one wrong bit each were all refused, and so were
packages with a missing, added or changed file. A forger who also rewrites the checksum list is
only noticed if the original checksum is known from elsewhere.

**How fast is it?** Median for the 31,705 records of Frankfurt/Main:

| Operation | Time |
|---|---:|
| Create the package | 0.39 s |
| Check the package | 0.01 s |
| Restore it into the database | 1.92 s |
| Store the records in bulk, instead of one by one | 1.22 s instead of 8.74 s |
| Read one year out of 1.27 million rows with an index, instead of without | 0.9 ms instead of 49 ms |

## What this project shows

- **Reproducible data processing.** The original archive is kept, versions never change, and
  ingesting the same file twice changes nothing.
- **Honest data quality.** Missing, impossible and unusual values are told apart. Nothing is
  corrected silently.
- **Standards, with evidence.** The package has no violation of a required rule in the RO-Crate
  validator. What is *not* followed is documented too.
- **Database design from measurements.** Constraints protect the structure, and the indexes were
  chosen by comparing query plans.
- **Tested software.** 282 automated tests run against a real PostgreSQL database, on every push.

## Quick start

You need [Docker](https://docs.docker.com/get-started/get-docker/) with Docker Compose and Git. On
Windows, use Docker Desktop and run the commands in PowerShell.

1. Get the code.

   ```bash
   git clone https://github.com/blackswift7/environmental-data-preservation.git
   ```

   ```bash
   cd environmental-data-preservation
   ```

2. Create the configuration file `.env` with random passwords.

   ```bash
   docker run --rm -v "${PWD}:/app" -w /app python:3.12-slim python scripts/init_env.py
   ```

3. Start the application. The first start downloads and builds the images, which takes a few
   minutes.

   ```bash
   docker compose up --build --detach --wait
   ```

4. Run the whole cycle with real data: download, check, describe, package, restore, compare. This
   needs internet access and takes well under a minute.

   ```bash
   docker compose exec web python manage.py demo
   ```

5. Open <http://localhost:8000>.

The demo ends with this report:

```text
Recovery report, run 1: succeeded
  Observations:          31705 original, 31705 restored
  Missing/added/changed: 0/0/0
  Identical documents:   9 of 9
  Same as original database:   yes
  Same package when exported:  yes
```

DWD adds new data once a year, so your numbers can be higher.

**GitHub Codespaces.** Choose *Code*, *Codespaces*, *Create codespace*. Step 2 runs automatically;
continue with step 3 and open port 8000 from the *Ports* tab. Set `DJANGO_ALLOWED_HOSTS` and
`DJANGO_CSRF_TRUSTED_ORIGINS` in `.env` if the page or the sign-in is refused; `.env.example`
shows the format.

**Port 8000 is in use?** Change `WEB_PORT` in `.env`.

**Stop** with `docker compose down`. This keeps the data. With `--volumes`, it also deletes the
database and all stored files.

### Use the administrator functions

Everyone can read everything. Creating packages and running recovery tests in the browser needs an
administrator:

```bash
docker compose exec web python manage.py createsuperuser
```

Then choose *Sign in* and open the *Packages* tab of a dataset.

## Web interface

| Page | Content |
|---|---|
| Overview | The research question, the latest answer, and all datasets |
| Metadata | Source, license, history of the data, locations, variables |
| Explore data | Temperature, precipitation and completeness for any station and period |
| Data quality | Completeness by year and every issue that was found |
| Packages | Download, content, checksum and recovery tests |
| Recovery history | A report for every attempt, including refused ones |

![Explore page with temperature, precipitation and completeness for each year](docs/images/explore.png)

![Quality page with the completeness of 16 variables in each year](docs/images/quality.png)

![Recovery report: 31,705 of 31,705 records restored, nothing changed](docs/images/recovery.png)

## Architecture

A modular monolith: one Django project, with one application per responsibility.

```mermaid
flowchart LR
  D[DWD Open Data] --> I[ingestion]
  I --> Q[validation]
  Q --> P[(PostgreSQL)]
  P --> W[dashboard and api]
  P --> E[preservation: export]
  E --> Z[/RO-Crate package/]
  Z --> R[preservation: restore]
  R --> N[(Separate PostgreSQL database)]
  N -. compare .-> Z
```

| Application | Responsibility |
|---|---|
| `ingestion` | Download, integrity checks and parsing |
| `validation` | Quality rules and reports |
| `datasets` | Datasets, versions, metadata and provenance |
| `observations` | Weather stations, their locations and the observations |
| `preservation` | RO-Crate export, restoration, comparison and benchmark |
| `api` | Read-only REST API |
| `dashboard` | Web interface and FAIR Signposting |

### Database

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
```

## API

The API is read-only. Interactive documentation: <http://localhost:8000/api/docs/>.

```bash
curl "http://localhost:8000/api/observations/?station=01420&date_from=2024-07-01&date_to=2024-07-31"
```

| Endpoint | Content |
|---|---|
| `/api/datasets/` | Datasets, with `/{id}/`, `/{id}/metadata/` and `/{id}/versions/` |
| `/api/stations/` | Stations and their location history |
| `/api/observations/` | Daily values by `station` or `version`, `date_from` and `date_to` |
| `/api/quality-reports/` | Quality reports |
| `/api/packages/` | Packages, with `/{id}/download/` |

## Commands

Run each with `docker compose exec web python manage.py` in front.

| Command | Effect |
|---|---|
| `demo --station 01420` | The whole cycle |
| `ingest_dwd --station 05792` | Add a station |
| `quality_report --station 01420` | Show the quality report |
| `dataset_metadata --station 01420` | Show the metadata |
| `create_package --station 01420` | Export a package |
| `restore_package PATH --sha256 CHECKSUM` | Check and restore a package. `--check-only` only checks it. |
| `export_site FOLDER --url ADDRESS` | Write a read-only copy of the web interface as plain files. [demo-site.yml](.github/workflows/demo-site.yml) uses it. |
| `benchmark` | Repeat the measurements. Takes about two minutes. |

## Documentation

| Document | Content |
|---|---|
| [Evaluation](docs/evaluation.md) | Experiments, results and limits |
| [Preservation](docs/preservation.md) | Package format, restoration, RO-Crate |
| [Data quality](docs/data-quality.md) | Metrics, rules and results for four stations |
| [Metadata](docs/metadata.md) | Origin and limits of each field, provenance |
| [Database design](docs/database-design.md) | Entities, constraints and indexes |
| [API](docs/api.md) | Filters, pages and errors |
| [FAIR Signposting](docs/signposting.md) | What is implemented and what is not |
| [DWD data](docs/dwd-dataset-findings.md) | Format, units and open questions of the source |

## Development

Run these while the application is running.

```bash
docker compose exec web pytest
```

```bash
docker compose exec web ruff check .
```

The database password is set when the database is first created. Changing it in `.env` later does
not change it in an existing database.

### Dependencies

`requirements/*.in` lists the direct dependencies and `requirements/*.txt` pins every version. To
update the pins, use [uv](https://docs.astral.sh/uv/):

```bash
uv pip compile --universal --python-version 3.12 --upgrade requirements/base.in -o requirements/base.txt
```

```bash
uv pip compile --universal --python-version 3.12 --upgrade requirements/dev.in -o requirements/dev.txt
```

## Limits

- **A prototype.** It was tested with one DWD product and four stations, on one
  Linux machine and in GitHub Actions. Docker Desktop on Windows and Codespaces are supported by
  design, but were not tried yet.
- **No long-term archive.** Files are kept on one disk. There are no copies in other places and no
  regular integrity checks.
- **Integrity, not authenticity.** Packages are not signed.
- **No persistent identifier.** There is no DOI, so the project does not claim to be fully FAIR.
- **Same software.** Packages were restored with the software that wrote them. Another program can
  read them, but restoring them that way was not tested.
- **Climate values are not homogenized.** Stations were moved and methods changed, so long trends
  need care.

## Next steps

Signed packages, scheduled integrity checks, a DOI from a test repository, other DWD products, and
a faster restoration with PostgreSQL `COPY`.

## Data source and license

Data: Deutscher Wetterdienst (DWD), Climate Data Center,
[daily station observations for Germany](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/historical/),
licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). No DWD data files are
stored in this repository. When you use or pass on the data, include the attribution that DWD
[asks for](https://www.dwd.de/DE/service/rechtliche_hinweise/vorlagen_quellenangabe.html):

> Quelle: Deutscher Wetterdienst

The charts in the screenshots show values calculated from this data.

The code is © 2026 blackswift7, all rights reserved. You may view, download and run it to evaluate
it; any other use needs permission. See [LICENSE](LICENSE).
