---
schema: keel-doc/1
title: CMP-31 — keel holds the vault's code standards, with checks that run on any repository
kind: design
layer: n/a
status: draft
owner: TBD
tags: [plan, template, downstream, standards, convergence]
summary: The slices, scope cuts and open questions for CMP-31, the campaign issue 41 asks for.
id: docs-internals-campaigns-cmp-31
created: 2026-12-11
updated: 2027-01-02
visibility: internal
canonical: true
---

## CMP-31 — keel holds the vault's code standards, with checks that run on any repository

Issue #41 asks for two things: keel holds the standards in the experience vault, so a project made from it gets them, and each check a standard needs runs on a repository that is not made from keel.
Today keel's checks need the judged tree's `config/project.json`, so none of them can judge another repository.
A planning agent drafted the slices below; the owner has not ruled on any slice except the first, which this campaign builds as a first cut.
The cap is five slices, one pass each and three review fix rounds each under CONVENTIONS §17.
Stop at the done-condition, or at the cap.
Will not do in CMP-31: judge a rule by a heuristic that is noisy on real code, build a mutation or planted-fault runner, or write a copy of a vault standard that keel only consumes.

| Slice | Gap | Status |
|-------|-----|--------|
| CMP-31.S1 | Check C finds `__all__` by substring, so a comment or a string passes it, and it judges only `src/`. A runner, `scripts/standard_checks.py`, judges the `__all__` rule (R-CODE-12) from the syntax tree on any repository root with no `config/project.json`, and check C calls the same function. | implemented — the runner is on main and check C calls it |
| CMP-31.S2 | Check O requires two module header fields where the owner accepted seven (issue #41, KEEL-CODE-5). The check, its schema and the headers move to the seven, and the runner judges them on a repository that is not keel's. | proposed, waits on the owner |
| CMP-31.S3 | No check holds Google-style docstrings: ruff `D` is not selected and no tool reads an `Args:` section. Turn on ruff `D` with the Google convention and a docstring-section checker, with a ceiling that shrinks. | proposed, waits on the owner |
| CMP-31.S4 | Keel teaches sentence-style log messages and holds no copy of the vault's logging standard. Keel adopts it as a consumer: a synced kernel with a pin, and the conformance check in `make verify`. | proposed, waits on the owner |
| CMP-31.S5 | The vault's first other check that does not run on a repository without keel's config, the exit-code check, is lifted behind the S1 runner. The config-line, changelog, make-entry-point and lint-baseline checks are separate capabilities: each becomes its own slice row, delivered as one commit under CONVENTIONS §20, when the owner rules on this one. | proposed, waits on the owner |

### Done-condition

A slice is done when its landing verify is green.
The campaign is done when a project generated from keel holds the logging standard and passes the module header, docstring and `__all__` checks, and each of those checks also passes or fails a repository not made from keel (issue #41).

### S1 as planned

- What is verified in code: check C (`scripts/check_structure.py`) tests `"__all__" not in fh.read()` and walks only `src/`; its fault-injection twin is registered in `scripts/checks_data.py`. `scripts/check_structure.py` states in its header that it is stdlib-only and runs on Python 3.6, and the new runner keeps that syntax floor.
- One function, `standard_checks.judge_init`, judges one `__init__.py` from its syntax tree: `__all__` is one top-level literal list or tuple of strings, every listed name is bound by a plain statement in the module body or in an if, try or with block there, or served by a module `__getattr__`, and no name is listed twice. A name the tree cannot show bound (bound only by a loop, a match or a walrus, deleted, or the target of an `except ... as`) is a "cannot be judged" finding with its fix, not a pass and not a claim that it is unbound. A module with an arbitrary namespace edit (any reference to exec, eval, globals, vars or locals at any depth, or an edit of `sys.modules`) can lose any name, so every listed name in it cannot be judged. `__all__` is judged only when it occurs exactly once in the module, as its one top-level assignment; any other occurrence, a local of that name included, cannot be judged. The runner and check C both call it, so they judge a parseable `__init__.py` by one rule. They differ on a file that cannot be judged: for an `__init__.py` that does not parse, check C skips it and check D reports it, while the runner has no check D beside it and fails the run with its own "cannot parse" line; for a folder or file that cannot be read, check C errors on the file it opens and the runner prints the path and exits 13 (could not judge).
- The runner takes `--root` for the repository and `--roots` for its code roots, reads no config, and treats a run that judges nothing as a failure with its own message, never a pass.
- A name only a star import may supply is a note: check C warns and the runner prints it, and neither fails.
- Check C walks every code root: its findings are errors under `src/` and warnings elsewhere. It keeps its finding for a directory with Python and no `__init__.py`; the runner does not report that finding.
- The proof it can fail is a set of fixtures and tests: `__all__` only in a comment or a string, a computed list, an unbound name, a duplicate and a clean package, each on a keel-shaped tree and on a tree with no keel file.

### Decisions the draft leaves to the owner

- Order: S2 changes the same registry and the same CONVENTIONS §6 table as S1, so the two run one after the other. S3 and S4 touch other files and may run beside S1.
- The draft proposes that a new gate in a generated project starts on a shrinking baseline, as the config-reads gate does, and not red.

### Scope cuts

- No check of an abstract base class's shape: ruff's B024 stays in the lint baseline and where to use one stays a judgement.
- No detector for a comparison against a config value, for general text matching or for unused code: each would be a heuristic that flags real code.
- No check of the vault's git-lane, landing, background-job or health-command rules, and none of its playbook-authoring rules: they are judgement, or they concern a process keel does not ship.
- No translation of a check into another language.

### Open questions for the owner

1. Who owns the checks that run on another repository: keel, as standalone scripts, or the vault, which keel syncs through the CMP-29 sync? The draft recommends keel for the header, `__all__` and docstring checks, which are keel's grammar, and the vault for the logging kernel.
2. Must every module carry all seven header fields, or only the ones its effect needs? The draft recommends all seven, with the value `none` allowed, and a tool-assisted migration.
3. How strict is the docstring rule: every function, or only public names and script entry points? The draft recommends the second, with tests excluded and a ceiling that shrinks.
4. How does the logging kernel reach keel? The CMP-29 sync copies only files a published card lists, and the logging standard has no card. The draft recommends a card, which keeps the "never edited in place" check working.
5. Must the checks that run on another repository stay Python 3.6-safe, as check_structure is, or may they need the project interpreter? S1 keeps 3.6 syntax and asks the code roots by `--roots`.
6. Which commit order for S2 against the header rewrite of about four hundred modules: split by directory, one pull request each?
