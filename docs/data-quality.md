# Data quality

## Three kinds of findings

| Category | Meaning | What happens to the data |
|---|---|---|
| Missing | The source has no value or no record | `NULL`, or no row |
| Invalid | The value or record cannot be right | Depends on the rule, see below |
| Unusual | Possible, but rare for the month | Stored unchanged and flagged |

Outliers are never removed. The unusual values of Frankfurt/Main include the cold winters of 1940,
1942 and 1956, which are part of the climate record.

## Rules

| Rule | Severity | Effect |
|---|---|---|
| `malformed_record` | error | Record rejected |
| `wrong_station` | error | Record rejected |
| `invalid_date` | error | Record rejected |
| `duplicate_record`: identical to an earlier one | warning | First kept, others rejected |
| `conflicting_record`: same date, other values | error | All records of the date rejected |
| `unreadable_value` | error | Value becomes `NULL` |
| `out_of_range` | error | Kept |
| `unknown_code` | error | Kept |
| `inconsistent_values`, such as minimum above maximum | error or warning | Kept |
| `precipitation_without_form` | warning | Kept |
| `unusual_value` | warning | Kept |
| `missing_value` | warning | `NULL` |
| `not_yet_measured` | info | `NULL` |
| `absent_day` | warning | No row |

Rejected lines and unreadable values are stored as text in `ValidationIssue.raw_value`, with their
line number. Consecutive days with the same missing variable are one issue with a period.

The whole ingestion stops when the columns changed, when more than 1 % of the records are
rejected, or when more than 1 % of the values of one variable are unreadable. That many problems
suggest a changed file format rather than single errors.

Limits are set in [`rules.toml`](../apps/validation/rules.toml). The report stores the rules that
were used. A report is written once, with its version; changed rules apply to new versions only.

### Where the limits come from

- **Ranges** follow the allowed values in DWD's `formate_kl.html`, a format description of the
  related subdaily data. Two limits are stricter, because they follow from the definition of the
  variable: humidity up to 100 % (DWD allows 110) and cloud cover up to 8 eighths (DWD allows 10).
  The document gives no range for mean wind speed in m/s; it uses the range of the gust.
- **Precipitation form codes** follow DWD's `code_kl.pdf`.
- **Quality levels** follow the description of the daily dataset.
- **Unusual values** use Tukey's fences: further than 3 times the interquartile range from the
  quartiles of the same calendar month. The factor 3 is the usual choice for "far out" values.

### Deliberately not reported

- **Ground minimum above air minimum.** This occurs on 2,721 days in Frankfurt/Main.
- **A precipitation form with an amount of 0**, on 5,500 days. It probably means traces too small
  to measure; DWD's documents do not say so explicitly.
- **Unusual precipitation, snow or wind.** Precipitation and snow are zero on most days, so the
  method would flag 2,674 and 1,556 ordinary days.

## Metrics

| Metric | Definition |
|---|---|
| Input records | Non-empty lines after the header |
| Accepted | Records stored in the database |
| Rejected | Records not stored. Input = accepted + rejected |
| With warnings | Accepted records with at least one issue of severity warning or error, including missing values |
| Duplicates | Records beyond the first with the same date, whether identical or conflicting |
| Calendar days | Days from the first to the last accepted record, both included |
| Absent days | Calendar days without an accepted record |
| Missing, per variable | Accepted records in which the source marks the value as missing |
| At start, per variable | The part of these before the first value of the variable |
| Unreadable, per variable | Values that were not usable numbers |
| Processing time | Reading and checking, without download and storage |

A missing quality level is counted, but is only an issue if there is a value it should describe.

## Transformations

| Step | From | To |
|---|---|---|
| Text encoding | ISO-8859-1 | Unicode |
| Column names and cells | Padded with spaces | Trimmed |
| Station identifier | `1420` | `01420` |
| Date | `YYYYMMDD` text | `date` |
| Measurements | Text | Exact `numeric`, no rounding or unit conversion |
| Codes | Text | Integer |
| Missing marker | `-999`; also `9` for the precipitation form | `NULL` |
| Unreadable value | Text | `NULL`, text kept in the issue |
| Record order | File order | By date |

The original archive is kept unchanged, so each step can be repeated and checked.

## Results with real data

Archives downloaded on 2026-12-28.

| | 01420 Frankfurt/Main | 05792 Zugspitze | 01048 Dresden-Klotzsche | 00044 Großenkneten |
|---|---|---|---|---|
| Input and accepted records | 31,705 | 45,703 | 28,184 | 20,808 |
| Rejected | 0 | 0 | 0 | 0 |
| With warnings | 1,626 | 3,139 | 1,422 | 11,878 |
| Unusual values | 14 | 29 | 29 | 25 |
| `out_of_range` | 0 | 36 | 0 | 0 |
| `unknown_code` | 0 | 0 | 84 | 0 |
| `inconsistent_values` | 0 | 1 | 1 | 0 |

- **Zugspitze:** 36 days between 1990 and 2001 have a mean humidity of exactly 101 %.
- **Dresden-Klotzsche:** 84 days between 1967 and 1990 have precipitation form 5, which
  `code_kl.pdf` does not define.
- **Both** have one day on which the mean wind speed is above the maximum gust.

These are observations about the published files, not claims that DWD made an error.

All 2,022,400 stored values were compared with the raw files by a separate script. None differed.

## Limitations

- Quartiles use the whole series of a station. Relocations, new instruments and climate change
  are not taken into account.
- Months with fewer than 100 values are not searched for unusual values.
- There is no comparison with neighbouring stations.
