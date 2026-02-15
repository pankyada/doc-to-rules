"""Tests for bank + technology relevance gating in consolidation."""

from policy_analyzer.agents.nodes.consolidate import (
    _is_bank_technology_obligation,
    _select_focus_rules,
)
from policy_analyzer.config import Settings
from policy_analyzer.models.consolidated import ConsolidatedRule
from policy_analyzer.models.extraction import RawObligation


def _make_obligation(
    title: str,
    description: str,
    verbatim_excerpt: str,
    source_clause_ref: str = "APP 11",
) -> RawObligation:
    return RawObligation(
        obligation_id="OBL-C1-1",
        title=title,
        description=description,
        obligation_type="requirement",
        actors=["bank"],
        source_clause_ref=source_clause_ref,
        verbatim_excerpt=verbatim_excerpt,
        source_chunk_id="C1",
    )


def test_bank_and_technology_obligation_is_kept():
    obligation = _make_obligation(
        title="Secure online banking systems",
        description="Banks must implement access control and security monitoring for customer-facing digital systems.",
        verbatim_excerpt="implement controls in online banking systems",
    )

    assert _is_bank_technology_obligation(obligation) is True


def test_generic_privacy_tech_obligation_is_kept_without_bank_keyword():
    obligation = _make_obligation(
        title="Destroy personal information when no longer required",
        description="An APP entity must destroy or de-identify personal information once it is no longer needed.",
        verbatim_excerpt="destroy or de-identify personal information",
        source_clause_ref="APP 11.2",
    )

    assert _is_bank_technology_obligation(obligation) is True


def test_bank_obligation_without_technology_signal_is_dropped():
    obligation = _make_obligation(
        title="Publish annual customer charter",
        description="Banks must publish a customer charter each year.",
        verbatim_excerpt="publish a customer charter",
        source_clause_ref="Clause 4",
    )

    assert _is_bank_technology_obligation(obligation) is False


def test_meta_obligation_is_dropped_even_with_bank_keyword():
    obligation = _make_obligation(
        title="Attribute guideline content",
        description="Bank users must attribute reused guideline content under copyright terms.",
        verbatim_excerpt="reuse content under Creative Commons",
        source_clause_ref="Guidelines front matter",
    )

    assert _is_bank_technology_obligation(obligation) is False


def test_focus_selection_caps_to_target_window():
    settings = Settings(
        focus_target_min_rules=30,
        focus_target_max_rules=50,
        focus_rule_min_score=3,
    )
    rules = [
        ConsolidatedRule(
            rule_id=f"RULE-{idx:03d}",
            title=f"Secure digital system control {idx}",
            description="APP entity must implement security controls and monitor access logs.",
            rule_type="procedural",
            obligation_type="requirement",
            actors=["APP entity"],
            source_clause_refs=["APP 11"],
            merged_from=[f"OBL-{idx}"],
            confidence=0.8,
        )
        for idx in range(1, 81)
    ]

    selected = _select_focus_rules(rules, settings)
    assert 30 <= len(selected) <= 50
