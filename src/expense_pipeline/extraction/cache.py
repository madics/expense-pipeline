"""Local cache of successful AI responses, so an interrupted run can continue."""

from __future__ import annotations

import hashlib
from pathlib import Path

from pydantic import ValidationError

from ..models import DocumentFacts


class FactsCache:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    @staticmethod
    def key(*parts: str | bytes) -> str:
        """Hash all inputs that influence the response, keeping their boundaries."""
        digest = hashlib.sha256()
        for part in parts:
            data = part.encode() if isinstance(part, str) else part
            digest.update(len(data).to_bytes(8, "big"))
            digest.update(data)
        return digest.hexdigest()

    def get(self, key: str) -> DocumentFacts | None:
        try:
            return DocumentFacts.model_validate_json(self._path(key).read_bytes())
        except (OSError, ValidationError):
            return None

    def put(self, key: str, facts: DocumentFacts) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        temporary = self._path(key).with_suffix(".tmp")
        temporary.write_text(facts.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(self._path(key))

    def _path(self, key: str) -> Path:
        return self._folder / f"{key}.json"
