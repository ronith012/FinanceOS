import pytest

from financeos.domain.dates import DateParseError, parse_iso_date, parse_utc_datetime


def test_parse_iso_date():
    assert parse_iso_date("2024-01-02").isoformat() == "2024-01-02"


def test_ambiguous_date_rejected():
    with pytest.raises(DateParseError):
        parse_iso_date("03/04/2025")


def test_ambiguous_date_accepted_with_explicit_format():
    assert parse_iso_date("03/04/2025", explicit_format="%m/%d/%Y").isoformat() == "2025-03-04"


def test_timezone_less_instant_rejected_without_policy():
    with pytest.raises(DateParseError):
        parse_utc_datetime("2024-01-02T10:00:00")


def test_timezone_less_instant_accepted_with_utc_policy():
    dt = parse_utc_datetime("2024-01-02T10:00:00", assume_timezone="UTC")
    assert dt.isoformat() == "2024-01-02T10:00:00+00:00"


def test_explicit_z_suffix():
    dt = parse_utc_datetime("2024-01-02T10:00:00Z")
    assert dt.isoformat() == "2024-01-02T10:00:00+00:00"
