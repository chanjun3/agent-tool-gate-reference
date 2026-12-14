import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tool_gate.evidence import EventStore, EventType


def digest(event):
    body = {k: v for k, v in event.items() if k != "current_hash"}
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256((body["prev_hash"] + "\n" + encoded).encode()).hexdigest()


def check(events):
    previous, seq = "0" * 64, None
    for event in events:
        if event["prev_hash"] != previous or digest(event) != event["current_hash"]:
            raise ValueError("hash")
        if seq is not None and event["seq"] <= seq:
            raise ValueError("sequence")
        previous, seq = event["current_hash"], event["seq"]


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            store = EventStore(path)
            for kind in [EventType.TOOL_CALL_REQUESTED, EventType.TOOL_CALL_FAILED]:
                store.append(run_id="demo", event_type=kind, data={"note": "確認"})
            raw = path.read_bytes()
            self.assertNotIn(b"\r", raw)
            self.events = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual(len(self.events), 2)
        check(self.events)

    def test_t6_modified_hash(self):
        self.events[-1]["current_hash"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "hash"):
            check(self.events)

    def test_t7_duplicate_sequence_with_valid_hash(self):
        last = self.events[-1]
        last["seq"] = self.events[0]["seq"]
        last["current_hash"] = digest(last)
        with self.assertRaisesRegex(ValueError, "sequence"):
            check(self.events)
