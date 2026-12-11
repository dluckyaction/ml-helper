"""Tests for the polars implementation of the tabular data foundation.

Each test names the ``tabular-data`` spec scenario it protects. URL tests
replace ``urllib.request.urlopen`` with a stub returning fixed bytes, which
exercises the download step without the network.
"""

import io
import urllib.error
import urllib.request

import polars as pl
import pytest
from ml_helper.core.tabular_data import TableReadError
from ml_helper.infrastructure.shared.tabular_data import PolarsTabularData

CSV_BYTES = b"date,value,store\n2025-01-01,3,a\n2025-01-02,0,b\n"
EXPECTED = pl.DataFrame(
    {"date": ["2025-01-01", "2025-01-02"], "value": [3, 0], "store": ["a", "b"]}
)


def _parquet_bytes() -> bytes:
    buffer = io.BytesIO()
    EXPECTED.write_parquet(buffer)
    return buffer.getvalue()


@pytest.fixture
def served(monkeypatch):
    """Replace urlopen; record the requested URLs."""
    requested = []

    def fake_urlopen(url):
        requested.append(url)
        return io.BytesIO(CSV_BYTES)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return requested


def test_reads_csv_from_a_local_path(tmp_path):
    """Scenario: Local path."""
    path = tmp_path / "sales.csv"
    path.write_bytes(CSV_BYTES)
    assert PolarsTabularData().read(str(path)).equals(EXPECTED)


def test_reads_parquet_from_a_local_path(tmp_path):
    """Scenario: Local path (Parquet, read through pyarrow)."""
    path = tmp_path / "sales.parquet"
    path.write_bytes(_parquet_bytes())
    assert PolarsTabularData().read(path).equals(EXPECTED)


def test_reads_uploaded_contents_with_their_name():
    """Scenario: Uploaded contents."""
    table = PolarsTabularData().read(_parquet_bytes(), name="sales.parquet")
    assert table.equals(EXPECTED)


def test_downloads_and_reads_a_url(served):
    """Scenario: URL in any case."""
    url = "HTTPS://example.org/sales.csv"
    assert PolarsTabularData().read(url).equals(EXPECTED)
    assert served == [url]


def test_explicit_name_gives_a_url_its_format(served):
    """Scenario: URL without a suffix."""
    table = PolarsTabularData().read("https://example.org/export?id=3", name="export.csv")
    assert table.equals(EXPECTED)


def test_upload_without_a_name_is_rejected():
    """Scenario: Upload without a name."""
    with pytest.raises(TableReadError, match="file name"):
        PolarsTabularData().read(CSV_BYTES)


def test_missing_local_file_is_reported(tmp_path):
    """Scenario: Missing local file."""
    path = tmp_path / "missing.csv"
    with pytest.raises(TableReadError, match="missing.csv"):
        PolarsTabularData().read(path)


def test_failed_download_is_reported(monkeypatch):
    """Scenario: Download fails."""

    def failing_urlopen(url):
        raise urllib.error.URLError("unreachable")

    monkeypatch.setattr(urllib.request, "urlopen", failing_urlopen)
    url = "https://example.org/sales.csv"
    with pytest.raises(TableReadError, match="example.org/sales.csv"):
        PolarsTabularData().read(url)


def test_contents_not_matching_the_format_are_reported():
    """Scenario: Contents do not match the format."""
    with pytest.raises(TableReadError, match="sales.parquet"):
        PolarsTabularData().read(b"plain text, not parquet", name="sales.parquet")


def test_reader_options_apply_to_every_read():
    """Scenario: Semicolon-separated file."""
    reader = PolarsTabularData(separator=";")
    table = reader.read(b"date;value\n2025-01-01;3\n", name="sales.csv")
    assert table.columns == ["date", "value"]


def test_columns_are_listed_in_source_order():
    """Scenario: Column names in order."""
    reader = PolarsTabularData()
    table = reader.read(CSV_BYTES, name="sales.csv")
    assert reader.columns(table) == ("date", "value", "store")
