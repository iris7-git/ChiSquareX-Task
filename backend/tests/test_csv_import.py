import pytest

from app.services.csv_import import CsvFileError, parse_csv


def parse(text: str, max_rows: int = 10):
    return parse_csv(text.encode(), max_rows=max_rows)


def test_good_rows_and_bad_rows_are_isolated():
    parsed = parse('source,raw_text,external_id\nemail,"Hi, I am Aarav",A1\nfax,hello,\nform,,\n')
    ok, bad_source, empty = parsed.rows
    assert [r.row_number for r in parsed.rows] == [1, 2, 3]
    assert ok.request is not None and ok.request.raw_text == "Hi, I am Aarav"
    assert ok.request.external_id == "A1"
    assert bad_source.request is None and "source" in bad_source.error
    assert empty.request is None and "raw_text" in empty.error


def test_bom_case_insensitive_headers_and_ignored_columns():
    parsed = parse("\ufeff Source ,RAW_TEXT,Notes\nemail,hi there,x\n")
    assert parsed.rows[0].request is not None
    assert parsed.ignored_columns == ["Notes"]


def test_missing_required_header():
    with pytest.raises(CsvFileError, match="raw_text"):
        parse("source,text\nemail,hi\n")


def test_duplicate_header():
    with pytest.raises(CsvFileError, match="Duplicate"):
        parse("source,raw_text,SOURCE\nemail,hi,x\n")


def test_semicolon_delimiter_hint():
    with pytest.raises(CsvFileError, match="commas"):
        parse("source;raw_text\nemail;hi\n")


def test_empty_file_and_header_only():
    with pytest.raises(CsvFileError, match="empty"):
        parse("\n\n")
    assert parse("source,raw_text\n").rows == []


def test_too_many_rows():
    with pytest.raises(CsvFileError, match="Too many rows"):
        parse("source,raw_text\nemail,a\nemail,b\nemail,c\n", max_rows=2)


def test_not_utf8():
    with pytest.raises(CsvFileError, match="UTF-8"):
        parse_csv(b"source,raw_text\nemail,\xff\xfe\n", max_rows=10)


def test_unquoted_comma_is_a_row_error_not_a_file_error():
    parsed = parse("source,raw_text\nemail,Hi, I am Aarav\nemail,fine\n")
    assert parsed.rows[0].request is None and "contains commas" in parsed.rows[0].error
    assert parsed.rows[1].request is not None


def test_blank_lines_skipped_but_counted():
    parsed = parse("source,raw_text\n\nemail,hi\n\n")
    assert [r.row_number for r in parsed.rows] == [2]


def test_oversized_field_invalidates_only_that_row():
    parsed = parse("source,raw_text\nemail," + "a" * 200_000 + "\nemail,ok\n")
    assert parsed.rows[0].request is None and "Malformed" in parsed.rows[0].error
    assert parsed.rows[1].request is not None