# Kernel index

Read this index; do not read the code under it. Product code never imports kernel/ or checks/.

**Built:** nothing yet in kernel/. This slice ships the four checks below and their selftest.

**Planned, not built** (a step that names one of these says so; do it by hand until it exists): `findings.py`
(write `findings.json` and `reads.json` from the closed lists), `family.py` (fill both model families from the
ledger's run records, so the reviewer's own claim is not the evidence), `handover.py`, the evidence listers for
`LOOK.md`, and `examples/`. Until `findings.py` exists, write `findings.json` (`review-findings/1`) and `reads.json` (`review-reads/1`) by hand from the fields listed in Formats.md; `head` holds one good file of each. Until `family.py` exists, the two family fields are your own statement and RV-04 checks only that the labels differ.

## Checks (run by the ledger at the node's run; `run_all.py --local` is your own loop, never the verdict)

Every check takes `--head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR`
and writes `OUT/<id>.json` (`playbook-check/1`: check, passed, items, findings with stable ids). It reads only those files and its own `checks/config.json`, and calls no git. The review node's outputs `findings.json` and `reads.json` are read from `--head`.
How the launcher exports them there is not agreed yet. Proposed answer (inferred from the vault, unconfirmed): the node writes both files to `work/`, as the four review eval contracts in `config.json` already say, and the launcher passes the folder that holds them as `--head`. Pages: `config.json` (the four review cases under `playbook_eval`), Playbook eval runner.md, `checks/_common.py`.

| Exit | Meaning |
|---|---|
| 0 | PASS |
| 1 | FINDINGS |
| 2 | USAGE |
| 3 | CONFIG |
| 4 | INPUT: `findings.json` or `reads.json` cannot be read or has the wrong shape |
| 5 | EMPTY: the check applies and judged zero items |
| 6 | BUG |

| Check | Catches | Setting | Rule |
|---|---|---|---|
| RV-01 ranked | A finding with no rank or an unknown one, no severity, a duplicate id, a verdict that disagrees with the STOPs | none | R-AGT-46 |
| RV-02 stop-evidence | A STOP with no STOP test or no evidence, any finding or verdict with no evidence | none | R-AGT-46, R-AGT-13 |
| RV-03 reads | A review that read nothing (EMPTY), a read count that differs from the list, a read with no ref | none | R-AGT-13 |
| RV-04 family | Author and reviewer in the same model family, or a family missing or unknown | none | R-AGT-26 |

Selftest: `py -B selftest.py` runs a good, an empty, an input and one bad fixture per
predicate, and asserts the exact finding id that fired.

What this does not prove: RV-02 checks that each evidence slot is filled, not that the evidence is true; that is the LOOK pass. The behaviour evals RV-E1 to RV-E4 cannot run yet (Playbook eval runner.md lists them as unmet), so the selftest proves the checks, not the playbook.
