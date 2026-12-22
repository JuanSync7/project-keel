---
schema: keel-doc/1
title: Integration tests
kind: tests
layer: n/a
status: template
owner: TBD
summary: Two or more real components together, named by scenario.
id: tests-integration-readme
created: 2026-06-17
updated: 2026-12-22
visibility: internal
canonical: true
---

# Integration tests

Two or more real components together, named by scenario. Do **not** mirror source files — one file per scenario.

| Member | For | Not for |
|---|---|---|
| `test_ci_pipeline_gate.py` | Adapter parity, CI cancellation, explicit permissions, deployment-scoped Pages writes and pinned external workflow references. | Canary cadence and uploads belong to the template's release checks. |
