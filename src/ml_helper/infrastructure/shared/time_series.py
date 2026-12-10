"""Polars implementation of the time series foundation.

Implements the ``SeriesPreparer`` port documented in
``ml_helper.core.time_series``. A series is a polars DataFrame with a
``timestamp`` column of naive ``Datetime("us")`` and a ``value`` column of
``Float64``, ordered by timestamp.

Time zones are dropped keeping the local clock: a zone-aware column is made
naive with ``replace_time_zone(None)``, and a UTC offset written after a time
of day is removed from the text before parsing, because polars would
otherwise convert the timestamp to UTC.
"""

import polars as pl
from ml_helper.core.time_series import (
    TIMESTAMP_COLUMN,
    VALUE_COLUMN,
    Period,
    SeriesCheck,
    SeriesError,
    TimestampFormat,
    TimeUnit,
)

# A trailing UTC offset (Z, +01:00, -0300) that follows a time of day.
_OFFSET = r"(\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)\s*(?:Z|[+-]\d{2}:?\d{2})$"
_TIME_SUFFIXES = ("", " %H:%M", " %H:%M:%S")
_DATE_PATTERNS = {
    TimestampFormat.DAY_FIRST: "%d/%m/%Y",
    TimestampFormat.MONTH_FIRST: "%m/%d/%Y",
    TimestampFormat.YEAR_MONTH: "%Y-%m",
}


class PolarsTimeSeries:
    """Prepares and checks time series held in polars DataFrames."""

    def prepare(
        self,
        table: pl.DataFrame,
        time_column: str,
        value_column: str,
        timestamp_format: TimestampFormat = TimestampFormat.AUTO,
    ) -> pl.DataFrame:
        """Turn ``table`` into a ``timestamp`` / ``value`` series ordered by time."""
        missing = [c for c in (time_column, value_column) if c not in table.columns]
        if missing:
            raise SeriesError(f"Column(s) not found: {', '.join(missing)}.")
        if table.height == 0:
            raise SeriesError("The series is empty: the table has no rows.")

        times = table.get_column(time_column)
        values = table.get_column(value_column)
        _reject_empty(times, time_column)
        _reject_empty(values, value_column)

        return pl.DataFrame(
            {
                TIMESTAMP_COLUMN: _to_timestamps(times, time_column, timestamp_format),
                VALUE_COLUMN: _to_values(values, value_column),
            }
        ).sort(TIMESTAMP_COLUMN, maintain_order=True)

    def check(self, series: pl.DataFrame, period: Period) -> SeriesCheck:
        """Count rows, duplicate timestamps, and missing periods for ``period``."""
        number = _unit_number(pl.col(TIMESTAMP_COLUMN), period.unit) // period.every
        step = number.sort().diff()
        counts = series.select(
            rows=pl.len(),
            duplicates=(step == 0).sum(),
            missing=(step - 1).clip(lower_bound=0).sum(),
        ).row(0, named=True)
        return SeriesCheck(
            rows=counts["rows"],
            duplicate_timestamps=counts["duplicates"],
            missing_periods=counts["missing"],
        )


_MICROSECONDS = {
    TimeUnit.SECOND: 1_000_000,
    TimeUnit.MINUTE: 60_000_000,
    TimeUnit.HOUR: 3_600_000_000,
    TimeUnit.DAY: 86_400_000_000,
}
_WEEK = 7 * _MICROSECONDS[TimeUnit.DAY]
_THURSDAY_TO_MONDAY = 3 * _MICROSECONDS[TimeUnit.DAY]  # 1970-01-01 is a Thursday


def _unit_number(timestamp: pl.Expr, unit: TimeUnit) -> pl.Expr:
    """Number of whole ``unit`` blocks since 1970-01-01 00:00 (integer only).

    Fixed-length units use integer arithmetic on microseconds instead of
    durations, which overflow in the 32-bit browser build of polars.
    """
    if unit in _MICROSECONDS:
        return timestamp.dt.epoch("us") // _MICROSECONDS[unit]
    if unit is TimeUnit.WEEK:
        return (timestamp.dt.epoch("us") + _THURSDAY_TO_MONDAY) // _WEEK
    year = timestamp.dt.year().cast(pl.Int64)
    if unit is TimeUnit.MONTH:
        return year * 12 + timestamp.dt.month().cast(pl.Int64) - 1
    return year


