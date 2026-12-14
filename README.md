# Agent Tool Gate Reference

**How do you know a rejected tool request never reached the tool?**

A rejection log tells you what the gate decided. A counter at the tool tells you what actually ran. This Python reference implementation checks both: **one call for the valid request, zero calls for each of four rejected requests**.

At **FTTH株式会社**, **Ushimizu (牛水)** designed a broader AI agent workflow that separates proposals, authorization, execution, and audit. This repository isolates the final check before execution so you can test it without a model, credentials, or a live service.

## Where the gate fits

An agent can propose an action. Policy and, when required, a human reviewer determine whether it may proceed. Even then, the caller must check the exact tool and arguments it is about to use. Permission to list items, for example, does not authorize an extra parameter.

```mermaid
flowchart TD
    A[Agent proposes an action] --> B{Upstream policy}
    B -->|Review required| C{Human review}
    B -->|Deny| D[Stop upstream]
    C -->|Reject| D
    B -->|Allow| E
    C -->|Approve| E
    subgraph Example [What this repository tests]
        E[Record the request] --> F{Tool and arguments valid?}
        F -->|No| G[Record the reason and stop]
        F -->|Yes| H[Caller invokes the mock]
    end
```

The tests start with an assumed upstream authorization. The model cannot grant itself permission. The design keeps two questions separate: **who may act** and **whether this particular call conforms to the tool contract**.

## One extra argument changes the outcome

The only allowed tool, `mock_list_items`, accepts an empty argument object. Start with this valid request:

```json
{
  "schema_version": "tool_request.v1",
  "request_id": "demo-01",
  "tool": { "name": "mock_list_items", "version": "v1" },
  "args": {},
  "dry_run": false
}
```

Change only `args` to `{"extra": true}`. The tool is still on the allowlist and the request still has the right overall shape. The [tool-specific schema](schemas/tools/mock_list_items.schema.json) rejects the extra argument. The gate records `G2_ARGS_SCHEMA_INVALID` and raises an exception before the caller reaches the mock.

The valid request is a positive control: a disconnected mock would also report zero calls for every rejection, but it would fail the first test.

## What the tests measure

The [gate tests](tests/test_gate.py) check that the gate has recorded `ToolCallRequested` before validation starts, while the mock call count is still zero. On rejection, the last event must be `ToolCallFailed` with the expected reason.

| Case | Change from the valid request | Mock calls | Outcome |
|---|---|---:|---|
| T1 | None | 1 | Allowed |
| T2 | Use an unlisted tool name | 0 | `G2_TOOL_NOT_ALLOWED` |
| T3 | Add an unexpected argument | 0 | `G2_ARGS_SCHEMA_INVALID` |
| T4 | Add an unexpected top-level field | 0 | `G2_SCHEMA_INVALID` |
| T5 | Remove the argument schema from the test copy | 0 | `G2_ARGS_SCHEMA_MISSING` |

The [evidence tests](tests/test_evidence.py) check two different properties of a synthetic, two-event log:

- **T6 — Integrity:** changing the stored hash causes the independent hash calculation to disagree.
- **T7 — Ordering:** duplicating a sequence number and recalculating the hash leaves the hash valid. A separate ordering check still rejects the record.

On December 12, 2026, all seven tests passed with both unittest and pytest 9.2.0 on Windows 11 AMD64, CPython 3.12.6. The Windows verification used a second fresh environment to reinstall 12 packages offline from wheels with recorded SHA-256 hashes. The same seven tests also passed with unittest on Linux, CPython 3.12.16, using locally available dependencies.

## Run the seven tests

From the repository root, use Python 3.12 and PowerShell on Windows. Package installation requires access to a package index. The tests use local files and a mock.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip check
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The verbose run prints the call counts and rejection codes. Expect seven tests and an `OK` summary. To run the same suite with pytest:

```powershell
.\.venv\Scripts\python.exe -m pip install "pytest==9.2.0"
.\.venv\Scripts\python.exe -m compileall -q src
.\.venv\Scripts\python.exe -m pytest -q
```

[Runtime dependencies](requirements.lock) are pinned by version. This file does not include pytest or wheel hashes. These commands run the same tests; they do not recreate the exact wheel set used for the Windows verification.

## Implementation and limits

[Gate2Tool.enforce](src/tool_gate/gate.py) records the attempt and calls the validator. The validator checks the tool name, [allowlist](config/allowlist.json), [request schema](schemas/tool_request.schema.json), and argument schema in that order. The test harness supplies the allowlist and calls the mock only after the gate returns normally. Calling the validator alone would skip the audit writes.

[EventStore](src/tool_gate/evidence.py) appends one JSON record per line. Each record links to the previous hash. The tests use an independent calculation to check those links and the record contents.

**Scope:** Zero calls means zero invocations of the instrumented mock on this path. Rejections still write audit records. The example does not prevent a different caller from bypassing the gate, establish who authorized a request, or provide a sandbox. It does not guarantee a failure record for every malformed input or I/O error. The hash chain alone cannot detect a complete rewrite by someone able to replace the entire log.

## Engineering ownership

As the sole developer on this project at FTTH, Ushimizu defined the execution boundary and failure behavior, directed AI-assisted implementation, reviewed the code, and designed the tests. One deliberate choice was to count calls independently of the audit records: a bug in the logging path should never be enough to make a failed control look effective.

## Open design question: when should a batch stop?

In a separate data collection workflow at FTTH, a single blocked lookup could put unrelated records on hold. That raised a question beyond the scope of this gate: **how far should a failure propagate?**

Consider two lookups. If the first is denied, it stays blocked. The second can proceed only if it has its own authorization, does not depend on the first result, and falls outside the denial’s scope. If a shared permission is uncertain, both must wait.

This repository tests the decision for one tool call. Determining which other tasks can safely continue is an ongoing workflow design problem.

## License

Copyright 2026 FTTH株式会社

FTTH株式会社 publishes Agent Tool Gate Reference under the
[Apache License, Version 2.0](LICENSE). This license covers the source code,
tests, schemas, configuration and documentation in this repository.
Third-party dependencies remain under their own licenses.
