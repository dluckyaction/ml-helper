# Design

## Context

See proposal.md for motivation. Today `infrastructure/shared/time_series_reader.py`
reads CSV or Parquet with pandas from a path, a URL, or a file-like object
carrying a `.name`, checks the two requested columns, and returns
`LoadedSeries(dates, values)`. Its only user is the Syntetos-Boylan pipeline;
the notebook wraps uploads in a `BytesIO` with a `.name` attribute to fit it.

The web delivery the architecture defaults to is a marimo WebAssembly export.
marimo 0.25 loads **Pyodide 314.0.0** (Python 3.14). A spike ran the relevant
calls inside that exact Pyodide under Node:

| Check | Result in Pyodide 314.0.0 |
| --- | --- |
| polars version shipped | 1.33.1 (local lock: 1.44.2) |
| `pl.read_csv(bytes)`, `.lazy()`, `group_by` | OK |
| `str.to_date()` inference, `read_csv(try_parse_dates=True)` | OK |
| `str.to_datetime()` | OK |
| `pl.read_parquet(bytes)` | fails: the build has no native Parquet reader |
| `pl.read_parquet(bytes, use_pyarrow=True)` | OK (pyarrow 22.0.0 ships) |
| `upsample` / `date_range` with `1d` or `1w` | fails: `Could not convert 86400000000 to usize` (32-bit target) |
| `upsample` / `date_range` with `1mo` | OK |
| `diff().dt.total_days()`, `is_duplicated()` | OK |
| `pl.read_csv(url)`, `pd.read_csv(url)`, `urllib.urlopen(url)` | fail: `TLS not supported in this environment` |
| `pyodide.http.pyfetch(url)` → bytes → `pl.read_csv` | OK |

Task 1 then ran a marimo WebAssembly export of a throwaway notebook in a real
browser (2026-12-05, `sys.platform == "emscripten"`). All 30 checks passed:

| Check in the browser | Result |
| --- | --- |
| `urllib.request.urlopen(url).read()` **before** any patch | OK: marimo's WebAssembly runtime already routes urllib through the browser |
| the same after `pyodide_http.patch_all()`, then `pl.read_csv(bytes)` | OK |
| `pl.read_parquet(bytes, use_pyarrow=True)` | OK |
| the D9 unit numbers on all 13 `check` scenarios of the spec (second to year, 15 minutes, 3 months, the daylight saving hour) | OK, counts equal the spec |
| the D8 rules: inference with offsets removed, day first, ISO `T`, per-row `coalesce` of month-first patterns, `%Y-%m`, `replace_time_zone(None)`, `pl.from_epoch`, year to 1 January, date to date-time | OK |

Timestamp parsing measured locally with polars 1.44, `str.to_datetime()`
without a format:

| Input | Result |
| --- | --- |
| `2025-01-03`, `2025-01-03 10:00`, `2025-01-03 10:00:05`, `2025-01-03T10:00:05`, `2025-01-03T10:00:05.123` | parsed; a date alone becomes 00:00 |
| `13/04/2025`, `13/04/2025 10:00`, `13/04/2025 10:00:05` | parsed day first |
| `03/04/2025` | 3 April, day first, no warning |
| `04/13/2025 10:00`, `2025-01` | fail: no format found |
| `2025-01-03T10:00:05Z`, `2025-01-03T10:00:05+01:00` | parsed **and converted to UTC** (`+01:00` 10:00 becomes 09:00 UTC) |
| explicit `%d/%m/%Y` on `13/04/2025 10:00`, or `%d/%m/%Y %H:%M` on `13/04/2025` | fail: an explicit format must match exactly |
| offset removed from the text first, then parsed | local clock kept (`01:30+01:00` → `01:30`) |
| zone-aware column, `dt.replace_time_zone(None)` | local clock kept |
| `pl.from_epoch(1735898400, time_unit="s")` | 2025-01-03 10:00:00 |

## Goals / Non-Goals

**Goals:**

