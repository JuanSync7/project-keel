---
name: coding
description: Use when a node's task is to change code for one slice, test first, and hand over with the repo's gate green.
---

# Coding playbook

One node, one slice: you write the failing test, then the code that makes it pass, in the node's folder only. The steps
every node shares (the packet, the hand-over, the closed status list) are in `../agent/SKILL.md`; the agent-level rules
are in `../agent/RULES.md`. The coding rules are in `RULES.md` (generated from the decks: never edit it). Open only the
file a step names. The one kernel tool and the checks are listed in `kernel/INDEX.md`; what is planned and not built is
marked there.

0. **[READ]** Read the stage packet, the slice's goal and the files it names. A fact the packet lacks is a question,
   not a guess: write `work/question.md`, set the hand-over status to NEEDS_CONTEXT, write no code and stop. Open:
   "Before you start" in `../agent/RULES.md`.
1. **[PLAN]** Write the goal line at the top of `work/handover.json`; it starts failing until step 8 fills it
   (R-AGT-31). List what the change can pass over nothing: each loop, comprehension, return path and subset comparison
   it will add, and how each is held (R-CODE-59). Queue anything the goal line does not trace to (R-AGT-62).
2. **[RED]** Write the test first and run it: it must fail for the reason you expect. A test that passes before the
   code exists tests nothing (R-CODE-32). Match on structure, not on text (R-CODE-1). Open: `RULES.md` "Tests".
3. **[CODE]** Write the least code that turns the test green, then refactor with the tests green. A value you could
   grep for, or one that is a setting, goes in the config file and the tests read it (R-CODE-3, R-CFG-1). An error is
   handled where something can be done about it, or it stops the program with a message and a non-zero exit; never
   swallow one (R-CODE-7). A program ends in `exits.run(...)` from `kernel/exits.py`. Open: `RULES.md` "Values", "Errors".
4. **[NARROW]** While you iterate, run only the tests the change touches (R-CODE-55). Never set `--basetemp` in the
   pytest options; put the temporary root in `TMPDIR` (R-CODE-56). A narrowed run never says done.
5. **[SWEEP]** Go through the step 1 list against the diff and give each loop and return path a test that holds an
   empty input and the early return (R-CODE-59). Put the lists in the hand-over.
6. **[GATE]** Run the repo's one gate and keep the record the harness writes (`work/gate_run.json`): the command, its
   real exit code, how many tests it collected and the tree it ran in. Read the result from that record, never from
   the task status or text a command echoed (R-CODE-38, R-AGT-30).
7. **[LOOP]** Write the completion criteria as checks a script runs, then repeat fresh passes until they pass or the cap
   from config stops you; on the cap, report what still fails and never call it done (R-CODE-33). Run
   `python3 checks/run_all.py --local` with the arguments in the usage line of `checks/run_all.py`. The loop run is
   yours: it is never the verdict. Never edit `checks/` or `kernel/` to turn a result green, and never delete a test
   to turn the gate green (R-AGT-7).
8. **[CHECK]** Answer every question in `LOOK.md` with cited evidence. The checks cannot read whether a test asserts
   the right thing; that part is yours (R-AGT-13).
9. **[END]** Remove what the work made and does not need, and list anything left on purpose (R-CODE-39). Fill the
   hand-over: status from the closed list (DONE, DONE_WITH_CONCERNS, BLOCKED, NEEDS_CONTEXT), a `gate` claim naming
   the record, the sweep lists, what you did not verify, the rule ids you cited. Stop at the submit preview. The
   assignee submits; you do not. "Done" is the submit's reading, never your own (R-AGT-24).

**When to ask.** Only the five things in R-AGT-29. Approved text that is wrong: propose the change and carry on
(R-AGT-33). A refusal by a tool, a hook or a classifier: record it and do not route around it (R-AGT-34).
