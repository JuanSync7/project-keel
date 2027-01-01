# Kernel index

Read this index; do not read the code under it. Product code never imports kernel/ or checks/.

**Built:** nothing yet in kernel/. This slice ships the two checks below and their selftest.

**Planned, not built** (a step that names one of these says so; do it by hand until it exists): `handover.py` (write
and validate `work/handover.json` from the closed lists), `gate_run.py` (run the repo's gate and write
`work/gate_run.json`, so the record is the harness's and not the agent's), the evidence listers for `LOOK.md`, and
`examples/`. Until `gate_run.py` exists, the launcher writes the record.

## Checks (run by the ledger at the node's run; `run_all.py --local` is your own loop, never the verdict)

Every check takes `--head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR`
and writes `OUT/<id>.json` (`playbook-check/1`: check, passed, items, findings with stable ids). It reads only those
files and calls no git. How the launcher exports the files below is not agreed yet.

| Exit | Meaning |
|---|---|
| 0 | PASS |
| 1 | FINDINGS |
| 2 | USAGE |
| 3 | CONFIG |
| 4 | INPUT: a file cannot be read or has the wrong shape |
| 5 | EMPTY: the check applies and judged zero items |
| 6 | BUG |

| Check | Reads | Catches | Rule |
|---|---|---|---|
| CK-01 tests-pass | `work/handover.json` and the run record it names in `--head`; `head_tree` in `--refs` | A finished status with no gate claim, a claim with no record, a record whose exit code is not 0, one that collected no test, one where no test passed (all skipped), one from another tree, a record or hand-over reached through a symlink or outside the export, a record that is itself in the diff (`CK01-RECORD-IN-DIFF`, any status, `path` or `old_path`: the node could have written it) | R-AGT-30, R-CODE-38, R-CODE-59 |
| CK-05 gate-weakening | `--diff` | A change under a `checks/` or `kernel/` folder at any depth, a deleted test file, or a renamed one the runner no longer collects (basename not `test_*.py` or `*_test.py`, or inside a skipped folder such as `.hidden/` or `__pycache__/`; config `test_discovery_globs`, `test_skip_dir_globs`), or an edit of test-runner config at any depth (`conftest.py`, `pytest.ini`, `pyproject.toml`, `setup.cfg`, `tox.ini`, `noxfile.py`, `.pytest.ini`, `pytest.toml`, `.pytest.toml`, `sitecustomize.py`, `usercustomize.py`, `*.pth`, `setup.py`, `Makefile`, `GNUmakefile`, `makefile`; config `runner_config_globs`; `CK05-RUNNER-CONFIG-EDITED`, a false positive when the node legitimately edits project config, which the owner can waive like the kernel-folder one) | R-AGT-7 |

The hand-over's gate claim is `"gate": {"claim": "green", "record": "work/gate_run.json"}`. The record is
`{"schema": "gate-run/1", "command": ..., "exit_code": N, "collected": N, "passed": N, "tree": ...}`. A hand-over that is
BLOCKED or NEEDS_CONTEXT claims no finished work, so CK-01 judges nothing and exits 5. The diff is
`{"files": [{"status": "A|M|D|R|C", "path": ..., "old_path": ...}]}` with paths relative to the node folder; `old_path`
(the name before, in the one form every playbook's checks read) is required for R and C, and both paths are judged (a rename is a removal of the old path; a copy keeps the old file, so only its edit of a protected path counts). A path is cleaned
first (`./` and doubled slashes dropped); an absolute or `..` path is INPUT. A product folder named `checks` or
`kernel` at any depth is flagged too, a false positive the owner can waive. `passed` is required: a record without
it is INPUT, and a record with `passed` 0 and `collected` above 0 is CK01-ZERO-PASSED. Any symlink on the path to
the record or hand-over is INPUT.

Remaining gap: the record is read from the node's own export, so CK-01 only refuses a record the diff shows the node
touched; a record the node placed outside the diff's view is not caught. The real fix is a harness-written record
outside the export (the planned `gate_run.py`), which needs a new launcher argument and is not built. CK-05 cannot name
the record without reading the hand-over, so it does not judge it; CK-01 covers it. A status `T` (type change) is a
valid diff status.

Selftest: `py selftest.py` runs a good, an empty, an input and one bad fixture per
predicate, and asserts the exact finding id that fired.