- Core protocols that name the operations of each foundation and leave the
  data representation to infrastructure.
- One reading path for every source kind, and the same behavior locally and
  in the browser.
- Time series at any resolution from seconds to years, with one timestamp
  type for all of them.
- Choices a user makes in a notebook (time unit, timestamp format) available
  as core enums, ready to become dropdowns.

**Non-Goals:**

- Moving Syntetos-Boylan onto the foundations, deleting the old reader, or
  dropping pandas (all in `simplify-syntetos-classification`).
- Resolving duplicates or gaps (aggregation, filling, interpolation).
- Converting between time zones, and resolutions finer than a second for
  periods (timestamps themselves keep microseconds).
- File formats other than CSV and Parquet.
- Checking protocol conformance with a type checker (roadmap "Futuribles").
- An automated test in the browser runtime.

## Decisions

### D1. Core protocols name operations; infrastructure picks the representation

Each foundation has one core `Protocol` listing the operations its concept
supports, generic over the representation:

```python
# core/tabular_data.py
class TabularData[TableT](Protocol):
    def read(self, source: str | Path | bytes, *, name: str | None = None) -> TableT: ...
    def columns(self, table: TableT) -> tuple[str, ...]: ...

# core/time_series.py
class SeriesPreparer[TableT, SeriesT](Protocol):
    def prepare(self, table: TableT, time_column: str, value_column: str,
                timestamp_format: TimestampFormat = TimestampFormat.AUTO) -> SeriesT: ...
    def check(self, series: SeriesT, period: Period) -> SeriesCheck: ...
```

- Ports use the Python 3.12 generic syntax: no `TypeVar` declarations and no
  variance markers. Python ignores both at runtime and the project runs no
  type checker, so they would only add reading cost.
- Infrastructure provides one plain class per protocol, `PolarsTabularData`
  and `PolarsTimeSeries`, without inheriting from the protocol and without
  module-level shortcut functions, so there is one way to call each foundation.
- Only plain core types cross back into core: `tuple[str, ...]`,
  `SeriesCheck`, `Period`, and the enums.
- Conformance is enforced by review.
- Alternatives: a callable port (`__call__`) for the reader, rejected because
  the reader has two operations; `Any` instead of type parameters, rejected
  because the parameters document what flows between the two foundations
  (`TabularData[T]` produces the `T` that `SeriesPreparer[T, S]` takes).

### D2. Polars only; Parquet through pyarrow

Both implementations use polars. Parquet is read with
`pl.read_parquet(..., use_pyarrow=True)` everywhere, not only in the browser,
so local tests exercise the same path. The polars requirement drops to
`>=1.33` to match Pyodide.

- Alternatives: keeping pandas (it fails on URLs in the browser just like
  polars and adds nothing here); branching to native Parquet locally (two
  paths, one untested).

### D3. Every source becomes content plus a file name

`read` works in two steps. Step 1 depends on the source kind; step 2 is the
same for all:

```
PATH    -> the path itself (polars reads the file)   + name from the path
URL     -> bytes downloaded with urllib              + name from the URL path
UPLOAD  -> the bytes given                           + name given (required)
           |
           v
READERS[table_format(name)](content, **options)  -> table
```

- `READERS` maps `TableFormat` to `pl.read_csv` and to
  `partial(pl.read_parquet, use_pyarrow=True)`.
- The reader never parses dates (`try_parse_dates` is not set), so
  timestamps reach `prepare` as the text or the Parquet type they were stored
  with.
- An explicit `name` overrides the name taken from a path or URL.
- Polars, OS, and download exceptions are wrapped in `TableReadError` with
  `raise ... from exc`.
- Uploads become `read(upload.contents, name=upload.name)`, which removes the
  `BytesIO` workaround once the notebook moves (next change).

### D4. URLs are downloaded with urllib, which marimo makes work in the browser

