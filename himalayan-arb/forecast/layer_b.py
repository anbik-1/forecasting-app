"""U6 Layer B — LLM Reasoning agent.

Layer B slots between Layer A (deterministic rules) and Layer C (naive
baseline) in the forecast pipeline.  It takes:

* A summary of the most recent price facts.
* Layer A's rule-implied direction / magnitude / confidence.
* The active event-calendar entries for the forecast window.

...and produces a :class:`~forecast.schemas.LayerBOutput` — a directional
call with narrative reasoning grounded in the structural rules from
research/04-forecasting-methodology.md §2.

The agent is orchestrated as a LangGraph state machine with three nodes:

1. ``summarize_facts``        — pure Python summary of the facts DataFrame.
2. ``apply_structural_rules`` — pure Python: builds the calendar summary
                                and the rules crib-sheet for the LLM.
3. ``reason_directional``     — the single LLM call that emits the final
                                LayerBOutput.

Every Anthropic call goes through :class:`shared.llm_client.LLMClient`.
"""

from __future__ import annotations

from typing import Any, TypedDict

import pandas as pd
from langgraph.graph import END, StateGraph

from forecast.prompts import (
    LAYER_B_PROMPT_VERSION,
    LAYER_B_SYSTEM_PROMPT,
    build_layer_b_user_prompt,
)
from forecast.schemas import LayerBOutput
from shared.llm_client import LLMClient
from shared.logging import get_logger

_log = get_logger(__name__)


# --------------------------------------------------------------------------- #
# State                                                                        #
# --------------------------------------------------------------------------- #


class LayerBState(TypedDict, total=False):
    """Mutable state threaded through the Layer B graph."""

    facts_df: pd.DataFrame
    commodity: str
    grade: str
    horizon: str
    event_calendar_entries: list[dict[str, Any]]
    layer_a_output: dict[str, Any]

    facts_summary: str
    layer_a_summary: str
    event_calendar_summary: str
    output: LayerBOutput


# --------------------------------------------------------------------------- #
# Pure-Python summarizers                                                      #
# --------------------------------------------------------------------------- #


def _summarize_facts(df: pd.DataFrame, commodity: str, grade: str) -> str:
    """Return a short prose summary of the recent price facts."""
    slice_df = df[
        (df["commodity"] == commodity) & (df["grade"] == grade)
    ].copy()
    if slice_df.empty:
        return f"No facts for {commodity}/{grade}."
    slice_df.sort_values("event_date", inplace=True)
    latest = slice_df.iloc[-1]
    n = len(slice_df)

    prices = slice_df["value_numeric"].astype(float)
    ma7 = float(prices.tail(7).mean()) if n >= 7 else float("nan")
    ma14 = float(prices.tail(14).mean()) if n >= 14 else float("nan")
    latest_val = float(latest["value_numeric"])
    latest_date = latest["event_date"]
    location = latest.get("location", "?")

    momentum_7d = (
        (latest_val - ma7) / ma7 if ma7 == ma7 and ma7 > 0 else float("nan")
    )
    momentum_14d = (
        (latest_val - ma14) / ma14
        if ma14 == ma14 and ma14 > 0
        else float("nan")
    )

    parts = [
        f"n_facts={n}",
        f"latest={latest_val:.2f} on {latest_date} at {location}",
    ]
    if ma7 == ma7:
        parts.append(f"MA7={ma7:.2f} (dev {momentum_7d:+.2%})")
    if ma14 == ma14:
        parts.append(f"MA14={ma14:.2f} (dev {momentum_14d:+.2%})")
    return "; ".join(parts) + "."


def _summarize_layer_a(layer_a: dict[str, Any]) -> str:
    """Return a compact one-line summary of the Layer A output."""
    direction = layer_a.get("direction", "unknown")
    magnitude = layer_a.get("magnitude_band")
    confidence = layer_a.get("tier_confidence", "low")
    rules_fired = layer_a.get("rules_fired", []) or []
    parts = [f"direction={direction}", f"confidence={confidence}"]
    if magnitude is not None:
        parts.append(f"magnitude={magnitude}")
    if rules_fired:
        parts.append(f"rules_fired={rules_fired}")
    return "; ".join(parts) + "."


