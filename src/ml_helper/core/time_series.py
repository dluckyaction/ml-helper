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

from dataclasses import dataclass
from enum import Enum
from typing import Protocol

TIMESTAMP_COLUMN = "timestamp"
VALUE_COLUMN = "value"


class SeriesError(Exception):
    """Raised when a table cannot become a series, or a period is invalid."""


class TimestampFormat(Enum):
    """How timestamps are written in a time column; values are UI labels."""

    AUTO = "auto"
    DAY_FIRST = "day_first"
    MONTH_FIRST = "month_first"
    YEAR_MONTH = "year_month"
    YEAR = "year"
    UNIX_SECONDS = "unix_seconds"


class TimeUnit(Enum):
    """Calendar and clock units a period is counted in; values are UI labels."""

    SECOND = "second"
    MINUTE = "minute"
    HOUR = "hour"
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    YEAR = "year"


@dataclass(frozen=True)
class Period:
    """Expected spacing between observations: ``every`` units of ``unit``."""

    unit: TimeUnit
    every: int = 1

    def __post_init__(self) -> None:
        if self.every < 1:
            raise SeriesError(
                f"A period count must be at least one, got {self.every}."
            )


@dataclass(frozen=True)
class SeriesCheck:
    """Counts found by checking a series against a period."""

    rows: int
    duplicate_timestamps: int
    missing_periods: int


class SeriesPreparer[TableT, SeriesT](Protocol):
    """Port preparing a series from a table and checking it against a period.

    ``TableT`` is the table type an implementation accepts; ``SeriesT`` is
    whatever it uses to represent a series.
    """

    def prepare(
        self,
        table: TableT,
        time_column: str,
        value_column: str,
        timestamp_format: TimestampFormat = TimestampFormat.AUTO,
    ) -> SeriesT:
        """Turn ``table`` into a series ordered by timestamp."""
        ...

    def check(self, series: SeriesT, period: Period) -> SeriesCheck:
        """Count the rows, duplicate timestamps, and missing periods."""
        ...


def is_regular(check: SeriesCheck) -> bool:
    """A series is regular when it has no duplicate timestamp and no gap."""
    return check.duplicate_timestamps == 0 and check.missing_periods == 0
