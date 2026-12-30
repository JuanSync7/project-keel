---
schema: keel-doc/1
title: containers — agent rules
kind: rules
layer: n/a
status: template
owner: TBD
summary: Local agent rules inside containers/.
id: containers-agent
created: 2026-06-17
updated: 2026-12-30
visibility: internal
canonical: true
---

# Agent rules — `containers/`

These rules are **local and authoritative** for this directory. They inherit from the root `AGENTS.md` and `CONVENTIONS.md`; where they conflict, the more specific (this) file wins.

## Rules

- An image installs the project's packages from `pyproject.toml` and copies whole
  folders; `.dockerignore` at the root lists what may enter. Pass a secret when the
  container starts, never as an `ARG`, an `ENV` or a copied file.
- Pin base images; keep build context small.
