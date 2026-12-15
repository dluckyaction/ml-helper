# tabular-data Specification

## Purpose

Documents and provides how a table is read from a local file, a URL, or an uploaded file, in CSV or Parquet, so every topic that takes tabular input relies on one reader that behaves the same locally and in the browser.

## Requirements

### Requirement: Source kinds

The reader SHALL accept a table from three kinds of source: a local file path, an HTTP or HTTPS URL, or the raw contents of an uploaded file. A text source starting with `http://` or `https://`, in any letter case, SHALL be a URL; any other text or path SHALL be a local path; raw contents SHALL be an upload.

#### Scenario: Local path

- **WHEN** the source is `data/sales.csv` or a path object pointing to an existing CSV file
- **THEN** the table in that file is read

#### Scenario: URL in any case

- **WHEN** the source is `HTTPS://example.org/sales.csv`
- **THEN** it is treated as a URL and the file it points to is downloaded and read

#### Scenario: Uploaded contents

- **WHEN** the source is the contents of an uploaded file together with its file name `sales.parquet`
- **THEN** the table in those contents is read

### Requirement: Table format from the file name

The reader SHALL read CSV and Parquet tables and SHALL decide the format from the suffix of the file name, ignoring letter case. The file name SHALL come from the path, from the last segment of the URL path without its query, or from the name given with an upload. A caller MAY give a file name explicitly, which then overrides the one taken from the path or URL.

#### Scenario: Suffix in upper case

- **WHEN** the file name is `SALES.PARQUET`
- **THEN** the table is read as Parquet

#### Scenario: URL with a query

- **WHEN** the source is `https://example.org/data/sales.csv?raw=1`
- **THEN** the file name is `sales.csv` and the table is read as CSV

#### Scenario: URL without a suffix

- **WHEN** the source is `https://example.org/export?id=3` and the caller gives the file name `export.csv`
- **THEN** the table is read as CSV

#### Scenario: Unsupported suffix

- **WHEN** the file name is `sales.xlsx`
- **THEN** a table read error is raised naming the file and the supported formats

### Requirement: Upload needs a file name

The reader SHALL reject uploaded contents given without a file name, because the contents alone do not tell the format.

#### Scenario: Upload without a name

- **WHEN** the source is uploaded contents and no file name is given
- **THEN** a table read error is raised explaining that the file name is needed

### Requirement: Unreadable sources are reported

The reader SHALL raise a table read error, naming the source, when a local file does not exist, a URL cannot be downloaded, or the contents cannot be parsed in the format the file name declares. No other error type SHALL reach the caller for these cases.

#### Scenario: Missing local file

- **WHEN** the source is a path to a file that does not exist
- **THEN** a table read error is raised naming the path

#### Scenario: Download fails

- **WHEN** the source is a URL whose download fails
- **THEN** a table read error is raised naming the URL

#### Scenario: Contents do not match the format

- **WHEN** the file name is `sales.parquet` but its contents are plain text
- **THEN** a table read error is raised naming the file

### Requirement: Reading options

The reader SHALL accept reading options, such as the CSV field separator, when the reader is created, and SHALL apply them to every table it reads. Options SHALL NOT be passed per read.

#### Scenario: Semicolon-separated file

- **WHEN** a reader created with the separator `;` reads a CSV file whose fields are separated by `;`
- **THEN** the table has one column per field

### Requirement: Table columns

The reader SHALL list the column names of a table it has read, in the order they appear in the source, so a caller can offer them as choices.

#### Scenario: Column names in order

- **WHEN** a CSV file with the header `date,value,store` is read and its columns are listed
- **THEN** the result is `date`, `value`, `store`, in that order

### Requirement: Browser compatibility

The reader SHALL behave the same when it runs locally and when it runs in the browser runtime used by WebAssembly exports, for every source kind and format.

#### Scenario: URL read in the browser

- **WHEN** a WebAssembly export reads a CSV file from a URL whose server allows cross-origin requests
- **THEN** the table is read as it is locally

#### Scenario: Parquet read in the browser

- **WHEN** a WebAssembly export reads uploaded Parquet contents
- **THEN** the table is read as it is locally
