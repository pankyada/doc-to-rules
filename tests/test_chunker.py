"""Tests for the section-aware document chunker."""

from __future__ import annotations

from policy_analyzer.ingestion.chunker import chunk_document
from policy_analyzer.models.documents import DocumentFormat, SourceMetadata


def _make_source(filename: str = "test.txt") -> SourceMetadata:
    return SourceMetadata(filename=filename, format=DocumentFormat.TXT)


def test_basic_chunking():
    text = "This is a short document.\n\nIt has two paragraphs."
    chunks = chunk_document(text, _make_source(), target_size=2000, min_size=10)
    assert len(chunks) >= 1
    assert chunks[0].source.filename == "test.txt"


def test_section_splitting():
    text = (
        "Preamble text here.\n\n"
        "APP 1 - Open and transparent management\n"
        "1.1 An entity must do X.\n"
        "1.2 An entity must do Y.\n\n"
        "APP 2 - Anonymity and pseudonymity\n"
        "2.1 An entity must give individuals the option.\n\n"
        "APP 3 - Collection of solicited information\n"
        "3.1 An entity must not collect unless necessary.\n"
    )
    chunks = chunk_document(text, _make_source(), target_size=2000, min_size=10)
    # Should split on APP boundaries
    assert len(chunks) >= 3


def test_oversized_section_subsplit():
    # Create a section that exceeds target_size
    long_section = "APP 1 - Long section\n" + ("This is a sentence. " * 200)
    chunks = chunk_document(long_section, _make_source(), target_size=200, min_size=50)
    assert len(chunks) > 1
    for chunk in chunks:
        assert len(chunk.text) <= 250  # some tolerance for overlap


def test_min_size_filtering():
    text = "APP 1 - Title\nX\n\nAPP 2 - Another\nThis has enough content to pass the filter."
    chunks = chunk_document(text, _make_source(), target_size=2000, min_size=30)
    # Short chunks should be filtered out
    for chunk in chunks:
        assert len(chunk.text) >= 30


def test_chunk_ids_and_metadata():
    text = "Section 1 - Intro\nSome content here.\n\nSection 2 - Details\nMore content here."
    source = _make_source("policy.txt")
    chunks = chunk_document(text, source, target_size=2000, min_size=10)
    for chunk in chunks:
        assert chunk.chunk_id.startswith("policy.txt::chunk_")
        assert chunk.source.filename == "policy.txt"
        assert chunk.char_start >= 0
        assert chunk.char_end > chunk.char_start
