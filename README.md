---
schema: keel-doc/1
title: Project Keel
kind: readme
layer: n/a
status: template
owner: TBD
tags: [template, scaffold, project_keel]
summary: A generic, polyglot-aware, agent-friendly project skeleton that stays honest.
id: readme
created: 2026-06-17
updated: 2027-01-02
visibility: internal
canonical: true
---
# Project Keel

Project Keel is a generic project skeleton with a strict, documented structure
that is friendly to both humans and coding agents. It comes from the keel
template, which gives it three things. A structure gate:
`scripts/check_structure.py` runs checks A to Z, plus any checks the project
adds under `structure.project_checks`, on every commit and in `make verify`.
Agent-safety rails: every make target is labelled with its effect, a gate runner
refuses a target outside the labels it allows, and every child process starts
from an allowlisted environment. An update channel: `copier update` brings the
template's later fixes into the project.

Before a first commit, do the [Quickstart](#quickstart) and read **[Your first
change](CONTRIBUTING.md#your-first-change)**, one short section. Everything else here
is for the moment you need it.

## Who it is for

- **For** a team, with or without coding agents, that wants a Python backend
  whose layout, documents and make targets are checked by machine on every
  commit, and that will take the template's fixes as `copier update` delivers
  them.
- **Not for** a project with no Python, or one that cannot keep a fixed
  top-level layout; [the limits guide](docs/guides/limits-and-troubleshooting.md)
  says what adopting costs.

## What keel is not

- **Not a sandbox.** The child-process allowlist and the effect labels are
  defence in depth: a child still runs as your user
  ([ADR-K-0012](docs/adr/keel/K-0012-child-process-environment-allowlist.md),
  [ADR-K-0011](docs/adr/keel/K-0011-make-target-effect-labels.md)).
- **Not code review.** A green gate says the structure, the documents and the
  tests hold; it does not say the change is right.
- **Not a host.** keel generates and checks a repository; it does not deploy or
  run your service.
- **Not a requirements tracker.** Which requirement is met right now belongs
  in a companion ledger system; keel holds the code and the documents.

## Prerequisites

- GNU make, bash and git, on Linux or macOS (`Makefile`).
- A bare `python3` on the path: pre-commit runs the gate with it
  (`.pre-commit-config.yaml`).
- The project interpreter, at the version `pyproject.toml` `requires-python`
  sets.
- Node 24 (`toolchain.node_major` in `config/project.json`), for a frontend
  app; `make setup` installs its packages.
- copier, at the version floor
  [generate-and-upgrade.md](docs/guides/generate-and-upgrade.md) states, to
  generate or update a project.
- shellcheck, shfmt and bats, the tools `config/project.json` `shell.linter`,
  `shell.formatter` and `shell.test_runner` name, once the project has a shell
  script and `shell.enabled` is `true`; keel installs none of them
  ([shell-style.md](docs/guides/shell-style.md)).

## Quickstart

```bash
pipx install copier
copier copy --trust --vcs-ref HEAD gh:JuanSync7/project-keel my-project
cd my-project
git init && git add -A && git commit -q -m "chore: generate project"   # the hooks, the history scan and the subject gate need a commit
make setup                            # everything this machine needs; safe to run again
make verify                           # every gate: checks, secret scan, lint, types, tests, frontend tests
```

`make setup` creates `.venv`, installs the packages `pyproject.toml` declares for
the gate, both commit hooks and the pinned secret scanner, and
with a frontend app its packages and the browser its journey drives. It installs only what is missing,
never overwrites a file or a `.venv`, never commits for you, and ends with
`make doctor`, which prints one line per item, each problem with the command
that fixes it. Run `make doctor` alone whenever a machine is in doubt: it
installs nothing. [The same steps by
hand](docs/guides/generate-and-upgrade.md#set-up-a-machine-by-hand) are in the
generate guide.

The command takes keel's current `main` (`--vcs-ref HEAD`), because the newest
release, v0.3.0, does not have `make setup`; until the next release, give
`copier update` the same flag. With no `--vcs-ref`, copier resolves the **newest
tag**. Pin one with `--vcs-ref v0.3.0` when you need two projects generated from
the same keel. copier accepts any git URL or absolute local path in
place of `gh:JuanSync7/project-keel`; a relative path cannot be updated.

In a checkout of keel, `make setup` also installs the `template` extra, because
`make new` and the template's own copier tests run copier from the venv:

```bash
make setup
make new DEST=../my-project           # the same generation, against the checkout
```

[generate-and-upgrade.md](docs/guides/generate-and-upgrade.md) says what
`make new` records and when it refuses.

In a template fix or review round, run `make test-fast` before `make test-ship`,
then the full `make verify`.
The fast tier runs the collected Python suite minus the configured renderer
modules on `tests.workers` workers; [dev-loops.md](docs/guides/dev-loops.md)
describes the ladder.
Generated projects declare an empty ship set, so both tier targets refuse it;
use `make test` there.

If your system `python3` predates `pyproject.toml` `requires-python`, `make setup`
stops and names the floor: run it as `make setup PY=python3.11`, or with any
newer interpreter. That interpreter builds `.venv`, and `Makefile` `PY` picks
`.venv/bin/python` up from then on.

### On a new machine

A clone or a copy on another machine carries none of the per-machine state, so
run this there first:

```bash
make setup
```

A copied `.venv` names its old machine's interpreter by absolute path. When it
cannot run here, `make setup` leaves it and names the command that rebuilds it.

## Top-level layout

```
.
├── src/            # all production source
│   ├── frontend/   #   UI / client (TS/JS-leaning)
│   ├── backend/    #   server / domain / services (Python-leaning)
│   ├── shared/     #   FE<->BE data contract (DTOs/enums/error codes)
│   └── app/        #   OPTIONAL composition root (single-process apps only)
├── tests/          # unit (mirrors src/) + integration/e2e/smoke (by scenario)
├── test-docs/      # test plans, generated requirement coverage, test strategy
├── docs/           # architecture / specs / design / guides / reference / adr
├── agents/         # autonomous/LLM agents
├── mcp/            # Model Context Protocol servers (tool gateways)
├── api/            # transports: REST/OpenAPI (FastAPI), gRPC, nginx edge
├── wiki/           # generated knowledge/index site (read by mcp/ and agents/)
├── scripts/        # dev + CI automation (deterministic checks, corpus jobs)
├── config/         # configuration (committed defaults + examples)
├── demo/           # runnable demos / examples
├── containers/     # Dockerfiles, compose, image build context
├── evals/          # eval harness and suites; `make verify` replays them
├── changelog.d/    # keel only: unreleased changelog entries, one file each
├── ops/            # deploy, IaC, runbooks, observability
├── models/         # model backends the agents/app run on (adapters + registry)
├── runtimes/       # agent control flow: a neutral Plan, engines as adapters
├── .github/        # CI definitions (workflows)
├── .agents/        # pages pinned from agent-kit, and the tool that copies them
├── .claude/        # agent config shared with the team (settings, skills)
├── pyproject.toml  # Python src-layout packaging + tool config
├── Makefile        # task runner (test, lint, fmt, run, ...)
└── CONVENTIONS.md  # frontmatter schema + taxonomy (reference)
```

## The three load-bearing conventions

1. **`__init__.py` is the API.** Nothing leaves a package except through
   its `__init__.py` (`__all__`). Private modules are `_underscore`d.
   (TS analog: an `index.ts` barrel; Rust: `pub` in `mod.rs`.)
2. **Every top-level dir is declared and labeled.** `README.md` + `AGENTS.md` with YAML
   frontmatter (`kind`, `layer`, `status`, `public_api`, `tags`) so
   files sort and route mechanically. `CLAUDE.md` holds the one-line pointer.
3. **Tests mirror only where it helps.** `tests/unit/` mirrors `src/`
   1:1; integration/e2e/smoke are organized by scenario.

## Making it yours

Select optional surfaces through `copier update` and its `optional_surfaces`
question so the recorded selection governs later updates.
`copier update --trust --data showcase=false` removes the showcase.
Decline `containers` there to remove template-owned container files and their
documentation rows; project files and their directory labels stay. When the
directory stays, restore its line in the layout tree above and its rows in
`docs/README.md`: the update removes both.
Add your own routes and startup code in `api/rest_fastapi/project_api.py`, which
`app.py` mounts and no update touches
([how](api/rest_fastapi/README.md#your-own-routes-and-startup)).
Replacing the example, `src/backend/example_feature/`, also touches
`src/backend/__init__.py`, `src/app/__main__.py`, `demo/run_demo.py`,
`api/grpc/server.py`, the `/things` route in `api/rest_fastapi/app.py` with its
`schemas.py`, `docs/specs/example-feature.md` with its link in `docs/README.md`,
and the tests that name them: `tests/unit/backend/test_example_feature.py`,
`tests/unit/api/test_rest_app.py` and `tests/e2e/test_rest_over_socket.py`.

Keep `models/` even if you call no model: `agents/`, `evals/`, `mcp/` and
`scripts/` import it, so without it `make typecheck` and the tests fail.
Before you remove another directory, search the code for imports of it. Then drop
its README from `config/project.json` `rosters.readmes` if it is listed there,
and run `make verify`: `make check` names each document that still links into the
directory, by file and line. Project
generation is `copier`-based (see [ADR-K-0004](docs/adr/keel/K-0004-project-templating-copier.md)).

## Updating

From inside the project, with your work committed, pull the template's changes:

```bash
copier update --trust    # re-runs the Q&A with your recorded answers as defaults
```

An update removes what you declined, restamps the documents it changed, and
stops on a conflict it cannot settle.
[generate-and-upgrade.md](docs/guides/generate-and-upgrade.md) lists each step
it runs, with its exit codes and how to recover, and says how to preview an
update with `make audit-project` first.

## Showcase demo (synced docs site)

A minimalist docs/wiki site presents this template as a product and
renders **live from the backend** — overview, features, the
deterministic-check catalogue, and a browsable index of every
doc/module/script:

```bash
make site-data   # build the wiki corpus the site reads
make run-api     # FastAPI on transports.rest.port (default 8000)
make run-web     # the dev server of the first app under src/frontend (it prints its URL)
```

See [`docs/guides/showcase-site.md`](docs/guides/showcase-site.md).

## Where to read next

- [docs/README.md](docs/README.md) says how the documentation is organised.
- [The guide index](docs/guides/README.md) lists every guide and who it is for.
- [CONTRIBUTING.md](CONTRIBUTING.md) is the steps for one change, and how a
  release is cut.
- [AGENTS.md](AGENTS.md) is the rules every coding agent here follows.
- [Generate and upgrade](docs/guides/generate-and-upgrade.md) covers
  generation, adoption and `copier update`.
- [Limits and troubleshooting](docs/guides/limits-and-troubleshooting.md) says
  where keel stops, every waiver and every exit code.
- [CONVENTIONS.md](CONVENTIONS.md) defines the labels and the taxonomy.
- [Settings reference](docs/reference/settings.md), which lists every setting
  with its default.
- [Feature catalogue](docs/reference/features.md), which lists every feature
  with its limits.
