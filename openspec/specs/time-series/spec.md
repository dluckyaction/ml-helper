# time-series Specification

## Purpose

Documents and provides how a table becomes a time series of timestamps and values at any resolution from seconds to years, which inputs are not a usable series, and how a series is checked for duplicate timestamps and missing periods against an expected period, leaving their resolution to each topic.

## Requirements

### Requirement: Series from a table

Preparing a series SHALL take a table, the name of its time column, and the name of its value column, and SHALL return a series made of exactly two parts, named `timestamp` and `value`, ordered by timestamp from earliest to latest. Other columns of the table SHALL NOT be kept.

#### Scenario: Unordered table with an extra column

- **WHEN** a table with columns `when`, `units`, and `store`, whose rows are not in time order, is prepared with time column `when` and value column `units`
- **THEN** the series has only the parts `timestamp` and `value`, holding the `when` and `units` data, ordered by timestamp

### Requirement: Timestamps

Every timestamp of a series SHALL be a date and time of day with microsecond resolution. A time of day present in the input SHALL be kept; a date without a time of day SHALL become that day at 00:00. Input with a finer resolution than microseconds SHALL be truncated to microseconds.

#### Scenario: Date without time of day

- **WHEN** the time column holds `2025-01-03`
- **THEN** the timestamp is 3 January 2025 at 00:00:00

#### Scenario: Time of day kept

- **WHEN** the time column holds `2025-01-03 10:15:30`
- **THEN** the timestamp is 3 January 2025 at 10:15:30

### Requirement: Time zones

A series SHALL hold timestamps without a time zone. A timestamp given with a time zone or a UTC offset SHALL keep its local clock reading and lose the zone, with no conversion between zones.

#### Scenario: UTC offset in text

- **WHEN** the time column holds `2025-03-30T01:30+01:00`
- **THEN** the timestamp is 30 March 2025 at 01:30, without a time zone

#### Scenario: Zone-aware column

- **WHEN** the time column already holds date-times in the zone `Europe/Madrid`, one of them 1 February 2025 at 00:00
- **THEN** that timestamp is 1 February 2025 at 00:00, without a time zone

### Requirement: Timestamp formats

Preparing a series SHALL accept a timestamp format chosen from a fixed set: automatic, day first, month first, year and month, year, and Unix seconds. Automatic SHALL be the default and SHALL read ISO 8601 dates and date-times, and day-first dates with slashes. Every text format SHALL accept the time of day as optional. A time column that already holds dates or date-times SHALL be used without parsing.

#### Scenario: Ambiguous slash date in automatic mode

- **WHEN** the time column holds `03/04/2025` and the format is automatic
- **THEN** the timestamp is 3 April 2025 at 00:00

#### Scenario: ISO date-time in automatic mode

- **WHEN** the time column holds `2025-01-03T10:00:05` and the format is automatic
- **THEN** the timestamp is 3 January 2025 at 10:00:05

#### Scenario: Month-first format with and without time

- **WHEN** the time column holds `04/13/2025` and `04/14/2025 10:00` and the format is month first
- **THEN** the timestamps are 13 April 2025 at 00:00 and 14 April 2025 at 10:00

#### Scenario: Year and month format

- **WHEN** the time column holds `2025-01` and the format is year and month
- **THEN** the timestamp is 1 January 2025 at 00:00

### Requirement: Numeric timestamps

A time column of whole numbers SHALL be read as years with the year format, each becoming 1 January at 00:00, or as seconds since 1970-01-01 00:00 with the Unix seconds format. With the automatic format, a whole-number time column SHALL be rejected with a series error suggesting the year or Unix seconds format, never guessed.

#### Scenario: Year numbers

- **WHEN** the time column holds the number `2025` and the format is year
- **THEN** the timestamp is 1 January 2025 at 00:00

#### Scenario: Unix seconds

- **WHEN** the time column holds the number `1735898400` and the format is Unix seconds
- **THEN** the timestamp is 3 January 2025 at 10:00:00

#### Scenario: Whole numbers in automatic mode

- **WHEN** the time column holds the numbers `2024` and `2025` and the format is automatic
- **THEN** a series error is raised suggesting the year or Unix seconds format

### Requirement: Unusable input is rejected

Preparing a series SHALL raise a series error, naming the column and, where there is one, the first offending value, when the time or value column is missing, a timestamp cannot be parsed in the chosen format, a value is not numeric, a timestamp or value is empty, or the table has no rows.

#### Scenario: Missing column

- **WHEN** the value column `units` does not exist in the table
- **THEN** a series error is raised naming `units`

#### Scenario: Unparseable timestamp

- **WHEN** the time column holds `2025-01-03` and `soon` with the automatic format
- **THEN** a series error is raised naming the time column and `soon`

