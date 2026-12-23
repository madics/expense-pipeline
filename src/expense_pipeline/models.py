"""Domain models shared by all pipeline steps."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema


class Category(StrEnum):
    MEAL = "meal"
    TRANSPORT = "transport"
    ACCOMMODATION = "accommodation"
    EQUIPMENT = "equipment"
    SOFTWARE = "software"
    SERVICES = "services"
    OTHER = "other"


class Decision(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    MANUAL_REVIEW = "MANUAL_REVIEW"


def round_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# The model returns amounts as strings, so they never pass through a float.
Money = Annotated[Decimal, WithJsonSchema({"type": "string"})]


class _Extracted(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LineItem(_Extracted):
    description: str
    amount: Money = Field(description="Line total as a plain decimal string, e.g. '-12.50'")
    category: Category
    is_alcohol: bool
    is_personal: bool
    transport_kind: Literal["public", "taxi", "other"] | None
    nights: int | None = Field(description="Nights covered by an accommodation line, else null")


# A plain "HH:MM" string in the schema, parsed into a time.
Clock = Annotated[time, WithJsonSchema({"type": "string", "description": "HH:MM, 24-hour"})]


class StatedEvent(_Extracted):
    """An event the expense was tied to, with the hours at which such events usually happen."""

    name: str
    usual_start: Clock
    usual_end: Clock


class DocumentFacts(_Extracted):
    """Facts the AI reads from a document. It deliberately contains no decision."""

    issuer: str
    document_number: str | None
    issue_date: date | None = Field(description="YYYY-MM-DD with a four-digit year")
    issue_time: Clock | None
    document_kind: Literal["invoice", "receipt", "ticket", "credit_note", "other"]
    currency: str = Field(description="ISO 4217 code")
    total: Money = Field(description="Grand total as a plain decimal string")
    items: list[LineItem]
    client_name: str | None
    purpose_summary: str
    purpose_is_clear: bool
    matches_description: bool
    mismatch_reason: str | None
    stated_event: StatedEvent | None
    suspicious_circumstances: str | None


@dataclass(frozen=True)
class Claim:
    """One row of claims.csv. Invalid cells become None and are listed in problems."""

    id: str
    employee: str
    submitted_date: date | None
    amount: Decimal | None
    description: str
    document: str
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class Document:
    content: bytes
    text: str


@dataclass(frozen=True)
class Finding:
    """One triggered rule.

    `blocking` marks data that cannot be trusted. Violations computed from such data
    are not clear violations, so a blocking finding always leads to manual review.
    """

    code: str
    outcome: Decision
    message: str
    check: str = ""
    blocking: bool = False


@dataclass(frozen=True)
class Result:
    id: str
    category: Category
    amount: Decimal
    decision: Decision
    reasoning: str
