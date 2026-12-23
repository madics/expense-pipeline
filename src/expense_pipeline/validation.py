"""Step 3: check that extracted facts make sense and are really in the document.

The PDF text layer is read without AI. It may list table rows out of order, but every
printed value is in it, so it can confirm or contradict what the model returned.
"""

from __future__ import annotations

import re
from datetime import date, time
from decimal import Decimal

from .config import Policy
from .models import Claim, Decision, DocumentFacts, Finding
from .text import normalize

DATE_FORMATS = ("%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%d %m %Y", "%Y %m %d", "%m %d %Y")


def validate(claim: Claim, facts: DocumentFacts, text: str, policy: Policy) -> list[Finding]:
    """Return a blocking finding for every value that cannot be trusted."""
    return [
        *validate_claim(claim),
        *_check_consistency(claim, facts, policy),
        *_check_against_text(claim, facts, text),
    ]


def validate_claim(claim: Claim) -> list[Finding]:
    return [_unreliable("invalid_claim", problem, "the claim data") for problem in claim.problems]


def extraction_failed(reason: str) -> Finding:
    return _unreliable(
        "extraction_failed",
        f"the document was not processed because {reason}",
        "the document by hand, as the category is unknown and the amount is only the claimed one",
    )


def _unreliable(code: str, message: str, check: str) -> Finding:
    return Finding(code, Decision.MANUAL_REVIEW, message, check, blocking=True)


def _check_consistency(claim: Claim, facts: DocumentFacts, policy: Policy) -> list[Finding]:
    findings = []
    items_total = sum((item.amount for item in facts.items), Decimal(0))
    if abs(items_total - facts.total) > policy.amount_tolerance:
        findings.append(
            _unreliable(
                "total_mismatch",
                f"the line items add up to {items_total:.2f}, but the document total is "
                f"{facts.total:.2f}",
                "the line items and the total on the document",
            )
        )
    if facts.currency.upper() != policy.currency:
        findings.append(
            _unreliable(
                "foreign_currency",
                f"the document is in {facts.currency}, not {policy.currency}",
                f"the amount converted to {policy.currency}",
            )
        )
    if facts.issue_date is None:
        findings.append(_unreliable("missing_date", "the document has no date", "its date"))
    elif claim.submitted_date and facts.issue_date > claim.submitted_date:
        findings.append(
            _unreliable(
                "future_date",
                f"the document date {facts.issue_date} is after the claim was submitted",
                "the document date",
            )
        )
    return findings


def _check_against_text(claim: Claim, facts: DocumentFacts, text: str) -> list[Finding]:
    normalized = normalize(text)
    if not normalized:
        return [
            _unreliable(
                "no_text_layer",
                "the document is an image, so the values read by the AI cannot be confirmed",
                "the amounts and items on the document",
            )
        ]
    unconfirmed = []
    if not _has_amount(facts.total, text):
        unconfirmed.append("total amount")
    if not all(_has_amount(item.amount, text) for item in facts.items):
        unconfirmed.append("line item amounts")
    if facts.document_number and normalize(facts.document_number) not in normalized:
        unconfirmed.append("document number")
    if facts.issue_date and not _has_date(facts.issue_date, normalized):
        unconfirmed.append("document date")
    if facts.issue_time and not _has_time(facts.issue_time, normalized):
        unconfirmed.append("document time")
    client = normalize(facts.client_name or "")
    if client and client not in normalized and client not in normalize(claim.description):
        unconfirmed.append("client name")
    if not unconfirmed:
        return []
    fields = ", ".join(unconfirmed)
    return [
        _unreliable(
            "unconfirmed_values",
            f"values read by the AI were not found in the document text: {fields}",
            f"the {fields} on the document",
        )
    ]


def _has_amount(amount: Decimal, text: str) -> bool:
    plain = f"{abs(amount):.2f}"
    grouped = f"{abs(amount):,.2f}"
    swapped = grouped.translate(str.maketrans(",.", ".,"))
    variants = {plain, plain.replace(".", ","), grouped, swapped}
    pattern = "|".join(re.escape(variant) for variant in variants)
    return re.search(rf"(?<![\d.,])(?:{pattern})(?!\d)", text) is not None


def _has_time(value: time, normalized_text: str) -> bool:
    printed = {f"{value:%H %M}", f"{value.hour} {value:%M}"}
    return any(f" {variant} " in f" {normalized_text} " for variant in printed)


def _has_date(value: date, normalized_text: str) -> bool:
    printed = {normalize(value.strftime(pattern)) for pattern in DATE_FORMATS}
    printed |= {re.sub(r"\b0", "", variant) for variant in printed}
    padded = f" {normalized_text} "
    return any(f" {variant} " in padded for variant in printed)
