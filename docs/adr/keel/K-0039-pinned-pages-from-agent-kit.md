---
schema: keel-doc/1
title: "ADR-K-0039: keel pins three agent-kit pages, checks them offline, and every walk leaves out an unchanged copy"
kind: adr
layer: n/a
status: accepted
owner: TBD
tags: [adr, playbooks, agents, third-party, template]
summary: "keel pins the agent-kit items agent, coding and review in .agents/skills, copied and judged by agent-kit's own tool, which is kept in the tree with a checked sha256. make verify fails a copy that differs from its lock row, with no network; a pull request that changes one, and a weekly run, compares with agent-kit itself and warns of a newer version. Every walk of the source tree leaves out a copy that is as its row records. A generated project gets the tool, the two make targets and no page."
id: docs-adr-0039-pinned-pages-from-agent-kit
created: 2026-12-31
updated: 2027-01-02
visibility: internal
canonical: true
---

# ADR-K-0039: keel pins three agent-kit pages, checks them offline, and every walk leaves out an unchanged copy

**Status:** accepted 2027-01-02 by the maintainer. It answers the two points
[ADR-K-0032](K-0032-playbooks-come-from-agent-kit-not-the-vault.md) left open until
agent-kit had a release: the first pinned item, and which gates may skip one.

## Context

agent-kit released 1.0.0 on 2026-12-25. Its own tool copies an item at a tag, records
each file's sha256 in `.agent-kit-lock.json` and reports drift. keel cites rules by id,
such as R-CODE-12, and held none of their text. An agent opens a page when the root
rules name its path; a list of installed skills alone did not lead one there in a trial
on the owner's other repositories.

## Decision

- **Three items are pinned: `coding`, `review`, and `agent`, which both of them open.**
  They lie in `.agents/skills/<id>/`. The root `AGENTS.md` names the page for each kind of
  request and says which steps of a page do not apply here, and `tests/unit/scripts/test_agent_kit.py` fails when a page it
  names is not pinned here. keel's own rules win where the two differ.
- **agent-kit's tool is the only copier and the only lock reader.** It is kept as
  `.agents/agent-kit-sync`. `scripts/agent_kit.py` runs it only when its sha256 is the
  recorded one, and calls its functions for the offline check.
- **The gate compares the copies with the lock, offline.** `make check-agent-kit`, in
  `check-all`, fails a file that was edited, lost or added, a symbolic link at or under a
  copy, bytecode git tracks there, and a copy whose lock row is gone. It refuses a lock
  row it would not have written. It starts no process but git and needs no network.
  It trusts the lock: a copy and its row edited together pass it.
- **The comparison with agent-kit does not trust the lock.** It fetches agent-kit once,
  copies each pinned item again into an empty folder, and fails when the new lock row is
  not the row keel holds or agent-kit has no such version; one such item does not hide
  another. A newer version is a warning, and so is a source that is down or silent for
  300 seconds. `.github/workflows/pinned-pages.yml` runs it on each pull request that
  changed `.agents/`, the lock, the script, a module it imports or the workflow, and weekly.
  `make agent-kit` with no item does the same by hand.
- **Every walk of the source tree leaves out a copy that is as its lock row records.**
  `scripts/changed_cache.py` `left_out_trees`, the one reader ADR-K-0030 names, adds each
  such folder to the declared trees. A copy with any finding, a folder the lock does not
  name, and a row that points outside `.agents/skills/` are judged like any other file, so
  a file dropped in by hand is never hidden. ADR-K-0030 refuses a tree git tracks; this is
  the one exception, and its record is the lock. The shell gate and check_M list files from
  git and ask the same reader. The committed-secret gate and the secret scanner do not:
  they read the copies.
- **A generated project gets no page.** It gets the tool, the script and the two targets,
  and takes what it wants. `AGENTS.md` ships as keel has it: its table of
  pinned pages applies only when the lock exists, and a row only while the lock lists its
  id. It gives the exact path, so a reader has nothing to work out. The
  minimal project stays under its size limit.
- **Feedback is an issue on agent-kit.** It names the item, its version and the rule id.
  This amends ADR-K-0032, which said a correction "travels as a file" for the vault to
  review: agent-kit now has a release and an issue form, and an adopter has no vault. A
  page is never edited here, and the fix comes back as a release.
- **agent-kit's licence notices ship beside its tool**, in keel and in a project:
  `.agents/LICENSE` (MIT, the tool and the code) and `.agents/LICENSE-docs` (CC BY 4.0, the
  prose).

## Alternatives considered

- **Fetch the tool at each check.** The gate would need the network, and an outage would
  turn it red.
- **Skip `.agents/` by its name.** A file dropped in there by hand would escape every
  gate. ADR-K-0029 rejected a folder name for the same reason.
- **A skip in each gate that fails.** With all 31 items of agent-kit 1.0.0 pinned in a
  generated project, check_A, check_F, the shell gate and four gate tests failed, each on
  a different item. The next item would have found the next gate.
- **An `AGENTS.md` twin without that section.** `copier update` could not then carry the
  rules file a project edited under its old name: that step cannot render a twin that
  includes another file.
- **Pin the whole rule package.** It is 50 files, a third of them about posts and prose.
- **Ship the pages to every project.** A project may use other rules, and its size limit is near.

## Consequences

- agent-kit ships each item one version behind its source, so a new rule reaches keel
  after agent-kit's next release and a pin moved here.
- A new version of the tool is taken by hand: the file and both constants in one commit.
- `make agent-kit` runs third-party code with the child environment's allowlist. The
  code is reviewed when its hash changes, not sandboxed.
- A pull request can change the script, the modules it imports and the workflow that judge
  it. Such a diff runs the comparison, but as the pull request wrote it, so a person must
  read that diff.
- An unreachable source only warns. A page and its lock row edited together could so be
  merged during an outage, and the weekly run finds them.
