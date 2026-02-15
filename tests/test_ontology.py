"""Tests for the RDF ontology schema and ABox builder."""

from __future__ import annotations

from rdflib import RDF, RDFS, Namespace

from policy_analyzer.config import Settings
from policy_analyzer.ontology.builder import build_abox
from policy_analyzer.ontology.schema import build_tbox, get_namespace


def test_tbox_has_all_classes():
    ns = Namespace("http://test.example/risk#")
    g = build_tbox(ns)

    expected_classes = [
        "PolicySource",
        "PolicyClause",
        "Trigger",
        "Rule",
        "ProceduralRule",
        "ComplianceRule",
        "RiskType",
        "RiskScenario",
        "RiskEvent",
        "RiskTreatment",
        "Control",
        "EvidenceRequirement",
        "LexicalUnit",
        "DataCategory",
        "ProcessingActivity",
        "RiskRating",
    ]
    for cls_name in expected_classes:
        assert (ns[cls_name], RDF.type, RDFS.Class) in g, f"Missing class: {cls_name}"


def test_tbox_subclass_relationships():
    ns = Namespace("http://test.example/risk#")
    g = build_tbox(ns)
    assert (ns["ProceduralRule"], RDFS.subClassOf, ns["Rule"]) in g
    assert (ns["ComplianceRule"], RDFS.subClassOf, ns["Rule"]) in g


def test_tbox_has_rating_instances():
    ns = Namespace("http://test.example/risk#")
    g = build_tbox(ns)
    assert (ns["ratingLow"], RDF.type, ns["RiskRating"]) in g
    assert (ns["ratingHigh"], RDF.type, ns["RiskRating"]) in g


def test_tbox_has_data_categories():
    ns = Namespace("http://test.example/risk#")
    g = build_tbox(ns)
    assert (ns["PersonalInformation"], RDF.type, ns["DataCategory"]) in g
    assert (ns["SensitivePersonalInformation"], RDF.type, ns["DataCategory"]) in g


def test_tbox_has_processing_activities():
    ns = Namespace("http://test.example/risk#")
    g = build_tbox(ns)
    for act in ["Collect", "Store", "Use", "Disclose", "Transfer", "Delete", "Log", "TrainML"]:
        assert (ns[act], RDF.type, ns["ProcessingActivity"]) in g


def test_tbox_serializes_to_turtle():
    ns = Namespace("http://test.example/risk#")
    g = build_tbox(ns)
    ttl = g.serialize(format="turtle")
    assert "PolicySource" in ttl
    assert "ProceduralRule" in ttl


def test_abox_builds_from_fixtures(
    sample_source_meta,
    sample_consolidated_rule,
    sample_enrichment,
    sample_lexical_unit,
    settings,
):
    g = build_abox(
        source=sample_source_meta,
        rules=[sample_consolidated_rule],
        enrichments=[sample_enrichment],
        lexical_units=[sample_lexical_unit],
        settings=settings,
    )

    ns = get_namespace(settings)

    # Check policy source
    assert (ns["sample_policy_txt"], RDF.type, ns["PolicySource"]) in g

    # Check rule
    assert (ns["RULE_001"], RDF.type, ns["ProceduralRule"]) in g

    # Check trigger
    assert (ns["TRG_001_1"], RDF.type, ns["Trigger"]) in g

    # Check control
    assert (ns["CTL_001_1"], RDF.type, ns["Control"]) in g

    # Check scenario
    assert (ns["SCN_001_1"], RDF.type, ns["RiskScenario"]) in g

    # Check event
    assert (ns["EVT_001_1"], RDF.type, ns["RiskEvent"]) in g

    # Check treatment
    assert (ns["TRT_001_1"], RDF.type, ns["RiskTreatment"]) in g

    # Check lexical unit
    assert (ns["LEX_customer_database"], RDF.type, ns["LexicalUnit"]) in g

    # Check risk rating link
    assert (ns["RULE_001"], ns["producesRating"], ns["ratingHigh"]) in g


def test_abox_serializes_to_turtle(
    sample_source_meta,
    sample_consolidated_rule,
    sample_enrichment,
    sample_lexical_unit,
    settings,
):
    g = build_abox(
        source=sample_source_meta,
        rules=[sample_consolidated_rule],
        enrichments=[sample_enrichment],
        lexical_units=[sample_lexical_unit],
        settings=settings,
    )
    ttl = g.serialize(format="turtle")
    assert "RULE_001" in ttl
    assert "TRG_001_1" in ttl
    assert "customer_database" in ttl
