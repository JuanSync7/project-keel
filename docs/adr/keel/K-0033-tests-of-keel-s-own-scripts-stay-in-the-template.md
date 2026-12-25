---
schema: keel-doc/1
title: "ADR-K-0033: the tests of keel's own scripts stay in the template"
kind: adr
layer: n/a
status: proposed
owner: TBD
tags: [adr, template, tests, copier]
summary: "tests/unit/scripts/ proves the scripts keel ships and judges no project's code, so a generated project does not receive it. A script header or a practice that names such a test says template-test:<path>, which resolves on the file in the template and on the recorded _commit in a project. An update removes each such test the project never changed, keeps and names a changed one, and leaves the project's own tests in that directory alone. A project that edits a shipped script copies the test it wants from the recorded version."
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
were the tests under `tests/unit/scripts/`: 28% of its lines. They prove the
scripts keel ships. keel's suite and CI run them on every version, and a project
that left the scripts alone learns nothing from a second run. A script header
(`rerun_proof:`) and a practice (`enforced_by`) name some of them as evidence,
and check_T and check_V refuse a path that is not on disk.

## Decision

- **The directory does not ship.** `copier.yml` `_exclude` names
  `tests/unit/scripts`. keel runs every test in it as before.
- **A test that judges a project's files does ship.** It lives outside that
  directory. `tests/integration/test_transport_requirements_gate.py` holds a
  project's `requirements.txt` files to its `pyproject.toml` extras, and
  `tests/integration/test_agent_spend_cap_gate.py` fails a project's entry point
  that reaches a model and that no test holds to the spend cap.
- **`template-test:<path>` names a test that stayed behind.** In the template the
  file must exist and must be one copier leaves out under every answer. In a
  project the form resolves on the one `_commit` of `.copier-answers.yml`, the
  version whose suite ran the test, and is refused without one.
- **An update never deletes a project's work.** One migration,
  `keep_edited_retired.py --unshipped --prune tests/unit/scripts`, removes a test
  the project left as keel wrote it, keeps and names one it changed, and says
  nothing of the project's own tests there. It acts only on the update from a
  version that still shipped them.
- **Editing a shipped script brings no test by default.** The upgrade guide shows
  how to copy one from the recorded version.

## Consequences

- A project's first update removes about 115 files. Most of the saving is text:
  these tests are quick to run, and the slow ones are keel's integration tests,
  which still ship.
- A changed test that an update kept gets no further update, and its row in
  `pattern_allowlist.allowed` leaves the manifest, so the project puts the row
  back or removes the test.
- In a project, `template-test:` rests on the recorded version and proves nothing
  about a script the project edited.

- `test_manifest_refusals.py` asked a project for a row in keel's own table for
  each script that reads the manifest. It stays behind:
  `tests/integration/test_config_reads_gate.py` ships and judges how a project's
  script reads config.

## Alternatives considered

- **A shipped list of template-only paths.** A second record beside `copier.yml`
  that goes stale without a sign.
- **A copier question that keeps the tests.** Every answer set would have to be
  rendered and tested, for a copy that one git command makes.
- **A package that holds the scripts.** It needs the same line drawn between
  keel's own tests and a project's gates, so it can follow.
