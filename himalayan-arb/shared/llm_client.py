"""Abstract LLM client for himalayan-arb (Unit 4 Extraction + Unit 6 Layer B).

Two rules govern this module:

1. **Every Anthropic call goes through this abstraction.** Nothing else in
   the repo imports :mod:`langchain_anthropic` — only :class:`RealAnthropicClient`
   does.  Callers depend on the :class:`LLMClient` :class:`Protocol` and receive
   whichever concrete implementation :func:`get_llm_client` decides is right
   for the current :class:`~shared.config.Config`.

2. **Mockable by default.** :class:`MockAnthropicClient` produces schema-conforming
   default outputs for any :class:`~pydantic.BaseModel` subclass, so tests and
   demos work without ``ANTHROPIC_API_KEY`` set.  Canned responses can be pre-
   registered by prompt hash for deterministic assertions.

All LLM invocations — real or mock — persist a row into ``llm_calls`` when a
``session_factory`` is provided at construction time, giving the operator a
complete audit trail per Unit-6 acceptance criteria.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from typing import Any, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel, SecretStr

from shared.costs import compute_call_cost
from shared.exceptions import ConfigurationError
from shared.logging import get_correlation_id, get_logger

_log = get_logger(__name__)

TModel = TypeVar("TModel", bound=BaseModel)

# Type alias for the optional session factory used for audit logging.
# It must return a context manager yielding a SQLAlchemy Session; the same
# signature ``shared.db.session_scope`` already produces.
SessionFactory = Callable[[], AbstractContextManager[Any]]


# ---------------------------------------------------------------------------
# Prompt hashing helper
# ---------------------------------------------------------------------------


def hash_prompt(system: str, user: str) -> str:
    """Return a SHA-256 hex digest of ``system + '\\n\\n' + user``.

    Used both as an audit-log key (in ``llm_calls.prompt_hash``) and as the
    lookup key inside :class:`MockAnthropicClient.responses`.  The exact
    concatenation form is stable so tests can precompute the hash.
    """
    material = f"{system}\n\n{user}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class LLMClient(Protocol):
    """Abstract LLM client interface.

    Implementations MUST NOT leak provider-specific types across this boundary.
    """

    model_name: str

    async def complete_structured(
        self,
        system: str,
        user: str,
        output_schema: type[TModel],
        *,
        purpose: str | None = None,
    ) -> TModel:
        """Return a validated ``output_schema`` instance from the model."""
        ...


# ---------------------------------------------------------------------------
# Schema-conforming default synthesis (used by MockAnthropicClient fallback)
# ---------------------------------------------------------------------------


def _default_for_annotation(annotation: Any) -> Any:  # noqa: ANN401
    """Return a minimal, valid-looking Python value for a type annotation.

    Handles the common cases we hit in extraction/layer-b schemas:
    ``str``, ``int``, ``float``, ``bool``, ``list``, ``dict``, ``None``,
    optional unions, and nested pydantic models.  Falls back to ``None``
    if the annotation is unrecognised — the caller then relies on the
    field's own default value.
    """
    import typing as t

    origin = t.get_origin(annotation)
    args = t.get_args(annotation)

    # Optional[X] / Union[X, None]: prefer None (Pydantic accepts it if the
    # field allows it), else fall through to X.
    if origin is t.Union or (origin is None and args):
        non_none = [a for a in args if a is not type(None)]
        if type(None) in args:
            return None
        if len(non_none) == 1:
            return _default_for_annotation(non_none[0])
    if origin in (list, tuple, set, frozenset):
        return origin() if origin is not tuple else ()
    if origin in (dict,):
        return {}
    if annotation is str:
        return ""
    if annotation is int:
        return 0
    if annotation is float:
        return 0.0
    if annotation is bool:
        return False
    if annotation is type(None):
        return None
    # Nested pydantic model
    try:
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            return _schema_default(annotation)
    except TypeError:  # pragma: no cover - annotation isn't a class
        pass
    return None


def _schema_default(schema: type[TModel]) -> TModel:
    """Build a valid, minimal instance of ``schema``.

    Strategy:

    1. Try ``schema()`` — succeeds when every field has a default.
    2. Otherwise, synthesise one placeholder per required field using
       :func:`_default_for_annotation` and construct.
    """
    try:
        return schema()  # type: ignore[call-arg]
    except Exception:
        pass

    values: dict[str, Any] = {}
    for name, field in schema.model_fields.items():
        if field.is_required():
            values[name] = _default_for_annotation(field.annotation)
    return schema(**values)


# ---------------------------------------------------------------------------
# Audit logging (writes to llm_calls, best-effort)
# ---------------------------------------------------------------------------


def _persist_llm_call(
    session_factory: SessionFactory | None,
    *,
    model: str,
    prompt_hash: str,
    prompt_tokens: int,
    completion_tokens: int,
    cost_usd: float,
    latency_ms: int,
    success: bool,
    error_message: str | None,
    purpose: str | None,
    correlation_id: str | None,
) -> None:
    """Write an ``llm_calls`` row.  Never raises — logging is best-effort."""
    if session_factory is None:
        return
    try:
        # Local import to avoid a hard dep on shared.models at module import.
        from shared.models import LLMCall  # noqa: WPS433 - deliberate lazy import

        with session_factory() as session:
            session.add(
                LLMCall(
                    called_at=datetime.now(timezone.utc),
                    model=model,
                    prompt_hash=prompt_hash,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    cost_usd=cost_usd,
                    latency_ms=latency_ms,
                    success=success,
                    error_message=error_message,
                    purpose=purpose,
                    correlation_id=correlation_id,
                )
            )
    except Exception as exc:  # noqa: BLE001 - never fail the caller on log write
        _log.warning("llm_call.audit_write_failed", error=repr(exc))


# ---------------------------------------------------------------------------
# MockAnthropicClient — schema-conforming defaults + canned responses
# ---------------------------------------------------------------------------


class MockAnthropicClient:
    """In-process LLM client for tests and no-key demos.

    Parameters
    ----------
    responses:
        Optional map ``{prompt_hash: response}`` where ``response`` is either
        a dict, a :class:`BaseModel` instance, or an :class:`Exception` to
        raise.  Keys are the digest returned by :func:`hash_prompt`.
    session_factory:
        Optional session context-manager factory (typically
        ``functools.partial(session_scope, config=cfg)``).  When provided,
        every call is logged to the ``llm_calls`` table.
    model_name:
        Reported ``model_name`` in logs and returned in ``llm_calls.model``.
    """

    def __init__(
        self,
        responses: dict[str, Any] | None = None,
        *,
        session_factory: SessionFactory | None = None,
        model_name: str = "mock-claude-sonnet-4-6",
    ) -> None:
        self.responses: dict[str, Any] = dict(responses) if responses else {}
        self.session_factory = session_factory
        self.model_name = model_name
        #: In-memory audit trail — every complete_structured call appends an entry.
        self.call_log: list[dict[str, Any]] = []

    def register_response(self, system: str, user: str, response: Any) -> str:
        """Register a canned ``response`` under ``hash_prompt(system, user)``.

        Returns the prompt hash so the test can assert on lookup semantics.
        """
        key = hash_prompt(system, user)
        self.responses[key] = response
        return key

    async def complete_structured(
        self,
        system: str,
        user: str,
        output_schema: type[TModel],
        *,
        purpose: str | None = None,
    ) -> TModel:
        prompt_hash = hash_prompt(system, user)
        start = time.perf_counter()
        error_message: str | None = None
        success = True
        result: TModel | None = None
        try:
            if prompt_hash in self.responses:
                raw = self.responses[prompt_hash]
                if isinstance(raw, Exception):
                    raise raw
                if isinstance(raw, output_schema):
                    result = raw
                elif isinstance(raw, BaseModel):
                    result = output_schema.model_validate(raw.model_dump())
                else:
                    result = output_schema.model_validate(raw)
            else:
                result = _schema_default(output_schema)
        except Exception as exc:
            success = False
            error_message = repr(exc)[:500]
            latency_ms = int((time.perf_counter() - start) * 1000)
            self._log_call(
                prompt_hash=prompt_hash,
                latency_ms=latency_ms,
                success=success,
                error_message=error_message,
                purpose=purpose,
            )
            raise
        latency_ms = int((time.perf_counter() - start) * 1000)
        self._log_call(
            prompt_hash=prompt_hash,
            latency_ms=latency_ms,
            success=success,
            error_message=error_message,
            purpose=purpose,
        )
        assert result is not None  # for type-checker
        return result

    def _log_call(
        self,
        *,
        prompt_hash: str,
        latency_ms: int,
        success: bool,
        error_message: str | None,
        purpose: str | None,
    ) -> None:
        entry = {
            "timestamp": datetime.now(timezone.utc),
            "model": self.model_name,
            "prompt_hash": prompt_hash,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost_usd": 0.0,
            "latency_ms": latency_ms,
            "success": success,
            "error_message": error_message,
            "purpose": purpose,
            "correlation_id": get_correlation_id(),
        }
        self.call_log.append(entry)
        _persist_llm_call(
            self.session_factory,
            model=self.model_name,
            prompt_hash=prompt_hash,
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=0.0,
            latency_ms=latency_ms,
            success=success,
            error_message=error_message,
            purpose=purpose,
            correlation_id=get_correlation_id(),
        )


# ---------------------------------------------------------------------------
# RealAnthropicClient — thin wrapper around langchain-anthropic
# ---------------------------------------------------------------------------


class RealAnthropicClient:
    """Production LLM client backed by ``langchain-anthropic``.

    Uses ``ChatAnthropic.with_structured_output(schema)`` so the model is
    forced to emit JSON matching the target Pydantic schema.  Prompt caching
    is enabled on the system prompt via ``cache_control={'type': 'ephemeral'}``
    on the system message (Anthropic prompt-caching contract as of 2025-11).

    Every call persists an ``llm_calls`` row (best-effort) when a
    ``session_factory`` is supplied.
    """

    def __init__(
        self,
        api_key: SecretStr,
        model: str = "claude-sonnet-4-6",
        *,
        session_factory: SessionFactory | None = None,
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> None:
        self._api_key = api_key
        self.model_name = model
        self.session_factory = session_factory
        self.temperature = temperature
        self.max_tokens = max_tokens
        # ChatAnthropic clients are lazily instantiated per output schema
        # so we can memoise ``.with_structured_output`` handles.
        self._structured_cache: dict[type[BaseModel], Any] = {}

    def _get_structured_llm(self, output_schema: type[BaseModel]) -> Any:  # noqa: ANN401
        cached = self._structured_cache.get(output_schema)
        if cached is not None:
            return cached
        # Deferred import — langchain-anthropic is only required when the real
        # client is actually used.
        from langchain_anthropic import ChatAnthropic  # noqa: WPS433

        llm = ChatAnthropic(
            model=self.model_name,
            api_key=self._api_key.get_secret_value(),
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        structured = llm.with_structured_output(output_schema)
        self._structured_cache[output_schema] = structured
        return structured

    async def complete_structured(
        self,
        system: str,
        user: str,
        output_schema: type[TModel],
        *,
        purpose: str | None = None,
    ) -> TModel:
        from langchain_core.messages import HumanMessage, SystemMessage  # noqa: WPS433

        prompt_hash = hash_prompt(system, user)
        start = time.perf_counter()
        error_message: str | None = None
        success = True
        prompt_tokens = 0
        completion_tokens = 0
        try:
            structured = self._get_structured_llm(output_schema)
            # Enable prompt caching on the (usually large, stable) system prompt.
            system_message = SystemMessage(
                content=system,
                additional_kwargs={
                    "cache_control": {"type": "ephemeral"},
                },
            )
            user_message = HumanMessage(content=user)
            # LangChain's structured-output wrapper exposes ``ainvoke``.
            result_model = await structured.ainvoke(
                [system_message, user_message]
            )
            if not isinstance(result_model, output_schema):
                result_model = output_schema.model_validate(
                    result_model
                    if isinstance(result_model, dict)
                    else getattr(result_model, "model_dump", lambda: result_model)()
                )
            return result_model  # type: ignore[return-value]
        except Exception as exc:
            success = False
            error_message = repr(exc)[:500]
            raise
        finally:
            latency_ms = int((time.perf_counter() - start) * 1000)
            _persist_llm_call(
                self.session_factory,
                model=self.model_name,
                prompt_hash=prompt_hash,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cost_usd=0.0,
                latency_ms=latency_ms,
                success=success,
                error_message=error_message,
                purpose=purpose,
                correlation_id=get_correlation_id(),
            )


# ---------------------------------------------------------------------------
# RealBedrockClient — thin wrapper around langchain-aws (Converse API)
# ---------------------------------------------------------------------------


class RealBedrockClient:
    """Production LLM client backed by ``langchain-aws`` (AWS Bedrock Converse).

    Used when the operator has no Anthropic model access on Bedrock and points
    the app at a non-Claude model (e.g. Mistral Large 3) via an application
    inference profile.  Mirrors :class:`RealAnthropicClient` on purpose so the
    callers (extraction agent, Layer B) see an identical :class:`LLMClient`.

    Differences from the Anthropic client:

    * ``model_id`` is a Bedrock model id *or* an application-inference-profile
      ARN; the AWS region is passed explicitly (resolved via
      :func:`shared.config.resolve_aws_region`, never hardcoded).
    * No Anthropic ``cache_control`` kwarg on the system message (that is an
      Anthropic-only prompt-caching contract).
    * ``model_name`` is a short label (``bedrock_model_label``) rather than the
      ARN, so ``llm_calls.model`` and pricing lookups stay readable.
    * Token usage **is** captured from the Converse response and cost computed
      via :func:`shared.costs.compute_call_cost` (the Anthropic client currently
      records zeros).
    """

    def __init__(
        self,
        model_id: str,
        *,
        region: str,
        model_label: str = "mistral-large-3",
        provider: str | None = None,
        structured_output_method: str = "tool_calling",
        session_factory: SessionFactory | None = None,
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> None:
        self._model_id = model_id
        self.model_name = model_label
        self._region = region
        self._provider = provider
        self._structured_output_method = structured_output_method
        self.session_factory = session_factory
        self.temperature = temperature
        self.max_tokens = max_tokens
        # ChatBedrockConverse structured-output handles are memoised per schema.
        self._structured_cache: dict[type[BaseModel], Any] = {}

    def _get_structured_llm(self, output_schema: type[BaseModel]) -> Any:  # noqa: ANN401
        cached = self._structured_cache.get(output_schema)
        if cached is not None:
            return cached
        # Deferred import — langchain-aws is only required when the Bedrock
        # client is actually used.
        from langchain_aws import ChatBedrockConverse  # noqa: WPS433

        converse_kwargs: dict[str, Any] = {
            "model_id": self._model_id,
            "region_name": self._region,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        # ChatBedrockConverse cannot infer the model family from an inference-
        # profile ARN — the provider must be passed explicitly in that case.
        if self._provider:
            converse_kwargs["provider"] = self._provider
        llm = ChatBedrockConverse(**converse_kwargs)
        # ``include_raw=True`` returns {"raw": AIMessage, "parsed": <schema>,
        # "parsing_error": ...} so we can read Converse token usage off the raw
        # message.  Only pass ``method`` for the non-default json_* strategies;
        # the default tool-calling path lets langchain-aws pick its own literal
        # (avoids a version-specific "tool_calling" vs "function_calling" clash).
        kwargs: dict[str, Any] = {"include_raw": True}
        if self._structured_output_method in ("json_schema", "json_mode"):
            kwargs["method"] = self._structured_output_method
        structured = llm.with_structured_output(output_schema, **kwargs)
        self._structured_cache[output_schema] = structured
        return structured

    async def complete_structured(
        self,
        system: str,
        user: str,
        output_schema: type[TModel],
        *,
        purpose: str | None = None,
    ) -> TModel:
        from langchain_core.messages import HumanMessage, SystemMessage  # noqa: WPS433

        prompt_hash = hash_prompt(system, user)
        start = time.perf_counter()
        error_message: str | None = None
        success = True
        prompt_tokens = 0
        completion_tokens = 0
        cost_usd = 0.0
        try:
            structured = self._get_structured_llm(output_schema)
            system_message = SystemMessage(content=system)
            user_message = HumanMessage(content=user)
            envelope = await structured.ainvoke([system_message, user_message])
            # include_raw=True → dict envelope. Be defensive in case a future
            # langchain-aws returns the parsed model directly.
            if isinstance(envelope, dict):
                parsed = envelope.get("parsed")
                raw = envelope.get("raw")
                if parsed is None:
                    parse_err = envelope.get("parsing_error")
                    raise ValueError(
                        "Bedrock structured output did not parse into "
                        f"{output_schema.__name__}: {parse_err!r}"
                    )
                # Capture token usage from the raw Converse response.
                usage = getattr(raw, "usage_metadata", None) or {}
                prompt_tokens = int(usage.get("input_tokens", 0) or 0)
                completion_tokens = int(usage.get("output_tokens", 0) or 0)
                cost_usd = float(
                    compute_call_cost(prompt_tokens, completion_tokens, self.model_name)
                )
                result_model = parsed
            else:
                result_model = envelope
            if not isinstance(result_model, output_schema):
                result_model = output_schema.model_validate(
                    result_model
                    if isinstance(result_model, dict)
                    else getattr(result_model, "model_dump", lambda: result_model)()
                )
            return result_model  # type: ignore[return-value]
        except Exception as exc:
            success = False
            error_message = repr(exc)[:500]
            raise
        finally:
            latency_ms = int((time.perf_counter() - start) * 1000)
            _persist_llm_call(
                self.session_factory,
                model=self.model_name,
                prompt_hash=prompt_hash,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cost_usd=cost_usd,
                latency_ms=latency_ms,
                success=success,
                error_message=error_message,
                purpose=purpose,
                correlation_id=get_correlation_id(),
            )


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def get_llm_client(
    config: Any,
    *,
    session_factory: SessionFactory | None = None,
) -> LLMClient:
    """Return the appropriate :class:`LLMClient` for the current config.

    * ``config.llm_provider == "bedrock"`` → :class:`RealBedrockClient`
      (requires ``config.bedrock_model_id``; region resolved via D-14).
    * ``config.anthropic_api_key is None`` → :class:`MockAnthropicClient`.
    * ``config.anthropic_api_key is set``   → :class:`RealAnthropicClient`.

    ``session_factory`` (optional) enables ``llm_calls`` audit logging.
    Typically constructed as ``functools.partial(session_scope, config=config)``
    by the caller.
    """
    provider = getattr(config, "llm_provider", "anthropic")
    if provider == "bedrock":
        model_id = getattr(config, "bedrock_model_id", None)
        if not model_id:
            raise ConfigurationError(
                "llm_provider='bedrock' but bedrock_model_id is not set — "
                "set BEDROCK_MODEL_ID to the model id or inference-profile ARN."
            )
        # Lazy import to avoid any chance of an import cycle (config imports
        # nothing from this module, but keep it defensive).
        from shared.config import resolve_aws_region  # noqa: WPS433

        region = resolve_aws_region()
        label = getattr(config, "bedrock_model_label", "mistral-large-3")
        provider = getattr(config, "bedrock_provider", None)
        method = getattr(config, "bedrock_structured_output_method", "tool_calling")
        _log.info(
            "llm_client.selected",
            impl="RealBedrockClient",
            model=label,
            provider=provider,
            region=region,
        )
        return RealBedrockClient(
            model_id=model_id,
            region=region,
            model_label=label,
            provider=provider,
            structured_output_method=method,
            session_factory=session_factory,
        )

    api_key = getattr(config, "anthropic_api_key", None)
    model = getattr(config, "anthropic_model", "claude-sonnet-4-6")
    if api_key is None:
        _log.info(
            "llm_client.selected",
            impl="MockAnthropicClient",
            reason="anthropic_api_key not set",
        )
        return MockAnthropicClient(
            session_factory=session_factory,
            model_name=f"mock-{model}",
        )
    _log.info("llm_client.selected", impl="RealAnthropicClient", model=model)
    return RealAnthropicClient(
        api_key=api_key,
        model=model,
        session_factory=session_factory,
    )


__all__ = [
    "LLMClient",
    "MockAnthropicClient",
    "RealAnthropicClient",
    "RealBedrockClient",
    "get_llm_client",
    "hash_prompt",
]
