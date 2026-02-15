"""Pipeline state definition for the LangGraph pipeline."""

from __future__ import annotations

from typing import Annotated, Optional, TypedDict

from policy_analyzer.config import Settings
from policy_analyzer.models.consolidated import ConsolidatedRule
from policy_analyzer.models.documents import DocumentChunk, SourceMetadata
from policy_analyzer.models.extraction import ChunkExtractionResult
from policy_analyzer.models.risk import InternalRiskRule, LexicalUnit, RuleEnrichment


def _replace(_, new):
    """Reducer that overwrites the previous value."""
    return new


class PipelineState(TypedDict, total=False):
    """State passed through the LangGraph pipeline."""

    # Inputs
    file_path: Annotated[str, _replace]
    settings: Annotated[Optional[Settings], _replace]

    # Stage 0: Ingest
    source_meta: Annotated[Optional[SourceMetadata], _replace]
    full_text: Annotated[str, _replace]
    chunks: Annotated[list[DocumentChunk], _replace]

    # Stage 1: Extract
    chunk_extractions: Annotated[list[ChunkExtractionResult], _replace]

    # Stage 2: Consolidate
    consolidated_rules: Annotated[list[ConsolidatedRule], _replace]

    # Stage 3: Enrich
    enrichments: Annotated[list[RuleEnrichment], _replace]

    # Stage 4: Lexical
    lexical_units: Annotated[list[LexicalUnit], _replace]

    # Stage 5: Internal post-processing
    internal_rules: Annotated[list[InternalRiskRule], _replace]

    # Error
    error: Annotated[Optional[str], _replace]
