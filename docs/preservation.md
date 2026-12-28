# Preservation and restoration

A package is one ZIP file that contains everything needed to understand a dataset version, check it
and restore it without the database it came from.

## Content

| File | Content |
|---|---|
| `ro-crate-metadata.json` | Describes the package and how its parts belong together (RO-Crate 1.3) |
| `data/raw/*.zip` | The original archive of DWD, unchanged |
| `data/observations.csv` | The processed observations |
| `data/stations.csv` | The location history of the station |
| `metadata/metadata.json` | Metadata and provenance (schema.org, JSON-LD) |
| `metadata/data-dictionary.json`, `.csv` | Meaning, unit and codes of every column |
| `metadata/quality-report.json` | Summary of the quality checks |
| `metadata/quality-issues.csv` | Every issue that was found |
| `metadata/processing-configuration.json` | The rules and limits that were used |
| `metadata/version.json` | Identity, source and checksums |
| `README.md` | Introduction for people |
| `package-format.txt` | Version of this layout |
| `manifest-sha256.txt` | Checksum of every other file |

Only open formats are used: ZIP, CSV, JSON and plain text. Without this software, the files can be
checked on Linux after unpacking:

```bash
sha256sum --check manifest-sha256.txt
```

## The same content gives the same file

Rows are sorted by natural keys, numbers are written exactly as the database stores them, and the
ZIP has a fixed date. No internal `id` and no export time are included. Exporting a version twice
therefore gives the same bytes and the same checksum, even from a restored database.

This makes a strong and simple test possible: if a restored version exports to the same checksum,
nothing that belongs to the package was lost. The compressed bytes can differ between versions of
the compression library zlib. In that case, the comparison of the unpacked documents still works.

## Restoration

```bash
docker compose exec web python manage.py create_package --station 01420
```

```bash
docker compose exec web python manage.py restore_package PATH --sha256 CHECKSUM
```

`create_package` prints the path and the checksum. The restoration has these steps:

1. Check the ZIP: checksum, sizes, unsafe paths, manifest, format version, original archive.
2. Create the separate database `<POSTGRES_DB>_restored`. The original database is never written
   to, except for the entry in the recovery history.
3. Write everything in one transaction. After an error, nothing remains.
4. Read everything back and compare it with the package, value by value and byte by byte.
5. If the original version still exists here, compare with it too, and export again.

The run only counts as successful if every comparison agrees. A package that is already in the
target database is refused; `--reset` empties the target first.

### What the comparison can and cannot show

| Question | Answered by |
|---|---|
| Was the file damaged on the way? | Checksums in the manifest |
| Is it really the exported file? | Only by `--sha256`, with a checksum received separately |
| Do both databases say the same? | Comparison of all documents |
| Is the data scientifically correct? | Not answered here; see [data-quality.md](data-quality.md) |

The checksums protect against accidents. Someone who changes the data on purpose can write a new
manifest. That would need a signature.

## RO-Crate

The package was checked with [roc-validator](https://github.com/crs4/rocrate-validator), for real
data and in the automated tests: no violation of a **required** rule. These **recommended** rules
are not followed:

| Recommendation | Reason |
|---|---|
| The publisher of the package is an organization with a URL | There is no such organization, and none was invented |
| The publisher has a contact | Same reason |
| Organizations are identified by a ROR id | The id of DWD was not verified |
| The manifest has a size | Its size cannot be known when the description is written, because the manifest contains the checksum of the description |
| Places have a `Geometry` | Coordinates are given as `GeoCoordinates` of schema.org |

The provenance uses schema.org actions. No separate profile, such as Workflow Run RO-Crate, is
claimed.
