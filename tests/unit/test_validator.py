from financeos.domain.csv_parser import parse_csv
from financeos.domain.schema import FieldMapping
from financeos.domain.validator import validate_records


def _mappings():
    return [
        FieldMapping(source_name="company", display_name="Company", semantic_type="text"),
        FieldMapping(
            source_name="revenue",
            display_name="Revenue",
            semantic_type="currency_amount",
            currency_code="USD",
            required=True,
        ),
    ]


def test_valid_rows_pass():
    csv_bytes = b"company,revenue\nAcme,100\nGlobex,200\n"
    records = parse_csv(csv_bytes).records
    report = validate_records(records, _mappings())
    assert report.total == 2
    assert report.invalid_count == 0
    assert report.valid_count == 2


def test_missing_required_field_is_error():
    csv_bytes = b"company,revenue\nAcme,\n"
    records = parse_csv(csv_bytes).records
    report = validate_records(records, _mappings())
    assert report.invalid_count == 1
    codes = [i.code for i in report.issues]
    assert "REQUIRED_MISSING" in codes


def test_invalid_decimal_is_error_not_silently_coerced():
    csv_bytes = b"company,revenue\nAcme,not-a-number\n"
    records = parse_csv(csv_bytes).records
    report = validate_records(records, _mappings())
    assert report.invalid_count == 1
    assert report.normalized_by_record[1]["Revenue"].status == "invalid"
    assert report.normalized_by_record[1]["Revenue"].value_text is None


def test_currency_amount_without_currency_code_is_error():
    mapping = FieldMapping(source_name="revenue", display_name="Revenue", semantic_type="currency_amount")
    csv_bytes = b"revenue\n100\n"
    records = parse_csv(csv_bytes).records
    report = validate_records(records, [mapping])
    assert any(i.code == "CURRENCY_MISSING" for i in report.issues)


def test_duplicate_field_mapping_flagged():
    mappings = [
        FieldMapping(source_name="revenue", display_name="A", semantic_type="text"),
        FieldMapping(source_name="revenue", display_name="B", semantic_type="text"),
    ]
    records = parse_csv(b"revenue\n1\n").records
    report = validate_records(records, mappings)
    assert any(i.code == "DUPLICATE_FIELD" for i in report.issues)
