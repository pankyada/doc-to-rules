"""Shared test fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from policy_analyzer.config import Settings
from policy_analyzer.models.consolidated import ConsolidatedRule
from policy_analyzer.models.documents import DocumentFormat, SourceMetadata
from policy_analyzer.models.extraction import ChunkExtractionResult, RawObligation
from policy_analyzer.models.risk import (
    Control,
    EvidenceRequirement,
    LexicalUnit,
    RiskEvent,
    RiskScenario,
    RiskTreatment,
    RuleEnrichment,
    Trigger,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_policy_path() -> Path:
    return FIXTURES_DIR / "sample_policy.txt"


@pytest.fixture
def sample_source_meta() -> SourceMetadata:
    return SourceMetadata(
        filename="sample_policy.txt",
        format=DocumentFormat.TXT,
        title="Australian Privacy Principles Summary",
        jurisdiction="Australia",
    )


@pytest.fixture
def sample_raw_obligation() -> RawObligation:
    return RawObligation(
        obligation_id="OBL-C0-1",
        title="Protect personal information from misuse",
        description="An APP entity must take reasonable steps to protect personal information from misuse and loss.",
        obligation_type="requirement",
        actors=["APP entity"],
        source_clause_ref="APP 11",
        verbatim_excerpt="take reasonable steps to protect personal information it holds from misuse",
        source_chunk_id="sample_policy.txt::chunk_0",
    )


@pytest.fixture
def sample_consolidated_rule() -> ConsolidatedRule:
    return ConsolidatedRule(
        rule_id="RULE-001",
        title="Protect personal information from misuse and loss",
        description="An APP entity must take reasonable steps to protect PI from misuse, interference, loss, and unauthorised access.",
        rule_type="procedural",
        obligation_type="requirement",
        actors=["APP entity"],
        source_clause_refs=["APP 11"],
        merged_from=["OBL-C0-1"],
        confidence=1.0,
    )


@pytest.fixture
def sample_enrichment() -> RuleEnrichment:
    return RuleEnrichment(
        rule_id="RULE-001",
        triggers=[
            Trigger(trigger_id="TRG-001-1", label="Personal information stored or processed"),
        ],
        scenarios=[
            RiskScenario(
                scenario_id="SCN-001-1",
                label="Weak access controls allow unauthorised data access",
                events=[
                    RiskEvent(
                        event_id="EVT-001-1",
                        label="Unauthorised access to customer PI",
                        technology_vector="database",
                    )
                ],
            ),
        ],
        controls=[
            Control(control_id="CTL-001-1", label="RBAC + least privilege"),
            Control(control_id="CTL-001-2", label="Encryption at rest"),
        ],
        treatments=[
            RiskTreatment(
                treatment_id="TRT-001-1",
                label="Reduce unauthorised access risk",
                control_ids=["CTL-001-1", "CTL-001-2"],
            ),
        ],
        evidence_requirements=[],
        risk_rating="High",
    )


@pytest.fixture
def sample_lexical_unit() -> LexicalUnit:
    return LexicalUnit(
        phrase="customer database",
        maps_to_trigger="TRG-001-1",
        maps_to_data_category="PersonalInformation",
        maps_to_activity="Store",
        related_phrases=["user data store", "client records"],
    )


@pytest.fixture
def settings() -> Settings:
    return Settings(
        api_key="test-key",
        api_base="http://localhost:4000",
        model_name="gpt-4o",
        rdf_namespace="http://test.example/risk#",
    )
