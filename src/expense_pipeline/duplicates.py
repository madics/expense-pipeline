"""Step 4: find claims that share the same document."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable, Mapping

from .models import DocumentFacts
from .text import normalize


def find_duplicates(
    facts: Mapping[str, DocumentFacts], texts: Mapping[str, str]
) -> dict[str, list[str]]:
    """Map each claim id to the other claims that submitted the same document.

    Documents match on issuer, number, date and total, or on identical text. The text
    match still works when the AI failed on, or misread, one of the copies.
    """
    groups: dict[Hashable, set[str]] = defaultdict(set)
    for claim_id, item in facts.items():
        if item.document_number and item.issue_date:
            number = normalize(item.document_number)
            groups[normalize(item.issuer), number, item.issue_date, item.total].add(claim_id)
    for claim_id, text in texts.items():
        if normalized := normalize(text):
            groups[normalized].add(claim_id)

    order = {claim_id: index for index, claim_id in enumerate([*texts, *facts])}
    others: dict[str, set[str]] = defaultdict(set)
    for group in groups.values():
        for claim_id in group:
            others[claim_id] |= group - {claim_id}
    return {claim_id: sorted(ids, key=order.get) for claim_id, ids in others.items() if ids}
