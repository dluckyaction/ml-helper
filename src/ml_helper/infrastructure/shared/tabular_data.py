"""Polars implementation of the tabular data foundation.

Implements the ``TabularData`` port documented in
``ml_helper.core.tabular_data``. Every source becomes content polars can
parse plus a file name that tells the format: a local path is handed to
polars as is, a URL is downloaded to bytes with urllib, and an upload is
already bytes. The parse step is then one call for every source kind.

In a marimo WebAssembly export, urllib downloads through the browser because
marimo's runtime routes it there, so no browser-specific code is needed here.
Parquet is read through pyarrow because the polars build in Pyodide has no
native Parquet reader.
"""

import urllib.request
from functools import partial
from pathlib import Path

import polars as pl
from ml_helper.core.tabular_data import (
    SourceKind,
    TableFormat,
    TableReadError,
    file_name,
    source_kind,
    table_format,
)

READERS = {
    TableFormat.CSV: pl.read_csv,
    TableFormat.PARQUET: partial(pl.read_parquet, use_pyarrow=True),
}


class PolarsTabularData:
    """Reads CSV and Parquet tables into polars DataFrames.

    ``options`` are polars reading options (for example ``separator=";"``),
    applied to every table this reader reads.
    """

    def __init__(self, **options) -> None:
        self._options = options

    def read(self, source: str | Path | bytes, *, name: str | None = None) -> pl.DataFrame:
        """Read the table in ``source``; ``name`` gives or overrides its file name."""
        match source_kind(source):
            case SourceKind.UPLOAD:
                if name is None:
                    raise TableReadError(
                        "An uploaded file needs its file name to tell its format."
                    )
                content = source
            case SourceKind.URL:
                content = _download(source)
            case SourceKind.PATH:
                if not Path(source).is_file():
                    raise TableReadError(f"No such file: {source}")
                content = Path(source)

        name = name or file_name(source)
        reader = READERS[table_format(name)]
        try:
            return reader(content, **self._options)
        except Exception as exc:
            raise TableReadError(f"Could not read '{name}': {exc}") from exc

    def columns(self, table: pl.DataFrame) -> tuple[str, ...]:
        """Column names of ``table``, in source order."""
        return tuple(table.columns)


def _download(url: str) -> bytes:
    try:
        with urllib.request.urlopen(url) as response:
            return response.read()
    except Exception as exc:
        raise TableReadError(f"Could not download '{url}': {exc}") from exc
