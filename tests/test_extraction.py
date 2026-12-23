from types import SimpleNamespace

import openai
import pytest
from conftest import make_facts

from expense_pipeline.errors import ExtractionError, FatalError
from expense_pipeline.extraction.cache import FactsCache
from expense_pipeline.extraction.client import OpenAIExtractor
from expense_pipeline.extraction.retry import RateLimiter
from expense_pipeline.models import Document

DOCUMENT = Document(content=b"pdf", text="text")
FACTS = make_facts()
VALID = SimpleNamespace(status="completed", output_text=FACTS.model_dump_json())
INVALID = SimpleNamespace(status="completed", output_text='{"issuer": "private value"}')
REFUSED = SimpleNamespace(status="completed", output_text="")
CUT_OFF = SimpleNamespace(status="incomplete", output_text='{"iss')
REQUEST = SimpleNamespace(headers={})
TIMEOUT = openai.APITimeoutError(request=REQUEST)


def http_error(status, code=None, **headers):
    kinds = {
        400: openai.BadRequestError,
        401: openai.AuthenticationError,
        403: openai.PermissionDeniedError,
        404: openai.NotFoundError,
        429: openai.RateLimitError,
    }
    response = SimpleNamespace(
        status_code=status, headers=headers, request=REQUEST, history=[], next_request=None
    )
    kind = kinds.get(status, openai.InternalServerError)
    return kind("message", response=response, body={"code": code})


class FakeTime:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class FakeClient:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []
        self.responses = self

    def create(self, **request):
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def build(*answers, cache=None, rpm=60_000):
    client, time = FakeClient(*answers), FakeTime()
    limiter = RateLimiter(rpm, time.clock, time.sleep)
    return OpenAIExtractor(client, "model", limiter, cache, time.sleep), client, time


@pytest.mark.parametrize("error", [http_error(429), http_error(500), http_error(503), TIMEOUT])
def test_temporary_errors_are_retried(error):
    extractor, client, _ = build(error, error, VALID)
    assert extractor.extract("1", DOCUMENT, "x") == FACTS
    assert len(client.requests) == 3


def test_gives_up_on_one_claim_after_five_attempts():
    extractor, client, time = build(*[http_error(503)] * 5)
    with pytest.raises(ExtractionError, match="5 attempts"):
        extractor.extract("1", DOCUMENT, "x")
    assert len(client.requests) == 5
    backoff = [seconds for seconds in time.sleeps if seconds > 0.01]
    assert len(backoff) == 4 and backoff[-1] > backoff[0]


def test_retry_after_is_respected():
    extractor, _, time = build(http_error(429, **{"retry-after": "42"}), VALID)
    extractor.extract("1", DOCUMENT, "x")
    assert max(time.sleeps) == 42


def test_very_long_retry_after_stops_the_run():
    extractor, _, _ = build(http_error(429, **{"retry-after": "3600"}))
    with pytest.raises(FatalError, match="continues from the cache"):
        extractor.extract("1", DOCUMENT, "x")


@pytest.mark.parametrize(
    "error",
    [http_error(401), http_error(403), http_error(404), http_error(429, "insufficient_quota")],
)
def test_permanent_errors_stop_the_run_without_retry(error):
    extractor, client, _ = build(error)
    with pytest.raises(FatalError):
        extractor.extract("1", DOCUMENT, "x")
    assert len(client.requests) == 1


def test_rejected_document_fails_only_its_claim():
    extractor, client, _ = build(http_error(400))
    with pytest.raises(ExtractionError, match="HTTP 400"):
        extractor.extract("1", DOCUMENT, "x")
    assert len(client.requests) == 1


@pytest.mark.parametrize("answer", [INVALID, REFUSED, CUT_OFF])
def test_unusable_answer_gets_one_correction(answer, caplog):
    extractor, client, _ = build(answer, VALID)
    assert extractor.extract("1", DOCUMENT, "x") == FACTS
    assert "could not be used" in client.requests[1]["input"][0]["content"][1]["text"]
    assert "private value" not in caplog.text

    extractor, client, _ = build(answer, answer)
    with pytest.raises(ExtractionError, match="usable answer"):
        extractor.extract("1", DOCUMENT, "x")


def test_rate_limit_spaces_requests_including_retries():
    extractor, _, time = build(VALID, VALID, VALID, rpm=15)
    for claim_id in "123":
        extractor.extract(claim_id, DOCUMENT, "x")
    assert time.sleeps == [4.0, 4.0]


def test_cache_avoids_a_second_request_only_for_the_same_input(tmp_path):
    extractor, client, _ = build(VALID, VALID, cache=FactsCache(tmp_path))
    assert extractor.extract("1", DOCUMENT, "x") == extractor.extract("2", DOCUMENT, "x")
    assert len(client.requests) == 1
    extractor.extract("3", DOCUMENT, "another description")
    assert len(client.requests) == 2


def test_failures_and_damaged_cache_files_are_not_reused(tmp_path):
    cache = FactsCache(tmp_path)
    extractor, _, _ = build(http_error(400), VALID, VALID, cache=cache)
    with pytest.raises(ExtractionError):
        extractor.extract("1", DOCUMENT, "x")
    assert extractor.extract("1", DOCUMENT, "x") == FACTS
    for file in tmp_path.iterdir():
        file.write_text("damaged", encoding="utf-8")
    assert extractor.extract("1", DOCUMENT, "x") == FACTS


def test_claimed_amount_and_file_name_are_not_sent():
    extractor, client, _ = build(VALID)
    extractor.extract("1", DOCUMENT, "Lunch")
    file, prompt = client.requests[0]["input"][0]["content"]
    assert file["filename"] == "document.pdf"
    assert "<description>Lunch</description>" in prompt["text"]