def _summarize_calendar(entries: list[dict[str, Any]] | None) -> str:
    """Return a bullet-listing of active calendar entries for the LLM."""
    if not entries:
        return "(none active)"
    lines: list[str] = []
    for entry in entries:
        name = entry.get("name", "unnamed")
        etype = entry.get("event_type", "?")
        start = entry.get("active_start", "?")
        end = entry.get("active_end", "?")
        commodities = entry.get("commodity_scope", [])
        lines.append(
            f"- {name} (type={etype}, {start}→{end}, scope={commodities})"
        )
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Reasoner                                                                     #
# --------------------------------------------------------------------------- #


class LayerBReasoner:
    """LLM-backed Layer B reasoning agent.

    Parameters
    ----------
    llm_client:
        :class:`shared.llm_client.LLMClient` implementation (real or mock).
    """

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm_client = llm_client
        self._graph = self._build_graph()

    # ------------------------------------------------------------------ nodes

    async def _node_summarize_facts(self, state: LayerBState) -> LayerBState:
        state["facts_summary"] = _summarize_facts(
            state["facts_df"], state["commodity"], state["grade"]
        )
        _log.info(
            "layer_b.summarize_facts",
            commodity=state["commodity"],
            grade=state["grade"],
        )
        return state

    async def _node_apply_structural_rules(
        self, state: LayerBState
    ) -> LayerBState:
        state["layer_a_summary"] = _summarize_layer_a(
            state.get("layer_a_output") or {}
        )
        state["event_calendar_summary"] = _summarize_calendar(
            state.get("event_calendar_entries") or []
        )
        _log.info(
            "layer_b.apply_structural_rules",
            commodity=state["commodity"],
            grade=state["grade"],
        )
        return state

    async def _node_reason_directional(
        self, state: LayerBState
    ) -> LayerBState:
        user_prompt = build_layer_b_user_prompt(
            commodity=state["commodity"],
            grade=state["grade"],
            horizon=state["horizon"],
            facts_summary=state["facts_summary"],
            layer_a_summary=state["layer_a_summary"],
            event_calendar_summary=state["event_calendar_summary"],
        )
        output = await self.llm_client.complete_structured(
            system=LAYER_B_SYSTEM_PROMPT,
            user=user_prompt,
            output_schema=LayerBOutput,
            purpose="forecast.layer_b",
        )
        # Force the recorded model_version regardless of what the LLM emitted;
        # this ties an old forecast to the exact prompt code that produced it.
        state["output"] = LayerBOutput(
            direction=output.direction,
            magnitude_band=output.magnitude_band,
            confidence=output.confidence,
            reasoning=output.reasoning or "(no reasoning)",
            rules_referenced=list(output.rules_referenced),
            event_calendar_influence=output.event_calendar_influence,
            model_version=LAYER_B_PROMPT_VERSION,
        )
        _log.info(
            "layer_b.reason_directional",
            direction=state["output"].direction,
            confidence=state["output"].confidence,
        )
        return state

    # -------------------------------------------------------------- graph

    def _build_graph(self):  # noqa: ANN201 - runtime graph object
        graph: StateGraph = StateGraph(LayerBState)
        graph.add_node("summarize_facts", self._node_summarize_facts)
        graph.add_node("apply_structural_rules", self._node_apply_structural_rules)
        graph.add_node("reason_directional", self._node_reason_directional)
        graph.set_entry_point("summarize_facts")
        graph.add_edge("summarize_facts", "apply_structural_rules")
        graph.add_edge("apply_structural_rules", "reason_directional")
        graph.add_edge("reason_directional", END)
        return graph.compile()

    # -------------------------------------------------------------- public

    async def reason(
        self,
        *,
        facts_df: pd.DataFrame,
        commodity: str,
        grade: str,
        horizon: str,
        layer_a_output: dict[str, Any] | None = None,
        event_calendar_entries: list[dict[str, Any]] | None = None,
    ) -> LayerBOutput:
        """Run the Layer B reasoning graph and return the final output."""
        initial: LayerBState = {
            "facts_df": facts_df,
            "commodity": commodity,
            "grade": grade,
            "horizon": horizon,
            "layer_a_output": dict(layer_a_output or {}),
            "event_calendar_entries": list(event_calendar_entries or []),
        }
        final: LayerBState = await self._graph.ainvoke(initial)  # type: ignore[assignment]
        return final["output"]


__all__ = [
    "LAYER_B_PROMPT_VERSION",
    "LayerBReasoner",
]