#### Scenario: Non-numeric value

- **WHEN** the value column holds `12` and `n/a`
- **THEN** a series error is raised naming the value column and `n/a`

#### Scenario: Empty value

- **WHEN** one row of the value column is empty
- **THEN** a series error is raised naming the value column

#### Scenario: Empty timestamp

- **WHEN** one row of the time column is empty
- **THEN** a series error is raised naming the time column

#### Scenario: No rows

- **WHEN** the table has the requested columns but no rows
- **THEN** a series error is raised stating that the series is empty

### Requirement: Periods

Checking a series SHALL use a period made of a time unit (second, minute, hour, day, week, month, or year) and a whole count of at least one, such as 15 minutes or 3 months. Periods SHALL be consecutive blocks counted from 1970-01-01 at 00:00; weeks SHALL start on Monday, and months and years SHALL follow the calendar.

#### Scenario: Two timestamps in the same week

- **WHEN** a series has the timestamps Monday 6 January 2025 and Sunday 12 January 2025 and is checked by 1 week
- **THEN** both timestamps fall in the same period

#### Scenario: Fifteen-minute blocks

- **WHEN** a series has the timestamps 10:00, 10:14, and 10:15 of one day and is checked by 15 minutes
- **THEN** 10:00 and 10:14 fall in the same period and 10:15 starts the next one

#### Scenario: Three months are calendar quarters

- **WHEN** a series has the timestamps 15 January and 31 March 2025 and is checked by 3 months
- **THEN** both timestamps fall in the same period

#### Scenario: Count below one

- **WHEN** a period of 0 hours is requested
- **THEN** a series error is raised stating that the count must be at least one

### Requirement: Duplicate timestamps are counted

Checking a series SHALL count duplicate timestamps: every row that falls in a period already holding an earlier row. Duplicates SHALL be counted, never removed or merged.

#### Scenario: Two rows in one month

- **WHEN** a series has the timestamps 1 January, 15 January, and 1 February 2025 and is checked by 1 month
- **THEN** the check reports one duplicate timestamp

#### Scenario: Two rows in one hour

- **WHEN** a series has the timestamps 10:00 and 10:30 of one day and is checked by 1 hour
- **THEN** the check reports one duplicate timestamp

### Requirement: Missing periods are counted

Checking a series SHALL count missing periods: the periods between the earliest and the latest timestamp that hold no row. Missing periods SHALL be counted, never filled.

#### Scenario: Missing days

- **WHEN** a series has the timestamps 1, 2, 4, and 8 January 2025 and is checked by 1 day
- **THEN** the check reports four missing periods

#### Scenario: Months of different lengths

- **WHEN** a series has the timestamps 31 January, 28 February, and 1 April 2025 and is checked by 1 month
- **THEN** the check reports one missing period, March

#### Scenario: Missing quarter

- **WHEN** a series has the timestamps 15 January 2025 and 15 July 2025 and is checked by 3 months
- **THEN** the check reports one missing period

#### Scenario: Missing fifteen-minute blocks

- **WHEN** a series has the timestamps 10:00, 10:15, and 11:00 of one day and is checked by 15 minutes
- **THEN** the check reports two missing periods

#### Scenario: Daylight saving change in local time

- **WHEN** a series of local clock readings has the timestamps 01:00 and 03:00 of 30 March 2025, the night clocks in Spain skip from 02:00 to 03:00, and it is checked by 1 hour
- **THEN** the check reports one missing period

### Requirement: Check result

Checking a series SHALL report the number of rows, the number of duplicate timestamps, and the number of missing periods.

#### Scenario: Complete check

- **WHEN** a series with the timestamps 1, 1, and 3 January 2025 is checked by 1 day
- **THEN** the check reports three rows, one duplicate timestamp, and one missing period

### Requirement: Regular series

A series SHALL be regular when its check reports no duplicate timestamp and no missing period, and irregular otherwise. Whether an irregular series is used, and how its duplicates and gaps are resolved, SHALL be left to the topic using it.

#### Scenario: No duplicates and no gaps

- **WHEN** a check reports zero duplicate timestamps and zero missing periods
- **THEN** the series is regular

#### Scenario: One duplicate

- **WHEN** a check reports one duplicate timestamp and zero missing periods
- **THEN** the series is irregular

#### Scenario: One gap

- **WHEN** a check reports zero duplicate timestamps and one missing period
- **THEN** the series is irregular

### Requirement: Browser compatibility

Preparing and checking a series SHALL give the same results locally and in the browser runtime used by WebAssembly exports, for every time unit.

#### Scenario: Sub-daily check in the browser

- **WHEN** a WebAssembly export checks a series by 15 minutes and by 1 day
- **THEN** the counts equal those computed locally for the same series
