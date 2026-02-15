"""Section-aware document chunking for regulatory/policy texts."""

from __future__ import annotations

import re

from langchain_text_splitters import RecursiveCharacterTextSplitter

from policy_analyzer.models.documents import DocumentChunk, SourceMetadata

# Matches common regulatory section headers
SECTION_PATTERN = re.compile(
    r"^(?:"
    r"(?:Part|Section|Chapter|Division|APP|Schedule|Principle|Article)\s+\d+[\.\d]*"
    r"|(?:\d+[\.\d]*)\s+[A-Z]"
    r"|#{1,4}\s+"
    r")",
    re.MULTILINE,
)


def _split_by_sections(text: str) -> list[tuple[int, str]]:
    """Split text at section boundaries, returning (char_start, section_text) pairs."""
    matches = list(SECTION_PATTERN.finditer(text))
    if not matches:
        return [(0, text)]

    sections: list[tuple[int, str]] = []

    # Text before first section header
    if matches[0].start() > 0:
        preamble = text[: matches[0].start()].strip()
        if preamble:
            sections.append((0, preamble))

    for i, match in enumerate(matches):
        start = match.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        section_text = text[start:end].strip()
        if section_text:
            sections.append((start, section_text))

    return sections


def chunk_document(
    text: str,
    source: SourceMetadata,
    target_size: int = 2000,
    overlap: int = 200,
    min_size: int = 100,
) -> list[DocumentChunk]:
    """Chunk a document using section-aware splitting with recursive fallback.

    1. Split at section boundaries (regulatory headers).
    2. If a section exceeds target_size, sub-split with RecursiveCharacterTextSplitter.
    3. Discard fragments below min_size.
    """
    sections = _split_by_sections(text)

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=target_size,
        chunk_overlap=overlap,
        separators=["\n\n", "\n", ". ", " "],
    )

    raw_chunks: list[tuple[int, str]] = []
    for char_start, section_text in sections:
        if len(section_text) <= target_size:
            raw_chunks.append((char_start, section_text))
        else:
            sub_texts = splitter.split_text(section_text)
            offset = char_start
            for sub in sub_texts:
                # Find approximate position in original text
                idx = text.find(sub[:50], offset)
                if idx == -1:
                    idx = offset
                raw_chunks.append((idx, sub))
                offset = idx + len(sub) - overlap

    chunks: list[DocumentChunk] = []
    for i, (char_start, chunk_text) in enumerate(raw_chunks):
        if len(chunk_text) < min_size:
            continue
        chunks.append(
            DocumentChunk(
                chunk_id=f"{source.filename}::chunk_{i}",
                chunk_index=i,
                text=chunk_text,
                source=source,
                char_start=char_start,
                char_end=char_start + len(chunk_text),
            )
        )

    return chunks
