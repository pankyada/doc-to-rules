"""LangGraph pipeline assembly — the main processing graph."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from langgraph.graph import END, START, StateGraph

from policy_analyzer.agents.checkpoints import StageCheckpointStore
from policy_analyzer.agents.nodes.consolidate import consolidate_node
from policy_analyzer.agents.nodes.enrich import enrich_rules_node
from policy_analyzer.agents.nodes.extract import extract_chunks_node, ingest_node
from policy_analyzer.agents.nodes.lexical import lexical_node
from policy_analyzer.agents.nodes.postprocess import postprocess_internal_rules_node
from policy_analyzer.agents.state import PipelineState
from policy_analyzer.models.consolidated import ConsolidatedRule
from policy_analyzer.models.documents import DocumentChunk, SourceMetadata
from policy_analyzer.models.extraction import ChunkExtractionResult
from policy_analyzer.models.risk import InternalRiskRule, LexicalUnit, RuleEnrichment

logger = logging.getLogger(__name__)

_STAGE_SPECS: tuple[tuple[str, Any], ...] = (
    ("ingest", ingest_node),
    ("extract", extract_chunks_node),
    ("consolidate", consolidate_node),
    ("enrich", enrich_rules_node),
    ("lexical", lexical_node),
    ("postprocess", postprocess_internal_rules_node),
)


def _to_jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _to_jsonable(item) for key, item in value.items()}
    return value


def _stage_payload(stage: str, state: dict[str, Any]) -> dict[str, Any]:
    if stage == "ingest":
        return _to_jsonable(
            {
                "source_meta": state.get("source_meta"),
                "full_text": state.get("full_text", ""),
                "chunks": state.get("chunks", []),
            }
        )
    if stage == "extract":
        return _to_jsonable({"chunk_extractions": state.get("chunk_extractions", [])})
    if stage == "consolidate":
        return _to_jsonable({"consolidated_rules": state.get("consolidated_rules", [])})
    if stage == "enrich":
        return _to_jsonable({"enrichments": state.get("enrichments", [])})
    if stage == "lexical":
        return _to_jsonable({"lexical_units": state.get("lexical_units", [])})
    if stage == "postprocess":
        return _to_jsonable({"internal_rules": state.get("internal_rules", [])})
    raise ValueError(f"Unknown stage: {stage}")


def _apply_stage_payload(stage: str, payload: dict[str, Any], state: dict[str, Any]) -> None:
    if stage == "ingest":
        state["source_meta"] = SourceMetadata.model_validate(payload["source_meta"])
        state["full_text"] = payload["full_text"]
        state["chunks"] = [DocumentChunk.model_validate(item) for item in payload["chunks"]]
        return
    if stage == "extract":
        state["chunk_extractions"] = [
            ChunkExtractionResult.model_validate(item) for item in payload["chunk_extractions"]
        ]
        return
    if stage == "consolidate":
        state["consolidated_rules"] = [
            ConsolidatedRule.model_validate(item) for item in payload["consolidated_rules"]
        ]
        return
    if stage == "enrich":
        state["enrichments"] = [RuleEnrichment.model_validate(item) for item in payload["enrichments"]]
        return
    if stage == "lexical":
        state["lexical_units"] = [LexicalUnit.model_validate(item) for item in payload["lexical_units"]]
        return
    if stage == "postprocess":
        state["internal_rules"] = [
            InternalRiskRule.model_validate(item) for item in payload["internal_rules"]
        ]
        return
    raise ValueError(f"Unknown stage: {stage}")


def _stage_summary(stage: str, state: dict[str, Any]) -> str:
    if stage == "ingest":
        return f"chunks={len(state.get('chunks', []))}"
    if stage == "extract":
        extractions = state.get("chunk_extractions", [])
        obligations = sum(len(ext.obligations) for ext in extractions)
        return f"chunk_extractions={len(extractions)}, obligations={obligations}"
    if stage == "consolidate":
        return f"rules={len(state.get('consolidated_rules', []))}"
    if stage == "enrich":
        return f"enrichments={len(state.get('enrichments', []))}"
    if stage == "lexical":
        return f"lexical_units={len(state.get('lexical_units', []))}"
    if stage == "postprocess":
        return f"internal_rules={len(state.get('internal_rules', []))}"
    return "done"


def build_graph():
    """Build and compile the policy analysis pipeline.

    Pipeline:
        [ingest] → [extract_chunks] → [consolidate] → [enrich_rules] → [lexical] → END
    """
    graph = StateGraph(PipelineState)

    # Add nodes
    graph.add_node("ingest", ingest_node)
    graph.add_node("extract_chunks", extract_chunks_node)
    graph.add_node("consolidate", consolidate_node)
    graph.add_node("enrich_rules", enrich_rules_node)
    graph.add_node("lexical", lexical_node)
    graph.add_node("postprocess", postprocess_internal_rules_node)

    # Linear pipeline edges
    graph.add_edge(START, "ingest")
    graph.add_edge("ingest", "extract_chunks")
    graph.add_edge("extract_chunks", "consolidate")
    graph.add_edge("consolidate", "enrich_rules")
    graph.add_edge("enrich_rules", "lexical")
    graph.add_edge("lexical", "postprocess")
    graph.add_edge("postprocess", END)

    return graph.compile()


def run_pipeline(
    file_path: str,
    settings=None,
    checkpoint_dir: str | None = None,
    resume: bool = True,
    start_from: str | None = None,
    stop_after: str | None = None,
) -> dict:
    """Run staged pipeline with optional checkpointing/resume."""
    state: dict[str, Any] = {"file_path": file_path, "settings": settings}

    stage_names = [stage for stage, _ in _STAGE_SPECS]
    if start_from and start_from not in stage_names:
        raise ValueError(f"Invalid start_from '{start_from}'. Valid stages: {', '.join(stage_names)}")
    if stop_after and stop_after not in stage_names:
        raise ValueError(f"Invalid stop_after '{stop_after}'. Valid stages: {', '.join(stage_names)}")

    start_idx = stage_names.index(start_from) if start_from else 0
    checkpoint_store: StageCheckpointStore | None = None
    if checkpoint_dir:
        checkpoint_store = StageCheckpointStore(Path(checkpoint_dir), Path(file_path))
        if start_from:
            checkpoint_store.reset_from(start_from)
            logger.info("Checkpoint reset from stage '%s'", start_from)

    for idx, (stage, node_fn) in enumerate(_STAGE_SPECS, start=1):
        stage_idx = stage_names.index(stage)
        should_load = (
            checkpoint_store is not None
            and resume
            and (start_from is None or stage_idx < start_idx)
        )

        if should_load:
            payload = checkpoint_store.load_stage(stage)
            if payload is not None:
                _apply_stage_payload(stage, payload, state)
                logger.info(
                    "[Stage %d/%d] %s loaded from checkpoint (%s)",
                    idx,
                    len(_STAGE_SPECS),
                    stage,
                    _stage_summary(stage, state),
                )
                if stop_after == stage:
                    logger.info("Stopping after stage '%s' (loaded from checkpoint)", stage)
                    break
                continue

        if start_from and stage_idx < start_idx and checkpoint_store and resume:
            # Required upstream checkpoint missing; compute it now.
            logger.info(
                "[Stage %d/%d] %s checkpoint missing; running to satisfy '%s' start",
                idx,
                len(_STAGE_SPECS),
                stage,
                start_from,
            )
        elif start_from and stage_idx < start_idx and not checkpoint_store:
            logger.info(
                "[Stage %d/%d] %s running (no checkpoint store configured)",
                idx,
                len(_STAGE_SPECS),
                stage,
            )
        elif start_from and stage_idx < start_idx and checkpoint_store and not resume:
            logger.info(
                "[Stage %d/%d] %s running (resume disabled)",
                idx,
                len(_STAGE_SPECS),
                stage,
            )
        else:
            logger.info("[Stage %d/%d] %s running...", idx, len(_STAGE_SPECS), stage)

        t0 = time.time()
        update = node_fn(state)
        state.update(update)
        elapsed = time.time() - t0

        summary = _stage_summary(stage, state)
        logger.info("[Stage %d/%d] %s completed in %.1fs (%s)", idx, len(_STAGE_SPECS), stage, elapsed, summary)

        if checkpoint_store is not None:
            stage_path = checkpoint_store.save_stage(stage, _stage_payload(stage, state), summary)
            logger.info("[Stage %d/%d] %s checkpoint saved: %s", idx, len(_STAGE_SPECS), stage, stage_path)

        if stop_after == stage:
            logger.info("Stopping after stage '%s' as requested", stage)
            break

    return state
