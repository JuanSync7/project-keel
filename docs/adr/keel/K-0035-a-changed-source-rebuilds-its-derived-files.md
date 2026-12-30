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
updated: 2026-12-30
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
- **Two places run it:** `before-gate` and the `derived-files` commit hook. `before-gate` is
  a prerequisite of every make target that judges a derived file, and the first goal of
  `make verify`, whose record is red when it fails. A rebuilt committed file is named. The
  hook then stops the commit once, so nobody commits a file they have not seen.
- **`CI` and `RALPH` mean nobody is there to commit.** With a `make_targets.unattended_vars`
  variable set, a stale committed file fails and is not written: keel's own in its gate, a
  project's own in `before-gate`, because no other gate judges it. A git-ignored file is
  still rebuilt. An entry with no `check` whose output git tracks is refused.
- **A rebuild never drops what it cannot remake.** A line that neither a commit nor a
  recorded build holds is a person's, whatever a check says. Recorded are the last text of each
  file and the newest 1,000 lines that builds brought into it, so a build that a stash or a
  part-staged commit brings back is known. Such a line typed again by hand is taken for a
  build's. A git-ignored file is rebuilt all the
  same, and a copy kept when its bytes are not the last build's; the corpus keeps model text.
- **A builder that writes back a file it read fails if the file changed since** (`expected=`
  in `scripts/atomic_write.py`); a project's own builder needs the same. Still lost is a save
  between that comparison and the rename, or into a generated part as its builder starts.
- **Conflict markers are git's, the rest is not.** In a file git lists as unmerged, a whole
  set of marker lines in the order git writes is ignored; any other marker, and any text
  between them that no side holds, stops the rebuild.
- **An entry is accepted whole or undone whole.** No builder starts before its outputs are
  saved in the git directory. A lost line, a failed builder, a check that still fails, a
  command past `make_targets.refresh_timeout_seconds`, Ctrl-C and SIGTERM put every output
  back and name it; only a new `updated:` stamp stays.
- **A killed run is not undone.** The tree may have moved on by a commit, a checkout or an
  edit, so the next run writes nothing into it from the save. Where a file differs from the
  save, both texts go to `keel-refresh-found/` in the git directory all worktrees share, unless
  a commit holds them. The run prints where, then judges the tree as it is: a hand edit may be
  gone from the file, and the gate passes. An undo keeps text there too.
- **Nothing stale is a success.** Builders that undo each other are an error naming them.
- **A merge, cherry-pick or rebase in progress keeps its dates.** The judge and the writer
  of `updated:` leave a document staged as the other side wrote it.
- **The first build stays a choice.** No absent git-ignored file or `openapi.json` is created.

## What this changes in earlier decisions

ADR-K-0008 decision 4 had a stale local corpus fail and name `make site-data`. The gate
rebuilds it first.

ADR-K-0011 has a composite's label cover what its prerequisites reach. `before-gate` is
`[local]`, which is true where the label is used: the gate runner sets `RALPH`, and then no
file git lists is written. For a person it can rewrite a generated file, and says so. This is
the one exception: the runner would refuse every gate labelled `[tree]`.

## Alternatives considered

- **Rebuild inside each `--check`.** Rejected: a check that writes proves nothing in CI.
- **Rebuild and add the file to the commit.** Rejected: it commits a file nobody saw.
- **Stop at git-ignored files.** Rejected: the owner asked for every derived file.

## Consequences

- `keel-refresh.json` in the git directory records the last tree found current, so a run
  with nothing changed starts no check (0.13 s in a default project on 2026-12-28, against
  6.6 s for the first run after an edit). Each rebuilt entry is then checked once more.
- A generated file whose rebuild needs a model or a person's decision stays outside: a
  recorded eval answer, and the `make gate-baseline` record.
- A staged change with an unstaged rebuild by `scripts/refresh.py` can stop the commit twice:
  pre-commit first rolls the hook's rebuild back over the unstaged one. Where you ran the
  builder yourself, the next stop also asks you to delete the lines only that build holds.
