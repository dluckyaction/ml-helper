"""Decision tests for the tabular data foundation.

The decisions take a source or a file name and return a kind or a format, so
they need no test double. Each test names the ``tabular-data`` spec scenario
it protects.
"""

from pathlib import Path

import pytest
from ml_helper.core.tabular_data import (
    SourceKind,
    TableFormat,
    TableReadError,
    file_name,
    source_kind,
    table_format,
)


@pytest.mark.parametrize("source", ["data/sales.csv", Path("data/sales.csv")])
def test_text_or_path_is_a_local_path(source):
    """Scenario: Local path."""
    assert source_kind(source) is SourceKind.PATH


def test_url_is_recognized_in_any_case():
    """Scenario: URL in any case."""
    assert source_kind("HTTPS://example.org/sales.csv") is SourceKind.URL


def test_bytes_are_an_upload():
    """Scenario: Uploaded contents."""
    assert source_kind(b"date,value\n") is SourceKind.UPLOAD


def test_format_suffix_ignores_case():
    """Scenario: Suffix in upper case."""
    assert table_format("SALES.PARQUET") is TableFormat.PARQUET


def test_url_file_name_ignores_the_query():
    """Scenario: URL with a query."""
    name = file_name("https://example.org/data/sales.csv?raw=1")
    assert name == "sales.csv"
    assert table_format(name) is TableFormat.CSV


def test_unsupported_suffix_is_rejected():
    """Scenario: Unsupported suffix."""
    with pytest.raises(TableReadError, match=r"sales\.xlsx"):
        table_format("sales.xlsx")
