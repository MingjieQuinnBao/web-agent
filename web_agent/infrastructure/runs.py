"""One atomic JSON record per model invocation, without credentials."""

import json
import os
from pathlib import Path
import re
from uuid import uuid4
from ..domain import UserError


class FileRuns:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _validate(run_id: str):
        if not re.fullmatch(r"[0-9a-f]{32}", run_id):
            raise UserError("invalidRunId")

    def write(self, record: dict) -> None:
        self._validate(record["id"])
        target = self.root / f'{record["id"]}.json'
        temporary = self.root / f".{uuid4().hex}.tmp"
        from .media import diagnostic_data
        temporary.write_text(json.dumps(diagnostic_data(record), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, target)

    def get(self, run_id: str) -> dict:
        self._validate(run_id)
        return json.loads((self.root / f"{run_id}.json").read_text(encoding="utf-8"))

    def recent(self, session_id: str = "", limit: int = 100) -> list[dict]:
        result = []
        for path in sorted(self.root.glob("*.json"), key=lambda item: item.stat().st_mtime_ns, reverse=True):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if session_id and record.get("session_id") != session_id:
                continue
            result.append({key: record.get(key) for key in (
                "id", "session_id", "created_at", "question", "model", "actual_model", "status", "seconds",
                "usage", "warnings", "materials", "error", "finish_reason")}
                | {"call_count": len(record.get("calls", [])),
                   "recovered": record.get("status") == "degraded" or any(
                       isinstance(step, dict) and step.get("code") in {"retryModel", "modelFailover", "extendOutput"}
                       for step in record.get("steps", []))})
            if len(result) >= limit:
                break
        return result
