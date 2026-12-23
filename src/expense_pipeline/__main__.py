"""Command-line interface."""

from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter
from pathlib import Path

from .config import load_ai_settings, load_policy
from .errors import FatalError
from .extraction.cache import FactsCache
from .extraction.client import OpenAIExtractor, create_client
from .extraction.retry import RateLimiter
from .loading import load_claims
from .output import write_audit, write_results
from .pipeline import run


def parse_arguments(arguments: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="expense_pipeline", description="Review expense claims against the expense policy."
    )
    parser.add_argument("--claims", type=Path, default=Path("claims.csv"))
    parser.add_argument("--documents", type=Path, default=Path("documents"))
    parser.add_argument("--policy", type=Path, default=Path("config/policy.toml"))
    parser.add_argument("--output", type=Path, default=Path("results.csv"))
    parser.add_argument("--audit", type=Path, default=Path("runs/audit.jsonl"))
    parser.add_argument("--rpm", type=int, default=15, help="AI requests per minute (default: 15)")
    parser.add_argument("--no-cache", action="store_true", help="always ask the AI again")
    options = parser.parse_args(arguments)
    if options.rpm < 1:
        parser.error("--rpm must be at least 1")
    return options


def main(arguments: list[str] | None = None) -> int:
    options = parse_arguments(arguments)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    try:
        policy = load_policy(options.policy)
        claims = load_claims(options.claims)
        settings = load_ai_settings()
        extractor = OpenAIExtractor(
            client=create_client(settings),
            model=settings.model,
            limiter=RateLimiter(options.rpm),
            cache=None if options.no_cache else FactsCache(Path(".cache")),
        )
        outcomes = run(claims, options.documents, extractor, policy)
        write_audit(options.audit, outcomes)
        rows = [
            {
                "id": outcome.result.id,
                "category": outcome.result.category.value,
                "amount_eur": f"{outcome.result.amount:.2f}",
                "decision": outcome.result.decision.value,
                "reasoning": outcome.result.reasoning,
            }
            for outcome in outcomes
        ]
        write_results(options.output, rows, [claim.id for claim in claims])
    except FatalError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. The next run continues from the cache.", file=sys.stderr)
        return 130

    counts = Counter(outcome.result.decision.value for outcome in outcomes)
    summary = ", ".join(f"{count} {decision}" for decision, count in sorted(counts.items()))
    failed = sum(outcome.facts is None for outcome in outcomes)
    print(f"Wrote {len(outcomes)} results to {options.output}: {summary}.")
    if failed:
        print(f"{failed} documents could not be processed and need manual review.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
