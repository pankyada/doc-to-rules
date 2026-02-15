"""Stage 2 consolidation models — deduplicated and merged rules."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ConsolidatedRule(BaseModel):
    """A deduplicated, merged rule from multiple raw obligations."""

    rule_id: str = Field(description="Stable ID, e.g. RULE-001")
    title: str = Field(description="Short imperative title, max 12 words")
    description: str = Field(description="Two-sentence max summary")
    rule_type: Literal["procedural", "compliance"] = Field(
        description="procedural = produces risk rating; compliance = requires evidence"
    )
    obligation_type: Literal["prohibition", "requirement", "permission", "condition"]
    actors: list[str]
    source_clause_refs: list[str] = Field(
        description="All clause references that contributed to this rule"
    )
    merged_from: list[str] = Field(
        description="obligation_ids that were merged into this rule"
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Merge confidence: 1.0 = exact duplicate, 0.5-0.9 = partial overlap",
    )


class ConsolidationInput(BaseModel):
    """Input to the consolidation LLM call — a cluster of similar obligations."""

    obligations: list[dict] = Field(description="List of raw obligation dicts to merge")


class ConsolidationOutput(BaseModel):
    """Output of the consolidation LLM call."""

    rules: list[ConsolidatedRule]
