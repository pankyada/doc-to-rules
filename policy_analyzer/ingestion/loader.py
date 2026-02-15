"""Unified document loader for PDF, DOCX, and TXT files."""

from __future__ import annotations

from pathlib import Path

from policy_analyzer.models.documents import DocumentFormat, SourceMetadata

# Map suffix → loader class path (lazy import to avoid heavy deps at import time)
_LOADER_MAP = {
    ".pdf": ("langchain_community.document_loaders", "PyPDFLoader"),
    ".docx": ("langchain_community.document_loaders", "Docx2txtLoader"),
    ".txt": ("langchain_community.document_loaders", "TextLoader"),
}


def _get_loader(suffix: str):
    """Dynamically import and return the loader class for a file suffix."""
    if suffix not in _LOADER_MAP:
        raise ValueError(f"Unsupported format: {suffix}. Supported: {list(_LOADER_MAP)}")
    module_path, class_name = _LOADER_MAP[suffix]
    import importlib

    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def load_document(path: Path) -> tuple[str, SourceMetadata]:
    """Load a document and return (full_text, metadata).

    Supports: .pdf, .docx, .txt
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Document not found: {path}")

    suffix = path.suffix.lower()
    loader_cls = _get_loader(suffix)
    docs = loader_cls(str(path)).load()
    full_text = "\n\n".join(doc.page_content for doc in docs)

    fmt = suffix.lstrip(".")
    meta = SourceMetadata(
        filename=path.name,
        format=DocumentFormat(fmt),
        title=path.stem.replace("_", " ").replace("-", " ").title(),
    )
    return full_text, meta
