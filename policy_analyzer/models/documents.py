"""Source document and chunk models."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class DocumentFormat(str, Enum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"


class SourceMetadata(BaseModel):
    """Provenance of the source document."""

    filename: str
    format: DocumentFormat
    title: str | None = None
    jurisdiction: str | None = None
    effective_date: str | None = None


class DocumentChunk(BaseModel):
    """A single chunk of a source document."""

    chunk_id: str = Field(description="Unique ID: {filename}::chunk_{n}")
    chunk_index: int
    text: str
    source: SourceMetadata
    char_start: int
    char_end: int
