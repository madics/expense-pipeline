# AI expense pipeline

Reads `claims.csv` and the attached PDF invoices and receipts, applies the expense policy, and
writes `results.csv` with a category, an amount in EUR, a decision and a short explanation for
every claim.

**The idea in one sentence:** the AI reads the document and returns facts, and plain, tested code
makes the decision.

## Run it

You need [uv](https://docs.astral.sh/uv/) (it installs a suitable Python if needed) and an OpenAI
API key.

```
cp .env.example .env        # then put your key in .env
uv sync
uv run python -m expense_pipeline
```

Without uv, use Python 3.12 or newer: `pip install -e .`, then `python -m expense_pipeline`.

| Setting in `.env` | Meaning |
|---|---|
| `OPENAI_API_KEY` | Your API key. `.env` is ignored by git |
| `OPENAI_MODEL` | Model name, for example `gpt-5.4-mini` |

Values in `.env` win over system environment variables, so a stale key from another tool is not
used by accident.

Useful options: `--rpm 15` (AI requests per minute), `--no-cache` (ask the AI again) and
`--output path`. Run `python -m expense_pipeline --help` for all of them.

```
uv run pytest                                   # tests, no API calls
uv run python eval/evaluate.py results.csv      # compare with the labelled expectations
```

## AI model

OpenAI `gpt-5.4-mini`, through the Responses API.

- It accepts a PDF directly, so table layout is preserved.
- It supports strict structured output, so every answer follows a fixed schema.
- Reading a one-page receipt is a small task, so a small and inexpensive model is a good fit.

It runs with low reasoning effort. Without it, the same beer or course was labelled differently from
one run to the next.

The model name is only a setting, but it must be a model that supports reasoning effort. Another provider needs a new class with one `extract` method.

## How it arrives at a result

| Step | Done by | What happens |
|---|---|---|
| 1. Load | Code | Checks the CSV structure, ids, dates, amounts and PDF files |
| 2. Extract | **AI** | One request per document returns facts in a strict schema |
| 3. Validate | Code | Checks that the facts add up and are really printed in the PDF |
| 4. Find duplicates | Code | Compares all documents with each other |
| 5. Decide | Code | Applies the policy; limits come from `config/policy.toml` |
| 6. Explain | Code | Builds the reasoning from the rules that were triggered |
| 7. Write | Code | Checks the finished file, then replaces `results.csv` |

**What the AI judges.** Tasks that need understanding: the category of each line item, whether an
item is alcohol or personal, whether the business purpose is clear, whether the document matches
the description, and at what hours the event named by the employee usually takes place. Code then
compares those hours with the printed time.

**What the AI does not do.** It does not see the claimed amount, does not know the limits and does
not suggest a decision. The same facts therefore always give the same decision.

**How the AI is checked.** The PDF text is also read without AI. The total, line amounts, document
number, date, time and client name returned by the model must be found there (the client may also be
named in the claim). If one is missing, the claim goes to manual review.

**How a decision is chosen.** Every triggered rule is collected, then the first match wins:

1. Unreliable data or a credit note: `MANUAL_REVIEW`
2. A clear policy violation: `REJECTED`
3. A reason for doubt, a duplicate, or purchases over 200 EUR: `MANUAL_REVIEW`
4. Otherwise: `APPROVED`

Each run also writes `runs/audit.jsonl` with the facts, all triggered rules and the decision for
every claim. It stays local.

### Where the policy leaves room

These are our interpretations:

| Situation | Handling |
|---|---|
| The claimed amount differs from the document | `REJECTED`; the result shows the document amount |
| No clear business purpose | `REJECTED` |
| A stated purpose, but implausible circumstances | `MANUAL_REVIEW` |
| Only part of a document is alcohol or personal | `MANUAL_REVIEW`, as the output has no partial amount |
| A mixed bill, such as a hotel with dinner and parking | Each limit applies to its own lines |
| An unusual time | More than 3 hours outside the usual hours of the stated event; public transport is exempt |
| A duplicate | Every copy goes to review and names the other claim |
| Category `other` without a violation | `MANUAL_REVIEW`, as the policy has no rule for it |

### Errors

- Rate limits, server errors and timeouts are retried up to five times with growing, randomised
  delays. `Retry-After` is respected, and retries count towards the rate limit.
- An invalid answer gets one correction request. If that fails, only that claim goes to manual
  review and the run continues.
- An invalid key, an unknown model or a used-up quota stops the run with a clear message. The
  previous `results.csv` stays untouched, and the next run continues from the local cache.

## Results

The committed `results.csv` comes from a real run: 22 `APPROVED`, 8 `REJECTED` and 10
`MANUAL_REVIEW`.

Measured on 23 December 2026 against our own labels (see the next section):

| Version | Runs | Decisions | Categories | Amounts | Wrong approvals |
|---|---|---|---|---|---|
| First full run | 1 | 39/40 | 40/40 | 40/40 | 1 |
| Time check moved to code | 1 | 39/40 | 39/40 | 40/40 | 0 |
| Low reasoning effort (final) | 4 | 40/40 each | 40/40 each | 40/40 each | 0 |

In the final version three of the four runs were made without the cache, and category, amount and
decision were identical in all four. A run took about two and a half minutes.

The evaluation led to both changes. The first run approved a night-time taxi to a business meeting,
because the model judged the time inconsistently, so that comparison is now done in code. The
second run showed that item labels varied between runs. As the prompt was adjusted on these same 40
documents, the final score is optimistic and does not predict accuracy on new ones.

## Protecting against regressions

`eval/expected.csv` holds a hand-made label for each claim, committed before the first full run.
The pipeline never reads it. `eval/evaluate.py` compares a run with it and fails when:

- any claim is wrongly approved, which is the most expensive mistake,
- any amount is wrong,
- fewer than 95% of decisions or categories match,
- several runs of the same version disagree with each other.

For every change to the prompt, model or schema I would:

1. Run the unit tests, which cover the rules and their boundaries without the AI.
2. Run the evaluation three times with `--no-cache` and compare it with the current version.
3. Look at every changed claim. A fix must be a general rule, never an exception for one document.
4. Pin the exact model version, so that the provider cannot change it unnoticed.

In production I would run this in CI, add every corrected manual review to the labelled set, and
keep part of that set hidden while tuning the prompt. The labels are our reading of the policy,
not an official answer key, and 40 documents are a small sample.

## With more time

- A larger labelled set with scans, photos, other languages and currencies.
- Currency conversion with the rate on the document date. Today such claims go to manual review.
- OCR as a second check for documents without a text layer, which now also go to manual review.
- A small review screen that shows the document next to the facts and triggered rules.
- Parallel requests within the rate limit, for larger batches.

## Project layout

```
config/policy.toml       policy limits
src/expense_pipeline/    one module per step; extraction/ holds everything about the AI call
tests/                   unit and end-to-end tests with a fake AI
eval/                    labelled expectations and the evaluation script
docs/, CLAUDE.md         working notes and rules used while building this (in Serbian)
```

Built with the help of Claude Code.
