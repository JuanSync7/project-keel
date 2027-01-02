---
schema: keel-doc/1
title: Root agent rules
kind: rules
layer: n/a
status: template
owner: TBD
summary: Global rules for any agent working in this repo.
id: agent
created: 2026-06-17
updated: 2027-01-02
visibility: internal
canonical: true
---
# Agent rules — repo root

This is the one rules file for every agent tool: `CLAUDE.md` beside it holds only
`@AGENTS.md`. Edit `AGENTS.md`, never `CLAUDE.md`. A directory's own `AGENTS.md`
adds rules for that directory and wins where it is more specific.

Before a first change, read no other document, except a page the next section pins.
Open a page below when its row applies, and of `CONVENTIONS.md` only the section (§) a row or a message cites. A
gate that refuses a change names the file and the fix.

## Open the pinned page for the work first
This applies when `.agent-kit-lock.json` exists; without it, no page is pinned, so go to
"Every change". Before the first edit or review, a small one too, find the row that
matches the request, open its page and follow it as
`docs/guides/agent-kit.md` ("Read a page in this repository") says. A row counts
only while the lock lists its id. This file wins where they differ.

| The request is to | Id | Open first |
|---|---|---|
| write or change code | `coding` | `.agents/skills/coding/SKILL.md` |
| review a change | `review` | `.agents/skills/review/SKILL.md` |

## Every change
- **Test first.** The test of `src/<pkg>/<mod>.py` is
  `tests/unit/<pkg>/test_<mod>.py`, and of `_<mod>.py` the same. Write that file yourself: `make new-test` makes
  it for a person. See it fail for the right reason, make the smallest change that passes, then
  refactor. A public symbol with no test is unfinished.
- **Write Python to the house pattern.** A module, a test too, opens with a
  docstring of a `title:` and a one-line `summary:` (check_O). Readability and
  loud failure come before speed. A docstring says what; a comment gives a reason
  or a measurement, never what the code says.
- **Import a package's public names from the package**, never from a `_*` module
  (check_D). A new public name is re-exported in `__init__.py` and listed in
  `__all__`.
- **Solve the class of inputs, not the example.** Name the general rule before you
  special-case. Never put a test's or an eval's expected value in `src/` logic;
  real data goes in a `*_data.py` registry (§18).
- **Stay vendor-neutral.** Name the neutral concept first. No provider or tool name
  goes in a doer; it goes in a thin adapter, and provider choice stays behind
  `models/` (§7).
- **Keep the layers.** `api/`, `mcp/`, `scripts/`, `app/`, hooks and schedules are
  thin and hold no business logic; that is in `src/` (§2, §7).
- **Keep `config/project.json` true** when a fact it states changes (§15).
- **Commit** as `<type>(<scope>): <what>`; the scope is optional.
- **Let the gate decide "done".** A step is finished when `make verify`, or the
  smallest sufficient `make` target, exits 0, never on your own report.

## Open the page when you
| When you | Open |
|---|---|
| write Python beyond a small function, or a failure path | `docs/guides/python-style.md` |
| write or change a document | `docs/guides/doc-style.md` |
| write a shell script | `docs/guides/shell-style.md` |
| add a package, or an import between packages | §3 |
| add a directory at the root or under `agents/` | §2 |
| write code that writes into the tree | `docs/guides/idempotency.md` |
| make a file from other files | `docs/guides/deterministic-checks.md`, "Derived files rebuild themselves" |
| add or change a make target | §7, "Make targets declare their effect" |
| start a child process | §7, "Child processes get an allowlisted environment" |
| end a program | `docs/guides/python-style.md` §3; shell, `docs/guides/shell-style.md` §4 |
| read or add a setting or a secret | §8 |
| add a route, a page or an endpoint, or write a requirement | §17, `docs/specs/README.md` |
| fix a reported bug | [the bug-report path](docs/guides/generic-solution.md#from-a-bug-report-to-a-class-fix); review alone holds its search, scope and repair |
| plan work of more than one edit | `docs/guides/dev-loops.md` |
| name a campaign or a slice, or deliver one | §20 |
| work in a template checkout: each fix or review round, a documents-only one too | `make test-fast`, then `make test-ship`, before `make verify` (`docs/guides/dev-loops.md`) |

## Work of more than one edit
- Write the plan and its done-condition down first. Slice it vertically: each slice
  is one capability through the layers, verifiable alone.
- Each pass does one slice, runs `make verify` and commits. Find what is left from
  the repository each pass, and search before assuming something is unbuilt. Give
  heavy reading to a subagent.
- Stop at the done-condition or the pass cap (5 if the task gives none), and report
  what is done and what remains.

## Never
- Run a `[tree]`, `[cost]` (it spends money) or `[write]` make target unattended, or
  label a target narrower than what it does. An agent or a loop runs a gate through
  `scripts/run_make_target.py`, which refuses a label outside
  `make_targets.gate_effects` and fails a run that changed the tree.
- Hand a child process `os.environ`, or spawn with `os.system` or `os.popen`
  (check_X).
- End a program other than through `scripts/exit_codes.py` or
  `scripts/exit_codes.sh`. In a generated project, code under `src/` ends its entry
  block with `sys.exit(main())`.
- Read `config/project.json`, `config/practices.json` or a variable they declare
  outside `scripts/config_loader.py`, or bury a default in the code that reads it.
- Commit a secret. `config/` holds defaults and `*.example.*` only.
- Ask a person to rebuild a stale derived file: the gate and `git commit` rebuild it.
