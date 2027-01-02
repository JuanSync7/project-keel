---
schema: keel-doc/1
title: "ADR-K-0038: a project owes no row, heading or trigger for what it adds"
kind: adr
layer: n/a
status: accepted
owner: TBD
tags: [adr, template, reference, readme, ci]
summary: "keel's settings reference, feature catalogue, README headings and .gitignore rule describe keel. In the template each stays as strict as it was. In a generated project a feature, variable or flag the project added owes no row, a setting's row covers what is put inside it, the README's headings and the ignored names are the project's, and config/project.json ci_pipeline.github_on holds the events its CI starts on."
id: docs-adr-0038-a-project-owes-no-row-for-what-it-adds
created: 2026-12-31
updated: 2027-01-01
visibility: internal
canonical: true
---

# ADR-K-0038: a project owes no row, heading or trigger for what it adds

**Status:** accepted 2027-01-01 by the maintainer. It narrows one line of
[ADR-K-0033](K-0033-tests-of-keel-s-own-scripts-stay-in-the-template.md), which kept
`tests/integration/test_ignore_patterns.py` in a project.

## Context

A trial used the template as four kinds of owner. Ordinary edits were refused by rules
written for keel's own repository: a make target and a workflow needed a row in keel's
feature catalogue, with a Ships cell that means nothing in a project; seven settings
failed when filled in the shape their own rows give; a rewritten README needed five
headings; `data/` in `.gitignore` failed two tests; a CI trigger could not be changed.
Each was found only by a full `make verify`.

## Decision

- **The two reference documents describe what keel ships.** The template still owes one
  row for every key, variable, flag and feature. In a generated project nothing the
  project adds owes one. A row that is false still fails: a wrong effect label, a wrong
  default, a row for something removed.
- **A setting's row covers what is inside it.** A project that fills an empty object owes
  no nested row. A key that no row covers is refused, because it is more often a
  misspelling. One test in the template fills every setting that ships empty.
- **The README's headings and layout tree are the project's.** A layout tree that is kept
  must be true. The links `doc_drift.one_hop` lists stay owed, and the project edits
  that list.
- **What a project ignores is the project's.** `tests/integration/test_ignore_patterns.py`
  stays in the template.
- **The CI events are a setting.** `ci_pipeline.github_on` holds them, and `ci.yml`
  must agree with it. The default stays every push and every pull request, so a push to
  a branch with an open pull request runs twice. A project may choose the single-run
  form, a push to its default branch and every pull request.

## Alternatives considered

- **A record of what keel shipped, to tell a project's own rows apart.** Not needed: the
  template already proves that keel's features have rows, so a missing row in a project
  is always the project's own.
- **Nested rows for the seven settings.** The next setting would fail the same way.
- **Leaving the CI trigger unjudged in a project.** Smaller, but an edit that stops CI from
  starting would pass without a word.
- **The single-run form as the default.** An unedited project whose default branch is not
  `main` or `master` would lose CI at an update without a word, and a pull request with a
  merge conflict gets no run. A double run is visible; a missing one is not.
- **Skipping the pull request run instead of the push run.** A skipped job reports success
  to a required check, and the pull request's run tests the merge.
- **One concurrency group for both runs.** The cancelled run shows as a failed check, and a
  fork's branch named `main` would cancel the run on `main`.

## Consequences

- A project's own variable can stay undocumented; review holds that.
- A project that keeps the default pays for the second run.
