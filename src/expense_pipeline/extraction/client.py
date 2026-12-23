"""Step 2: ask the OpenAI model for the facts in one document."""

from __future__ import annotations

import base64
import json
import logging
import time
from collections.abc import Callable

import openai
from pydantic import ValidationError

from ..config import AISettings
from ..errors import ExtractionError, FatalError
from ..models import Document, DocumentFacts
from .cache import FactsCache
from .prompt import SYSTEM_PROMPT, user_prompt
from .retry import RateLimiter, TransientError, call_with_retry

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 60.0
# Without reasoning the model labels the same item differently from run to run.
REASONING_EFFORT = "low"
QUOTA_CODES = {"insufficient_quota", "billing_hard_limit_reached"}
SCHEMA = DocumentFacts.model_json_schema()


class InvalidResponseError(Exception):
    """The model answered, but the answer cannot be used."""


def create_client(settings: AISettings) -> openai.OpenAI:
    # Retries are ours alone, so that each one is counted by the rate limiter.
    return openai.OpenAI(api_key=settings.api_key, max_retries=0, timeout=REQUEST_TIMEOUT)


class OpenAIExtractor:
    def __init__(
        self,
        client: openai.OpenAI,
        model: str,
        limiter: RateLimiter,
        cache: FactsCache | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._model = model
        self._limiter = limiter
        self._cache = cache
        self._sleep = sleep

    def extract(self, claim_id: str, document: Document, description: str) -> DocumentFacts:
        key = FactsCache.key(
            self._model,
            REASONING_EFFORT,
            SYSTEM_PROMPT,
            json.dumps(SCHEMA),
            document.content,
            description,
        )
        if self._cache and (cached := self._cache.get(key)):
            logger.info("Claim %s: facts loaded from cache", claim_id)
            return cached
        facts = self._request_valid_facts(claim_id, document, description)
        if self._cache:
            self._cache.put(key, facts)
        return facts

    def _request_valid_facts(
        self, claim_id: str, document: Document, description: str
    ) -> DocumentFacts:
        """Give the model one chance to correct an unusable answer."""
        feedback = ""
        for _ in range(2):
            prompt = user_prompt(description) + feedback
            try:
                answer = call_with_retry(
                    lambda prompt=prompt: self._request(document, prompt),
                    self._limiter,
                    claim_id,
                    self._sleep,
                )
                return _parse(answer)
            except InvalidResponseError as error:
                logger.warning("Claim %s: unusable AI answer (%s)", claim_id, error)
                feedback = f"\n\nYour previous answer could not be used: {error}. Correct it."
        raise ExtractionError("the AI service did not return a usable answer")

    def _request(self, document: Document, prompt: str) -> str:
        encoded = base64.b64encode(document.content).decode()
        content = [
            {
                "type": "input_file",
                # The real file name is not sent, as it carries no facts about the expense.
                "filename": "document.pdf",
                "file_data": f"data:application/pdf;base64,{encoded}",
            },
            {"type": "input_text", "text": prompt},
        ]
        output_format = {
            "type": "json_schema",
            "name": "document_facts",
            "strict": True,
            "schema": SCHEMA,
        }
        try:
            response = self._client.responses.create(
                model=self._model,
                instructions=SYSTEM_PROMPT,
                input=[{"role": "user", "content": content}],
                text={"format": output_format},
                reasoning={"effort": REASONING_EFFORT},
                store=False,
            )
        except openai.APIError as error:
            raise _classify(error) from error
        if response.status != "completed":
            raise InvalidResponseError("the answer was cut off")
        if not response.output_text:
            raise InvalidResponseError("the answer was refused or empty")
        return response.output_text


def _parse(answer: str) -> DocumentFacts:
    try:
        return DocumentFacts.model_validate_json(answer)
    except ValidationError as error:
        # Only locations and messages: the values are document content and must not be logged.
        details = "; ".join(
            f"{'.'.join(map(str, item['loc']))}: {item['type']}" for item in error.errors()[:5]
        )
        raise InvalidResponseError(f"invalid fields: {details}") from None


def _classify(error: openai.APIError) -> Exception:
    """Decide whether an API error ends the run, is retried, or fails one claim."""
    if isinstance(error, openai.APIConnectionError):  # includes timeouts
        return TransientError(type(error).__name__)
    status = getattr(error, "status_code", None)
    if status == 429 and error.code in QUOTA_CODES:
        return FatalError("The OpenAI quota is used up. Add credit and run the pipeline again.")
    if status in (401, 403):
        return FatalError(f"OpenAI refused the API key (HTTP {status}). Check OPENAI_API_KEY.")
    if status == 404:
        return FatalError("OpenAI does not offer the configured model. Check OPENAI_MODEL.")
    if status is None or status in (408, 409, 429) or status >= 500:
        return TransientError(f"HTTP {status}", _retry_after(error))
    return ExtractionError(f"the AI service rejected the document (HTTP {status})")


def _retry_after(error: openai.APIError) -> float | None:
    headers = getattr(getattr(error, "response", None), "headers", {})
    try:
        return max(float(headers.get("retry-after")), 0.0)
    except (TypeError, ValueError):
        return None
