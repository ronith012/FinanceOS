from financeos.domain.units import UnitValue, canonical_currency_code, currency_compatible, group_compatible


def test_canonical_currency_alias():
    assert canonical_currency_code("US Dollar") == "USD"
    assert canonical_currency_code("usd") == "USD"


def test_unknown_currency_label_stays_none():
    assert canonical_currency_code("Zorkmids") is None


def test_different_currencies_incompatible():
    usd = UnitValue(None, "USD", 0)
    eur = UnitValue(None, "EUR", 0)
    assert not currency_compatible(usd, eur)
    assert not group_compatible(usd, eur)


def test_same_currency_compatible():
    a = UnitValue(None, "USD", 0)
    b = UnitValue(None, "USD", 0)
    assert group_compatible(a, b)


def test_no_currency_label_is_compatible_with_itself():
    a = UnitValue(None, None, 0)
    b = UnitValue(None, None, 0)
    assert group_compatible(a, b)
