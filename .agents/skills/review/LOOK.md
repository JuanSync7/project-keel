# Look: questions to answer while you review

Answer each with the evidence it names; a bare "yes" is not an answer (R-AGT-13). Evidence listers are planned and
not built: until they exist, cite the diff and the test output.

| # | Question | Evidence to cite | Rule |
|---|---|---|---|
| Q1 | Is the reviewer a different model family from the author? | The two family names in `findings.json` | R-AGT-26 |
| Q2 | Does the change fix the class of the bug or only the named case? What sibling inputs reach the same cause? | The cause named as a mechanism, the siblings searched | R-CODE-44 |
| Q3 | Is anything in the change not traced to the task (a key, a flag, code with no consumer)? | The file and line, the consumer found or not | R-CODE-54 |
| Q4 | Is any value hardcoded that could change, or any secret present, in code or in docs? | The literal, file and line; for a secret the file and line only, never the value | R-CFG-6 |
| Q5 | Does each STOP meet a STOP test: a check that passed before and fails now, or a promise now false? | The failing line or the promise line, quoted | R-AGT-46 |
| Q6 | What did you not read or run? | The hand-over's list | R-AGT-13, 24 |
