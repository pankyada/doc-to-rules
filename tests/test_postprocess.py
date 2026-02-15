"""Tests for internal risk-rule post-processing stage."""

from policy_analyzer.agents.nodes.postprocess import postprocess_internal_rules_node
from policy_analyzer.models.consolidated import ConsolidatedRule
from policy_analyzer.models.risk import InternalRiskRule


def test_postprocess_generates_structured_internal_rule(
    monkeypatch,
    sample_consolidated_rule,
    sample_enrichment,
):
    class _FakeLLM:
        async def ainvoke(self, _messages):
            return InternalRiskRule(
                internal_rule_id="IRM-001",
                source_rule_id="RULE-001",
                source_rule_type="procedural",
                audience="RiskExecutiveLLM",
                statement="IF Collects/Handles Sensitive Personal Information THEN Inherent Risk is High",
                Rules="Collects/Handles Sensitive Personal Information",
                InherentRisk="High",
                Impact="NA",
                Likelihood="NA",
                rationale="context aware rewrite",
                source_clause_refs=["APP 11"],
            )

    monkeypatch.setattr(
        "policy_analyzer.agents.nodes.postprocess.get_structured_llm",
        lambda *_args, **_kwargs: _FakeLLM(),
    )

    state = {
        "consolidated_rules": [sample_consolidated_rule],
        "enrichments": [sample_enrichment],
    }
    update = postprocess_internal_rules_node(state)
    internal_rules = update["internal_rules"]

    assert len(internal_rules) == 1
    item = internal_rules[0]
    assert item.source_rule_id == "RULE-001"
    assert item.audience == "RiskExecutiveLLM"
    assert item.InherentRisk == "High"
    assert item.Impact == "NA"
    assert item.Likelihood == "NA"
    assert item.statement.startswith("IF ")


def test_compliance_rule_forces_na_risk_dimensions(monkeypatch):
    class _FakeLLM:
        async def ainvoke(self, _messages):
            return InternalRiskRule(
                internal_rule_id="IRM-001",
                source_rule_id="RULE-009",
                source_rule_type="compliance",
                audience="EngineeringTeams",
                statement="IF customer data is collected THEN provide APP notice",
                Rules="customer data is collected",
                InherentRisk="Medium",
                Impact="High",
                Likelihood="High",
                rationale="llm suggestion",
                source_clause_refs=["APP 5"],
            )

    monkeypatch.setattr(
        "policy_analyzer.agents.nodes.postprocess.get_structured_llm",
        lambda *_args, **_kwargs: _FakeLLM(),
    )

    compliance_rule = ConsolidatedRule(
        rule_id="RULE-009",
        title="Provide APP notice at collection",
        description="An APP entity must notify individuals of APP 5 matters at collection.",
        rule_type="compliance",
        obligation_type="requirement",
        actors=["APP entity"],
        source_clause_refs=["APP 5"],
        merged_from=["OBL-5"],
        confidence=1.0,
    )

    update = postprocess_internal_rules_node(
        {
            "consolidated_rules": [compliance_rule],
            "enrichments": [],
        }
    )
    item = update["internal_rules"][0]
    assert item.audience == "EngineeringTeams"
    assert item.InherentRisk == "NA"
    assert item.Impact == "NA"
    assert item.Likelihood == "NA"
