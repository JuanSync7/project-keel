---
schema: keel-doc/1
title: Contributing
kind: doc
form: guide
layer: n/a
status: template
owner: TBD
summary: How to add code/tests/docs without breaking the structure.
id: contributing
created: 2026-06-17
updated: 2027-01-02
visibility: internal
canonical: true
---
# Contributing

## Your first change

This section is all you need to read before a first commit, after `make setup`. A
refused commit names the file and prints the line to add.

1. Create the test first, failing: `make new-test SOURCE=src/backend/tally.py`
   writes `tests/unit/backend/test_tally.py`, or write the file yourself, as an agent
   does. Put what the code should do in it:

   ```python
   """
   title: Tally tests
   summary: Checks that a text's words are counted.
   """

   from backend.tally import count_words


   def test_count_words_ignores_extra_spaces():
       assert count_words(" two  words ") == 2
   ```

2. Write `src/backend/tally.py`. Each module, a test too, opens with a `title:` and
   a `summary:` of one line each:

   ```python
   """
   title: Tally
   summary: Counts the words of a text.
   """


   def count_words(text: str) -> int:
       """Return the number of words in *text*."""
       return len(text.split())
   ```

3. Commit with the subject `<type>: <what>`, such as `feat: count words`. A refusal
   lists the types.
4. Run `make verify` before you push. Done means it exits 0. With a frontend app it
   needs the Node version `toolchain.node_major` in `config/project.json` sets
   ([Prerequisites](README.md#prerequisites)).

## When a change is more than that

Read a row when it is what you are doing. A `§` is a section of `CONVENTIONS.md`:
open that section, not the whole file.

| When you | Do |
|---|---|
| add a package | Make a directory under `src/backend/`. Its `__init__.py` opens with the same docstring, imports each public name from a private module (`from ._count import count_words`) and lists it in `__all__`. Give each exported name its own docstring (§3). |
| add a top-level directory | Declare it in `config/project.json` `structure.extra_toplevel`, and add a `README.md`, an `AGENTS.md` and the one-line `CLAUDE.md`. A directory directly under `agents/` needs the same files (§2). |
| add behavior across components | Add a `tests/integration` or `tests/e2e` scenario and, if a user sees it, a plan entry in `test-docs/` (§17). |
| make a failing case pass | Fix the general rule, never the case: no expected output goes in `src/` (§18). `make advise` flags a literal that is both a test's expected value and in `src/`, and fails nothing. Genuine data goes in a `*_data.py` registry; mark an intended literal `# generic-ok: <reason>`. `docs/guides/generic-solution.md` shows how. |
| write more than a small function | Read `docs/guides/python-style.md`. |
| write a document | Read `docs/guides/doc-style.md`. |
| plan work of several commits | Read `docs/guides/dev-loops.md`. |
| add a setting or a feature to keel itself | Add its row to `docs/reference/settings.md` or `docs/reference/features.md` in the same change. A setting is a JSON key, copier question, make variable, environment variable or command-line flag. A feature is a check letter, make target, checker script, copier job, gate test, scripts module another module imports, agent, MCP server, model or runtime adapter, workflow or skill; its row states its limits. `tests/integration/test_reference_drift.py` fails until the row is there. Of what it adds, a generated project owes a row only for a key in `config/project.json` or a variable with a `KEYS` row (§8, "To add a key"). |

When a merge conflicts only on a document's `updated:` date,
`python3 scripts/jobs/resolve_stamp_conflicts.py` keeps the later one and names
each one it leaves to you.

When a gate refuses you, `docs/guides/limits-and-troubleshooting.md` lists every
waiver, every exit code the gate's scripts return and the common fixes; when you
generate, adopt or update a project, `docs/guides/generate-and-upgrade.md` lists
each step `copier update` runs and how to recover from it.

## Release

A release follows [ADR-K-0016](docs/adr/keel/K-0016-release-order-tag-before-verify.md),
which replaces the order in decision 4 of
[ADR-K-0009](docs/adr/keel/K-0009-release-identity-and-the-tag-ordering-rule.md).
`tests/integration/test_release_identity.py` fails `make verify` while a dated
version heading in `docs/internals/CHANGELOG.md` has no matching tag, so the tag comes first:

1. In keel, run `python3 scripts/assemble_fragments.py --release <version> --date <YYYY-MM-DD>`
   to rotate the entry files into `## [<version>] — <YYYY-MM-DD>`, open an empty
   `[Unreleased]`, and delete the consumed entries. A generated project edits its
   own changelog by hand; check_Q holds its headings to the
   [configured grammar](docs/guides/deterministic-checks.md#the-checks).
   Update every version checkout line and commit the changelog and entry deletions together.
   ADR-K-0016 lists those lines for the keel template itself. In keel, also
   drop `--vcs-ref HEAD` from the `copier copy` commands of `README.md`, the
   generate guide and their `.jinja` twins:
   `tests/integration/test_canary_wiring.py` fails them once the new tag exists.
   Every mode refuses an entry whose complete line run appears in the newest
   dated section, naming every matching file and the released version.
   If that refusal appears after an interrupted release, delete the listed
   entry files: their text is already released. Then rerun the assembly.
2. Tag that commit locally: `git tag -a v<version> -m "v<version>"`.
3. Run `make verify`.
4. In the keel template, run `make canary` too, through
   `python3 scripts/launch.py -- make canary`, which sends it to the farm
   `config/project.json` `launcher.farm.adapter` names and sizes the job from
   its `launcher.long_scripts` entry: it renders each
   `canary.answer_sets` set fresh and as an update from the release before
   this tag, and runs that project's `make verify`. A generated project's
   `make canary` is a stub that exits 2, so a project skips this step.
5. On green, push both together: `git push --atomic origin main v<version>`.
6. On red, `git tag -d v<version>`, fix, commit, and go back to step 2.
