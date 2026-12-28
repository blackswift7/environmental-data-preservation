# Evaluation

**English** | [فارسی](evaluation.fa.md)

All numbers were measured on 28 December 2026 with real DWD data. The results for Frankfurt/Main are
in [results/benchmark.json](results/benchmark.json). To repeat them, start the application, run
`demo`, and then:

```bash
docker compose exec web python manage.py benchmark --output /tmp/benchmark.json
```

The command works in a temporary database and deletes it afterwards.

## Setup

| | |
|---|---|
| Machine | Virtual machine, 4 CPUs (Intel Xeon, 2.30 GHz), 15.7 GiB of memory |
| Software | Linux 6.18, Docker, Python 3.12.16, PostgreSQL 17.12 with default settings |
| Data | Station 01420, version 1: 31,705 daily records with 16 values each |
| Repetitions | 5; queries 20. The tables show the median and the range. |

Results on other machines will differ. The ratios are more useful than the absolute times.

## 1. Does a restored dataset equal the original?

Four stations were downloaded, packaged and restored into a separate, empty database.

| Station | Original | Restored | Missing | Added | Changed | Identical documents | Same package on export |
|---|---:|---:|---:|---:|---:|---:|---|
| 00044 Großenkneten | 20,808 | 20,808 | 0 | 0 | 0 | 9 of 9 | Yes |
| 01048 Dresden-Klotzsche | 28,184 | 28,184 | 0 | 0 | 0 | 9 of 9 | Yes |
| 01420 Frankfurt/Main | 31,705 | 31,705 | 0 | 0 | 0 | 9 of 9 | Yes |
| 05792 Zugspitze | 45,703 | 45,703 | 0 | 0 | 0 | 9 of 9 | Yes |

The nine documents are the observations, locations, metadata with provenance, data dictionary (two
formats), quality report, quality issues, configuration and version. They are compared byte for
byte.

This compares the software with itself: an error made in both directions could stay hidden. One
independent check was therefore made. The 364 yearly values behind the charts of Frankfurt/Main
were calculated again directly from DWD's original file, without code of this project. All agreed.

## 2. Is a damaged package noticed?

In 1,000 copies of the package, one randomly chosen bit was changed. All 1,000 were refused.

| Package | Without a known checksum | With a known checksum |
|---|---|---|
| Unchanged | Accepted | Accepted |
| Second half missing | Refused | Refused |
| A file removed | Refused | Refused |
| A file added | Refused | Refused |
| A value changed | Refused | Refused |
| **A value and the manifest changed** | **Accepted** | Refused |

The last row is the important limit: the package can prove that it was not damaged by accident, but
not that nobody changed it on purpose. For that, the checksum must come from a separate source.

## 3. How long does preservation take?

| Step | Median | Range |
|---|---:|---:|
| Create the package | 390 ms | 388 to 393 ms |
| Check the package | 13 ms | 13 to 14 ms |
| Write it to the database | 1,924 ms | 1,847 to 2,268 ms |
| Read it back and compare | 230 ms | 214 to 254 ms |

The package has 1.52 MB, its content 3.58 MB unpacked. A recovery run in the application takes
longer than these steps, because it also compares with the original database and exports the result
again.

## 4. One by one or in bulk?

31,705 observations were stored in one transaction, which was then undone.

| Method | Median | Range |
|---|---:|---:|
| `save()` for each record | 8,745 ms | 7,803 to 12,008 ms |
| `bulk_create` in batches | 1,219 ms | 1,215 to 1,242 ms |

Storing in bulk is about 7 times faster, because it needs far fewer round trips to the database. The
price: Django does not validate each object, so the rules are database constraints. See
[database-design.md](database-design.md).

## 5. With or without an index?

One year of one station (366 rows) was read from 1,268,200 rows. The table held 40 copies of the
real dataset.

| Table | Median | Range |
|---|---:|---:|
| With indexes | 0.88 ms | 0.71 to 1.32 ms |
| Without indexes | 49.2 ms | 47.8 to 64.9 ms |

The index makes this query about 56 times faster. With only one version of one station, the
difference would be much smaller.

## Limits of this evaluation

- One machine and one DWD product.
- The data was in memory; reading from a cold disk was not measured.
- The restoration used the same software version as the export.
- Times include Python and Django, not only the database.
