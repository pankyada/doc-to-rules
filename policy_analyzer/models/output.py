"""Final output model — all entities before RDF conversion."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from .consolidated import ConsolidatedRule
from .documents import SourceMetadata
from .risk import (
    Control,
    EvidenceRequirement,
    InternalRiskRule,
    LexicalUnit,
    RiskScenario,
    RiskTreatment,
    RuleEnrichment,
    Trigger,
)


class PolicyRiskGraph(BaseModel):
    """Complete extracted risk knowledge graph — ready for RDF serialization."""

    generated_at: datetime = Field(default_factory=datetime.utcnow)
    source: SourceMetadata
    document_summary: str = Field(description="Three-sentence summary of the entire document")

    rules: list[ConsolidatedRule]
    enrichments: list[RuleEnrichment]
    lexical_units: list[LexicalUnit]
    internal_rules: list[InternalRiskRule] = Field(default_factory=list)

    # Deduplicated global registries (built during RDF construction)
    all_triggers: list[Trigger] = Field(default_factory=list)
    all_controls: list[Control] = Field(default_factory=list)
    all_scenarios: list[RiskScenario] = Field(default_factory=list)
    all_treatments: list[RiskTreatment] = Field(default_factory=list)
    all_evidence: list[EvidenceRequirement] = Field(default_factory=list)

    metadata: dict = Field(
        default_factory=dict,
        description="Pipeline metadata: model used, chunk count, timings",
    )