In the browser, WebAssembly code cannot open network connections and Pyodide
has no TLS, so no library can fetch a URL itself. Only the browser's own
`fetch` or `XMLHttpRequest` can. marimo's WebAssembly runtime already routes
urllib through the browser (task 1), so `read` downloads with
`urllib.request.urlopen(url).read()` everywhere: one synchronous call, no
platform branch, and no patch in our code.

- The planned `pyodide_http.patch_all()` call is dropped: it is redundant
  inside marimo, and adding it would be a process-wide side effect for no
  gain. If marimo stops patching urllib, adding that call at import under
  `sys.platform == "emscripten"` restores the behavior (also verified by
  task 1).
- Alternative: `pyodide.http.pyfetch`, verified by the spike but async; it
  would make `read`, the pipelines, and the notebook cells async, and its
  browser branch would never run under pytest.
- Consequence: in the browser, URL reading works inside marimo exports. Plain
  Pyodide outside marimo would need the patch above; no topic delivers that
  way.

### D5. Reading options go to the implementation's constructor

`PolarsTabularData(**options)` stores polars options (for example
`separator=";"`) and applies them on every `read`. The protocol's `read` has
no options, so code holding a `TabularData` never uses library-specific
words. This keeps the roadmap's "options pass through unchanged" and moves it
to where the library is chosen.

- Alternatives: `**options` on `read` (library words leak through the
  protocol: `separator` in polars is `sep` in pandas); core enums per option
  (for example a `Delimiter` enum), deferred until a notebook needs such a
  dropdown.

### D6. One error per foundation, defined in core

`TableReadError` in `core/tabular_data.py`, `SeriesError` in
`core/time_series.py`, both plain `Exception` subclasses, raised by
infrastructure (and by `Period` for a count below one, a scalar check).
Messages name the input (file, URL, column, first offending value), never a
library internal. A shared base class would make `time_series` depend on
`tabular_data`, and a separate core errors module would need to be a topic of
its own, which the knowledge docstring and catalog guards require of every
core module.

### D7. `prepare` rejects, `check` reports

`prepare` rejects what no topic could recover from (missing column,
unparseable timestamp, non-numeric value, empty timestamp or value, no rows).
`check` counts duplicate timestamps and missing periods and never resolves
them: zero filling is right for counts and wrong for measurements such as
temperature, so resolution is a topic decision. Keeping `check` separate
means `period` is only asked for where it matters, and the prepared series
stays a plain frame.

### D8. Timestamps: one type, local clock, formats by date order

Every series holds `Datetime("us")` with no time zone. The time part is
`TIMESTAMP_COLUMN = "timestamp"`; the user's column is named by the
`time_column` argument. Alternatives considered: keeping plain dates for
daily data (every consumer and `check` would handle two types), `time` as
the name (clashes with polars' `Time`, a time of day without a date).

**Time zones: keep the local clock, drop the zone.** A zone-aware column is
made naive with `dt.replace_time_zone(None)`; in text, a trailing `Z` or
`±HH:MM` / `±HHMM` offset is removed before parsing, because polars would
otherwise convert to UTC. Calendar periods then match what the data shows
(February stays February). Alternatives: converting to UTC (monthly local
data at midnight would land on the last day of the previous month), keeping
the zone (two counting rules and time-zone data in the browser), rejecting
zone-aware input. Accepted cost: in local-time data, a daylight saving
change appears as one missing hour in spring and one duplicate hour in
autumn.

**Formats.** `TimestampFormat` values are labels for dropdowns; the parsing
patterns live in infrastructure:

```python
class TimestampFormat(Enum):     # core/time_series.py
    AUTO = "auto"                # default
    DAY_FIRST = "day_first"
    MONTH_FIRST = "month_first"
    YEAR_MONTH = "year_month"
    YEAR = "year"
    UNIX_SECONDS = "unix_seconds"
```

`prepare` converts the time column in this order:

1. **Date-time column:** zone removed as above; time unit cast to
   microseconds (nanoseconds are truncated). **Date column:** cast to
   date-time, which gives 00:00.
2. **Whole-number column:** `YEAR` builds 1 January 00:00 of that year;
   `UNIX_SECONDS` uses `pl.from_epoch(..., time_unit="s")`; any other format
   raises `SeriesError` suggesting those two. A number is never guessed:
   `2025` could be a year or a second count.
3. **Text column:** the offset is removed, then
   - `AUTO`: `str.to_datetime(time_unit="us")` with polars' inference (ISO 8601
     dates and date-times, day-first slashes, optional time);
   - `DAY_FIRST` / `MONTH_FIRST`: the date pattern (`%d/%m/%Y`, `%m/%d/%Y`)
     alone, with ` %H:%M`, and with ` %H:%M:%S`, each tried per row with
     `strict=False` and combined with `coalesce`, so the time is optional
     and a column may mix both;
   - `YEAR_MONTH`: `%Y-%m`; `YEAR` and `UNIX_SECONDS`: the text is cast to an
     integer and handled as in step 2.
