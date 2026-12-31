---
schema: keel-doc/1
title: "ADR-K-0039: keel pins three agent-kit pages, checks them offline, and three style gates skip what the lock records"
kind: adr
layer: n/a
status: proposed
owner: TBD
tags: [adr, playbooks, agents, third-party, template]
summary: "keel pins the agent-kit items agent, coding and review in .agents/skills, copied and judged by agent-kit's own tool, which is kept in the tree with a checked sha256. make verify fails an edited copy with no network; the weekly canary warns of a newer version. Three gates about style skip a file the lock records. A generated project gets the tool, the two make targets and no page."
id: docs-adr-0039-pinned-pages-from-agent-kit
created: 2026-12-31
updated: 2026-12-31
visibility: internal
canonical: true
---

# ADR-K-0039: keel pins three agent-kit pages, checks them offline, and three style gates skip what the lock records

**Status:** proposed 2026-12-31. It answers the two points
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
  They lie in `.agents/skills/<id>/`. A table in the root `AGENTS.md` names the page for
  each kind of request, and `tests/unit/scripts/test_agent_kit.py` fails a named page
  that is not pinned. keel's own rules win where the two differ.
- **agent-kit's tool is the only copier and the only lock reader.** It is kept as
  `.agents/agent-kit-sync`. `scripts/agent_kit.py` runs it only when its sha256 is the
  recorded one, and calls its functions for the offline check.
- **The gate judges the copies and nothing else.** `make check-agent-kit`, in
  `check-all`, fails a file that was edited, lost or added, and a copy whose lock row is
  gone. It starts no process and needs no network.
- **News is a warning.** `make agent-kit` with no item asks for newer versions. The
  weekly canary does the same: a newer version or an unreachable source is a warning, a
  changed copy or a moved tag is a failure.
- **Three gates skip a file the lock records.** The exit gate, the import-layer gate and
  the swallowed-error gate say how keel writes its own code, and nobody may edit a copy to
  meet them. They read `tests/source_tree.py` `own_python_files`, which leaves out exactly
  the paths `scripts/agent_kit.py` `pinned_files` takes from the lock. A file the lock
  does not record is judged, in the same folder too; a row that points outside
  `.agents/skills/` excuses nothing; a damaged lock or tool excuses nothing. These were
  the three that failed when every gate test ran with the copies in place. The gates that look
  for harm, such as the committed-secret gate, read the copies like any other file.
- **A generated project gets no page.** It gets the tool, the script and the two targets,
  and takes what it wants. The minimal project stays under its size limit.
- **Feedback is an issue on agent-kit** that names the item and its version. A page is
  never edited here, and the fix comes back as a release.

## Alternatives considered

- **Fetch the tool at each check.** The gate would need the network, and an outage would
  turn it red.
- **Skip `.agents/` by its name.** A file dropped in there by hand would escape the three
  gates. ADR-K-0029 rejected a folder name for the same reason.
- **Pin the whole rule package.** It is 50 files, a third of them about posts and prose.
- **Ship the pages to every project.** 33 files for a reader who may use other rules.

## Consequences

- agent-kit ships each item one version behind its source, so a new rule reaches keel
  after agent-kit's next release and a pin moved here.
- A new version of the tool is taken by hand: the file and both constants in one commit.
- `make agent-kit` runs third-party code with the child environment's allowlist. The
  code is reviewed when its hash changes, not sandboxed.