def _reject_empty(column: pl.Series, name: str) -> None:
    empty = column.is_null()
    if empty.any():
        row = empty.arg_true()[0] + 1
        raise SeriesError(f"Column '{name}' has an empty value in data row {row}.")


def _to_values(values: pl.Series, name: str) -> pl.Series:
    if values.dtype.is_numeric():
        return values.cast(pl.Float64)
    if values.dtype == pl.String:
        numbers = values.cast(pl.Float64, strict=False)
        _reject_unparsed(values, numbers, f"Column '{name}' has a value that is not a number")
        return numbers
    raise SeriesError(f"Column '{name}' holds {values.dtype}, not numbers.")


def _to_timestamps(times: pl.Series, name: str, fmt: TimestampFormat) -> pl.Series:
    if isinstance(times.dtype, pl.Datetime):
        if times.dtype.time_zone is not None:
            times = times.dt.replace_time_zone(None)
        return times.dt.cast_time_unit("us")
    if times.dtype == pl.Date:
        return times.cast(pl.Datetime("us"))
    if times.dtype.is_integer():
        return _timestamps_from_numbers(times, name, fmt)
    if times.dtype == pl.String:
        return _timestamps_from_text(times, name, fmt)
    raise SeriesError(
        f"Column '{name}' holds {times.dtype}, which cannot be read as timestamps "
        f"with the {fmt.value} format."
    )


def _timestamps_from_text(texts: pl.Series, name: str, fmt: TimestampFormat) -> pl.Series:
    local = texts.str.replace(_OFFSET, "${1}")
    context = f"Column '{name}' has a value that cannot be read as a timestamp with the {fmt.value} format"

    if fmt is TimestampFormat.AUTO:
        try:
            parsed = local.str.to_datetime(time_unit="us", strict=False)
        except pl.exceptions.PolarsError as exc:
            raise SeriesError(f"{context}: '{texts[0]}'. Choose a timestamp format.") from exc
    elif fmt in _DATE_PATTERNS:
        pattern = _DATE_PATTERNS[fmt]
        suffixes = ("",) if fmt is TimestampFormat.YEAR_MONTH else _TIME_SUFFIXES
        attempts = [
            local.str.to_datetime(pattern + suffix, time_unit="us", strict=False)
            for suffix in suffixes
        ]
        parsed = pl.select(pl.coalesce([pl.lit(a) for a in attempts])).to_series()
    else:  # YEAR and UNIX_SECONDS: whole numbers written as text
        numbers = texts.str.strip_chars().cast(pl.Int64, strict=False)
        _reject_unparsed(texts, numbers, context)
        return _timestamps_from_numbers(numbers, name, fmt)

    _reject_unparsed(texts, parsed, context)
    return parsed.dt.replace_time_zone(None) if parsed.dtype.time_zone else parsed


def _timestamps_from_numbers(numbers: pl.Series, name: str, fmt: TimestampFormat) -> pl.Series:
    """Whole numbers are years or Unix seconds, never guessed."""
    if fmt is TimestampFormat.YEAR:
        years = pl.lit(numbers.cast(pl.Int32))
        return pl.select(pl.datetime(years, 1, 1, time_unit="us")).to_series()
    if fmt is TimestampFormat.UNIX_SECONDS:
        return pl.from_epoch(numbers, time_unit="s").dt.cast_time_unit("us")
    raise SeriesError(
        f"Column '{name}' holds whole numbers, which could be years or seconds: "
        "choose the year or Unix seconds timestamp format."
    )


def _reject_unparsed(original: pl.Series, parsed: pl.Series, context: str) -> None:
    unparsed = parsed.is_null() & original.is_not_null()
    if unparsed.any():
        raise SeriesError(f"{context}: '{original.filter(unparsed)[0]}'.")
