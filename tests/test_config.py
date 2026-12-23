from decimal import Decimal

import pytest

from expense_pipeline.config import AISettings, load_ai_settings, load_policy
from expense_pipeline.errors import FatalError


def test_policy_file_holds_the_assignment_limits(policy):
    assert (policy.meal, policy.meal_with_client) == (Decimal(30), Decimal(80))
    assert (policy.accommodation_per_night, policy.purchases) == (Decimal(120), Decimal(200))


def test_invalid_policy_is_fatal(tmp_path):
    path = tmp_path / "policy.toml"
    path.write_text("currency = 'EUR'", encoding="utf-8")
    with pytest.raises(FatalError, match="not valid"):
        load_policy(path)


def test_missing_key_is_fatal(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("OPENAI_MODEL", "some-model")
    with pytest.raises(FatalError, match="OPENAI_API_KEY"):
        load_ai_settings(tmp_path / ".env")


def test_settings_never_print_the_key():
    assert "secret" not in repr(AISettings(api_key="secret", model="some-model"))


def test_env_file_wins_over_the_system_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "stale")
    monkeypatch.setenv("OPENAI_MODEL", "stale")
    env_file = tmp_path / ".env"
    env_file.write_text("OPENAI_API_KEY=fresh\nOPENAI_MODEL=chosen\n", encoding="utf-8")
    assert load_ai_settings(env_file) == AISettings(api_key="fresh", model="chosen")
