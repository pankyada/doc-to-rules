"""Checkpoint persistence for staged pipeline execution."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

STAGE_ORDER: tuple[str, ...] = (
    "ingest",
    "extract",
    "consolidate",
    "enrich",
    "lexical",
    "postprocess",
)


def utc_now_iso() -> str:
    """Return timezone-aware UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


class StageCheckpointStore:
    """Persist stage outputs and execution metadata as JSON files."""

    def __init__(self, root_dir: Path, source_file: Path):
        self.root_dir = root_dir
        self.source_file = source_file.resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.root_dir / "manifest.json"
        self._manifest = self._load_manifest()

    def _default_manifest(self) -> dict[str, Any]:
        return {
            "source_file": str(self.source_file),
            "source_mtime": self._safe_mtime(self.source_file),
            "created_at": utc_now_iso(),
            "updated_at": utc_now_iso(),
            "stages": {},
        }

    @staticmethod
    def _safe_mtime(path: Path) -> float | None:
        try:
            return path.stat().st_mtime
        except Exception:
            return None

    def _load_manifest(self) -> dict[str, Any]:
        if not self.manifest_path.exists():
            manifest = self._default_manifest()
            self._write_manifest(manifest)
            return manifest

        try:
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("Checkpoint manifest is invalid; reinitializing")
            manifest = self._default_manifest()
            self._write_manifest(manifest)
            return manifest

        if manifest.get("source_file") != str(self.source_file):
            logger.warning("Checkpoint manifest belongs to a different source file; reinitializing")
            manifest = self._default_manifest()
            self._write_manifest(manifest)
            return manifest

        return manifest

    def _write_manifest(self, manifest: dict[str, Any]) -> None:
        manifest["updated_at"] = utc_now_iso()
        temp_path = self.manifest_path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        temp_path.replace(self.manifest_path)

    def _stage_path(self, stage: str) -> Path:
        return self.root_dir / f"{stage}.json"

    def reset_from(self, stage: str) -> None:
        """Delete checkpoint files for stage and all downstream stages."""
        if stage not in STAGE_ORDER:
            return

        start_idx = STAGE_ORDER.index(stage)
        stages = self._manifest.setdefault("stages", {})
        for stage_name in STAGE_ORDER[start_idx:]:
            path = self._stage_path(stage_name)
            if path.exists():
                path.unlink()
            stages.pop(stage_name, None)
        self._write_manifest(self._manifest)

    def save_stage(self, stage: str, data: dict[str, Any], summary: str) -> Path:
        """Write stage output and mark stage as complete."""
        stage_path = self._stage_path(stage)
        payload = {
            "meta": {
                "stage": stage,
                "saved_at": utc_now_iso(),
                "source_file": str(self.source_file),
                "source_mtime": self._safe_mtime(self.source_file),
                "summary": summary,
            },
            "data": data,
        }

        temp_path = stage_path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        temp_path.replace(stage_path)

        stages = self._manifest.setdefault("stages", {})
        stages[stage] = {
            "status": "completed",
            "saved_at": payload["meta"]["saved_at"],
            "summary": summary,
            "path": str(stage_path),
        }
        self._write_manifest(self._manifest)
        return stage_path

    def load_stage(self, stage: str) -> dict[str, Any] | None:
        """Load stage output if source metadata matches current file."""
        stage_path = self._stage_path(stage)
        if not stage_path.exists():
            return None

        try:
            payload = json.loads(stage_path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("Stage checkpoint %s is unreadable; ignoring", stage)
            return None

        meta = payload.get("meta", {})
        if meta.get("source_file") != str(self.source_file):
            logger.warning("Stage checkpoint %s belongs to another source; ignoring", stage)
            return None

        expected_mtime = self._safe_mtime(self.source_file)
        if expected_mtime is not None and meta.get("source_mtime") != expected_mtime:
            logger.warning("Source file changed since stage %s checkpoint; ignoring", stage)
            return None

        return payload.get("data")
