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

- **Table**: Abstraction that contains rows sharing the same named columns.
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

import re
from enum import Enum
from pathlib import Path, PurePath, PurePosixPath
from typing import Protocol
from urllib.parse import urlsplit

URL_PATTERN = re.compile(r"^https?://", re.IGNORECASE)


class SourceKind(Enum):
    """Where a table comes from."""

    PATH = "path"
    URL = "url"
    UPLOAD = "upload"


class TableFormat(Enum):
    """File formats that can be read, keyed by their file name suffix."""

    CSV = ".csv"
    PARQUET = ".parquet"


class TableReadError(Exception):
    """Raised when a table cannot be read from its source."""


class TabularData[TableT](Protocol):
    """Port for reading tables; ``TableT`` is the implementation's table type."""

    def read(self, source: str | Path | bytes, *, name: str | None = None) -> TableT:
        """Read the table in ``source``; ``name`` gives or overrides its file name."""
        ...

    def columns(self, table: TableT) -> tuple[str, ...]:
        """Column names of ``table``, in source order."""
        ...


def source_kind(source: str | Path | bytes) -> SourceKind:
    """Decide where ``source`` comes from: an upload, a URL, or a local path."""
    if isinstance(source, bytes):
        return SourceKind.UPLOAD
    if isinstance(source, str) and URL_PATTERN.match(source):
        return SourceKind.URL
    return SourceKind.PATH


def file_name(source: str | Path) -> str:
    """The file name of a path or URL; a URL's query is ignored."""
    if source_kind(source) is SourceKind.URL:
        return PurePosixPath(urlsplit(str(source)).path).name
    return PurePath(source).name


def table_format(name: str) -> TableFormat:
    """Decide the format from the suffix of ``name``, ignoring case."""
    suffix = PurePath(name).suffix.lower()
    try:
        return TableFormat(suffix)
    except ValueError:
        raise TableReadError(
            f"Unsupported file '{name}': expected a .csv or .parquet file."
        ) from None
