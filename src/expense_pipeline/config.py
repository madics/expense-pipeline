"""Runtime settings and the expense policy."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from dotenv import load_dotenv

from .errors import FatalError


@dataclass(frozen=True)
class AISettings:
    api_key: str
    model: str

    def __repr__(self) -> str:
        return f"AISettings(model={self.model!r}, api_key=***)"


@dataclass(frozen=True)
class Policy:
    currency: str
    amount_tolerance: Decimal
    event_margin_hours: int
    meal: Decimal
    meal_with_client: Decimal
    accommodation_per_night: Decimal
    purchases: Decimal


def load_ai_settings(env_file: Path = Path(".env")) -> AISettings:
    # The project's .env wins over keys left in the system environment by other tools.
    load_dotenv(env_file, override=True)
    values = {name: os.getenv(name, "").strip() for name in ("OPENAI_API_KEY", "OPENAI_MODEL")}
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise FatalError(f"Missing {', '.join(missing)}. Copy .env.example to .env and fill it in.")
    return AISettings(api_key=values["OPENAI_API_KEY"], model=values["OPENAI_MODEL"])


def load_policy(path: Path) -> Policy:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        limits = {name: Decimal(value) for name, value in raw["limits"].items()}
        return Policy(
            currency=raw["currency"],
            amount_tolerance=Decimal(raw["amount_tolerance"]),
            event_margin_hours=int(raw["event_margin_hours"]),
            **limits,
        )
    except OSError as error:
        raise FatalError(f"Cannot read the expense policy {path}: {error.strerror}") from error
    except (tomllib.TOMLDecodeError, KeyError, TypeError, ValueError, InvalidOperation) as error:
        raise FatalError(f"The expense policy {path} is not valid: {error!r}") from error