4. Any value still unparsed raises `SeriesError` naming the first one and
   suggesting a format.

`ISO` is not a member: `AUTO` reads every ISO variant.

### D9. Periods and counting from period numbers

```python
class TimeUnit(Enum):           # core/time_series.py
    SECOND = "second"; MINUTE = "minute"; HOUR = "hour"
    DAY = "day"; WEEK = "week"; MONTH = "month"; YEAR = "year"

@dataclass(frozen=True)
class Period:
    unit: TimeUnit
    every: int = 1               # below 1 raises SeriesError (scalar check)
```

Quarter is not a unit: it is `Period(TimeUnit.MONTH, 3)`. Alternatives: units
only (a 15-minute series checked by minute would report 14 missing periods
between every pair of rows); a curated list such as `FIFTEEN_MINUTES`
(arbitrary, misses 10 minutes or 2 hours).

`upsample` and `date_range` overflow in the browser for fixed durations (see
Context), so `check` maps each timestamp to an integer period number, divides
by `every`, and uses one `diff()` over the sorted numbers. With
`t = dt.epoch("us")` (microseconds since 1970-01-01 00:00, a 64-bit integer)
and floor division:

| `TimeUnit` | Unit number |
| --- | --- |
| `SECOND` | `t // 1_000_000` |
| `MINUTE` | `t // 60_000_000` |
| `HOUR` | `t // 3_600_000_000` |
| `DAY` | `t // 86_400_000_000` |
| `WEEK` | `(t + 3 × 86_400_000_000) // 604_800_000_000` (1970-01-01 is a Thursday; `+3` days starts weeks on Monday) |
| `MONTH` | `year * 12 + month - 1` |
| `YEAR` | `year` |

```
period number   = unit number // every
step            = sorted period numbers, diff()
duplicates      = count(step == 0)
missing_periods = sum(max(step - 1, 0))
rows            = number of rows
```

- Blocks count from 1970-01-01 00:00, so 15-minute blocks start at :00, :15,
  :30, :45; 6-hour blocks at 00, 06, 12, 18; 3-month blocks are calendar
  quarters. Multi-day and multi-week blocks start on an arbitrary day
  (counted from 1970-01-01, and from Monday 1969-12-29 for weeks).
- Floor division keeps timestamps before 1970 correct (`-1 // 7 == -1`).
- Every spec scenario for `check` was computed with these formulas in
  polars 1.44 and matches.
- Infrastructure holds the unit-to-expression mapping; core holds only the
  enum and the dataclass.

### D10. Additive change

The new modules sit next to `time_series_reader.py`, which keeps serving
Syntetos-Boylan unchanged until the next change rebuilds that topic. Two
readers coexist in `shared/` for one change; in exchange, nothing working
today is touched and no notebook code is written twice.

### D11. Tests

Tests follow the testing policy: core decisions as pure functions (no test
double needed, since they take strings, `Period`, and `SeriesCheck`),
infrastructure against hand-computed values and every rejected case in the
docstrings. URL reading patches `urllib.request.urlopen` to return bytes,
which tests step 1 without the network. Not tested: enum members, protocol
conformance, polars parsing beyond the rules in D8, and the browser runtime,
which task 1 checks by hand in a real WebAssembly export.

