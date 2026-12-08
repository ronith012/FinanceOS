"""Citation validation: reject fabricated/out-of-scope citations and mark
unsupported claims (FOS-033, 04-api-contracts.md #6: "Invalid citations are
rejected and not shown as verified output"; "Unsupported numeric claims are
removed/rejected or marked unsupported.")."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ValidatedClaim:
    text: str
    citation_ids: list[str] = field(default_factory=list)
    unsupported: bool = False

    def to_dict(self) -> dict:
        return {"text": self.text, "citation_ids": self.citation_ids, "unsupported": self.unsupported}


def validate_claims(claims, allowed_citation_ids: set[str]) -> tuple[list[ValidatedClaim], int]:
    """Strips any citation_id not present in `allowed_citation_ids` (a
    fabricated id, or one belonging to a different context/dataset scope).
    A claim left with zero citations after stripping - including one that
    never cited anything - is marked unsupported rather than shown as
    verified output."""
    validated: list[ValidatedClaim] = []
    unsupported_count = 0
    for claim in claims:
        text = claim.text if hasattr(claim, "text") else claim["text"]
        raw_ids = claim.citation_ids if hasattr(claim, "citation_ids") else claim.get("citation_ids", [])
        kept = [cid for cid in raw_ids if cid in allowed_citation_ids]
        unsupported = len(kept) == 0
        if unsupported:
            unsupported_count += 1
        validated.append(ValidatedClaim(text=text, citation_ids=kept, unsupported=unsupported))
    return validated, unsupported_count
