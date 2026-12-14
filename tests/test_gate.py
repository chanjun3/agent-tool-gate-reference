import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tool_gate.evidence import EventStore
from tool_gate.gate import Gate2Tool, Gate2Rejected

ROOT = Path(__file__).resolve().parents[1]


class GateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT / "schemas", self.root / "schemas")
        names = json.loads((ROOT / "config/allowlist.json").read_text("utf-8"))
        self.assertEqual(names, ["mock_list_items"])
        self.gate = Gate2Tool(self.root, set(names))
        self.log = self.root / "events.jsonl"
        self.store = EventStore(self.log)
        self.request = dict(schema_version="tool_request.v1", request_id="demo-01",
                            tool=dict(name="mock_list_items", version="v1"),
                            args={}, dry_run=False)
        self.tool = Mock()

    def events(self):
        return [json.loads(line) for line in self.log.read_bytes().splitlines()]

    def dispatch(self):
        self.gate.enforce(event_store=self.store, run_id="demo", tool_request=self.request)
        self.tool()

    def check_path(self, reason=None):
        validate = self.gate.validate

        def observed(request):
            self.assertEqual(self.events()[0]["event_type"], "ToolCallRequested")
            self.tool.assert_not_called()
            return validate(request)

        with patch.object(self.gate, "validate", side_effect=observed) as check:
            if reason:
                with self.assertRaises(Gate2Rejected):
                    self.dispatch()
                self.tool.assert_not_called()
                last = self.events()[-1]
                self.assertEqual(last["event_type"], "ToolCallFailed")
                self.assertEqual(last["data"]["gate_fail_code"], reason)
            else:
                self.dispatch()
                self.tool.assert_called_once_with()
            check.assert_called_once()
        print(self.id(), "calls=", self.tool.call_count, reason or "allow")

    def test_t1_allow(self):
        self.check_path()

    def test_t2_unlisted(self):
        self.request["tool"]["name"] = "demo_other"
        self.check_path("G2_TOOL_NOT_ALLOWED")

    def test_t3_extra_arg(self):
        self.request["args"]["extra"] = True
        self.check_path("G2_ARGS_SCHEMA_INVALID")

    def test_t4_extra_field(self):
        self.request["extra"] = True
        self.check_path("G2_SCHEMA_INVALID")

    def test_t5_missing_schema(self):
        (self.root / "schemas/tools/mock_list_items.schema.json").unlink()
        self.check_path("G2_ARGS_SCHEMA_MISSING")
