"""Stage 5 node — rewrite rules into internal bank risk-manager structured rules."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from policy_analyzer.config import Settings
from policy_analyzer.llm.client import get_structured_llm
from policy_analyzer.models.consolidated import ConsolidatedRule
from policy_analyzer.models.risk import InternalRiskRule, RuleEnrichment
from policy_analyzer.prompts.postprocess import POSTPROCESS_SYSTEM, POSTPROCESS_USER

logger = logging.getLogger(__name__)


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _condition_from_rule(rule: ConsolidatedRule, enrich: RuleEnrichment | None) -> str:
    if enrich and enrich.triggers:
        labels = [_compact(t.label.rstrip(".")) for t in enrich.triggers[:2]]
        return " or ".join(labels)
    return _compact(rule.title.rstrip("."))


def _infer_impact_likelihood(rule: ConsolidatedRule, enrich: RuleEnrichment | None) -> tuple[str, str, str]:
    text_parts = [rule.title, rule.description, " ".join(rule.source_clause_refs)]
    if enrich:
        text_parts.extend([t.label for t in enrich.triggers])
        text_parts.extend([s.label for s in enrich.scenarios])
        text_parts.extend([e.label for s in enrich.scenarios for e in s.events])

    text = " ".join(text_parts).lower()

    if any(k in text for k in ("sensitive personal", "health", "biometric", "financial information")):
        return "High", "High", "Sensitive personal data exposure has severe impact and recurring likelihood."
    if any(k in text for k in ("public facing", "internet", "online", "customer-facing", "external")):
        return "High", "High", "External exposure increases both impact and likelihood."
    if any(k in text for k in ("breach", "unauthorised", "access control", "encryption", "security")):
        return "High", "Medium", "Security control failure has high impact; likelihood depends on control maturity."
    if any(k in text for k in ("collect", "use", "disclose", "retain", "destroy", "de-identif")):
        return "Medium", "Medium", "Data lifecycle controls are material and commonly encountered."
    return "NA", "NA", "Impact and likelihood are not directly inferable from available context."


def _fallback_internal_rule(
    idx: int,
    rule: ConsolidatedRule,
    enrich: RuleEnrichment | None,
) -> InternalRiskRule:
    condition = _condition_from_rule(rule, enrich)
    controls = [c.label for c in enrich.controls] if enrich else []
    evidence = [e.label for e in enrich.evidence_requirements] if enrich else []

    if rule.rule_type == "procedural":
        inherent = enrich.risk_rating if (enrich and enrich.risk_rating) else "Medium"
        impact, likelihood, inferred_rationale = _infer_impact_likelihood(rule, enrich)
        statement = f"IF {condition} THEN Inherent Risk is {inherent}"
        rationale = (
            "Procedural rule evaluated by risk executives/LLMs for risk scoring. "
            f"{inferred_rationale}"
        )
        return InternalRiskRule(
            internal_rule_id=f"IRM-{idx:03d}",
            source_rule_id=rule.rule_id,
            source_rule_type=rule.rule_type,
            audience="RiskExecutiveLLM",
            statement=statement,
            Rules=condition,
            InherentRisk=inherent,
            Impact=impact,
            Likelihood=likelihood,
            rationale=rationale,
            source_clause_refs=rule.source_clause_refs,
            controls=controls,
            evidence=evidence,
        )

    statement = f"IF {condition} THEN this requirement must be satisfied for compliance"
    return InternalRiskRule(
        internal_rule_id=f"IRM-{idx:03d}",
        source_rule_id=rule.rule_id,
        source_rule_type=rule.rule_type,
        audience="EngineeringTeams",
        statement=statement,
        Rules=condition,
        InherentRisk="NA",
        Impact="NA",
        Likelihood="NA",
        rationale="Compliance rule used to determine whether the solution is compliant or non-compliant.",
        source_clause_refs=rule.source_clause_refs,
        controls=controls,
        evidence=evidence,
    )


def _normalize_generated_rule(
    generated: InternalRiskRule,
    internal_rule_id: str,
    rule: ConsolidatedRule,
    enrich: RuleEnrichment | None,
) -> InternalRiskRule:
    condition = _compact(generated.Rules or rule.title)
    controls = [c.label for c in enrich.controls] if enrich else []
    evidence = [e.label for e in enrich.evidence_requirements] if enrich else []

    generated.internal_rule_id = internal_rule_id
    generated.source_rule_id = rule.rule_id
    generated.source_rule_type = rule.rule_type
    generated.Rules = condition
    generated.source_clause_refs = rule.source_clause_refs
    if not generated.controls:
        generated.controls = controls
    if not generated.evidence:
        generated.evidence = evidence
    if not generated.statement.strip().upper().startswith("IF "):
        if rule.rule_type == "procedural":
            generated.statement = f"IF {condition} THEN Inherent Risk is {generated.InherentRisk}"
        else:
            generated.statement = (
                f"IF {condition} THEN this requirement must be satisfied for compliance"
            )
    if not generated.rationale.strip():
        generated.rationale = "Internal risk rule generated from source policy and risk enrichment context."

    if rule.rule_type == "procedural":
        generated.audience = "RiskExecutiveLLM"
        if generated.InherentRisk == "NA":
            generated.InherentRisk = enrich.risk_rating if (enrich and enrich.risk_rating) else "Medium"
        if generated.Impact == "NA" or generated.Likelihood == "NA":
            # Keep dimensions consistent when one side is missing.
            if generated.Impact != generated.Likelihood:
                generated.Impact = "NA"
                generated.Likelihood = "NA"
    else:
        generated.audience = "EngineeringTeams"
        generated.InherentRisk = "NA"
        generated.Impact = "NA"
        generated.Likelihood = "NA"

    return generated


async def _rewrite_single_rule(
    llm,
    rule: ConsolidatedRule,
    enrich: RuleEnrichment | None,
    internal_rule_id: str,
    semaphore: asyncio.Semaphore,
) -> InternalRiskRule:
    async with semaphore:
        enrich_json = json.dumps(enrich.model_dump(mode="json"), indent=2) if enrich else "{}"
        messages = [
            SystemMessage(content=POSTPROCESS_SYSTEM),
            HumanMessage(
                content=POSTPROCESS_USER.format(
                    internal_rule_id=internal_rule_id,
                    source_rule_id=rule.rule_id,
                    source_rule_type=rule.rule_type,
                    title=rule.title,
                    description=rule.description,
                    obligation_type=rule.obligation_type,
                    actors=", ".join(rule.actors),
                    source_clauses=", ".join(rule.source_clause_refs),
                    enrichment_json=enrich_json,
                )
            ),
        ]
        generated: InternalRiskRule = await llm.ainvoke(messages)
        return _normalize_generated_rule(generated, internal_rule_id, rule, enrich)


def postprocess_internal_rules_node(state: dict[str, Any]) -> dict[str, Any]:
    """Rewrite consolidated rules into structured internal bank rules."""
    rules: list[ConsolidatedRule] = state.get("consolidated_rules", [])
    enrichments: list[RuleEnrichment] = state.get("enrichments", [])
    settings: Settings = state.get("settings") or Settings()

    if settings.max_rules_for_postprocess > 0 and len(rules) > settings.max_rules_for_postprocess:
        logger.warning(
            "Capping postprocess rewrite to %d/%d rules to control cost",
            settings.max_rules_for_postprocess,
            len(rules),
        )
        rules = rules[: settings.max_rules_for_postprocess]

    enrich_map = {e.rule_id: e for e in enrichments}
    llm = get_structured_llm(InternalRiskRule, settings)

    async def _run_all():
        semaphore = asyncio.Semaphore(settings.extraction_concurrency)

        async def _rewrite_with_meta(idx: int, rule: ConsolidatedRule):
            internal_rule_id = f"IRM-{idx:03d}"
            try:
                result = await _rewrite_single_rule(
                    llm,
                    rule,
                    enrich_map.get(rule.rule_id),
                    internal_rule_id,
                    semaphore,
                )
                return idx, result, None
            except Exception as e:
                return idx, None, e

        tasks = [
            asyncio.create_task(_rewrite_with_meta(idx, rule))
            for idx, rule in enumerate(rules, start=1)
        ]
        completed = 0
        total = len(tasks)
        interval = max(1, settings.progress_log_interval)
        outputs: list[tuple[int, InternalRiskRule]] = []
        fallback_count = 0
        for task in asyncio.as_completed(tasks):
            idx, result, error = await task
            rule = rules[idx - 1]
            if error is not None or result is None:
                fallback_count += 1
                logger.warning("Postprocess LLM rewrite failed for %s: %s", rule.rule_id, error)
                result = _fallback_internal_rule(idx, rule, enrich_map.get(rule.rule_id))
            outputs.append((idx, result))
            completed += 1
            if completed % interval == 0 or completed == total:
                logger.info(
                    "Postprocess progress: %d/%d rules complete (%d fallback)",
                    completed,
                    total,
                    fallback_count,
                )
        outputs.sort(key=lambda item: item[0])
        return [item[1] for item in outputs]

    internal_rules = asyncio.run(_run_all())

    risk_exec = sum(1 for r in internal_rules if r.audience == "RiskExecutiveLLM")
    eng = sum(1 for r in internal_rules if r.audience == "EngineeringTeams")
    logger.info(
        "Post-processed %d internal rules (%d risk-executive procedural, %d engineering compliance)",
        len(internal_rules),
        risk_exec,
        eng,
    )

    return {"internal_rules": internal_rules}
