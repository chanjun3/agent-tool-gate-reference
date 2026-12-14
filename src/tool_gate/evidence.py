from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Literal, Optional

SCHEMA_VERSION = "v1"


class EventType(str, Enum):
    RUN_CREATED = "RunCreated"
    STEP_STARTED = "StepStarted"
    STEP_COMPLETED = "StepCompleted"
    STEP_FAILED = "StepFailed"
    RUN_COMPLETED = "RunCompleted"

    TOOL_CALL_REQUESTED = "ToolCallRequested"
    TOOL_CALL_FAILED = "ToolCallFailed"


@dataclass(frozen=True)
class Event:
    # Minimal, audit-ready envelope
    schema_version: str
    run_id: str
    seq: int
    event_type: str
    ts: str

    # Hash chain
    prev_hash: str
    current_hash: str

    # Optional fields for step events
    step_id: Optional[str] = None
    step_name: Optional[str] = None

    # Extra payload (kept small; heavy content should be externalized later)
    data: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "seq": self.seq,
            "event_type": self.event_type,
            "ts": self.ts,
            "prev_hash": self.prev_hash,
            "current_hash": self.current_hash,
        }
        if self.step_id is not None:
            d["step_id"] = self.step_id
        if self.step_name is not None:
            d["step_name"] = self.step_name
        if self.data is not None:
            d["data"] = self.data
        return d


# ============================================================
# Tool Gate (Gate-2) typed schemas (typed fields mandatory)
# ============================================================

GateName = Literal["Gate-2"]

GateFailCode = Literal[
    "G2_TOOL_NOT_ALLOWED",
    "G2_SCHEMA_INVALID",
    "G2_ARGS_SCHEMA_MISSING",
    "G2_ARGS_SCHEMA_INVALID",
    "G2_POLICY_DENIED",
]


def canonical_json(obj: Dict[str, Any]) -> str:
    # Deterministic JSON representation
    # - sort_keys: stable ordering
    # - separators: no spaces
    # - ensure_ascii=False: preserve unicode deterministically under UTF-8
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def build_hash_material(prev_hash: str, event_dict_without_current_hash: Dict[str, Any]) -> str:
    # Critical: current_hash must NOT be inside the hashed material
    # Material format is deterministic: prev_hash + "\n" + canonical_json
    return f"{prev_hash}\n{canonical_json(event_dict_without_current_hash)}"


def compute_current_hash(prev_hash: str, event_dict_without_current_hash: Dict[str, Any]) -> str:
    material = build_hash_material(prev_hash, event_dict_without_current_hash)
    return sha256_hex(material)


class JsonlWriter:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append_line(self, line: str) -> None:
        # Append-only write, LF newline, UTF-8
        with self.path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(line)
            f.write("\n")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class EventStore:
    def __init__(self, jsonl_path: Path) -> None:
        self.writer = JsonlWriter(jsonl_path)
        self._seq = 0
        self._last_hash = "0" * 64  # genesis prev_hash

    def append(
        self,
        *,
        run_id: str,
        event_type: EventType,
        step_id: Optional[str] = None,
        step_name: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
        ts: Optional[str] = None,
    ) -> Event:
        self._seq += 1
        ts_val = ts or _utc_now_iso()

        # Create event with placeholder current_hash (excluded from hash material)
        e = Event(
            schema_version=SCHEMA_VERSION,
            run_id=run_id,
            seq=self._seq,
            event_type=str(event_type.value),
            ts=ts_val,
            prev_hash=self._last_hash,
            current_hash="",  # placeholder
            step_id=step_id,
            step_name=step_name,
            data=data,
        )

        # Compute current_hash over event dict WITHOUT current_hash
        d = e.to_dict()
        d_wo = dict(d)
        d_wo.pop("current_hash", None)

        cur = compute_current_hash(self._last_hash, d_wo)

        # Finalize event + write JSONL
        e2 = replace(e, current_hash=cur)
        self.writer.append_line(canonical_json(e2.to_dict()))

        # Advance chain
        self._last_hash = cur
        return e2
