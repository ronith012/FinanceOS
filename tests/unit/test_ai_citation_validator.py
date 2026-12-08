"""FOS-033: fabricated/out-of-scope citations are rejected and claims left
with no valid citation are marked unsupported."""
from financeos.domain.ai_provider import AIClaim
from financeos.domain.ai_citation_validator import validate_claims


def test_valid_citation_is_kept():
    claims = [AIClaim(text="Revenue was 100 USD.", citation_ids=["c1"])]
    validated, unsupported_count = validate_claims(claims, allowed_citation_ids={"c1", "c2"})
    assert unsupported_count == 0
    assert validated[0].citation_ids == ["c1"]
    assert validated[0].unsupported is False


def test_fabricated_citation_is_stripped_and_marked_unsupported():
    claims = [AIClaim(text="Revenue was 999 USD.", citation_ids=["c999"])]
    validated, unsupported_count = validate_claims(claims, allowed_citation_ids={"c1", "c2"})
    assert unsupported_count == 1
    assert validated[0].citation_ids == []
    assert validated[0].unsupported is True


def test_claim_with_no_citation_is_marked_unsupported():
    claims = [AIClaim(text="Revenue grew significantly.", citation_ids=[])]
    validated, unsupported_count = validate_claims(claims, allowed_citation_ids={"c1"})
    assert unsupported_count == 1
    assert validated[0].unsupported is True


def test_mixed_valid_and_fabricated_ids_keeps_only_valid_ones():
    claims = [AIClaim(text="Revenue was 100 USD.", citation_ids=["c1", "c999"])]
    validated, unsupported_count = validate_claims(claims, allowed_citation_ids={"c1"})
    assert unsupported_count == 0
    assert validated[0].citation_ids == ["c1"]
    assert validated[0].unsupported is False


def test_accepts_plain_dict_claims_too():
    claims = [{"text": "Revenue was 100 USD.", "citation_ids": ["c1"]}]
    validated, unsupported_count = validate_claims(claims, allowed_citation_ids={"c1"})
    assert unsupported_count == 0
    assert validated[0].citation_ids == ["c1"]
