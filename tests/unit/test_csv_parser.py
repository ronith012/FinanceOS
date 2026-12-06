from financeos.domain.csv_parser import parse_csv
from financeos.errors import RowLimitExceededError


def test_parse_basic_csv_preserves_raw():
    result = parse_csv(b"name,amount\nAcme,100\n")
    assert result.display_headers == ["name", "amount"]
    assert result.records[0].raw_values == {"name": "Acme", "amount": "100"}
    assert result.records[0].source_record_locator == "csv:row:1"


def test_bom_is_stripped():
    raw = "﻿name,amount\nAcme,100\n".encode("utf-8")
    result = parse_csv(raw, encoding="utf-8-sig")
    assert result.display_headers == ["name", "amount"]


def test_duplicate_headers_get_stable_display_labels():
    raw = b"amount,amount\n1,2\n"
    result = parse_csv(raw)
    assert result.display_headers == ["amount", "amount (1)"]
    assert "amount" in result.duplicate_headers


def test_quoted_fields_with_embedded_comma():
    raw = b'name,note\n"Acme, Inc",hello\n'
    result = parse_csv(raw)
    assert result.records[0].raw_values["name"] == "Acme, Inc"


def test_row_limit_exceeded_raises():
    raw = b"a\n1\n2\n3\n"
    try:
        parse_csv(raw, max_rows=2)
        assert False, "expected RowLimitExceededError"
    except RowLimitExceededError:
        pass


def test_missing_trailing_columns_become_empty_string():
    raw = b"a,b,c\n1,2\n"
    result = parse_csv(raw)
    assert result.records[0].raw_values == {"a": "1", "b": "2", "c": ""}
