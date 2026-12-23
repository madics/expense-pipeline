"""Step 1: load claims.csv and the PDF documents."""

from __future__ import annotations

import csv
import io
import logging
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pypdf import PdfReader

from .errors import ExtractionError, FatalError
from .models import Claim, Document

logger = logging.getLogger(__name__)

CLAIM_COLUMNS = ("id", "employee", "submitted_date", "amount_eur", "description", "document")


def load_claims(path: Path) -> list[Claim]:
    """Read all claims. A broken file is fatal; a broken cell only marks its own claim."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            missing = [name for name in CLAIM_COLUMNS if name not in (reader.fieldnames or [])]
            if missing:
                raise FatalError(f"{path} is missing columns: {', '.join(missing)}")
            claims = [_parse_claim(row) for row in reader]
    except OSError as error:
        raise FatalError(f"Cannot read {path}: {error.strerror}") from error
    except (UnicodeDecodeError, csv.Error) as error:
        raise FatalError(f"{path} is not a valid UTF-8 CSV file: {error}") from error

    if not claims:
        raise FatalError(f"{path} contains no claims")
    if any(not claim.id for claim in claims):
        raise FatalError(f"{path} contains a claim without an id")
    repeated = [claim_id for claim_id, count in Counter(c.id for c in claims).items() if count > 1]
    if repeated:
        raise FatalError(f"{path} contains repeated claim ids: {', '.join(repeated)}")
    return claims


def _parse_claim(row: dict[str, str | None]) -> Claim:
    cells = {name: (row.get(name) or "").strip() for name in CLAIM_COLUMNS}
    problems = []

    amount = None
    try:
        amount = Decimal(cells["amount_eur"])
        if not amount.is_finite():
            raise InvalidOperation
    except InvalidOperation:
        amount = None
        problems.append(f"claimed amount '{cells['amount_eur']}' is not a number")

    submitted = None
    try:
        submitted = date.fromisoformat(cells["submitted_date"])
    except ValueError:
        problems.append(f"submitted date '{cells['submitted_date']}' is not a valid date")

    return Claim(
        id=cells["id"],
        employee=cells["employee"],
        submitted_date=submitted,
        amount=amount,
        description=cells["description"],
        document=cells["document"],
        problems=tuple(problems),
    )


def load_document(folder: Path, name: str) -> Document:
    """Read one PDF and its text layer, which later serves as a check on the AI."""
    if not name or Path(name).name != name:
        raise ExtractionError(f"'{name}' is not a valid document file name")
    try:
        content = (folder / name).read_bytes()
    except OSError as error:
        raise ExtractionError(f"the document file {name} is missing or cannot be read") from error
    try:
        pages = PdfReader(io.BytesIO(content)).pages
        text = "\n".join(page.extract_text() for page in pages)
    except Exception as error:  # pypdf raises many unrelated types for damaged files
        logger.warning("Cannot parse %s: %s", name, type(error).__name__)
        raise ExtractionError(f"the document file {name} is damaged or not a PDF") from error
    return Document(content=content, text=text)
