---
schema: keel-doc/1
title: "ADR-K-0028: a governed document names its format version as one family/n value, and check_A holds the set of versions it knows"
kind: adr
layer: n/a
status: proposed
owner: TBD
tags: [adr, docs, frontmatter, copier, upgrade]
summary: "Every document check_A governs carries `schema: keel-doc/1` as the first frontmatter key: one value, family and version in the form family/n. check_A refuses it missing, with a family it does not know, or with a version outside KNOWN_DOC_VERSIONS, in four separate messages (the fourth: a quoted `"schema":` key). A version moves only when the format's fields change, and a file moves to the new version when it is next edited, so the known versions are a set. scripts/jobs/stamp_docs.py is the one writer, run as a copier migration after the retired-file guard and before the stamp resolver. keel's JSON records keep their two keys until a later decision rules on them."
id: docs-adr-0028-one-way-to-name-a-document-format-version
created: 2026-11-25
updated: 2026-11-25
visibility: internal
canonical: true
---

# ADR-K-0028: a governed document names its format version as one family/n value, and check_A holds the set of versions it knows

**Status:** proposed. It edits no other ADR. It reads nothing from the manifest,
so it adds no config key ([ADR-K-0022](K-0022-one-config-loader.md)), and its
writer is a copier job under [ADR-K-0012](K-0012-child-process-environment-allowlist.md)
and the effect labels of [ADR-K-0011](K-0011-make-target-effect-labels.md).

## Context

A document's frontmatter is a format the corpus, the gates and the tools read,
and the format has fields that can change. Nothing in a document said which
version of the format it was written in, so a reader could not tell a file
written to an older format from a malformed one, and a change to the fields had
no way to say which files it left behind.

## Decision

- **One way to name a version.** The key is `schema` and the value is
  `family/n` in one value: `keel-doc/1`. The family says which format; `n` is a
  plain integer with no leading zero.
- **The stamp is required and is the first key.** Every document `check_A`
  governs carries it. It is first so that a template's stamp and a project's
  own edit of `updated:` do not share a hunk when copier merges them
  (`tests/integration/test_copier_doc_stamp.py` runs a real update both ways).
  A project that edited its first key (`title:`) does share one: the stamp
  sits directly above that line, and `resolve_stamp_conflicts.py` resolves that
  one-hunk conflict from the project's blob. It does not resolve a conflict of
  two hunks (the stamp and a distant `updated:`) or a `.md.jinja` twin; those
  stay with the operator, with a reason named.
- **Four messages.** `check_A` says the stamp is missing, the family is not
  `keel-doc`, the version is not one it knows, or the key is written quoted
  (`"schema":`), which YAML reads as the key but the stamp writer's and the
  resolver's line readers do not. A value with no `/` is named as not of the
  form `family/n`. `stamp_docs.py` and the resolver refuse a quoted key rather
  than add a second `schema:`; other keys' quoted spellings are not checked.
- **The known versions are a set, in one constant.** `KNOWN_DOC_VERSIONS` sits
  beside `REQUIRED_KEYS` in `scripts/check_structure.py`. It adds no config key:
  the set changes only with the code that reads the new fields.
- **A version number moves only when the format's fields change.** A file moves
  to the new version when it is next edited, not in one sweep, so two versions
  are known at once while a project migrates.
- **One writer.** `scripts/jobs/stamp_docs.py` inserts the line, keeps every
  other byte, and has a `--check` mode. Its selection is
  `scripts/corpus_level.py` `is_governed`, the rule `check_A` asks, so the
  checker and the writer cannot disagree on which files are governed. It runs as
  a copier `after` migration, after the guard that restores an edited retired
  document and before the stamp resolver, so a restored document is stamped
  and a deleted one stays deleted. The restamp stays last.
- **Stamping an accepted ADR's frontmatter is not an edit of its decision.** The
  decision text of an accepted ADR is unchanged by the stamp; the ADR lifecycle
  does not count it as a revision.

## Consequences

- A project's own governed documents gain the line on its next `copier update`,
  and `check_A` is red on one that does not have it.
- Every document the template ships was stamped in one mechanical commit, which
  moved each `updated:` to that day.
- The template-ADR rosters (`adr.template_adrs` in `config/project.json` and its
  template, this directory's README and `docs/README.md`) list this record.

## Alternatives considered

- **A `schema` path plus a `schema_version` key.** Two values can disagree and
  two keys can be present without each other; one `family/n` value cannot. It
  also needs two edits to move a file and two lines in every document.
- **A known version in config.** It would be a key with no consumer beyond the
  one check, and a project could set a version the code cannot read.
- **Stamp beside `updated:`.** A real update leaves conflict markers when the
  project edited `updated:`; the control case in the placement test shows it.

## Scope cuts

- Python docstring headers, config keys and the `playbooks/` folder are not
  stamped by this slice. A tool spec (`agents/tools/*.tool.md`) and the agent
  surface (`AGENT.md`) keep their own body formats unchanged, and their document
  frontmatter carries the stamp like any governed document.
- keel's JSON records keep their own two keys (a path and a version) until
  a later decision rules on them.
- Nothing checks that `schema` is the first key; `stamp_docs.py` writes it
  there and review holds the placement.
