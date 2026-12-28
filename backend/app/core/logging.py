from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SECRET_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_\-]{10,}|Bearer\s+[A-Za-z0-9._\-]+)",
    re.IGNORECASE,
)


def redact_text(value: str) -> str:
    return SECRET_PATTERN.sub("[REDACTED]", value)


class TraceRecorder:
    """Records structured, redacted JSON events for every model and tool action."""

    def __init__(self, trace_id: str) -> None:
        self.trace_id = trace_id
        self.events: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def record(self, event_type: str, **fields: Any) -> None:
        sanitized = {
            k: redact_text(v) if isinstance(v, str) else v
            for k, v in fields.items()
        }
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "trace_id": self.trace_id,
            "event": event_type,
            **sanitized,
        }
        with self._lock:
            self.events.append(event)

    def save(self, directory: str | Path | None = None, filename: str | None = None) -> Path:
        if directory is not None:
            out_dir = Path(directory)
        elif os.getenv("VERCEL"):
            out_dir = Path("/tmp/traces")
        else:
            out_dir = Path(__file__).resolve().parents[3] / "traces"
        out_dir.mkdir(parents=True, exist_ok=True)
        fname = filename or f"trace_{self.trace_id}.json"
        path = out_dir / fname
        payload = {"trace_id": self.trace_id, "events": self.events}
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path
