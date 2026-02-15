"""Stage 3 enrichment models — triggers, scenarios, events, controls, treatments, evidence."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Trigger(BaseModel):
    """Observable condition that activates a rule."""

    trigger_id: str = Field(description="e.g. TRG-001")
    label: str = Field(description="Concise canonical label, max 10 words")


class RiskEvent(BaseModel):
    """A concrete materialised risk."""

    event_id: str = Field(description="e.g. EVT-001")
    label: str = Field(description="One sentence, max 15 words")
    technology_vector: str = Field(
        description="Tech component: API | database | ML_model | UI | integration | logs | cloud"
    )


class RiskScenario(BaseModel):
    """A scenario where a technology solution causes rule violation."""

    scenario_id: str = Field(description="e.g. SCN-001")
    label: str = Field(description="One sentence, max 20 words")
    events: list[RiskEvent] = Field(description="1-2 concrete risk events from this scenario")


class Control(BaseModel):
    """A reusable mitigation measure."""

    control_id: str = Field(description="e.g. CTL-001")
    label: str = Field(description="Concise control name, max 8 words")


class RiskTreatment(BaseModel):
    """A bundle of controls that mitigates a scenario."""

    treatment_id: str = Field(description="e.g. TRT-001")
    label: str = Field(description="Treatment strategy name, max 10 words")
    control_ids: list[str] = Field(description="IDs of controls in this treatment")


class EvidenceRequirement(BaseModel):
    """An artefact that must exist for compliance."""

    evidence_id: str = Field(description="e.g. EVR-001")
    label: str = Field(description="What artefact must exist, max 15 words")


RiskRating = Literal["Low", "Medium", "Medium-High", "High"]
RiskLevelOrNA = Literal["Low", "Medium", "Medium-High", "High", "NA"]
ImpactLikelihood = Literal["Low", "Medium", "High", "NA"]


class RuleEnrichment(BaseModel):
    """Complete enrichment output for a single consolidated rule."""

    rule_id: str
    triggers: list[Trigger] = Field(description="2-3 observable triggers")
    scenarios: list[RiskScenario] = Field(description="1-2 technology risk scenarios")
    controls: list[Control] = Field(description="2-4 reusable mitigations")
    treatments: list[RiskTreatment] = Field(description="1-2 treatment bundles")
    evidence_requirements: list[EvidenceRequirement] = Field(
        default_factory=list,
        description="Required evidence artefacts (compliance rules only)",
    )
    risk_rating: RiskRating | None = Field(
        default=None,
        description="Inherent risk rating (procedural rules only): Low/Medium/Medium-High/High",
    )


class LexicalUnit(BaseModel):
    """A phrase that maps to ontology entities for signal detection."""

    phrase: str = Field(description="Key phrase as it would appear in a solution description")
    maps_to_trigger: str | None = Field(
        default=None, description="trigger_id this phrase indicates"
    )
    maps_to_data_category: str | None = Field(
        default=None,
        description="Data category: PersonalInformation | SensitivePersonalInformation | None",
    )
    maps_to_activity: str | None = Field(
        default=None,
        description="Processing activity: Collect|Store|Use|Disclose|Transfer|Delete|Log|TrainML | None",
    )
    related_phrases: list[str] = Field(
        default_factory=list, description="Synonymous phrases"
    )


class TriggerLexicalOutput(BaseModel):
    """LLM output for lexical unit extraction for a set of triggers."""

    lexical_units: list[LexicalUnit]


class InternalRiskRule(BaseModel):
    """Bank-internal structured rule for engineering and risk operations."""

    internal_rule_id: str = Field(description="Stable internal ID, e.g. IRM-001")
    source_rule_id: str = Field(description="Original consolidated rule ID, e.g. RULE-001")
    source_rule_type: Literal["procedural", "compliance"]
    audience: Literal["EngineeringTeams", "RiskExecutiveLLM"]
    statement: str = Field(
        description='Operational statement, e.g. "IF <condition> THEN Inherent Risk is High"'
    )
    Rules: str = Field(description="Condition phrase used to evaluate a tech application")
    InherentRisk: RiskLevelOrNA
    Impact: ImpactLikelihood
    Likelihood: ImpactLikelihood
    rationale: str = Field(description="Short rationale for assigned levels")
    source_clause_refs: list[str] = Field(description="Traceability back to policy clauses")
    controls: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
