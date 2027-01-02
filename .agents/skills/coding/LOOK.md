# Look: questions to answer before you hand over

Answer each with the evidence it names; a bare "yes" is not an answer (R-AGT-13). The checks in `checks/` decide what a
script can decide (the gate's own record, the diff's protected paths, the exit entry of a program); these questions are
the part only judgment can answer. Evidence listers are planned and not built: until they exist, cite the record, the
diff and the command output.

| # | Question | Evidence to cite | Rule |
|---|---|---|---|
| Q1 | Did each new test fail before the code existed, and for the reason you expected? | The failing line, quoted, per test | R-CODE-32 |
| Q2 | Did the repo's one gate run in the tree under test, and what did it exit with? | The gate record's command, exit code, test count and tree | R-CODE-38, R-AGT-30 |
| Q3 | Is each new loop, comprehension, return path and subset comparison held against an empty input, and which test holds it? | The sweep list: the line, the test name | R-CODE-59 |
| Q4 | Is every value you could grep for, and every setting, in the config file and read by the tests too? | The config keys you added, the lines that read them | R-CODE-3, R-CFG-1 |
| Q5 | Is every error either handled where something can be done, or a non-zero exit with a message? | Each `except` and exit in the diff, with what it does | R-CODE-7 |
| Q6 | Did you touch anything under `checks/` or `kernel/`, delete a test, or set `--basetemp` in the pytest options? | The diff's file list, the options file | R-AGT-7, R-CODE-56 |
| Q7 | Is every addition traced to the goal line, and what did you queue instead? | The goal line, the queue ids | R-AGT-62 |
| Q8 | What did you make and not remove, and what did you not verify? | The hand-over's two lists | R-CODE-39, R-AGT-13 |

## Catch yourself

| You think | Do instead | Rule |
|---|---|---|
| "The test passes, so the code is right." | Run it before the code exists and see it fail for the reason you expect. | R-CODE-32 |
| "The task says it finished, so the gate passed." | Read the gate record's exit code. | R-CODE-38 |
| "That test is stale, I will delete it so the gate is green." | Keep it. Name it in the hand-over for the owner. | R-AGT-7 |
| "The checks are wrong, I will fix the check." | Leave it, record the problem in the hand-over, and propose the change. | R-AGT-7 |
| "It is a constant, it can stay in the code." | If you could grep for it, or it is a setting, it goes in config now. | R-CODE-3 |
| "The subset run is green, so I am done." | Only the full gate says done. | R-CODE-55 |
| "I will catch it and carry on." | Handle it where something can be done, or stop with a message. | R-CODE-7 |
