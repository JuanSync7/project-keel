---
schema: keel-doc/1
title: "ADR-K-0033: the tests of keel's own scripts stay in the template"
kind: adr
layer: n/a
status: proposed
owner: TBD
tags: [adr, template, tests, copier]
summary: "A test that proves a tool keel ships and judges no file a project's author writes stays in the template: tests/unit/scripts/, the tests of the test helpers, about 40 modules of tests/integration/ and the helpers only they use. A module that also judges project files ships, or its judging test moves to a small one that does. A script header or a practice names a test left behind as template-test:<path>, which resolves on the file in the template and on the recorded _commit in a project. copier.yml _exclude is the one list; an update removes each listed test the project never changed, keeps and names a changed one, and leaves the project's own tests alone."
id: docs-adr-0033-tests-of-keel-s-own-scripts-stay-in-the-template
created: 2026-12-25
updated: 2026-12-25
visibility: internal
canonical: true
---

# ADR-K-0033: the tests of keel's own scripts stay in the template

**Status:** proposed 2026-12-25, on issue #74.

## Context

A minimal project (no showcase, no frontend) held 669 files, and 115 of them
were the tests under `tests/unit/scripts/`: 28% of its lines. Another 17 test
the test helpers, and about 40 integration modules drive keel's own scripts,
jobs and recipes; those take most of the time a project's `make verify` spends
in tests. All of them prove the tools keel ships. keel's suite and CI run them on
every version, and a project that left the tools alone learns nothing from a
second run. A script header
(`rerun_proof:`) and a practice (`enforced_by`) name some of them as evidence,
and check_T and check_V refuse a path that is not on disk.

## Decision

- **A test of a keel tool does not ship.** `copier.yml` `_exclude` names
  `tests/unit/scripts`, `tests/unit/test_*.py` and each integration module, one
  line each, with the helpers and fixtures only they use. keel runs every one of
  them as before.
- **The question for a module is whether any test in it judges a file a project's
  author writes.** If one does, the module ships, or that test moves to a small
  module that ships. In doubt it ships, and so does a new module until someone
  adds its line.
- **What was split or kept for that reason:**
  - `tests/integration/test_idempotence.py` ships as the place for a project's own
    writers, with one case as the pattern. keel's cases are in
    `test_idempotence_keel.py`.
  - `tests/integration/test_makefile_docs_gate.py` holds a project's documents to
    its Makefile, out of the tests of the gate's record and of the isolation guard.
  - `tests/integration/test_requirement_trace_gate.py` holds a project's requirement
    markers to pytest's own collection, which `make trace` cannot do.
  - `tests/integration/test_slow_test_loop.py` judges a project's pytest recipes,
    and `tests/integration/test_committed_secrets_gate.py` its commit hooks.
  - `tests/integration/test_conflict_entry_points.py` starts a project's scripts on
    a manifest with a conflict, one case where the template runs three.
  - `test_config_default_lines_docs.py`, `test_effect_vocabulary.py`,
    `test_expiring_tier_wiring.py`, `test_format_owners_gate.py` and
    `test_one_liveness_helper.py` ship unchanged.
  - From the first step, `test_transport_requirements_gate.py` and
    `test_agent_spend_cap_gate.py`.
- **`template-test:<path>` names a test that stayed behind.** In the template the
  file must exist and must be one copier leaves out under every answer. In a
  project the form resolves on the one `_commit` of `.copier-answers.yml`, the
  version whose suite ran the test, and is refused without one.
- **An update never deletes a project's work, and `_exclude` is the only list.**
  One migration, `keep_edited_retired.py --unshipped --prune tests`, reads
  `_exclude` at the version the project comes from and at the one being applied.
  What only the second lists below `tests` is removed where the project left it as
  keel wrote it, kept and named where it changed, and the project's own tests there
  are not named.
- **Editing a shipped tool brings no test by default.** The upgrade guide shows
  how to copy one from the recorded version.

## Consequences

- A project's first update removes about 175 files.
- A changed test that an update kept gets no further update, and its row in
  `pattern_allowlist.allowed` leaves the manifest, so the project puts the row
  back or removes the test. It may import a helper that left, and then needs that too.
- In a project, `template-test:` rests on the recorded version and proves nothing
  about a tool the project edited.
- Four tests asked a project for a row in a table inside keel's own test file, and
  they stay behind. `test_manifest_refusals.py` wanted one for each script that reads
  the manifest; `tests/integration/test_config_reads_gate.py` ships and judges how a
  project's script reads config. `test_exit_codes_cli.py` and
  `test_root_config_discovery.py` wanted one for each script with a `--root`, to
  prove that a wrong directory is refused as one: no shipped test holds a project's
  script to that. `test_script_copy.py` wanted a project's test to copy scripts
  through the helper: a copy that lacks an import fails in that test itself.

## Alternatives considered

- **A shipped list of template-only paths.** A second record beside `copier.yml`
  that goes stale without a sign.
- **One directory, or a name pattern, for the tests that stay behind.** One line in
  `_exclude`, but every module moves, and with it the history, the documents that
  name it and the edits a project made. A list with a reason per row costs a line
  when a module is added.
- **Each path again in `_migrations`.** Two lists of 45 paths that must agree.
- **A copier question that keeps the tests.** Every answer set would have to be
  rendered and tested, for a copy that one git command makes.
- **A package that holds the scripts.** It needs the same line drawn between
  keel's own tests and a project's gates, so it can follow.
