---
schema: keel-doc/1
title: CMP-30 — three gates stop refusing code an adopting project may lawfully write
kind: design
layer: n/a
status: draft
owner: TBD
tags: [plan, template, downstream, credentials, convergence]
summary: The convergence record, slices and decisions for CMP-30.
id: docs-internals-campaigns-cmp-30
created: 2026-12-03
updated: 2026-12-11
visibility: internal
canonical: true
---

## CMP-30 — three gates stop refusing code an adopting project may lawfully write

An adopting project reported three gates that fail code it has no accepted way to write differently (queue rows 240, 244 with 250, and 249).
Each failure is reproduced on a planted tree in a scratch clone of the template, and each queue row records what was run.
The owner approved one design for each on 2026-12-03, and this campaign builds them.
Each slice loosens a gate, so each slice proves both directions: the lawful shape passes, and the nearest unlawful shape still fails.
The cap is three slices, one pass each and three review fix rounds each under CONVENTIONS §17.
Stop at the done-condition, or at the cap.
Will not do in CMP-30: put check_X in the expiring tier, close the helper-name gap of queue row 253, add a per-line reason form to the exit gate, or leave out a tree that git tracks.

| Slice | Gap | Status |
|-------|-----|--------|
| CMP-30.S1 | The exit gate fails `os._exit` in the child of a fork, the one place Python's `os` documentation says the call belongs, and no config entry clears the finding (queue row 249). The gate accepts `os._exit` only inside the child branch of a fork, and still fails it in the parent branch and where no fork precedes it. | implemented — landing verify green at 8c7f2f1b (`make test-ship` 2797 s, full `make verify` 3885 s) |
| CMP-30.S2 | A git-ignored tree under a code home, such as a vendored checkout or a build output, fails the structure gate and the tests that walk the source tree, and no config key leaves it out (queue rows 244 and 250). `config/project.json` declares each excluded tree with a reason, every walker reads that one declaration, and an entry is refused when git tracks a file under it or does not ignore it. | implemented — landing verify green at 8c7f2f1b (`make test-ship` 2797 s, full `make verify` 3885 s); the owner has accepted ADR K-0030 |
| CMP-30.S3 | check_X accepts `build_child_env` only from `scripts/child_env.py`, which code under `src/` cannot import once it is installed (queue row 240). The helper and its allowlist become importable from the shipped package, check_X accepts that one location beside the first, and a new ADR records the change beside ADR-K-0012. | implemented — landing verify green at 8c7f2f1b (`make test-ship` 2797 s, full `make verify` 3885 s); the owner has accepted ADR K-0031 |

### Done-condition

A slice is done when its landing verify is green.
The campaign is done when the reporting project runs the three gates on its adoption worktree and reports each of its three findings gone.

### S2 cache review plan — 2026-12-11

This review round belongs to CMP-30.S2 and has a cap of one implementation pass.
Only a positively confirmed absence of a repository exempts the configured cache
from refusal; missing git and other failures leave its safety unknown.
The fixed directory-name skip lists stay unchanged.

1. Reproduce the missing-program exemption, the default-cache traversal claim,
   and the stale check_H documentation with failing focused tests.
2. Distinguish confirmed repository absence while preserving existing git error
   catches, refuse unknown cache safety, and prove custom-cache traversal.
3. Correct the changelog fragment, settings reference, README twins and check_H
   documentation, then assemble the fragments.
4. Run the owner's five-file pytest selection, structure check, Ruff checks and
   fragment freshness check; remove `.bt-codex` and leave changes uncommitted.

The review done-condition is that these requested checks pass and all three
findings have a recorded result. The owner prohibits make and commits for this
round, so neither the ship set nor full verify is run here.

#### Review result and corrections — 2026-12-11

All three findings reproduced before the fix: the first selection had four
failures and one pass, and the second had two failures.
The seven review cases pass after the fix.
The default-cache traversal assertion was corrected because `.pytest_cache`
belongs to both fixed name skip lists; the original `LeftOut((), ())`
assertion remains, and a custom-cache file is walked by both walker families.
The requested five-file selection ran twice with 271 passes and ten failures.
Six failures discover the parent checkout from scratch paths that tests expect
to have no repository; four walker cases read the parent checkout's manifest
because scratch is beneath that checkout. This harness issue remains outside
the review fix. The requested checks therefore do not establish the review
done-condition.
Fragment assembly and its freshness check, Ruff lint, and Ruff formatting pass.
After removal of `.bt-codex`, the structure check has zero errors and four
writer-effect warnings. Its earlier run before cleanup had 31 scratch-document
errors; the first formatting check also failed before the formatting repair.
Changes remain uncommitted for the orchestrator.

### Decisions

The owner made each choice on 2026-12-03 from a decision form that gave the options and what each one loosens.

- The exit gate accepts `os._exit` by shape, not by a written reason on the line. A reason form would excuse any exit its writer chose to explain, and the shape excuses one.
- An excluded tree is declared, not read from git's own listing. A listing through git would make every `.gitignore` line an exclusion nobody reviewed, and a declared entry is a reviewed diff.
- An exclusion entry is refused when git tracks a file under its path or does not ignore the path, and an absent path is not refused. A git-ignored tree is absent in a fresh clone, so refusing an absent path would fail `ci` on every declared entry. The form the owner approved refused an absent path; the run changed that clause the same day and reported it.
- With no git work tree, a non-empty exclusion list is a config error, because nothing can show that an entry is untracked and ignored. An empty list reads no git.
- The child-environment helper is shipped inside the package, and a project does not declare a helper name of its own. A declared name would let any function stand in for the allowlist.
- ADR-K-0012 is accepted and is not edited. S3 writes a new ADR, K-0031, which landed proposed and which the owner has since accepted.
- S3 does not close queue row 253, and its proof still refuses the stand-in module of that row at the new location.

### S3 as planned

S3 starts after its contract is written: where the helper lives, where an installed package reads the allowlist from, and which import check_X accepts.
The reporting project states that its wheel ships one package, named after the project, and that nothing reads `config/project.json` at run time, so the helper and the allowlist both travel inside that package.

### What waits for the owner

- Acceptance of the ADR that S3 writes.
