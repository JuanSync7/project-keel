---
schema: keel-doc/1
title: CMP-32 — the event agent in the current format, and what issue 40 still asks for
kind: design
layer: n/a
status: draft
owner: TBD
tags: [plan, template, downstream, agents, playbooks, convergence]
summary: The slices, scope cuts and open questions for CMP-32, the campaign issue 40 asks for.
id: docs-internals-campaigns-cmp-32
created: 2027-01-02
updated: 2027-01-02
visibility: internal
canonical: true
---

## CMP-32 — the event agent in the current format, and what issue 40 still asks for

Issue #40 asks for one `keel` agent on top that routes work to playbooks, a review playbook, the existing agents moved under it, and the event agent brought to the current format or retired.
The issue predates two records: playbooks come from the public repository `agent-kit` and not from the vault (ADR-K-0032, accepted), and keel pins pages for its own work and ships none to a generated project, which takes the pages it wants (ADR-K-0039, accepted).
This campaign builds the one part that neither record touches, the event agent (queue row 211).
Every other part is a question for the owner, and this record gives a recommendation for each.
The cap is two slices, one pass each and three review fix rounds each under CONVENTIONS §17.
Stop at the done-condition, or at the cap.
Will not do in CMP-32: change the words any agent sends to a model, edit a pinned page under `.agents/skills/`, write to the vault or to `agent-kit`, or delete an agent.

| Slice | Gap | Status |
|-------|-----|--------|
| CMP-32.S1 | `agents/triage/` keeps its prompt in Python, has no `prompt.md` or `tools.md`, and returns a bare `str`, so a caller cannot tell a dry run's prompt from a model's answer except by a text prefix. The prompt moves to `prompt.md` with every byte it sends unchanged, `tools.md` states that the agent has no tools, and `triage()` returns a frozen result that says which of the two its text is. | implemented — the agent returns `Triage` and holds every §13 file |
| CMP-32.S2 | CONVENTIONS §13 lists the files an agent directory must hold, and no gate requires `prompt.md`, `tools.md` or `__init__.py`. `agents/triage/` lacked two of them without a finding. A check fails an agent directory that lacks one. | proposed, waits on the owner |

### What becomes of each part of issue 40

| Part of the issue | What is there now | Recommendation |
|---|---|---|
| A `keel` agent that holds the standing rules and routes work | `AGENTS.md` holds the standing rules, and its table sends a code change to the pinned `coding` page and a review to the pinned `review` page. | Count it as met for coding and review. The table does not choose among the other four agents, and each of those is started by its own command. A new agent is worth its cost only for a new permission boundary, data silo, owner or audience, and this one has none of them. |
| A `keel review` playbook | The pinned `review` page ranks findings with their evidence. Keel's scripted checks run in `make verify`. Nothing runs the two as one command. | Use the pinned page. If one command is wanted, it is a separate campaign, because it needs a model budget and recorded evals of its own. |
| The four other agents move under the `keel` agent | Each has its own entry point, recorded evals and tool manifest, and each works. | Leave them. A move rewrites four working agents and changes nothing a user can do. |
| The event agent is brought up to date or retired | One fixed prompt with no trigger wired to it. | S1 brings it up to date. Retiring it stays possible afterwards. |
| The playbooks are written in the vault and synced | ADR-K-0032 names `agent-kit` as the one source. | Count it as superseded. |

### Done-condition

A slice is done when its landing verify is green.
The campaign is done when `agents/triage/` holds every file CONVENTIONS §13 lists and returns a typed result, and the owner has ruled on each open question below.
The issue's own done-condition needs new wording. It asks for the review in a generated project, which has it only after it pins the `review` page itself (ADR-K-0039), and for a row in the vault's register, which no keel change can write.

### S1 as planned

- `agents/triage/prompt.md` holds exactly the text that `agents/triage/_brain.py` holds in `_PROMPT`, with one `{payload}` slot. The brain refuses a prompt file whose slot is missing or repeated, because filling it would otherwise drop the payload without a word.
- The payload is put in by position and is never read as a format string, so a payload with braces reaches the model as it was given.
- The proof that no byte changed is `test_recorded_prompt_bytes_are_preserved` in `tests/unit/agents/test_triage.py`, which spells the prompt out, and the recorded `prompt_sha256` values in `evals/datasets/example.jsonl`, which `make eval` compares with the code. Neither is edited in this slice.
- `triage()` returns `Triage`, a frozen dataclass with `text` and `dry_run`. In a dry run `text` is the prompt alone, as it is in `wiki_navigator`'s `Answer`, and `scripts/hooks/on_stop_triage.py` adds the `[dry-run]` line, so what the hook prints is unchanged.
- `evals/_doers.py` hands the scorers `.text`, because a doer returns a `str`; the recorded cases stay as they are. The hook's tests stub `triage`, so their stubs return a `Triage`.
- `Triage` is public, so `agents/triage/__init__.py` exports it, and every page that calls the agent the bare-`str` exception changes with the code: CONVENTIONS §13, the agent roster, the agent contract and the agent's own pages. `docs/README.md` and its Jinja twin link the two new files.
- The reply is not split into its three lines. A model may answer in another shape, and refusing that answer would lose text a person can still read.
- A caller outside keel that uses the returned `str` must read `.text`. The changelog entry says so under the changed section.

### Decisions the record leaves to the owner

- S2 adds a gate that an adopting project also runs. An adopter with an incomplete agent would go red on update, so the check needs the expiring tier or a template-only scope. The recommendation is the expiring tier.

### Scope cuts

- No command that runs the scripted checks and a model review together.
- No change to the evals of any agent, and no new recorded case.
- No trigger is wired to the event agent.

### Open questions for the owner

1. Does the table in `AGENTS.md` count as the `keel` agent of issue #40? The recommendation is yes.
2. Is the pinned `review` page enough, or is one `keel review` command wanted? The recommendation is the page.
3. Do the other four agents stay where they are? The recommendation is yes.
4. Is the event agent kept once it is in the current format, or retired? The recommendation is to keep it, as the smallest example of an agent.
5. Is S2 wanted, and in the expiring tier?

### Defence record

| Feature | Question | Answered in | Verdict | Change or cut |
|---|---|---|---|---|
| Prompt file | What fails if one byte of the prompt changes in the move? | S1 as planned | defended | — |
| Prompt file | What happens when the slot is missing from the file? | S1 as planned | defended | — |
| Typed result | Can a caller still take a dry run's prompt for an answer? | S1 as planned | defended | — |
| Typed result | Does a project that uses the bare string keep working? | S1 as planned | gap | Cut: no compatibility shim, because the return type is the change; the changelog entry names the edit |
| Agent layout | What stops the next agent from leaving out a file? | Decisions the record leaves to the owner | gap | Cut: S2 waits on the owner, and review holds the layout until then |
| Issue 40 | Can the issue close when this campaign does? | Done-condition | gap | Change: the owner rules on the open questions, and the issue's done-condition is rewritten to match |
