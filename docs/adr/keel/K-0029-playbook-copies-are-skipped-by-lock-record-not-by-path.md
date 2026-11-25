---
schema: keel-doc/1
title: "ADR-K-0029: a vault playbook copy is skipped by four jobs, keyed to the lock that records it and never to its folder"
kind: adr
layer: n/a
status: proposed
owner: TBD
tags: [adr, gate, template, vault, playbooks]
summary: "keel holds byte-exact copies of vault playbooks under playbooks/, recorded in playbooks/playbooks.lock.json. Four jobs skip a path only when that lock records it: the exit-code gate, the import-layer gate, restamp_docs and stamp_docs. The other whole-tree gates still judge a copy, and the code-root gates never read playbooks/, so the copy inventory is what finds an unrecorded file there. An unreadable lock stops the two rewriters. The CONVENTIONS section 9 question, and whether a copied check script may ship to a generated project, are left to the owner."
id: docs-adr-0029-playbook-copies-are-skipped-by-lock-record-not-by-path
created: 2026-11-25
updated: 2026-11-25
visibility: internal
canonical: true
---

# ADR-K-0029: a vault playbook copy is skipped by four jobs, keyed to the lock that records it and never to its folder

**Status:** proposed. It edits no other ADR. It reads its block through the one
loader of [ADR-K-0022](K-0022-one-config-loader.md) and labels its make targets
under [ADR-K-0011](K-0011-make-target-effect-labels.md).

## Context

`make sync-playbook-copies` copies a pinned vault playbook into `playbooks/`
byte for byte and records each file's sha256 in `playbooks/playbooks.lock.json`.
A copy is the vault's file: editing it here to satisfy a keel rule would make it
differ from the lock, which `make check-playbook-copies` fails. A rule that
enforces how keel's own files are written can therefore only fail on a copy, and
nobody here can fix it.

The first plan skipped the folder by its name. That was rejected for two
reasons the measurements found: `scripts/check_structure.py` `IGNORE_DIRS`
holds names and not paths, and the gates that stop harm read the tree through
the same walk. A prefix skip would also let a file dropped into `playbooks/`
by hand escape every gate.

## Decision

- **A skip is keyed to a lock record.** `scripts/playbook_lock.py`
  `recorded_paths` returns the paths the lock records; a path outside that set
  is judged as any other file, even under `playbooks/`.
- **Four jobs skip a recorded path.**
  - `tests/integration/test_exit_gate.py`, through `tests/source_tree.py`
    `judged_python_files`: a copy's exit style is the vault's.
  - `tests/integration/test_import_layers_gate.py`, the same way.
  - `scripts/jobs/restamp_docs.py`, which would rewrite `updated:`.
  - `scripts/jobs/stamp_docs.py`, which would add the format stamp.
  Each is pinned from both sides: the recorded file is skipped and an unrecorded
  neighbour in the same folder is judged.
- **Other gates are listed by how they select files.**
  - Whole-tree walks judge the copies folder. Two of them skip a recorded copy
    (above). The others stay on it: the child-environment gate (check_X), the
    swallowed-error and committed-secret gates, and the `check_structure`
    walks. A copy that fails one of them is a finding for the vault, and the
    sync does not hide it. A walk judges a copy unless a folder on its path is
    one the walk leaves out (`check_structure.IGNORE_DIRS`, for example `build`
    or `.venv`), so the sync and the inventory refuse a recorded path under such
    a folder, and `_left_out_folder` in `scripts/playbook_copies.py` is the one
    place that names the rule.
  - Code-root gates never read `playbooks/`: the CODE_ROOTS checks in
    `scripts/check_structure.py`, `config_reads.roots`, the ruff roots
    (`PY_ROOTS`) in the Makefile and the mypy file list in `pyproject.toml`.
    What keeps an unrecorded file from hiding under `playbooks/` is the
    inventory, `playbook_copies.inventory`, which reports any entry of the
    copies directory that the lock does not record, whatever its name or suffix;
    `tests/integration/test_playbook_inventory_gate.py` runs it on the real tree.
    The import-layer gate also reports an unrecorded `*.py` its walk reaches
    (`test_a_clean_file_the_lock_does_not_record_is_judged_by_the_layer_gate` in
    `tests/integration/test_import_layers_gate.py` pins that), but it is not the
    reason. Until `check-playbook-copies` joins `check-all`, the inventory gate
    test is what runs in the suite.
  - Limitation: a copy that carries governed document frontmatter is still
    judged by check_A and `scripts/jobs/review_docs.py` and is not rewritten by
    the jobs, so it would be red. None of the first files does; the fix belongs
    to a later slice.
- **An unreadable lock fails closed in the rewriters.** A lock that is not valid
  JSON or names another schema stops both rewriters with a usage failure and
  writes nothing. No manifest at all means no copies, which is the template's
  state.
- **The check target is last.** `check-playbook-copies` joins `check-all` in
  its own final commit. It fails with no pin, so a tree that has not synced is
  red until the first real sync; the sync waits on the owner's card edit in the
  vault.

## Consequences

- A project that pins no playbook has a red `make check-all` by design. The
  effect-proof sweep excuses the target by name through
  `make_targets.effect_proof_skip`, with that reason.
- `playbooks/README.md` lists its members in a roster that is empty in the
  template. After the first sync the lock and the copy folders are members, and
  the project adds their rows.
- The exit gate's shell walk is not skipped. No shell copy is known; the first
  one is a finding to rule on.

## Alternatives considered

- **Skip `playbooks/` by path.** Rejected above: it hides a hand-dropped file.
- **Skip nothing and fix copies.** A copy could not be fixed without breaking
  the lock; the vault would have to follow every keel rule.
- **Exclude the folder from the walk.** The harm-stopping gates would stop
  seeing the copied scripts.

## Scope cuts

- No lock file is committed by this change; the first sync writes it.
- Only one playbook at a time is synced (`PLAYBOOK=`); a sync of every pin in
  one run is not built.
- A whole-tree gate beyond the two above stays on the copies until the owner rules.

## Open question for the owner

CONVENTIONS section 9 says not to vendor a tool. A playbook copy may carry a
check script, and keel ships its tree to every generated project. Decide
whether a copied script is exempt from section 9, ships only in the template
repository, or is refused at the sync. Until the owner rules, the sync copies
only the files a published card reveals, and the exception is not recorded.

A second question: check_X stays on the copies. Each of the two first
playbooks carries a `checks/run_all.py` that starts a child process with no
`env=`, so check_X is red on those two files. The owner chooses (a) the vault
runner stops starting a child, which is recommended, (b) the two files are left
off the vault card, or (c) keel records an exception.
