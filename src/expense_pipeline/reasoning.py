"""Step 6: turn findings into one or two sentences for a person."""

from __future__ import annotations

from collections.abc import Sequence

from .models import Category, Decision, DocumentFacts, Finding


def explain(
    decision: Decision,
    category: Category,
    findings: Sequence[Finding],
    facts: DocumentFacts | None,
) -> str:
    if decision is Decision.APPROVED:
        if facts is None:
            raise ValueError("a claim cannot be approved without extracted facts")
        return (
            f"The {facts.total:.2f} EUR {category} expense matches the document and is within "
            f"policy. Purpose: {facts.purpose_summary.strip().rstrip('.')}."
        )

    reasons = [finding for finding in findings if finding.outcome is decision]
    # Unreliable data explains a review better than the rules evaluated on top of it.
    reasons.sort(key=lambda finding: not finding.blocking)
    summary = _capitalize("; ".join(finding.message for finding in reasons))
    if decision is Decision.REJECTED:
        return f"{summary}."
    checks = dict.fromkeys(finding.check for finding in reasons if finding.check)
    return f"{summary}. The reviewer should check {', and '.join(checks)}."


def _capitalize(text: str) -> str:
    return text[:1].upper() + text[1:]
