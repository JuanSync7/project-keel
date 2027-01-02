---
schema: keel-doc/1
title: tests — agent rules
kind: rules
layer: n/a
status: template
owner: TBD
summary: Local agent rules inside tests/.
id: tests-agent
created: 2026-06-17
updated: 2027-01-02
visibility: internal
canonical: true
---

# Agent rules — `tests/`

These rules are **local and authoritative** for this directory. They inherit from the root `AGENTS.md` and `CONVENTIONS.md`; where they conflict, the more specific (this) file wins.

## Rules

- A new `src/<pkg>/<mod>.py` REQUIRES a mirrored `tests/unit/<pkg>/test_<mod>.py`. Name an integration, e2e or smoke test by the scenario under test, never after a source file.
- Test through the package's public API (`__init__`), not its `_*` internals: tests are callers too.
- A fixture or golden value is an example of the contract, not the contract. Assert the behavior across edge, empty and boundary cases, and keep golden values in the test or a fixture, so that a hardcoded answer in `src/` cannot pass (CONVENTIONS §18).
- A new route, page or transport endpoint gets a `tests/e2e/` scenario in the same change, which names each endpoint it drives with `@pytest.mark.endpoint("<transport> <id>")` (CONVENTIONS §17).
- A test that is evidence for a requirement names it, one numbered criterion at a time: `@pytest.mark.req("REQ-0001#AC-1")`, string literals only, on the test function, its class or a `pytestmark`. Write `pytest.mark.req(...)`, or `mark.req(...)` after `from pytest import mark`; `make trace` reads no other name (`docs/specs/README.md`).
- A test must not rely on another test's side effect, or on running in the same process as another: `make test` runs the suite on `tests.workers` workers, and a module-scoped fixture runs once on each.
- Write scratch to `tmp_path`, and reach a live store only through the `store_copy` fixture. `tests/isolation_guard.py` fails a test that reaches past its tier and names the reach. Fix the reach, or move the test to the tier that allows it, before you give a reason in `tests.isolation.exempt`; never widen `unit`.
- A test that starts a child process passes `timeout=` the seconds `tests.child_timeout_seconds` names, read through `scripts/config_loader.py`. The guard does not see what a child does: give it a working directory under `tmp_path`, and keep it off the network yourself.

## Settings the guard reads

`tests/README.md` explains each; read it when the guard refuses a test or you change the guard.

- What a test may reach: `tests.isolation.tiers`, `tests.isolation.stores` and `tests.isolation.exempt`, on the axes `network`, `writes` and `stores`.
- Where scratch lives: `KEEL_TEST_SCRATCH`, `tests.memory_scratch_root`, `tests.memory_scratch_min_free_mb` and `tests.scratch_root`. The `child_scratch` fixture gives each test process its own directory there.