### Knowledge docstring drafts

`core/tabular_data.py`:

```
"""Reading tables from files, URLs, and uploads.

## Overview

Most data a topic consumes arrives as a table: rows of records with named
columns, stored in a file. This foundation names where a table can come from
(a local path, a URL, or an uploaded file), which file formats are read (CSV
and Parquet), and how the format is decided, so every topic reads its input
the same way, locally and in the browser.

This module holds the vocabulary, the source and format decisions, the
error, and the ``TabularData`` port. Reading is implemented in
``ml_helper.infrastructure.shared.tabular_data``.

## Definitions

- **Table**: rows sharing the same named columns.
- **CSV**: plain text, one record per line, fields separated by a delimiter
  (usually a comma), first line holding the column names (RFC 4180).
- **Parquet**: a binary, column-oriented format storing each column's type
  with the data, so dates and numbers need no parsing.
- **Source kind**: a local path, a URL (text starting with ``http://`` or
  ``https://``), or an upload (the file's contents as bytes).
- **File name**: the last segment of a path or of a URL's path, without the
  query, or the name given with an upload.

## Method

- The source kind is decided from the source alone: bytes are an upload;
  text matching ``URL_PATTERN`` is a URL; anything else is a local path.
- The format is decided from the file name's suffix, ignoring case:
  ``.csv`` or ``.parquet``. A name given by the caller overrides the one from
  the path or URL; an upload must come with one.
- Every source is turned into content plus a file name before parsing: a
  path is read from disk, a URL is downloaded, an upload is already content.
  The parse step is then the same for every source kind.
- Columns are read as stored: CSV text is not interpreted as dates, so a
  topic decides how to read its time column.

## Assumptions and limitations

- Only CSV and Parquet are read; any other suffix is rejected.
- A URL without a suffix needs an explicit file name.
- The whole file is held in memory before parsing; files are expected to be
  of teaching size.
- In the browser, a URL is downloaded through the browser, so the server
  must allow cross-origin requests (CORS); many do not.
- Reading options (delimiter, decimal mark, encoding) are given to the
  implementation when it is created and belong to the library it uses; they
  are not part of the port.
- Errors name the source; the underlying library error is kept as the cause.

## References

- Shafranovich, Y. (2005). RFC 4180: Common Format and MIME Type for
  Comma-Separated Values (CSV) Files. IETF.
- Apache Parquet. File format specification. https://parquet.apache.org/docs/
- Berners-Lee, T., Fielding, R., & Masinter, L. (2005). RFC 3986: Uniform
  Resource Identifier (URI): Generic Syntax. IETF.
- WHATWG. Fetch Standard: CORS protocol. https://fetch.spec.whatwg.org/
"""
```

`core/time_series.py`:

