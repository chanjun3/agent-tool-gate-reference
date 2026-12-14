# Verification

The harness injects only mock_list_items, with empty arguments, into the gate. It observes the requested event before validation and counts calls at the simulated execution boundary.

|Case|Mutation|Mock calls|Result|
|---|---|---:|---|
|T1|None|1|Allow|
|T2|Unlisted tool|0|G2_TOOL_NOT_ALLOWED|
|T3|Extra argument|0|G2_ARGS_SCHEMA_INVALID|
|T4|Extra envelope field|0|G2_SCHEMA_INVALID|
|T5|Missing argument schema in temporary copy|0|G2_ARGS_SCHEMA_MISSING|

T6 changes a stored hash. T7 duplicates a sequence number and recomputes the hash. The checks distinguish integrity failure from ordering failure. They use synthetic records, not complete event-schema validation.

Observed on Python 3.12.16 with jsonschema 4.26.0: 7 unittest cases passed. The version snapshot is not a wheel hash lock. The Linux run used locally available dependencies.

On December 12, 2026, the same seven cases passed on Windows 11 AMD64 (CPython 3.12.6): unittest in one fresh environment, then pytest 9.2.0 in another after offline installation from 12 wheels with recorded SHA-256 hashes. These runs used the same code, tests, schemas, configuration and runtime pins as this documentation revision. The wheel hashes were recorded after download, not independently authenticated. Neither the wheels nor the verification lock are included here.

See the [README](../README.md) for commands. Use synthetic inputs: failure details may contain local paths or input values. Start each event store with a new log; it does not restore sequence numbers or hashes from an existing file.

Scope: one synchronous path with well-shaped tool metadata. Malformed types, unreadable schemas and audit I/O failures may raise outside normal rejection handling. No guarantee of recovery, concurrent writers, resistance to complete log replacement or absence of all side effects.
