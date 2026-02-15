"""Stage 3 node — enrich consolidated rules with triggers, scenarios, controls, etc."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from policy_analyzer.config import Settings
from policy_analyzer.llm.client import get_structured_llm
from policy_analyzer.models.consolidated import ConsolidatedRule
from policy_analyzer.models.risk import RuleEnrichment
from policy_analyzer.prompts.enrichment import ENRICHMENT_SYSTEM, ENRICHMENT_USER

logger = logging.getLogger(__name__)


async def _enrich_single_rule(
    llm,
    rule: ConsolidatedRule,
    semaphore: asyncio.Semaphore,
) -> RuleEnrichment:
    """Enrich a single rule with risk knowledge graph entities."""
    async with semaphore:
        rule_number = rule.rule_id.replace("RULE-", "")
        messages = [
            SystemMessage(content=ENRICHMENT_SYSTEM.format(rule_number=rule_number)),
            HumanMessage(content=ENRICHMENT_USER.format(
                rule_id=rule.rule_id,
                title=rule.title,
                description=rule.description,
                rule_type=rule.rule_type,
                obligation_type=rule.obligation_type,
                actors=", ".join(rule.actors),
                source_clauses=", ".join(rule.source_clause_refs),
            )),
        ]
        result = await llm.ainvoke(messages)
        result.rule_id = rule.rule_id
        return result


def enrich_rules_node(state: dict[str, Any]) -> dict[str, Any]:
    """Enrich all consolidated rules with risk knowledge graph entities."""
    rules = state["consolidated_rules"]
    settings: Settings = state.get("settings") or Settings()
    if settings.max_rules_for_enrichment > 0 and len(rules) > settings.max_rules_for_enrichment:
        logger.warning(
            "Capping enrichment to %d/%d rules to control cost",
            settings.max_rules_for_enrichment,
            len(rules),
        )
        rules = rules[: settings.max_rules_for_enrichment]

    llm = get_structured_llm(RuleEnrichment, settings)

    async def _run_all():
        semaphore = asyncio.Semaphore(settings.extraction_concurrency)
        tasks = [
            asyncio.create_task(_enrich_single_rule(llm, rule, semaphore))
            for rule in rules
        ]
        total = len(tasks)
        completed = 0
        failed = 0
        results: list[RuleEnrichment] = []
        for task in asyncio.as_completed(tasks):
            try:
                result = await task
                results.append(result)
            except Exception as e:
                failed += 1
                logger.warning("Enrichment failed for a rule: %s", e)
            completed += 1
            interval = max(1, settings.progress_log_interval)
            if completed % interval == 0 or completed == total:
                logger.info(
                    "Enrichment progress: %d/%d rules complete (%d failed)",
                    completed,
                    total,
                    failed,
                )
        return results

    enrichments = asyncio.run(_run_all())

    logger.info("Enriched %d/%d rules", len(enrichments), len(rules))

    return {"enrichments": enrichments}
