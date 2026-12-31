---
schema: keel-doc/1
title: Pages from agent-kit
kind: doc
form: guide
layer: n/a
status: template
owner: TBD
tags: [agent-kit, playbooks, agents, pinning, guide]
summary: How to take a playbook from the public repository agent-kit at a version, what fails when a copy is edited, how to learn of a newer version, and how to send a correction back.
id: docs-guides-agent-kit
created: 2026-12-31
updated: 2026-12-31
visibility: internal
canonical: true
---

# Pages from agent-kit

`JuanSync7/agent-kit` is a public repository of playbooks, rules and standards for coding
agents. A project keeps copies of the ones it uses in `.agents/skills/`, each at one
version. A generated project starts with none.

## Take a page

```bash
make agent-kit ITEM=agent@1.1.0
make agent-kit ITEM=coding@1.2.0
make agent-kit ITEM=review@1.2.0
```

`coding` and `review` open pages of `agent`, so take the three together. The versions are
in agent-kit's README. Commit `.agents/` and `.agent-kit-lock.json` together. The table at
the top of the root `AGENTS.md` sends an agent to `coding` and `review`; add a row for any
other page you take, because an agent seldom opens a page no rule names.

## Keep it as released

`make check-agent-kit`, part of `make verify`, fails when a copied file was edited, lost or
added to, and when a copy has no row in the lock. It needs no network. Restore the file
with `git checkout -- .agents`, after looking at what you would lose.

## Take a newer version

`make agent-kit` with no `ITEM` asks agent-kit.

| Exit | Meaning |
|---|---|
| 0 | every copy is as released and current |
| 1 | a copy was changed, or its tag names another commit |
| 4 | a newer version is out: the line names it |
| 5 | agent-kit could not be reached, so nothing is known about newer versions |

Run `make agent-kit ITEM=<id>@<newer version>`, read the diff and commit it. A copy that was
edited is refused, never overwritten.

## Send a correction back

Open an issue on agent-kit that names the item, its version and the rule id. The pages are
generated for each release, so a change made here would be lost, and a pull request there is
read as an issue.

## The tool

`.agents/agent-kit-sync` is agent-kit's own program, unchanged. `scripts/agent_kit.py` holds
the commit it came from and its sha256, and refuses to run any other file. It needs Python
and git, and gets only the variables the child-environment allowlist passes.
