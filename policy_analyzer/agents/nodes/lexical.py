"""Stage 4 node — extract lexical units (phrases) that map to triggers."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from policy_analyzer.config import Settings
from policy_analyzer.llm.client import get_structured_llm
from policy_analyzer.models.risk import LexicalUnit, RuleEnrichment, Trigger, TriggerLexicalOutput
from policy_analyzer.prompts.lexical import LEXICAL_SYSTEM, LEXICAL_USER

logger = logging.getLogger(__name__)


def _collect_unique_triggers(enrichments: list[RuleEnrichment]) -> list[Trigger]:
    """Collect all unique triggers across enrichments."""
    seen: dict[str, Trigger] = {}
    for enrich in enrichments:
        for trigger in enrich.triggers:
            if trigger.trigger_id not in seen:
                seen[trigger.trigger_id] = trigger
    return list(seen.values())


def _batch_triggers(triggers: list[Trigger], batch_size: int = 5) -> list[list[Trigger]]:
    """Split triggers into batches for LLM calls."""
    return [triggers[i : i + batch_size] for i in range(0, len(triggers), batch_size)]


async def _extract_lexical_batch(
    llm,
    trigger_batch: list[Trigger],
    semaphore: asyncio.Semaphore,
) -> list[LexicalUnit]:
    """Extract lexical units for a batch of triggers."""
    async with semaphore:
        triggers_data = [t.model_dump() for t in trigger_batch]
        messages = [
            SystemMessage(content=LEXICAL_SYSTEM),
            HumanMessage(content=LEXICAL_USER.format(
                triggers_json=json.dumps(triggers_data, indent=2)
            )),
        ]
        result: TriggerLexicalOutput = await llm.ainvoke(messages)
        return result.lexical_units


def lexical_node(state: dict[str, Any]) -> dict[str, Any]:
    """Extract lexical units for all unique triggers."""
    enrichments = state["enrichments"]
    settings: Settings = state.get("settings") or Settings()
    llm = get_structured_llm(TriggerLexicalOutput, settings)

    all_triggers = _collect_unique_triggers(enrichments)
    if settings.max_triggers_for_lexical > 0 and len(all_triggers) > settings.max_triggers_for_lexical:
        logger.warning(
            "Capping lexical extraction to %d/%d triggers to control cost",
            settings.max_triggers_for_lexical,
            len(all_triggers),
        )
        all_triggers = all_triggers[: settings.max_triggers_for_lexical]
    batches = _batch_triggers(all_triggers, batch_size=5)

    logger.info("Extracting lexical units for %d triggers in %d batches", len(all_triggers), len(batches))

    async def _run_all():
        semaphore = asyncio.Semaphore(settings.extraction_concurrency)
        tasks = [
            asyncio.create_task(_extract_lexical_batch(llm, batch, semaphore))
            for batch in batches
        ]
        total = len(tasks)
        completed = 0
        failed = 0
        results: list[LexicalUnit] = []
        for task in asyncio.as_completed(tasks):
            try:
                result = await task
                results.extend(result)
            except Exception as e:
                failed += 1
                logger.warning("Lexical extraction failed for a batch: %s", e)
            completed += 1
            interval = max(1, settings.progress_log_interval)
            if completed % interval == 0 or completed == total:
                logger.info(
                    "Lexical progress: %d/%d batches complete (%d failed)",
                    completed,
                    total,
                    failed,
                )
        return results

    all_lexical = asyncio.run(_run_all())

    logger.info("Extracted %d lexical units", len(all_lexical))

    return {"lexical_units": all_lexical}
