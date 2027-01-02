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
updated: 2027-01-02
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
in agent-kit's README. Commit `.agents/` and `.agent-kit-lock.json` together.

The root `AGENTS.md` has a table that sends a reader to `coding` and `review` once the lock
lists them. A page nobody is
sent to is seldom opened, so for each other page you take add a row there: the request in
plain words, the id, and the exact path, such as
`| write a unit test | unit_test | .agents/skills/unit_test/SKILL.md |`.

## Read a page in this repository

The pages are written for a harness this repository does not have, so read them this way:

- The request is the packet, the node contract and the goal; your final message is the
  hand-over. Write no `work/` folder and no `handover.json`, `findings.json`,
  `reads.json` or `question.md`: `make check` refuses the folder. Put the findings,
  what you read and what you did not verify in the message, and ask a question there.
- Run no page's `checks/run_all.py`: the harness makes its inputs. The smallest
  sufficient `make` target is the loop. `make verify` is the gate, and its own exit
  status is the gate record.
- End a program through `scripts/exit_codes.py`, not the page's `kernel/exits.py`.
- Review a change even when its author is a model of your own family, and say so in the
  message.
- The root `AGENTS.md` wins where a page differs from it. Never edit a copy.

## Keep it as released

`make check-agent-kit`, part of `make verify`, fails when a copied file was edited, lost or
added to, when a symbolic link stands at or under a copy, and when a copy has no row in the
lock. It needs no network. Restore with `git checkout -- .agents .agent-kit-lock.json`,
after looking at what you would lose, and remove a file that was added. Bytecode in a
`__pycache__` folder, which running a page's script leaves, is not a finding. Bytecode
git tracks is one, and so is any where git does not answer: remove it.

It compares the copies with the lock, and both are files of your repository. A copy and a
lock row edited together pass it. `make agent-kit` with no `ITEM` does not trust the lock:
it copies each item again from agent-kit and compares. Run that in your own pull request
checks when `.agents/` or the lock changed, and fail on each status but 0, 4 and 5; keel
does.

While a copy is as the lock records, no other gate about how this repository writes its
own files reads it: `scripts/changed_cache.py` `left_out_trees` leaves its folder out. The
committed-secret gate and the secret scanner read it like any other file. ruff leaves out
all of `.agents/`, edited or not, by `extend-exclude` in `pyproject.toml`, so its commit
hook rewrites neither a copy nor agent-kit's own program.

## Take a newer version

`make agent-kit` with no `ITEM` prints one of these, and `scripts/agent_kit.py` ends with
the status beside it. `make` itself exits 2 for each status that is not 0 and prints the
number as `Error <n>`; a script that needs the number runs `python3 scripts/agent_kit.py`.

| Status of the script | Meaning |
|---|---|
| 0 | every copy is the released one and current, or no page is pinned |
| 1 | a copy or its lock row is not what agent-kit released, or agent-kit has no such version |
| 2 | the lock is not one the script wrote, or a file or git cannot be used |
| 4 | a newer version is out: the line names it |
| 5 | agent-kit could not be fetched, so nothing was compared |

Run `make agent-kit ITEM=<id>@<newer version>`, read the diff and commit it. A copy that was
edited is refused, never overwritten.

## Send a correction back

Open an issue on agent-kit that names the item, its version and the rule id. The pages are
generated for each release, so a change made here would be lost, and a pull request there is
read as an issue.

## Licences

agent-kit's notices are beside its tool and cover the copies: `.agents/LICENSE` (MIT) for
the tool and every file whose name does not end in `.md`, and `.agents/LICENSE-docs`
(CC BY 4.0) for each file that ends in `.md`. Keep both with the files.

## The tool

`.agents/agent-kit-sync` is agent-kit's own program, unchanged. `scripts/agent_kit.py` holds
the commit it came from and its sha256, and refuses to run any other file. It needs Python
and git, and gets only the variables the child-environment allowlist passes.
