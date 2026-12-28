# REST API

Read-only, JSON, no sign-in. Interactive documentation is at `/api/docs/`, the OpenAPI description
at `/api/schema/`.

| Endpoint | Content |
|---|---|
| `GET /api/datasets/` | Datasets with their latest version |
| `GET /api/datasets/{id}/` | One dataset |
| `GET /api/datasets/{id}/metadata/` | Metadata of the latest version (JSON-LD) |
| `GET /api/datasets/{id}/versions/` | All versions of a dataset |
| `GET /api/stations/`, `/{station_id}/` | Stations and their locations |
| `GET /api/observations/` | Daily observations |
| `GET /api/quality-reports/`, `/{id}/` | Quality reports, filter: `version` |
| `GET /api/packages/`, `/{id}/` | Packages |
| `GET /api/packages/{id}/download/` | The package file |

## Observations

| Parameter | Meaning |
|---|---|
| `station` | Five digits, such as `01420`. Selects the latest version of this station. |
| `version` | Id of a version, to read an earlier one |
| `date_from`, `date_to` | Inclusive, `YYYY-MM-DD` |

`station` or `version` is required, so a request never reads the whole table.

```bash
curl "http://localhost:8000/api/observations/?station=01420&date_from=2024-07-01&date_to=2024-07-31"
```

Measured values are strings, such as `"21.4"`, because JSON numbers can lose their exact decimal
form. `null` means that there is no value.

## Pages

Lists have `count`, `next`, `previous` and `results`. `page_size` is 100 by default and at most
1,000.

## Errors

All errors have the same form. An unknown parameter is an error too, so that a typing mistake does
not silently return unfiltered data.

```json
{
  "error": {
    "code": "invalid",
    "message": "The request has invalid parameters.",
    "fields": {"date_to": ["Must not be before date_from."]}
  }
}
```
