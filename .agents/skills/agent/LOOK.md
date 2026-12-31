# Look: questions to answer before you hand over

Answer each with the evidence it names; a bare "yes" is not an answer (R-AGT-13). Evidence listers are planned and
not built: until they exist, cite the record, the diff and the command output.

| # | Question | Evidence to cite | Rule |
|---|---|---|---|
| Q1 | Did the repo's gate run in the tree under test, and what did it exit with? | The gate record's command, exit code, test count and tree | R-AGT-30, R-CODE-38 |
| Q2 | Did the gate collect at least one test, and is each new loop, return path and subset comparison held against an empty input? | The collected count, the lines swept | R-CODE-59 |
| Q3 | Did you touch anything under `checks/` or `kernel/`, or delete a test? | The diff's file list | R-AGT-7 |
| Q4 | Is every addition traced to the goal line? | The goal line, the queue ids of what you left out | R-AGT-62 |
| Q5 | Did you change approved text, or retry a refused action another way? | The proposal file, the refusal record | R-AGT-33, R-AGT-34 |
| Q6 | What did you make and not remove, and what did you not verify? | The hand-over's two lists | R-CODE-39, R-AGT-13 |

## Catch yourself

| You think | Do instead | Rule |
|---|---|---|
| "The checks are wrong, I will fix the check." | Leave it, record the problem in the hand-over, and propose the change. | R-AGT-7 |
| "That test is stale, I will delete it so the gate is green." | Keep it. Name it in the hand-over for the owner. | R-AGT-7 |
| "The task says it finished, so the tests passed." | Read the gate record's exit code. | R-AGT-30 |
| "It is small, I will add it while I am here." | Queue it with an id. | R-AGT-62 |
| "The tool refused; another path gets there." | Record the refusal and work with the result as it stands. | R-AGT-34 |
