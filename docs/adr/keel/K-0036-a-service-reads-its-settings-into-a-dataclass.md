---
schema: keel-doc/1
title: "ADR-K-0036: a service reads its settings into a dataclass"
kind: adr
layer: n/a
status: accepted
owner: TBD
tags: [adr, settings, secrets, environment, startup]
summary: "A project's own service declares its settings and secrets as the fields of one dataclass. backend.util.read_settings fills it from the environment, one variable for each field, and names every missing or wrong variable at once without a value. The default is in the field, so no settings file is parsed. scripts/config_loader.py stays the reader of keel's own keys."
id: docs-adr-0036-a-service-reads-its-settings-into-a-dataclass
created: 2026-12-29
updated: 2026-12-31
visibility: internal
canonical: true
---

# ADR-K-0036: a service reads its settings into a dataclass

**Status:** accepted 2026-12-31 by the maintainer. It edits no other ADR: it says where the scope of
[ADR-K-0022](K-0022-one-config-loader.md) ends.

## Context

A service needs settings and secrets, and keel shipped no reader for them. CONVENTIONS §8
told a project to write its own over TOML files in `config/`. `AGENTS.md` sent every
declared variable through `scripts/config_loader.py`, a file the template updates. A trial
project wrote 74 lines, then edited that loader for one secret.

## Decision

- **The owner of a value decides its reader.** CONVENTIONS §8 states the rule, and every
  other document points there.
- **One dataclass is the table.** A field holds the name, the type and the default. The
  types are `str`, `int`, `float`, `bool` and `Secret`. A field with no default is required.
- **One source, the environment.** A field's variable is its upper-case name. An unset or
  blank variable takes the default.
- **Every fault at once, and no value in any of them.** `SettingsError` names each variable,
  and each field that cannot be read.
  A `Secret` shows its value only through `reveal()`.
- **A refused setting is exit 14, by choice.** `serve.py` reads the classes `project_api.py`
  lists in `required_settings` before the server starts. A list, because deciding by a class
  name stopped a project whose `Settings` was another library's.
  `scripts/run_app.py` turns a `SettingsError` into the same exit.
- **It lives in `backend.util`**, below the app and every transport. `src/` cannot import
  `scripts/`, and a client-server project deletes `src/app`.

## Alternatives considered

- **TOML files in `config/`.** Rejected: `tomllib` needs Python 3.11 and a project may
  declare 3.10. A default in a file is also a second place beside the field's type. The
  three example TOMLs, which no code read, are removed.
- **A second reader over JSON.** Rejected: it adds a path, a merge order and a second kind of
  fault, for values a variable already carries.
- **Rows in `scripts/config_loader.py`.** Rejected: a project would edit a file the template
  updates.
- **A third-party settings library.** Rejected: the standard library covers it in about 100
  lines.

## Consequences

- A setting with a structure, such as a list, is parsed by the service from a `str`.
- A misspelled variable of an optional setting is ignored: nothing separates it from a
  variable of another program. A field named as a common variable, such as `path` or
  `home`, reads that variable.
- A server started without `serve.py` stops on the same `SettingsError`, with that
  server's own exit status.
