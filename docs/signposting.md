# FAIR Signposting

[Signposting](https://signposting.org/FAIR/) gives programs the links that people find by reading a
page: what this is, its license, its metadata and its files. The links are sent in the HTTP header
`Link` and as `<link>` elements in the HTML.

```bash
curl --head http://localhost:8000/datasets/dwd-daily-kl-01420/v1/
```

## Implemented

| Page | Relation | Target |
|---|---|---|
| Landing page of a version | `type` | `https://schema.org/Dataset` and `https://schema.org/AboutPage` |
| | `license` | `https://spdx.org/licenses/CC-BY-4.0` |
| | `describedby` | Metadata (JSON-LD) and data dictionary (CSV) |
| | `item` | Observations (CSV) and preservation packages (ZIP) |
| Metadata files | `describes` | Landing page |
| Data files and packages | `collection` | Landing page |

The tests follow every link to this application and check that it answers, has the promised media
type and points back.

## Not implemented

| Part | Reason |
|---|---|
| `cite-as` | It needs a persistent identifier, such as a DOI. This project has none, and a local address must not pretend to be one. |
| `author` | It should point to a persistent identifier of the author. None was verified. |
| Level 2, link sets | Not needed for this small number of files |

Because `cite-as` is missing, this is a **part of Level 1** and not full compliance.
