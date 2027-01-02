# Kernel index

Read this index; do not read the code under it. Product code never imports `checks/`; a program copies `kernel/exits.py`
to where its own code imports it from.

**Built:** `exits.py`, the exit helper (R-CODE-6, R-CODE-31).

| Tool | Use | Rule |
|---|---|---|
| `exits.py` `run(prog, main, table)` | The last line of every program: `if __name__ == "__main__": exits.run("<name>", main, TABLE)`. `run` calls `main`, turns however it ended (a return, a `SystemExit`, any other exception, Ctrl-C) into an exit code, prints `<name>: exit <code> <NAME>: <meaning>` on stderr and exits with the code. stdout keeps only the program's own output. | R-CODE-31 |
| `exits.py` `CONVENTION` | The base table every program starts from: 0 OK, 1 FAILED, 2 USAGE (`run` adds the names of a run a signal stopped: 129 HANGUP, 130 INTERRUPTED, 141 READER_GONE when the reader of its output went away, 143 TERMINATED). A program adds its own codes above it, as `TABLE = exits.CONVENTION + [(3, "NAME", "what it means and what to do")]`, and its docs carry that one table. A table must not give 0, 1 or 2 other meanings; `check_table` refuses one that does not start with these codes, and codes 126 and above are the shell's. | R-CODE-6 |

Written for Python 3.6 and later. `kernel/exits.py` is the vault's `exits.py`, byte for byte; a test holds the
two equal, so change the vault's file and copy it here.

## Checks (run by the ledger at the node's run; `run_all.py --local` is your own loop, never the verdict)

Every check takes `--head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR` and
writes `OUT/<id>.json` (`playbook-check/1`: check, passed, items, findings with stable ids). It reads only those files
and calls no git, and needs no project setting. `run_all.py` runs each check whose `applies_when` (config.json) holds
for the diff and prints `NOT_APPLICABLE` for the others: CK-01 and CK-05 always apply, CO-01 and CO-02 only when the diff
holds a changed python file. It exits 5 when no check applied, and 3 when a check names an `applies_when` it does not know.

| Exit | Meaning |
|---|---|
| 0 | PASS |
| 1 | FINDINGS |
| 2 | USAGE |
| 3 | CONFIG |
| 4 | INPUT: a file cannot be read or has the wrong shape (a changed python file absent from the tree or not parsing, a hand-over or record that is missing or malformed, a path through a symlink or outside the export, an `__init__.py` an import lands on that does not parse) |
| 5 | EMPTY: the check applies and judged zero items |
| 6 | BUG |

