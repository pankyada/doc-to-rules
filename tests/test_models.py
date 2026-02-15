"""Tests for Pydantic models — serialization and validation."""

from __future__ import annotations

import json

from policy_analyzer.models.consolidated import ConsolidatedRule, ConsolidationOutput
from policy_analyzer.models.documents import DocumentChunk, DocumentFormat, SourceMetadata
from policy_analyzer.models.extraction import ChunkExtractionResult, RawObligation
from policy_analyzer.models.risk import (
    Control,
    EvidenceRequirement,
    InternalRiskRule,
    LexicalUnit,
    RiskEvent,
    RiskScenario,
    RiskTreatment,
    RuleEnrichment,
    Trigger,
    TriggerLexicalOutput,
)


def test_source_metadata_roundtrip():
    meta = SourceMetadata(filename="test.pdf", format=DocumentFormat.PDF, title="Test Doc")
    data = meta.model_dump()
    restored = SourceMetadata(**data)
    assert restored.filename == "test.pdf"
    assert restored.format == DocumentFormat.PDF


def test_document_chunk_creation(sample_source_meta):
    chunk = DocumentChunk(
        chunk_id="test.txt::chunk_0",
        chunk_index=0,
        text="Some text",
        source=sample_source_meta,
        char_start=0,
        char_end=9,
    )
    assert chunk.chunk_id == "test.txt::chunk_0"
    assert len(chunk.text) == 9


def test_raw_obligation_json(sample_raw_obligation):
    data = json.loads(sample_raw_obligation.model_dump_json())
    assert data["obligation_type"] == "requirement"
    assert "APP entity" in data["actors"]


def test_consolidated_rule_roundtrip(sample_consolidated_rule):
    data = sample_consolidated_rule.model_dump()
    restored = ConsolidatedRule(**data)
    assert restored.rule_id == "RULE-001"
    assert restored.rule_type == "procedural"
    assert restored.confidence == 1.0


def test_consolidation_output():
    output = ConsolidationOutput(
        rules=[
            ConsolidatedRule(
                rule_id="RULE-001",
                title="Test rule",
                description="A test rule.",
                rule_type="compliance",
                obligation_type="requirement",
                actors=["entity"],
                source_clause_refs=["S1"],
                merged_from=["OBL-1"],
                confidence=0.8,
            )
        ]
    )
    assert len(output.rules) == 1


def test_enrichment_roundtrip(sample_enrichment):
    data = json.loads(sample_enrichment.model_dump_json())
    restored = RuleEnrichment(**data)
    assert restored.rule_id == "RULE-001"
    assert len(restored.triggers) == 1
    assert len(restored.scenarios) == 1
    assert restored.scenarios[0].events[0].technology_vector == "database"
    assert restored.risk_rating == "High"


def test_lexical_unit_roundtrip(sample_lexical_unit):
    data = sample_lexical_unit.model_dump()
    restored = LexicalUnit(**data)
    assert restored.phrase == "customer database"
    assert restored.maps_to_trigger == "TRG-001-1"
    assert len(restored.related_phrases) == 2


def test_trigger_lexical_output():
    output = TriggerLexicalOutput(
        lexical_units=[
            LexicalUnit(
                phrase="health records",
                maps_to_trigger="TRG-001",
                maps_to_data_category="SensitivePersonalInformation",
                maps_to_activity="Store",
                related_phrases=["medical data"],
            )
        ]
    )
    assert len(output.lexical_units) == 1
    assert output.lexical_units[0].maps_to_data_category == "SensitivePersonalInformation"


def test_internal_risk_rule_roundtrip():
    rule = InternalRiskRule(
        internal_rule_id="IRM-001",
        source_rule_id="RULE-001",
        source_rule_type="procedural",
        audience="RiskExecutiveLLM",
        statement="IF Collects/Handles Sensitive Personal Information THEN Inherent Risk is High",
        Rules="Collects/Handles Sensitive Personal Information",
        InherentRisk="High",
        Impact="NA",
        Likelihood="NA",
        rationale="Procedural rule for risk triage.",
        source_clause_refs=["APP 11"],
    )
    data = rule.model_dump()
    restored = InternalRiskRule(**data)
    assert restored.internal_rule_id == "IRM-001"
    assert restored.InherentRisk == "High"
