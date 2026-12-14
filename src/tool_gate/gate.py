from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Set

from jsonschema import Draft202012Validator

from .evidence import EventStore, EventType, GateFailCode as ToolGateFailCode
from enum import StrEnum


class GateFailCode(StrEnum):
    # Gate-2 (Tool)
    G2_TOOL_NAME_INVALID = "G2_TOOL_NAME_INVALID"
    G2_TOOL_NOT_ALLOWED = "G2_TOOL_NOT_ALLOWED"
    G2_SCHEMA_INVALID = "G2_SCHEMA_INVALID"
    G2_ARGS_SCHEMA_MISSING = "G2_ARGS_SCHEMA_MISSING"
    G2_ARGS_SCHEMA_INVALID = "G2_ARGS_SCHEMA_INVALID"


@dataclass(frozen=True)
class GateResult:
    ok: bool
    gate_fail_code: Optional[str] = None
    error: Optional[str] = None


class Gate2Rejected(RuntimeError):
    """
    Raised when Gate-2 rejects a tool request.

    Contract:
    - ToolCallRequested MUST be appended at the entrance.
    - On validate NG, ToolCallFailed MUST be appended BEFORE raising.
    - After raising, tool execution MUST NOT happen.
    """

    def __init__(self, gate_fail_code: str, message: str) -> None:
        super().__init__(f"{gate_fail_code}: {message}")
        self.gate_fail_code = gate_fail_code
        self.message = message


class Gate2Tool:
    def __init__(self, repo_root: Path, allowlist: Set[str]) -> None:
        self.repo_root = repo_root
        self.allowlist = allowlist

        self.tool_request_schema_path = self.repo_root / "schemas" / "tool_request.schema.json"
        self.tools_schema_dir = self.repo_root / "schemas" / "tools"

        self._tool_request_validator = Draft202012Validator(self._load_json(self.tool_request_schema_path))

    def enforce(self, *, event_store: EventStore, run_id: str, tool_request: Dict[str, Any]) -> None:
        """
        Gate-2 entrance (Tool execution gate):

        - ALWAYS append ToolCallRequested at entry
        - validate (allowlist + schema)
        - on validate NG: append ToolCallFailed, then raise (do NOT execute tool)
        """
        tool = tool_request.get("tool") or {}
        tool_name = (tool.get("name") or "")
        tool_version = tool.get("version")

        # 0) entrance: always log the attempt
        event_store.append(
            run_id=run_id,
            event_type=EventType.TOOL_CALL_REQUESTED,
            data={
                "tool_name": tool_name,
                **({"tool_version": tool_version} if tool_version is not None else {}),
                "input_schema_id": "schemas/tool_request.schema.json",
                # NOTE: can be wired later to canonical-json hash of the request
                # "input_hash": "<sha256_hex>",
            },
        )

        r = self.validate(tool_request)
        if r.ok:
            return

        # Map Gate2 validation failure into the EventStore's GateFailCode literal set
        gate_fail_code: ToolGateFailCode = self._map_to_event_gate_fail_code(r.gate_fail_code)

        # 1) log failure, then stop hard (tool execution must NOT happen)
        event_store.append(
            run_id=run_id,
            event_type=EventType.TOOL_CALL_FAILED,
            data={
                "gate_name": "Gate-2",
                "gate_fail_code": gate_fail_code,
                "tool_name": tool_name,
                **({"tool_version": tool_version} if tool_version is not None else {}),
                "input_schema_id": "schemas/tool_request.schema.json",
                "fail_detail": r.error or "unknown",
            },
        )

        raise Gate2Rejected(r.gate_fail_code or "G2_UNKNOWN", r.error or "unknown")

    def validate(self, tool_request: Dict[str, Any]) -> GateResult:
        # 0) tool name sanity (reject dots etc. deterministically)
        tool_name = (((tool_request.get("tool") or {}).get("name")) or "")
        # Only allow [A-Za-z0-9_]. This prevents dots and path-like tricks from
        # influencing schema path resolution and keeps tool identifiers canonical.
        if not re.fullmatch(r"[A-Za-z0-9_]+", tool_name):
            return GateResult(False, GateFailCode.G2_TOOL_NAME_INVALID, f"invalid tool name '{tool_name}'")

        # 1) allowlist
        if tool_name not in self.allowlist:
            return GateResult(False, GateFailCode.G2_TOOL_NOT_ALLOWED, f"tool '{tool_name}' not allowed")

        # 2) envelope schema
        errors = sorted(self._tool_request_validator.iter_errors(tool_request), key=lambda e: e.json_path)
        if errors:
            msg = "; ".join([f"{e.json_path}: {e.message}" for e in errors[:3]])
            return GateResult(False, GateFailCode.G2_SCHEMA_INVALID, msg)

        # 3) per-tool args schema
        args_schema_path = self.tools_schema_dir / f"{tool_name}.schema.json"
        if not args_schema_path.exists():
            return GateResult(False, GateFailCode.G2_ARGS_SCHEMA_MISSING, f"missing args schema: {args_schema_path}")

        args_validator = Draft202012Validator(self._load_json(args_schema_path))
        args = tool_request.get("args") or {}
        arg_errors = sorted(args_validator.iter_errors(args), key=lambda e: e.json_path)
        if arg_errors:
            msg = "; ".join([f"{e.json_path}: {e.message}" for e in arg_errors[:3]])
            return GateResult(False, GateFailCode.G2_ARGS_SCHEMA_INVALID, msg)

        return GateResult(True)

    @staticmethod
    def _load_json(path: Path) -> Dict[str, Any]:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def _map_to_event_gate_fail_code(g2_code: Optional[str]) -> ToolGateFailCode:
        """Map internal Gate-2 codes to the Event Schema v1 vocabulary."""
        if g2_code == GateFailCode.G2_TOOL_NOT_ALLOWED:
            return "G2_TOOL_NOT_ALLOWED"
        if g2_code == GateFailCode.G2_TOOL_NAME_INVALID:
            return "G2_SCHEMA_INVALID"
        if g2_code == GateFailCode.G2_SCHEMA_INVALID:
            return "G2_SCHEMA_INVALID"
        if g2_code == GateFailCode.G2_ARGS_SCHEMA_MISSING:
            return "G2_ARGS_SCHEMA_MISSING"
        if g2_code == GateFailCode.G2_ARGS_SCHEMA_INVALID:
            return "G2_ARGS_SCHEMA_INVALID"
        raise ValueError(f"unknown internal Gate-2 failure code: {g2_code!r}")
