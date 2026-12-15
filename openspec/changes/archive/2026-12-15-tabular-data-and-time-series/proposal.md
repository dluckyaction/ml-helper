# Proposal

## Why

Reading a table and preparing a time series are groundwork every topic that
takes data relies on, yet today they are one undocumented module,
`infrastructure/shared/time_series_reader.py`. It mixes reading with
validation, depends on pandas, returns a custom `LoadedSeries` container, and
has no core counterpart explaining what it assumes. `core-foundations` made
room for foundation topics; this change adds the first two, so that
`simplify-syntetos-classification` can rebuild Syntetos-Boylan on them.

The web delivery the architecture defaults to also needs a reader that works
in the browser. A spike in Pyodide 314.0.0 (the runtime marimo 0.25 exports
to) showed that polars runs there, but cannot read Parquet natively, cannot
fetch URLs (neither can pandas), and overflows on daily and weekly durations.
The foundations are designed around those limits from the start.

## What Changes

- Add the foundation topic **`tabular_data`**: reading a table from a local
  path, a URL, or uploaded bytes, in CSV or Parquet.
  - Core: knowledge docstring; `SourceKind` and `TableFormat` enums,
    `URL_PATTERN`; the decisions `source_kind`, `file_name`, and
    `table_format`; `TableReadError`; and the `TabularData` protocol with the
    operations `read` and `columns`.
  - Infrastructure (`infrastructure/shared/tabular_data.py`):
    `PolarsTabularData`, which turns every source into content polars can
    parse (a local path as is, a URL downloaded to bytes, an upload's bytes)
    plus a file name that tells the format. Polars reading options are given
    to its constructor, so the protocol stays library-neutral.
- Add the foundation topic **`time_series`**: turning a table into a series
  of timestamps and values, at any resolution from seconds to years, and
  checking it against an expected period.
  - Core: knowledge docstring; `TimeUnit` and `TimestampFormat` enums, meant
    to feed notebook dropdowns; `Period` (a time unit and a count, such as
    15 minutes or 3 months); `TIMESTAMP_COLUMN` and `VALUE_COLUMN`;
    `SeriesCheck` (rows, duplicate timestamps, missing periods); the
    decision `is_regular`; `SeriesError`; and the `SeriesPreparer` protocol
    with the operations `prepare` and `check`.
  - Infrastructure (`infrastructure/shared/time_series.py`):
    `PolarsTimeSeries`. `prepare` turns every input into date-times with no
    time zone, keeping the local clock, and rejects what is not a usable
    series (missing column, unparseable timestamp, non-numeric or null
    value, no rows); `check` counts duplicates and gaps without resolving
    them, leaving that to each topic.
- Add both topics to the README Knowledge catalog as kind `foundation`.
- Lower the polars requirement to `>=1.33`, the version Pyodide ships, so
  local tests cannot rely on features the browser lacks.
- The change is **additive**: `time_series_reader.py`, `LoadedSeries`, their
  tests, and the Syntetos-Boylan pipeline and notebook stay as they are.

## Capabilities

### New Capabilities

- `tabular-data`: reading a table from a path, URL, or upload in CSV or
  Parquet, the source and format decisions, listing its columns, and the
  errors raised when a table cannot be read.
- `time-series`: preparing a two-part timestamp and value series from a
  table, the rejected inputs, timestamp parsing by format and time zone
  handling, and counting duplicate timestamps and missing periods for a
  chosen period.

### Modified Capabilities

None. `syntetos-classification` keeps its loading requirement until
`simplify-syntetos-classification` moves it onto these foundations, and
`project-baseline` keeps pandas in its dependency list until that change
removes the last pandas user.

## Impact

- **Topics affected:** two new topics, `tabular_data` and `time_series`, both
  of kind **foundation**. Syntetos-Boylan (technique) is not touched.
- **Layers touched:**
  - core: `core/tabular_data.py` and `core/time_series.py`, each with a full
    knowledge docstring, because the knowledge (formats, source kinds,
    timestamps, periods, gaps, time zones) is what the foundations publish.
  - infrastructure: `infrastructure/shared/tabular_data.py` and
    `infrastructure/shared/time_series.py`. They live in `shared/` because
    every topic that takes a table reuses them.
  - entrypoints: not touched. Foundations need no showcase; the notebook
    inputs that use them (period, timestamp format, and column dropdowns) arrive
    with the Syntetos-Boylan rebuild.
- **Dependencies:** polars lowered to `>=1.33`; pyarrow stays, now also
  needed to read Parquet in the browser; pandas stays until the old reader is
  removed. No new dependency: in the browser, marimo's runtime already lets
  urllib download URLs.
- **Tests:** new test modules for both foundations, following the testing
  policy. `tests/test_time_series_reader.py` is untouched.
- **Documents:** `README.md` (two catalog rows) and the local, git-ignored
  `ROADMAP_Nov2026.md` (section 2 decisions recorded; the deferred work added
  to section 3).
- **Deferred to `simplify-syntetos-classification`:** deleting
  `time_series_reader.py` and `LoadedSeries` with their tests; passing
  uploads as bytes plus a name; the period, timestamp format, and column
  dropdowns; gap handling through `check`; dropping pandas.
- **Deferred with no change scheduled (roadmap "Futuribles"):** checking
  protocol conformance with a type checker.
