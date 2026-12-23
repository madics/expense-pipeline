"""Connects the pipeline steps. Business rules live in the modules it calls."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from .config import Policy
from .duplicates import find_duplicates
from .errors import ExtractionError
from .loading import load_document
from .models import (
    Category,
    Claim,
    Decision,
    Document,
    DocumentFacts,
    Finding,
    Result,
    round_money,
)
from .policy import choose_category, decide, evaluate
from .reasoning import explain
from .validation import extraction_failed, validate, validate_claim

logger = logging.getLogger(__name__)


class FactExtractor(Protocol):
    def extract(self, claim_id: str, document: Document, description: str) -> DocumentFacts: ...


@dataclass(frozen=True)
class Outcome:
    """The result of one claim with everything that led to it."""

    claim: Claim
    facts: DocumentFacts | None
    findings: tuple[Finding, ...]
    result: Result


def run(
    claims: Sequence[Claim], documents: Path, extractor: FactExtractor, policy: Policy
) -> list[Outcome]:
    texts: dict[str, str] = {}
    facts: dict[str, DocumentFacts] = {}
    failures: dict[str, str] = {}
    for position, claim in enumerate(claims, start=1):
        logger.info("Claim %s: reading document (%d/%d)", claim.id, position, len(claims))
        try:
            document = load_document(documents, claim.document)
            texts[claim.id] = document.text
            facts[claim.id] = extractor.extract(claim.id, document, claim.description)
        except ExtractionError as error:
            logger.warning("Claim %s goes to manual review: %s", claim.id, error)
            failures[claim.id] = str(error)

    # Duplicates are only visible once every document has been read.
    duplicates = find_duplicates(facts, texts)

    outcomes = []
    for claim in claims:
        if claim.id in facts:
            findings = [
                *validate(claim, facts[claim.id], texts[claim.id], policy),
                *evaluate(claim, facts[claim.id], policy),
            ]
        else:
            findings = [*validate_claim(claim), extraction_failed(failures[claim.id])]
        if claim.id in duplicates:
            findings.append(_duplicate(duplicates[claim.id]))
        outcomes.append(_conclude(claim, facts.get(claim.id), findings))
    return outcomes


def _duplicate(other_ids: Sequence[str]) -> Finding:
    noun = "claim" if len(other_ids) == 1 else "claims"
    others = f"{noun} {', '.join(other_ids)}"
    return Finding(
        "duplicate_document",
        Decision.MANUAL_REVIEW,
        f"the same document was also submitted in {others}",
        f"{others} and reimburse the document at most once",
    )


def _conclude(claim: Claim, facts: DocumentFacts | None, findings: list[Finding]) -> Outcome:
    category = choose_category(facts.items) if facts else Category.OTHER
    amount = facts.total if facts else claim.amount or Decimal(0)
    decision = decide(findings)
    result = Result(
        id=claim.id,
        category=category,
        amount=round_money(amount),
        decision=decision,
        reasoning=explain(decision, category, findings, facts),
    )
    return Outcome(claim, facts, tuple(findings), result)
