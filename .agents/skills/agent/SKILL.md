---
name: agent
description: Use when you are an agent doing one node's task in the ledger and need the steps every node shares, from reading the packet to the hand-over.
---

# Agent playbook

The steps every node runs, whatever its kind: you get one checked packet, do one slice in the node's folder, check your
own output and hand over. A kind's own playbook (coding, review, merge and the others) adds its steps and rules on
top of these. The rules are in `RULES.md` (generated from the decks: never edit it). Open only the file a step names.
The tools you may run are listed in `kernel/INDEX.md`; what is planned and not built is marked there.

0. **[READ]** Read the stage packet and nothing else as input (R-AGT-51). A fact the packet lacks is a question, not a
   guess: write `work/question.md` (the fact, where you expected it, what you would do with each likely answer), set
   the hand-over status to NEEDS_CONTEXT and stop. Open: "Before you start" in `RULES.md`.
1. **[PLAN]** Write the goal line at the top of `work/handover.json`; it starts failing until step 5 fills it
   (R-AGT-31). Queue anything the goal line does not trace to, with an id; do not build it now (R-AGT-62).
2. **[WORK]** Do the slice with the kind's playbook. Approved text (a requirement, a rule, a spec) is never yours to
   edit: propose the change and carry on against the approved wording (R-AGT-33). The checks and the kernel are never
   yours to edit either (R-AGT-7). Open: "While you work" in `RULES.md`.
3. **[GATE]** Run the repo's one gate and keep the record the harness writes (`work/gate_run.json`): the command, its
   real exit code, how many tests it collected and the tree it ran in. Read the result from that record, never from
   the task status or from text a command echoed (R-AGT-30, R-CODE-38).
4. **[LOOP]** Run `python3 checks/run_all.py --local` with the arguments in `kernel/INDEX.md` until it passes. The loop
   run is yours: it is never the verdict. Never edit `checks/` or `kernel/` to turn a result green (R-AGT-7).
5. **[CHECK]** Answer every question in `LOOK.md` with cited evidence. The checks cannot read whether a claim is
   true; that part is yours (R-AGT-13).
6. **[END]** Remove what the work made and does not need, and list anything left on purpose (R-CODE-39). Fill the
   hand-over: status from the closed list (DONE, DONE_WITH_CONCERNS, BLOCKED, NEEDS_CONTEXT), a `gate` claim naming
   the record, what you did not verify, the rule ids you cited. Write the full report to a file and reply in under 15
   lines that name it (R-AGT-24). Stop at the submit preview. The assignee submits; you do not. "Done" is the
   submit's reading, never your own.

**When to ask.** Only the five things in R-AGT-29. Approved text that is wrong: propose the change and carry on
(R-AGT-33). A refusal by a tool, a hook or a classifier: record it and do not route around it (R-AGT-34).
