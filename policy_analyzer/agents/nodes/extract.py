"""Stage 1 nodes — ingest document and extract obligations from chunks."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from policy_analyzer.config import Settings
from policy_analyzer.ingestion.chunker import chunk_document
from policy_analyzer.ingestion.loader import load_document
from policy_analyzer.llm.client import get_structured_llm
from policy_analyzer.models.extraction import ChunkExtractionResult
from policy_analyzer.prompts.extraction import EXTRACTION_SYSTEM, EXTRACTION_USER

logger = logging.getLogger(__name__)


def ingest_node(state: dict[str, Any]) -> dict[str, Any]:
    """Load document from file_path, chunk it, populate state."""
    file_path = state["file_path"]
    settings: Settings = state.get("settings") or Settings()

    full_text, source_meta = load_document(Path(file_path))
    chunks = chunk_document(
        full_text,
        source_meta,
        target_size=settings.chunk_size,
        overlap=settings.chunk_overlap,
        min_size=settings.min_chunk_size,
    )

    logger.info("Ingested %s: %d chars → %d chunks", source_meta.filename, len(full_text), len(chunks))

    return {
        "source_meta": source_meta,
        "chunks": chunks,
        "full_text": full_text,
    }


async def _extract_single_chunk(
    llm,
    chunk_id: str,
    chunk_text: str,
    scope_hint: str,
    semaphore: asyncio.Semaphore,
) -> ChunkExtractionResult:
    """Extract obligations from a single chunk."""
    async with semaphore:
        messages = [
            SystemMessage(content=EXTRACTION_SYSTEM.format(scope_hint=scope_hint)),
            HumanMessage(content=EXTRACTION_USER.format(
                chunk_id=chunk_id,
                chunk_text=chunk_text,
            )),
        ]
        result = await llm.ainvoke(messages)
        # Ensure chunk_id is set and source_chunk_id is propagated
        result.chunk_id = chunk_id
        for obl in result.obligations:
            obl.source_chunk_id = chunk_id
        return result


def extract_chunks_node(state: dict[str, Any]) -> dict[str, Any]:
    """Extract obligations from all chunks concurrently."""
    chunks = state["chunks"]
    settings: Settings = state.get("settings") or Settings()
    llm = get_structured_llm(ChunkExtractionResult, settings)
    scope_hint = (
        "Keep obligations that are technology-control relevant and suitable for banking solution assessment, even if bank terms are implicit."
        if settings.focus_bank_technology
        else "Extract obligations from all domains without banking-specific filtering."
    )

    async def _run_all():
        semaphore = asyncio.Semaphore(settings.extraction_concurrency)
        tasks = [
            asyncio.create_task(
                _extract_single_chunk(llm, chunk.chunk_id, chunk.text, scope_hint, semaphore)
            )
            for chunk in chunks
        ]
        total = len(tasks)
        completed = 0
        failed = 0
        results: list[ChunkExtractionResult] = []
        for task in asyncio.as_completed(tasks):
            try:
                result = await task
                results.append(result)
            except Exception as e:
                failed += 1
                logger.warning("Extraction failed for a chunk: %s", e)
            completed += 1
            interval = max(1, settings.progress_log_interval)
            if completed % interval == 0 or completed == total:
                logger.info(
                    "Extraction progress: %d/%d chunks complete (%d failed)",
                    completed,
                    total,
                    failed,
                )
        return results

    extractions = asyncio.run(_run_all())

    total_obligations = sum(len(e.obligations) for e in extractions)
    logger.info(
        "Extracted %d obligations from %d/%d chunks",
        total_obligations,
        len(extractions),
        len(chunks),
    )

    return {"chunk_extractions": extractions}
