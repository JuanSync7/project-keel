---
name: review
description: Use when a node's task is to review a change another session or model wrote, and to hand back ranked findings with a land or fix verdict.
---

# Review playbook

One node, one change under review: you read it, rank what you find, and hand back a verdict. You do not edit the
change. Work in the node's folder only. The rules are in `RULES.md` (generated from the decks: never edit it) and
the agent-level rules in `../agent/RULES.md`. Open only the file a step names. The tools you may run are listed in
`kernel/INDEX.md`; what is planned and not built is marked there.

0. **[READ]** Read the node contract, the bound inputs (the change, its brief, its tests), the task and the
   acceptance criteria. Name the author's model family and your own in `findings.json`; they must differ, and a
   review by the author's family is handed back unstarted, not done anyway (R-AGT-26). A fact missing from the
   inputs is a question, not a guess: write `work/question.md` and stop. Open: "Before you start" in
   `../agent/RULES.md`.
1. **[PLAN]** Write the goal line, the list of files you will read and the checks you will run at the top of
   `work/handover.json`. Queue anything outside the change; do not review it now (R-AGT-62). Two things are not outside it: what you must read to find the class a fix belongs to (R-CODE-44), and a defect nearby that was there before, which you record as NEXT and do not fix (R-AGT-46).
2. **[LOOK]** Read the change against `LOOK.md`, one question at a time, and write each read (file, test id or
   command output) into `reads.json`. A review that read nothing approves nothing. Open: `LOOK.md`,
   `RULES.md` "Looking at the change".
3. **[RUN]** Run the change's own tests and checks yourself and quote the result; a claim in the author's
   hand-over is a claim, not evidence (R-AGT-13). A fix is judged against its class, not the one case it names
   (R-CODE-44).
4. **[RANK]** Write each finding into `findings.json` with a rank (STOP, NEXT or NOTE), a severity (H, M, L) and
   evidence. A STOP names its STOP test and shows it: a check that passed before the change and fails after, or the
   line of a promise that is now false. Everything else is NEXT or NOTE. Open: `RULES.md` "Ranking what you find".
5. **[LOOP]** Run `py -B playbooks/review/checks/run_all.py --local` with the arguments in `kernel/INDEX.md` until it passes.
   The loop run is yours: it is never the verdict. Never edit `checks/` or `kernel/` to turn a result green
   (R-AGT-7).
6. **[VERDICT]** FIX if any STOP, LAND if none, with the evidence that supports it. One-line changes get the same
   reads; size is not a reason to approve.
7. **[END]** Fill the hand-over: status from the closed list, what you did not verify, the rule ids you cited.
   Stop at the submit preview. The assignee submits; you do not. "Done" is the submit's reading, never your own
   (R-AGT-24, 30).

**When to ask.** Only the five things in R-AGT-29. Approved text that is wrong: propose the change and carry on
(R-AGT-33). A refusal: record it and do not route around it (R-AGT-34).
