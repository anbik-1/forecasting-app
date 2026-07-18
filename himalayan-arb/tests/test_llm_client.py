"""Unit tests for the Bedrock backend + provider selection in shared.llm_client.

These cover the additions made when wiring a non-Claude Bedrock model
(Mistral Large 3, via an application inference profile) as an alternative LLM
provider. The extraction agent and Layer B are exercised elsewhere against
``MockAnthropicClient``; here we test only the new code paths:

* ``get_llm_client`` provider dispatch (bedrock / anthropic-mock).
* ``RealBedrockClient.complete_structured`` mapping + audit-row emission,
  with the langchain-aws handle stubbed so no network/boto3 call happens.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel

from shared.config import Config
from shared.exceptions import ConfigurationError
from shared.llm_client import (
    MockAnthropicClient,
    RealBedrockClient,
    get_llm_client,
    hash_prompt,
)


class _Toy(BaseModel):
    """Minimal schema used to exercise structured output."""

    label: str = "x"
    n: int = 0


class _FakeRaw:
    """Stand-in for the raw AIMessage returned with include_raw=True."""

    usage_metadata = {"input_tokens": 12, "output_tokens": 5}


class _FakeStructured:
    """Stub for ``llm.with_structured_output(...)`` — returns a fixed envelope."""

    def __init__(self, envelope: Any) -> None:
        self._envelope = envelope

    async def ainvoke(self, _messages: Any) -> Any:  # noqa: ANN401
        return self._envelope


class _FakeSession:
    """Capture LLMCall rows without touching a real DB session."""

    def __init__(self, sink: list[Any]) -> None:
        self._sink = sink

    def __enter__(self) -> _FakeSession:
        return self

    def __exit__(self, *_exc: Any) -> bool:
        return False

    def add(self, obj: Any) -> None:  # noqa: ANN401
        self._sink.append(obj)


# ---------------------------------------------------------------------------
# Factory dispatch
# ---------------------------------------------------------------------------


def test_factory_selects_bedrock(monkeypatch: pytest.MonkeyPatch) -> None:
    # Region is resolved dynamically (D-14); stub it so the test needs no AWS.
    monkeypatch.setattr("shared.config.resolve_aws_region", lambda: "us-east-1")
    cfg = Config(
        llm_provider="bedrock",
        bedrock_model_id="arn:aws:bedrock:us-east-1:1234:application-inference-profile/toy",
    )
    client = get_llm_client(cfg)
    assert isinstance(client, RealBedrockClient)
    assert client.model_name == "mistral-large-3"  # default label
    assert client._model_id.endswith("/toy")
    assert client._region == "us-east-1"


def test_factory_bedrock_requires_model_id() -> None:
    cfg = Config(llm_provider="bedrock")  # no BEDROCK_MODEL_ID
    with pytest.raises(ConfigurationError):
        get_llm_client(cfg)


def test_factory_defaults_to_mock_without_key() -> None:
    # Default provider is anthropic; with no ANTHROPIC_API_KEY → mock client.
    cfg = Config()
    assert isinstance(get_llm_client(cfg), MockAnthropicClient)


# ---------------------------------------------------------------------------
# RealBedrockClient.complete_structured
# ---------------------------------------------------------------------------


async def test_bedrock_complete_structured_maps_and_audits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sink: list[Any] = []
    client = RealBedrockClient(
        model_id="arn:test",
        region="us-east-1",
        session_factory=lambda: _FakeSession(sink),
    )
    envelope = {
        "raw": _FakeRaw(),
        "parsed": _Toy(label="ok", n=3),
        "parsing_error": None,
    }
    monkeypatch.setattr(client, "_get_structured_llm", lambda _schema: _FakeStructured(envelope))

    result = await client.complete_structured(
        "system-prompt", "user-prompt", _Toy, purpose="test.bedrock"
    )

    assert isinstance(result, _Toy)
    assert (result.label, result.n) == ("ok", 3)

    # Exactly one audit row, with token usage read off the Converse response
    # and a computed (non-zero) cost.
    assert len(sink) == 1
    row = sink[0]
    assert row.model == "mistral-large-3"
    assert row.prompt_hash == hash_prompt("system-prompt", "user-prompt")
    assert row.prompt_tokens == 12
    assert row.completion_tokens == 5
    assert float(row.cost_usd) > 0.0
    assert row.success is True
    assert row.purpose == "test.bedrock"


async def test_bedrock_parse_failure_raises_and_audits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sink: list[Any] = []
    client = RealBedrockClient(
        model_id="arn:test",
        region="us-east-1",
        session_factory=lambda: _FakeSession(sink),
    )
    envelope = {"raw": _FakeRaw(), "parsed": None, "parsing_error": "boom"}
    monkeypatch.setattr(client, "_get_structured_llm", lambda _schema: _FakeStructured(envelope))

    with pytest.raises(ValueError):
        await client.complete_structured("s", "u", _Toy, purpose="test.fail")

    # Failure still writes an audit row flagged success=False.
    assert len(sink) == 1
    assert sink[0].success is False
    assert sink[0].purpose == "test.fail"
