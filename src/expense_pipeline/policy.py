"""Step 5: apply the expense policy to extracted facts.

Everything here is pure: the same facts always give the same findings and decision.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import time
from decimal import Decimal

from .config import Policy
from .models import Category, Claim, Decision, DocumentFacts, Finding, LineItem

PURCHASE_CATEGORIES = (Category.EQUIPMENT, Category.SOFTWARE, Category.SERVICES)
CREDIT_NOTE = "credit_note"


def choose_category(items: Sequence[LineItem]) -> Category:
    """Return the category with the largest total; ties follow the order in Category."""
    if not items:
        return Category.OTHER
    return max(Category, key=lambda category: abs(_total(items, category)))


def is_credit_note(facts: DocumentFacts) -> bool:
    return facts.total < 0 or facts.document_kind == "credit_note"


def evaluate(claim: Claim, facts: DocumentFacts, policy: Policy) -> list[Finding]:
    """Return every rule the claim triggers. No findings means it follows the policy."""
    findings = _check_amount(claim, facts, policy)
    if is_credit_note(facts):
        return [_credit_note(facts), *findings]
    return [
        *findings,
        *_check_non_reimbursable(facts),
        *_check_purpose(facts),
        *_check_event_time(facts, policy),
        *_check_meal(facts, policy),
        *_check_accommodation(facts, policy),
        *_check_purchases(facts, policy),
        *_check_uncovered(facts),
    ]


def decide(findings: Iterable[Finding]) -> Decision:
    findings = list(findings)
    if any(finding.blocking or finding.code == CREDIT_NOTE for finding in findings):
        return Decision.MANUAL_REVIEW
    outcomes = {finding.outcome for finding in findings}
    for decision in (Decision.REJECTED, Decision.MANUAL_REVIEW):
        if decision in outcomes:
            return decision
    return Decision.APPROVED


def _total(items: Iterable[LineItem], *categories: Category) -> Decimal:
    return sum((item.amount for item in items if item.category in categories), Decimal(0))


def _reject(code: str, message: str) -> Finding:
    return Finding(code, Decision.REJECTED, message)


def _review(code: str, message: str, check: str) -> Finding:
    return Finding(code, Decision.MANUAL_REVIEW, message, check)


def _credit_note(facts: DocumentFacts) -> Finding:
    return _review(
        CREDIT_NOTE,
        f"the document is a credit note for {facts.total:.2f} EUR",
        "that the original expense was reimbursed and the refund is booked against it",
    )


def _check_amount(claim: Claim, facts: DocumentFacts, policy: Policy) -> list[Finding]:
    if claim.amount is None or abs(claim.amount - facts.total) <= policy.amount_tolerance:
        return []
    return [
        _reject(
            "amount_mismatch",
            f"the claimed {claim.amount:.2f} EUR does not match the {facts.total:.2f} EUR "
            "on the document",
        )
    ]


def _check_non_reimbursable(facts: DocumentFacts) -> list[Finding]:
    excluded = [item for item in facts.items if item.is_alcohol or item.is_personal]
    if not excluded:
        return []
    kinds = []
    if any(item.is_alcohol for item in excluded):
        kinds.append("alcohol")
    if any(item.is_personal for item in excluded):
        kinds.append("personal expenses")
    kind = " and ".join(kinds)
    names = ", ".join(item.description for item in excluded)
    if len(excluded) == len(facts.items):
        return [_reject("non_reimbursable", f"{kind} cannot be reimbursed ({names})")]
    amount = sum((item.amount for item in excluded), Decimal(0))
    return [
        _review(
            "partly_non_reimbursable",
            f"{amount:.2f} EUR of the document is {kind} ({names})",
            "which part of the amount can be reimbursed",
        )
    ]


def _check_purpose(facts: DocumentFacts) -> list[Finding]:
    findings = []
    if not facts.purpose_is_clear and not _is_public_transport(facts):
        findings.append(
            _reject(
                "unclear_purpose", "neither the claim nor the document shows a business purpose"
            )
        )
    if not facts.matches_description:
        reason = facts.mismatch_reason or "the document differs from the claim description"
        findings.append(
            _review(
                "description_mismatch",
                f"the document does not match the description: {_clause(reason)}",
                "with the employee what was bought and whether the right document is attached",
            )
        )
    if facts.suspicious_circumstances:
        findings.append(
            _review(
                "suspicious_circumstances",
                f"the circumstances are unusual: {_clause(facts.suspicious_circumstances)}",
                "with the employee that the expense was for business",
            )
        )
    return findings


def _is_public_transport(facts: DocumentFacts) -> bool:
    return bool(facts.items) and all(item.transport_kind == "public" for item in facts.items)


def _check_event_time(facts: DocumentFacts, policy: Policy) -> list[Finding]:
    """Compare the printed time with the usual hours of the event the employee named."""
    event, printed = facts.stated_event, facts.issue_time
    if not event or not printed or _is_public_transport(facts):
        return []
    margin, day = policy.event_margin_hours * 60, 24 * 60
    start = _minutes(event.usual_start)
    duration = (_minutes(event.usual_end) - start) % day
    # Measured from the earliest acceptable minute, so ranges may cross midnight.
    if (_minutes(printed) - (start - margin)) % day <= duration + 2 * margin:
        return []
    return [
        _review(
            "unusual_time",
            f"the document is from {printed:%H:%M}, which is unusual for the stated purpose "
            f"({_clause(event.name)})",
            "with the employee that the expense was for business",
        )
    ]


def _minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def _check_meal(facts: DocumentFacts, policy: Policy) -> list[Finding]:
    total = _total(facts.items, Category.MEAL)
    limit = policy.meal_with_client if facts.client_name else policy.meal
    if total <= limit:
        return []
    kind = "a meal with a client" if facts.client_name else "a meal without a named client"
    return [_reject("meal_limit", f"{total:.2f} EUR exceeds the {limit:.2f} EUR limit for {kind}")]


def _check_accommodation(facts: DocumentFacts, policy: Policy) -> list[Finding]:
    stays = [item for item in facts.items if item.category is Category.ACCOMMODATION]
    if any(not item.nights or item.nights < 1 for item in stays):
        return [
            _review(
                "unknown_nights",
                "the number of nights is not clear from the document",
                "how many nights were booked and the price per night",
            )
        ]
    limit = policy.accommodation_per_night
    highest = max((item.amount / item.nights for item in stays), default=Decimal(0))
    if highest <= limit:
        return []
    return [
        _reject(
            "accommodation_limit",
            f"accommodation at {highest:.2f} EUR per night exceeds the {limit:.2f} EUR limit",
        )
    ]


def _check_purchases(facts: DocumentFacts, policy: Policy) -> list[Finding]:
    total = _total(facts.items, *PURCHASE_CATEGORIES)
    if total <= policy.purchases:
        return []
    return [
        _review(
            "purchase_limit",
            f"equipment, software and services total {total:.2f} EUR, above the "
            f"{policy.purchases:.2f} EUR automatic approval limit",
            "that the purchase was needed and approved by the budget owner",
        )
    ]


def _check_uncovered(facts: DocumentFacts) -> list[Finding]:
    if choose_category(facts.items) is not Category.OTHER:
        return []
    return [
        _review(
            "uncovered_category",
            "the policy has no rule for this type of expense",
            "whether the company reimburses it",
        )
    ]


def _clause(sentence: str) -> str:
    return sentence.strip().rstrip(".")