```
"""Time series: timestamps, values, and their regularity.

## Overview

A time series is a sequence of values observed at successive points in
time, at any resolution: every second, every 15 minutes, every day, every
month. Most time series methods assume the observations are equally spaced,
one per period, with no period repeated and none missing. This foundation
names how a table becomes a series, which inputs are not a series at all,
and how a series is checked against an expected period, so each topic can
decide what to do with duplicates and gaps.

This module holds the vocabulary, the period, the check result, the
regularity decision, the error, and the ``SeriesPreparer`` port.
Preparation and checks are implemented in
``ml_helper.infrastructure.shared.time_series``.

## Definitions

- **Timestamp**: a point in time, as a date and a time of day. A date
  without a time of day is that day at 00:00.
- **Series**: a ``timestamp`` part and a ``value`` part (``TIMESTAMP_COLUMN``,
  ``VALUE_COLUMN``), ordered by timestamp.
- **Time unit**: second, minute, hour, day, week (starting on Monday), month,
  or year.
- **Period**: the expected spacing between observations, as a time unit and
  a whole count: 1 day, 15 minutes, 3 months (a quarter).
- **Duplicate timestamp**: a row falling in a period already holding an
  earlier row.
- **Missing period**: a period between the first and the last timestamp
  holding no row.
- **Regular series**: a series with no duplicate timestamp and no missing
  period.
- **Timestamp format**: how timestamps are written in the time column:
  automatic, day first, month first, year and month, year, or Unix seconds.

## Method

- Preparing keeps the two named columns, turns the time column into
  timestamps in the chosen format, requires numeric values, and orders rows
  by timestamp.
- Periods are consecutive blocks counted from 1970-01-01 at 00:00; months and
  years follow the calendar. Checking numbers each timestamp's block and
  compares consecutive numbers: a step of 0 is a duplicate timestamp; a step
  of ``s > 1`` means ``s - 1`` missing periods.
- A series is regular when ``duplicate_timestamps == 0`` and
  ``missing_periods == 0``.

## Assumptions and limitations

- Rejected, not repaired: a missing time or value column, a timestamp that
  cannot be parsed, a non-numeric value, an empty timestamp or value, a
  table with no rows, and a period whose count is below one.
- Automatic parsing reads slash dates day first: ``03/04/2025`` is 3 April.
  Month-first, year-and-month, year, and Unix-second timestamps need their
  format chosen. A column of whole numbers is never guessed, because
  ``2025`` could be a year or a count of seconds.
- Time zones are dropped and the local clock reading is kept; no conversion
  between zones is made. In local-time data, a daylight saving change shows
  up as one missing hour in spring and one duplicate hour in autumn, which
  is what the clock recorded.
- Timestamps keep microseconds; finer input is truncated.
- Blocks of several days or weeks start on a fixed but arbitrary day
  counted from 1970; blocks of minutes and hours align with the clock, and
  blocks of months with the calendar year.
- Duplicate timestamps and missing periods are counted, never resolved. How
  to resolve them depends on what the values mean (a missing count is
  usually a zero, a missing measurement is not), so each topic chooses.
  Resolutions that do not depend on meaning, such as aggregating duplicates
  (sum, mean, last) or filling missing periods (constant, forward fill,
  linear interpolation), may later be offered here as explicit, opt-in
  operations that a topic selects; none is applied by default.

## References

- ISO 8601-1:2019. Date and time — Representations for information
  interchange. International Organization for Standardization.
- IEEE Std 1003.1 (POSIX), "Seconds Since the Epoch". The Open Group.
- Hyndman, R. J., & Athanasopoulos, G. (2021). *Forecasting: Principles and
  Practice* (3rd ed.), chapter 2, "Time series graphics". OTexts.
"""
```

## Risks / Trade-offs

- [A future marimo release stops patching urllib in the browser] → URL
  reading breaks only in WebAssembly exports; restore it with
  `pyodide_http.patch_all()` under `emscripten` (verified working by task 1).
- [The 32-bit browser build misbehaves on calls not yet exercised there] →
  Task 1 ran every D8 and D9 call on the spec scenarios in the browser; new
  calls added later should be checked the same way.
- [Local polars is newer than the browser's] → The requirement is lowered
  to `>=1.33`, but the lock still installs the newest; review avoids APIs
  newer than 1.33, and task 1 runs the real calls in Pyodide.
- [The polars build in Pyodide changes] → The spike is reproducible from the
  scratch scripts described in task 1; rerun it when marimo upgrades Pyodide.
- [Silent day-first reading of ambiguous dates] → Documented as a
  limitation, tested, and resolved by choosing a format.
- [Daylight saving artifacts in local-time sub-daily data] → Documented as
  a limitation and covered by a spec scenario; accepted for a teaching tool.
- [Protocol conformance is unchecked] → Review; type checking is listed in
  the roadmap's "Futuribles".
- [Two readers in `shared/` for one change] → The old one is removed by
  `simplify-syntetos-classification`, the next change in the roadmap.

## Migration Plan

None: the change only adds modules, tests, and catalog rows. Rollback is
reverting the change's commits.

