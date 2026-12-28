---
schema: keel-doc/1
title: "ADR-K-0035: a changed source rebuilds its derived files"
kind: adr
layer: n/a
status: proposed
owner: TBD
tags: [adr, derived-files, gate, make, pre-commit, idempotency]
summary: "When a source changes, the files made from it are rebuilt by the tools, never by a person told to run a command. scripts/refresh.py runs before every gate that judges a derived file and in the commit hook; config/project.json `derived_files` adds a project's own. With CI or RALPH set a committed file is only checked. Only a rebuild that would drop authored or model-written text stops and asks."
id: docs-adr-0035-a-changed-source-rebuilds-its-derived-files
created: 2026-12-28
updated: 2026-12-28
visibility: internal
canonical: true
---

# ADR-K-0035: a changed source rebuilds its derived files

**Status:** proposed 2026-12-28. The owner decided the principle; the mechanism below waits
for their review. It amends decision 4 of
[ADR-K-0008](K-0008-gated-module-contract-for-agent-interpretability.md) and one label rule of
[ADR-K-0011](K-0011-make-target-effect-labels.md).

## Context

keel makes nine kinds of file from other files. When a source changed, a gate failed and
named a command, and a person ran it. The command needed no judgement and lost nothing.

## Decision

- **The tools rebuild.** `scripts/refresh.py` holds the one list of derived files, each with
  its builder, its outputs and its check. `config/project.json` `derived_files` adds a
  project's own. No message about a stale file names a build command.
- **Two places run it:** `before-gate`, a prerequisite of every make target that judges a
  derived file, and the `derived-files` commit hook. A rebuilt committed file is named. The
  hook then stops the commit once, so nobody commits a file they have not seen.
- **`CI` and `RALPH` mean nobody is there to commit.** With a `make_targets.unattended_vars`
  variable set, a committed file is only checked, so a stale one fails: keel's own in its
  gate, a project's own in `before-gate`, because no other gate judges it. A git-ignored
  file is still rebuilt. An entry with no `check` whose output git tracks is refused.
- **A rebuild never drops what it cannot remake.** A line that neither a commit nor the last
  build holds was written by a person. A git-ignored file has no commit to compare with, so
  its builder keeps such text. The corpus keeps a model-written summary or link while its
  source text is the same. A summary whose source changed describes the old text, so it
  goes, as before. A corpus that holds such text and cannot be read is left alone.
- **An entry is accepted whole or undone whole.** No builder starts before its outputs are
  saved in the git directory. A lost line, a failed builder, a command past
  `make_targets.refresh_timeout_seconds`, Ctrl-C and SIGTERM put every output back and name
  it; only a new `updated:` stamp stays. After SIGKILL or a power cut the next `make refresh`
  or gate at a terminal does the same, and keeps what stood there until then in
  `keel-refresh-found/` in the git directory.
- **Nothing stale is a success.** Builders still at it after one round per entry undo each
  other, which is an error that names them.
- **A merge, cherry-pick or rebase in progress keeps its dates.** The judge and the writer
  of `updated:` leave a document staged as the other side wrote it.
- **The first build stays a choice.** A git-ignored file that is absent, and an
  `openapi.json` never published, are not created.

## What this changes in earlier decisions

ADR-K-0008 decision 4 had a stale local corpus fail and name `make site-data`.
`make check-corpus` still fails one, but the target rebuilds it first. The check itself
writes nothing.

ADR-K-0011 has a composite's label cover what its prerequisites reach. `before-gate` is
`[local]`, which is true where the label is used: the gate runner sets `RALPH`, and then no
file git lists is written. For a person at a terminal the same target can rewrite a generated
file, and says so. This is the one exception. Labelling every gate `[tree]` instead would
have the runner refuse all of them.

## Alternatives considered

- **Rebuild inside each `--check`.** Rejected: a check that writes proves nothing in CI.
- **Rebuild and add the file to the commit.** Rejected: it commits a file nobody saw.
- **Stop at git-ignored files.** Rejected: the owner asked for every derived file.

## Consequences

- A run with nothing changed took 0.13 s in a default project on 2026-12-28, because
  `keel-refresh.json` in the git directory records the last tree found current. The first
  run after an edit or a commit took 6.6 s there, and 4.0 s in a minimal project.
- A generated file whose rebuild needs a model or a person's decision stays outside: a
  recorded eval answer, and the `make gate-baseline` record.
- A committed file is compared with the commit the hook sees, so a staged change with an
  unstaged rebuild stops the commit until the rebuild is staged too.