| Check | Reads | Catches | Rule |
|---|---|---|---|
| CK-01 tests-pass | `work/handover.json` and the run record it names in `--head`; `head_tree` in `--refs` | A finished status with no gate claim (`CK01-NO-GATE`), a claim with no record (`CK01-NO-RECORD`), a record whose exit code is not 0 (`CK01-EXIT`), one that collected no test (`CK01-ZERO-TESTS`), one where no test passed, all skipped (`CK01-ZERO-PASSED`), one from another tree (`CK01-WRONG-TREE`), one that is itself in the diff as `path` or `old_path` of any status, so the node could have written it (`CK01-RECORD-IN-DIFF`) | R-CODE-38, R-CODE-59, R-AGT-30 |
| CK-05 gate-weakening | `--diff` | A change under a `checks/` or `kernel/` folder at any depth (`CK05-CHECKS-EDITED`, `CK05-KERNEL-EDITED`), a deleted test file, or a renamed one the runner no longer collects (`CK05-TEST-DELETED`; config `test_discovery_globs`, `test_skip_dir_globs`), or an edit of test-runner config at any depth (`conftest.py`, `pytest.ini`, `pyproject.toml`, `setup.cfg`, `tox.ini`, `noxfile.py`, `.pytest.ini`, `pytest.toml`, `.pytest.toml`, `sitecustomize.py`, `usercustomize.py`, `*.pth`, `setup.py`, `Makefile`, `GNUmakefile`, `makefile`; config `runner_config_globs`; `CK05-RUNNER-CONFIG-EDITED`, a false positive when the node legitimately edits project config, which the owner can waive like the kernel-folder one) | R-AGT-7 |
| CO-01 exit entry | the changed python files | A program whose `__main__` block is not the file's last statement (`CO01-MAIN-NOT-LAST`) or is not the one call `exits.run(...)` (`CO01-MAIN-BLOCK`); an exit table typed out, with its own meaning for 0, 1 or 2 (`CO01-TABLE-NOT-BASE`); a table the check cannot follow to `exits.CONVENTION` (`CO01-TABLE-UNKNOWN`, because unknown is not a pass); a reflective or dynamic construct it cannot prove harmless (`CO01-DYNAMIC`). Any other statement that runs code only when the file is started is a `__main__` block too, and a `CO01-MAIN-BLOCK` (another spelling, a `while`, a bare `and` or `or`, a name the same scope sets to the comparison; not a name with an annotation, another name for `__name__` or a `match`), unless the file also has the house block and this one holds only a call of `exits.run` (an early stop; its table is judged as well). A block that runs only on import (`!=`) is the library's. A file with no `__main__` block is a library and has no finding. | R-CODE-6, R-CODE-31 |
| CO-02 package surface | the changed python files, and the `__init__.py` of every package their imports land on | A changed `__init__.py` that binds a public name and has no `__all__` (`CO02-NO-ALL`), whose `__all__` is not one module-level list or tuple of string literals left unchanged (`CO02-ALL-NOT-LITERAL`), or that lists a name it does not bind (`CO02-ALL-UNBOUND`; a star import binds nothing the check can see); an import that reaches a private module or subpackage (one leading `_`) from outside its package, or absolutely from anywhere, including `pkg._sub` through an imported package (`CO02-REACH-IN`, Keel's check_D rule, plus relative imports into a sibling's private module); an import from outside a package of a name not in its literal `__all__` (`CO02-NOT-EXPORTED`). Absolute imports resolve from config `import_roots` (`.` and `src`), also through a folder with no `__init__.py`; one that lands on nothing in the export is not judged. A public module or subpackage may be imported. Files in config `reach_in_allowed_globs` (tests, a trial) may reach in. | R-CODE-12 |

The hand-over's gate claim is `"gate": {"claim": "green", "record": "work/gate_run.json"}`. The record is
`{"schema": "gate-run/1", "command": ..., "exit_code": N, "collected": N, "passed": N, "tree": ...}`. A hand-over that is
BLOCKED or NEEDS_CONTEXT claims no finished work, so CK-01 judges nothing and exits 5. The diff is
`{"files": [{"status": "A|M|D|R|C|T", "path": ..., "old_path": ...}]}` with paths relative to the node folder; `old_path`
(the name before, in the one form every playbook's checks read) is required for R and C. CK-05 judges both paths of a rename (a rename is a removal of the old path); a copy keeps the old
file, so only its edit of a protected path counts. A product folder named `checks` or `kernel` at any depth is flagged
too, a false positive the owner can waive.

What these checks do not read: whether the gate command ran the whole suite (a narrowed run with exit 0 passes CK-01;
R-CODE-55 stays a question in `LOOK.md`), a weakened gate configuration's contents (CK-05 flags an edit of the runner's config file by path, not what it
says), and whether a test asserts anything.

Remaining gap: the record is read from the node's own export, so CK-01 only refuses a record the diff shows the node
touched. The real fix is a harness-written record outside the export (the planned `gate_run.py`), which needs a new
launcher argument and is not built. CK-05 cannot name the record without reading the hand-over, so CK-01 covers it.

CO-02 does not follow imports made by name at run time (`importlib`, `__import__`): CO-01 refuses those in programs,
and the review is the control for libraries.

Selftest: `py selftest.py` runs a good, an empty, an input and one bad fixture per
predicate for each check, and asserts the exact finding id that fired.

**Planned, not built:** the docstring and code-file label checks (VAULT-95 slice c), and the review and unit_test
playbooks' check against this table; the launcher's record writer; planted faults in the checks (a container-only sweep).
