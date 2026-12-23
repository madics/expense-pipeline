from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from expense_pipeline.config import load_policy
from expense_pipeline.models import Category, Claim, DocumentFacts, LineItem

ROOT = Path(__file__).parent.parent


@pytest.fixture
def policy():
    return load_policy(ROOT / "config" / "policy.toml")


def make_item(amount="10.00", category=Category.MEAL, **changes) -> LineItem:
    values = {
        "description": "Item",
        "amount": Decimal(amount),
        "category": category,
        "is_alcohol": False,
        "is_personal": False,
        "transport_kind": None,
        "nights": None,
    }
    return LineItem(**(values | changes))


def make_facts(*items: LineItem, **changes) -> DocumentFacts:
    items = items or (make_item(),)
    values = {
        "issuer": "Seller Ltd",
        "document_number": "100/2026",
        "issue_date": date(2026, 12, 1),
        "issue_time": None,
        "document_kind": "receipt",
        "currency": "EUR",
        "total": sum(item.amount for item in items),
        "items": list(items),
        "client_name": None,
        "purpose_summary": "business expense",
        "purpose_is_clear": True,
        "matches_description": True,
        "mismatch_reason": None,
        "time_and_place_assessment": "Plausible.",
        "suspicious_circumstances": None,
    }
    return DocumentFacts(**(values | changes))


def make_claim(amount="10.00", **changes) -> Claim:
    values = {
        "id": "1",
        "employee": "Employee",
        "submitted_date": date(2026, 12, 2),
        "amount": Decimal(amount),
        "description": "Business expense",
        "document": "a.pdf",
    }
    return Claim(**(values | changes))
