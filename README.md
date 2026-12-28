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

Phase 1 of 13, project setup, is done: a Django project connected to PostgreSQL, running in
Docker Compose, with a health check and tests. There is no data ingestion yet.

## Architecture

A modular monolith: one Django project, with one application per responsibility.

```mermaid
flowchart LR
  U[Browser or API client] --> W[web: Django]
  W --> P[(db: PostgreSQL)]
  W --> V[/data volume: raw archives and packages/]
  D[DWD Open Data] -. Phase 2 .-> W
```

| Application | Responsibility (implemented in later phases) |
|---|---|
| `datasets` | Datasets, versions and research metadata |
| `ingestion` | Download, integrity checks and parsing |
| `observations` | Weather stations and climate observations |
| `validation` | Quality rules and reports |
| `preservation` | RO-Crate export and restoration |
| `api` | Read-only REST API |
| `dashboard` | Web interface |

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

If port 8000 is in use, change `WEB_PORT` in `.env`.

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
this repository.

[docs/dwd-dataset-findings.md](docs/dwd-dataset-findings.md) describes the format, units, missing
values and open questions.
