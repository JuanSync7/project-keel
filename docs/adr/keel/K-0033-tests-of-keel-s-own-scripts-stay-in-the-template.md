---
schema: keel-doc/1
title: "ADR-K-0033: the tests of keel's own scripts stay in the template"
kind: adr
layer: n/a
status: accepted
owner: TBD
tags: [adr, template, tests, copier]
summary: "A test that proves a tool keel ships and judges no file a project's author writes stays in the template: tests/unit/scripts/, the tests of the test helpers, about 40 modules of tests/integration/ and the helpers only they use. A module that also judges project files ships, or its judging test moves to a small one that does; the planted cases of a gate that ships are in test_<name>_proof.py, which one glob leaves out. A script header or a practice names a test left behind as template-test:<path>, which resolves on the file in the template and on the recorded _commit in a project. copier.yml _exclude is the one list; an update removes each listed test the project never changed, keeps and names a changed one, and leaves the project's own tests alone."
id: docs-adr-0033-tests-of-keel-s-own-scripts-stay-in-the-template
created: 2026-12-25
updated: 2026-12-31
visibility: internal
canonical: true
---

# ADR-K-0033: the tests of keel's own scripts stay in the template

**Status:** accepted 2026-12-26 by the maintainer, on issue #74.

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
- **A gate and its proof are two files.** A gate that ships as `test_<name>.py`
  keeps the tests that judge the tree, the checker they call, and its name, so a
  project's baseline and the check ids hold. The cases that feed the checker a
  planted fault are in `test_<name>_proof.py`. One line of `_exclude`,
  `tests/integration/test_*_proof.py`, leaves every proof behind, so a new one
  needs no line of its own. The objection below to a name pattern does not hold
  here, because a proof is a new file and the gate stays where it was. The proof imports the gate; the gate never imports the
  proof. A case that is the only judge of something in a project stays in the
  gate: the commit-message hook in `test_work_trailers.py` is one. Seventeen gates
  are split.
- **A test only the template can run goes in the proof too.** Such a test reads
  `copier.yml` or a `.jinja` twin and skips in every project, so it leaves with the
  checker code only it uses. A test some answer or some state of a project runs
  stays. So does one that shares its body with a test that ships, or saves a few
  lines: one case of `test_ignore_patterns.py`, two of
  `test_conflict_entry_points.py`, `test_rest_app.py` and `test_options.py`.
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

- The first fifteen split gates hold about 11,300 fewer lines in a minimal project,
  and the two split after them about 1,020. One planted fault or more per gate gave
  the same findings before and after the split.
- An update merges a split gate as it merges any file. A project that changed none of
  the moved cases loses them. One that changed a moved case, or added a test at the
  end of the file, gets one conflict whose new side is empty.
- A project that weakens a setting a gate reads, such as a phrase or a layer, no
  longer has the planted cases that show the gate going blind. Its own suite then
  proves less than keel's did.

## Alternatives considered

- **A shipped list of template-only paths.** A second record beside `copier.yml`
  that goes stale without a sign.
- **One directory, or a name pattern, for the tests that stay behind.** One line in
  `_exclude`, but every module moves, and with it the history, the documents that
  name it and the edits a project made. A list with a reason per row costs a line
  when a module is added.
- **The planted cases in the gate behind a skip.** The project still carries and
  collects them.
- **Each path again in `_migrations`.** Two lists of 45 paths that must agree.
- **A copier question that keeps the tests.** Every answer set would have to be
  rendered and tested, for a copy that one git command makes.
- **A package that holds the scripts.** It needs the same line drawn between
  keel's own tests and a project's gates, so it can follow.

## Amendment, proposed 2026-12-31

**Status of this section:** proposed; the maintainer has not ruled on it. It
applies the decision above to more tests and says what that costs a project.

- **One more gate is split, a split gate loses two more cases, and one more module
  stays behind.** They are `test_evals_gate.py` (35 cases leave),
  `test_empty_selection.py` (2) and `test_model_call_deadline.py` (21). A project's
  `make verify` runs 58 fewer tests than one rendered from commit 3248f6cb, minimal
  or default. That commit had already split the empty-selection, install-source and
  external-waiver gates, so their cases are not in the 58.
- **A test that runs a recipe of the project's own Makefile ships when no other
  shipped test catches the fault it plants**, though the input is made up. Two
  such tests stay for that reason: a frontend target that hides npm's failure
  (`test_gate_scope.py`), and a `make test` that lets a run be narrowed
  (`test_empty_selection.py`).
- **A project no longer proves that keel's tools work where it runs them.** Its suite
  says that its own files pass keel's gates. It does not say that a gate still
  catches a fault, or that the eval run or the model adapter behaves:
  - on its machine and operating system. keel's CI runs on Ubuntu alone;
  - on its Python. keel's CI runs every test on `toolchain.python` at each push, and on
    `toolchain.python_next` for each pull request and each push to main
    (`.github/workflows/python-next.yml`). Each week it runs the unit tests, the
    `test_*_proof.py` modules and the deadline tests on the oldest Python
    (`.github/workflows/canary.yml`). It infers the releases between, and the other
    integration modules left behind do not run on the oldest;
  - after an edit to a tool, to `tests/conftest.py` or to a test helper.

Rejected: a line that tells a project it edited a shipped tool.
`config/shipped-targets.json` holds a digest for each program a recipe reaches, so
the line is possible. The person who made the edit knows of it, and the line would
repeat on every run for as long as the edit stands. The record also leaves out
`tests/conftest.py`, the edit that reaches furthest. The upgrade guide says how to
copy the test instead.
