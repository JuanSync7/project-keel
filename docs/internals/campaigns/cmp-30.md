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
updated: 2026-12-08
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
| CMP-30.S2 | A git-ignored tree under a code home, such as a vendored checkout or a build output, fails the structure gate and the tests that walk the source tree, and no config key leaves it out (queue rows 244 and 250). `config/project.json` declares each excluded tree with a reason, every walker reads that one declaration, and an entry is refused when git tracks a file under it or does not ignore it. | implemented — landing verify green at 8c7f2f1b (`make test-ship` 2797 s, full `make verify` 3885 s); ADR K-0030 stays proposed until the owner accepts it |
| CMP-30.S3 | check_X accepts `build_child_env` only from `scripts/child_env.py`, which code under `src/` cannot import once it is installed (queue row 240). The helper and its allowlist become importable from the shipped package, check_X accepts that one location beside the first, and a new proposed ADR records the change beside ADR-K-0012. | implemented — landing verify green at 8c7f2f1b (`make test-ship` 2797 s, full `make verify` 3885 s); ADR K-0031 stays proposed until the owner accepts it |

### Done-condition

A slice is done when its landing verify is green.
The campaign is done when the reporting project runs the three gates on its adoption worktree and reports each of its three findings gone.

### Decisions

The owner made each choice on 2026-12-03 from a decision form that gave the options and what each one loosens.

- The exit gate accepts `os._exit` by shape, not by a written reason on the line. A reason form would excuse any exit its writer chose to explain, and the shape excuses one.
- An excluded tree is declared, not read from git's own listing. A listing through git would make every `.gitignore` line an exclusion nobody reviewed, and a declared entry is a reviewed diff.
- An exclusion entry is refused when git tracks a file under its path or does not ignore the path, and an absent path is not refused. A git-ignored tree is absent in a fresh clone, so refusing an absent path would fail `ci` on every declared entry. The form the owner approved refused an absent path; the run changed that clause the same day and reported it.
- With no git work tree, a non-empty exclusion list is a config error, because nothing can show that an entry is untracked and ignored. An empty list reads no git.
- The child-environment helper is shipped inside the package, and a project does not declare a helper name of its own. A declared name would let any function stand in for the allowlist.
- ADR-K-0012 is accepted and is not edited. S3 writes a new proposed ADR, which stays proposed until the owner accepts it.
- S3 does not close queue row 253, and its proof still refuses the stand-in module of that row at the new location.

### S3 as planned

S3 starts after its contract is written: where the helper lives, where an installed package reads the allowlist from, and which import check_X accepts.
The reporting project states that its wheel ships one package, named after the project, and that nothing reads `config/project.json` at run time, so the helper and the allowlist both travel inside that package.

### What waits for the owner

- Acceptance of the ADR that S3 writes.
