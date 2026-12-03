---
schema: keel-doc/1
title: "ADR-K-0031: a packaged copy of the child-environment helper, written and verified by keel, is how src/ code reaches the allowlist"
kind: adr
layer: n/a
status: proposed
owner: TBD
tags: [adr, gate, template, child-env]
summary: "Code under src/ that starts a child process cannot import scripts/child_env.py once the project is installed, because scripts/ is not a package of the wheel. A project declares packaged_child_env.path; scripts/child_env_copy.py writes six files there, three of them byte for byte the live helpers, and verifies them with one function that check_X reuses. check_X accepts the import name derived from the path only while that verification is clean. The helpers learn to share no module name with their live originals. A real build of the wheel is left to the adopting project's non-editable install."
id: docs-adr-0031-a-packaged-copy-of-the-child-environment-helper
created: 2026-12-03
updated: 2026-12-03
visibility: internal
canonical: true
---

# ADR-K-0031: a packaged copy of the child-environment helper, written and verified by keel, is how src/ code reaches the allowlist

**Status:** proposed. It edits no other ADR: [ADR-K-0012](K-0012-child-process-environment-allowlist.md)
still decides what a child receives, and the declaration is read through the one
loader of [ADR-K-0022](K-0022-one-config-loader.md). Its make targets carry the
labels of [ADR-K-0011](K-0011-make-target-effect-labels.md).

## Context

A project that ships a product under `src/` and starts child processes there
needs `build_child_env`. The helper lives in `scripts/`, which is not a package
of the wheel, so an installed product cannot import it. The reporting project
copied the helper into its package by hand; the copy then drifted from the live
file, and check_X could not tell a faithful copy from a stand-in that returned
the parent's whole environment.

## Decision

- **Keel writes the copy.** `packaged_child_env.path` names a directory inside
  an `import_layers.search_roots` entry. `scripts/child_env_copy.py` writes six
  files there: `__init__.py` and `scripts/__init__.py` generated,
  `scripts/child_env.py`, `scripts/config_loader.py` and
  `scripts/module_identity.py` byte for byte the live files, and
  `config/project.json`, a frozen subset of the manifest.
- **The frozen subset must give the same policy.** The writer refuses a subset
  whose `child_env_policy` differs from the live manifest's, so a dropped key is
  refused, not shipped.
- **One verification serves the writer and the gate.** `inspect` names each
  missing, stale or extra file. `--check` and check_X both call it, so the gate
  cannot accept what the writer would refuse.
- **check_X accepts a name only while the copy verifies.** The derived names are
  the import name and the import name followed by `.scripts.child_env`. A
  relative import of the copy stays a finding, because its origin cannot be
  read. A stand-in at the declared path fails verification.
- **The live helpers claim no name for the copy.** `module_identity` registers
  a dotted name only under `scripts`, and `child_env` loads the sibling loader
  by relative import when its package is not `scripts`, so the live files and
  the copy keep their own identity in either load order.
- **The writer deletes nothing.** An entry it did not write is reported by name.
- **The template declares no copy.** `packaged_child_env.path` is empty in keel,
  and a path under `tests/` or `scripts/`, a second home for the import name or
  a name an earlier search root shadows is refused.

## Consequences

- The frozen file ships through `[tool.setuptools.package-data]`. A static test
  holds the line in both pyproject twins. A real wheel build is not run here,
  because setuptools is not a declared test dependency; the reporting project's
  non-editable install is the proof, and a build that leaves the file out makes
  every child start refuse.
- Keel's own gate never runs a real declared copy: it proves the writer, the
  verification and check_X on planted projects.
- A path outside a search root has no derived name, and a general search-root
  resolver for imports is left to queue row 253.

## Alternatives considered

- **Move the helper into `src/` and import it from `scripts/`.** The template's
  scripts would then depend on a product package, which inverts the layers.
- **Let a project copy it by hand.** That is the drift the reporting project met.
- **Accept any import ending in `build_child_env`.** A stand-in would pass.

## Scope cuts

- No wheel build, no generalised resolver of search-root imports, and no
  automatic removal of a stale file.
