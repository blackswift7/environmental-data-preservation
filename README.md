# Environmental Research Data Preservation Platform

Can an environmental dataset be transferred to a new environment and restored without losing its
scientific data, metadata, provenance, or integrity?

This project explores that question with real daily climate observations from the Frankfurt/Main
weather station (DWD station 01420). It will ingest, validate, document, preserve, export and
restore them.

> This is an independent educational portfolio project. It is inspired by research data
> infrastructure initiatives but is not affiliated with Senckenberg, NFDI4Earth, SEND Earth Data
> or Deutscher Wetterdienst.

## Status

Phases 1 to 5 of 13 are done: the project setup, the ingestion of real DWD archives with
versioning and integrity checks, the database design, data quality reports, and research metadata with provenance.

## Architecture

A modular monolith: one Django project, with one application per responsibility.

```mermaid
flowchart LR
  U[Browser or API client] --> W[web: Django]
  W --> P[(db: PostgreSQL)]
  W --> V[/data volume: raw archives and packages/]
  D[DWD Open Data] --> W
```

| Application | Responsibility |
|---|---|
| `datasets` | Datasets, versions, research metadata and provenance |
| `ingestion` | Download, integrity checks and parsing |
| `observations` | Weather stations, their location history and climate observations |
| `validation` | Quality rules and reports |
| `preservation` | RO-Crate export and restoration (planned) |
| `api` | Read-only REST API (planned) |
| `dashboard` | Web interface (planned) |

## Quick start

You need Docker with Docker Compose. On Windows, use Docker Desktop.

1. Create your configuration.

   ```bash
   cp .env.example .env
   ```

   Then open `.env` and set `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD` to long random values.
   If you have Python, `python scripts/init_env.py` does both steps. In GitHub Codespaces this
   runs automatically.

2. Start the application.

   ```bash
   docker compose up --build
   ```

3. Open <http://localhost:8000/health/>. The answer is `{"status": "ok", "database": "ok"}`, or
   HTTP 503 when the database is unreachable.

4. In a second terminal, ingest the Frankfurt/Main data.

   ```bash
   docker compose exec web python manage.py ingest_dwd --station 01420
   ```

If port 8000 is in use, change `WEB_PORT` in `.env`.

## Ingestion

`ingest_dwd` looks the station's archive up in the DWD directory, downloads it, checks it and
stores its observations. `--url` selects a specific archive instead. The source and all limits can
be changed in `.env`; see `.env.example`.

- **Repeatable.** An archive is identified by its SHA-256 checksum. Ingesting the same one again
  is recorded as `skipped` and changes nothing.
- **Versioned.** A changed archive becomes a new version. Earlier versions stay as they were. DWD
  may publish an archive in which only the metadata changed; equal `observation_file_sha256`
  values reveal this.
- **Raw data is kept.** The original ZIP is stored as `raw/<sha256>.zip` in the data volume.
- **All or nothing.** A version and its observations are stored in one transaction.
- **Strict about structure.** Damaged archives, unsafe paths, excessive sizes and changed columns
  stop the ingestion. The reason is recorded in the `IngestionRun`. Problems in single records
  and values are reported instead; see [Data quality](#data-quality).
- **Missing values.** `-999` becomes `NULL`. Days without a row in the source get no row here.

The archive format has no signature. The checksum shows that a file has not changed since it was
downloaded, not that DWD created it; for that, the download relies on HTTPS.

## Data quality

Every version gets a quality report. It separates **missing** values, **invalid** values and
values that are **unusual** but possible. Nothing is corrected or removed silently: impossible
values are kept and flagged, and the source text of anything unusable is stored.

```bash
docker compose exec web python manage.py quality_report --station 01420
```

Use `--format json` for the machine-readable report and `--number` for an earlier version. The
rules are in [apps/validation/rules.toml](apps/validation/rules.toml).

[docs/data-quality.md](docs/data-quality.md) defines every metric, rule and transformation, and
shows results for four real stations.

## Metadata and provenance

Every version is described with [schema.org](https://schema.org/) terms in JSON-LD: source,
license, attribution, coverage, variables, quality summary, and how the data was downloaded,
converted and checked. A data dictionary explains each column, including how DWD measured it in
different periods.

```bash
docker compose exec web python manage.py dataset_metadata --station 01420
```

```bash
docker compose exec web python manage.py dataset_metadata --station 01420 --show dictionary-csv
```

[docs/metadata.md](docs/metadata.md) lists the origin and the limits of each field.

## Database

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
  DatasetVersion |o--o{ RestoreRun : "restored as"
```

[docs/database-design.md](docs/database-design.md) explains the decisions, the constraints and the
measured choice of indexes.

## Development

Run these while the application is running.

```bash
docker compose exec web pytest
```

```bash
docker compose exec web ruff check .
```

`docker compose down` stops the application and keeps the database. Adding `--volumes` deletes the
database and all stored archives.

The PostgreSQL password is set when the database is first created. Changing it in `.env` later
does not change it in an existing database.

## Dependencies

| Component | Version |
|---|---|
| Python | 3.12 |
| Django | 5.2 LTS |
| PostgreSQL | 17 |

`requirements/*.in` lists the direct dependencies and `requirements/*.txt` pins every version.
Libraries for later phases are added when they are first used. To update the pins, use
[uv](https://docs.astral.sh/uv/):

```bash
uv pip compile --universal --python-version 3.12 --upgrade requirements/base.in -o requirements/base.txt
```

```bash
uv pip compile --universal --python-version 3.12 --upgrade requirements/dev.in -o requirements/dev.txt
```

## Data source and attribution

Data: Deutscher Wetterdienst (DWD), Climate Data Center,
[daily station observations for Germany](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/historical/),
licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). No DWD data is stored in
this repository. When you use or pass on the data, include the attribution that DWD
[asks for](https://www.dwd.de/DE/service/rechtliche_hinweise/vorlagen_quellenangabe.html):

> Quelle: Deutscher Wetterdienst

[docs/dwd-dataset-findings.md](docs/dwd-dataset-findings.md) describes the format, units, missing
values and open questions.
