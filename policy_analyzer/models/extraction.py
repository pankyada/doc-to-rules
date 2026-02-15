"""Stage 1 extraction models — raw obligations from individual chunks."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class RawObligation(BaseModel):
    """A single obligation/rule extracted from one chunk."""

    obligation_id: str = Field(description="Temporary ID within chunk, e.g. OBL-C3-1")
    title: str = Field(description="Short imperative title, max 12 words")
    description: str = Field(description="One-sentence summary of the obligation, max 30 words")
    obligation_type: Literal["prohibition", "requirement", "permission", "condition"] = Field(
        description="Category of the obligation"
    )
    actors: list[str] = Field(
        description="Who must comply, e.g. ['APP entity', 'data processor']"
    )
    source_clause_ref: str = Field(
        description="Clause reference from the source, e.g. 'APP 11', 'Section 26WA'"
    )
    verbatim_excerpt: str = Field(
        description="Key phrase copied from source text, max 30 words"
    )
    source_chunk_id: str = Field(description="ID of the chunk this was extracted from")


class ChunkExtractionResult(BaseModel):
    """All obligations found in a single chunk."""

    chunk_id: str
    obligations: list[RawObligation]
    chunk_topic_summary: str = Field(description="One-line topic of this chunk")
