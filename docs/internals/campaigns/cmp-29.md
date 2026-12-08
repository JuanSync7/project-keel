---
schema: keel-doc/1
title: CMP-29 — what the vault issues reaches keel by a pinned sync
kind: design
layer: n/a
status: draft
owner: TBD
tags: [plan, template, downstream, freshness, taxonomy, effects, credentials, audit, convergence]
summary: The convergence record, slices and decisions for CMP-29.
id: docs-internals-campaigns-cmp-29
created: 2026-11-24
updated: 2026-12-08
visibility: internal
canonical: true
---

## CMP-29 — what the vault issues reaches keel by a pinned sync

Issue #39 asks for one source for what keel and the experience vault share.
The vault writes the document formats, the rule package and the playbooks, keel is where they are used, and a project generated from keel receives them with the template.
No config key or gate in keel names a vault version today: `config/project.json` holds no pin, document frontmatter carries no format version, and no gate compares a copy with its source.
The owner approved the campaign on 2026-11-24, with the playbook sync as the first slice and the version stamps as the second (queue row 210).
Issue #40, a `keel` agent on top of the synced playbooks, is a later campaign (queue row 211).
The owner approved S1 and S2 first, and on the same day confirmed S3 to S5 as the right reading of issue #39.
The cap is five slices, one pass each and three review fix rounds each under CONVENTIONS §17.
Stop at the done-condition, or at the cap.
Will not do in CMP-29: build the `keel` agent or move an existing agent under it (issue #40), reach the vault from `ci` or from a generated project's gate, write to the vault's repository, or change the vault's own publication checks.

| Slice | Gap | Status |
|-------|-----|--------|
| CMP-29.S1 | Keel cannot take a file from the vault and later prove its copy is unchanged. One playbook goes end to end: a pin in `config/project.json`, a sync that copies only the files the pin names and records each file's hash in a lock file, a gate that fails a copy that differs from the lock file, and a generated project that receives the copy and the gate. | implemented, except the first real sync and the `check-all` wiring — the sync (`make sync-playbook-copies`), the lock file, the check (`make check-playbook-copies`) and four skips keyed to the lock are on main; ADR-K-0029 is accepted, with its two questions for the owner still open; the first real sync waits for the owner's card edit (see "What waits for the owner"), and `check-playbook-copies` joins `check-all` in a commit held back from main until a playbook is pinned, because a tree with no pin would be red once the target is in `check-all` (see "What each landing leaves out"). Landing verify green at 493ffc86 (`make test-ship` 2054 s, full `make verify` 3204 s); the first landing verify, one commit earlier, failed on `tests/integration/test_doc_index.py` alone, because the docs index had no row for `playbooks/`, and 493ffc86 adds the row |
| CMP-29.S2 | A governed document does not say which version of its format it is written in, so a change to the format's fields cannot be told from an old file. Frontmatter carries a `schema:` stamp, check_A refuses a version it does not know, and an ADR records one way to name a format version across keel and the vault. | implemented — a governed document carries `schema: keel-doc/1` in its frontmatter, check_A refuses a version it does not know, and ADR-K-0028 (accepted) records the `family/n` naming; the automatic resolution of a stamp-line conflict on update left the slice and is queue row 212, so a project that edited a document's first key resolves that conflict by hand (see "What each landing leaves out"). Done — landing verify green at 493ffc86 |
| CMP-29.S3 | Issue #39 names the eval and gate schemas as the formats whose definition has one owner file. Each other format keel writes gets one definition file, and the S1 sync pins the vault's version of it. | implemented, except the pin and document frontmatter's owner file — the list-wide gate over the eight formats issue #39 names (`tests/integration/test_format_owners_gate.py`), the tool spec's owner file and the module docstring header's owner file are on main; document frontmatter has no owner file and stays a row with a reason (queue row 225); the agent surface's owner file is named by no config key and stays a row with a reason (queue row 223); the pin of the vault's version waits for a format manifest the vault publishes (see "S3 as planned" and "What each landing leaves out"). Landing verify green at 188e9b2e (`make test-ship` 2063 s, full `make verify` 3231 s) |
| CMP-29.S4 | Keel tracks no copy of the vault's rule package. The S1 sync pins and copies it, and the S1 gate holds the copy. | planned |
| CMP-29.S5 | A fix found in a keel project has no path back to the vault. A keel project writes a report in the vault's feedback format for the vault to review, and one change goes each way through the sync. | planned |
| CMP-29.S6 | The owner's code review of the S2 and S3 code on main found four defects, and each is reproduced on a scratch copy of main. Under `copier update`, a refusal of `scripts/jobs/stamp_docs.py` does not name the command that finishes the update. The stamp job passes over a document whose opening line check_A reads as frontmatter. A failed write in the stamp job ends in a traceback and not in a reported exit. `scripts/check_structure.py` `_tool_spec_schema_problem` accepts an owner file whose `required` list drops `public_api`. Each defect gets a failing test first and a fix for its class. | implemented — each of the four defects has a failing test and a fix for its class: a refusal that says to run a job again names the finish command under `copier update`; the stamp writer judges a document's opening by check_A's own reader; a failed write ends in a reported exit, leaves the file as it was and names a leftover temporary; the tool spec's owner file must require every key check_F always refused, `public_api` among them. Landing verify green at b52a4604 (`make test-ship` 2177 s, full `make verify` 3349 s) |

### Done-condition

A slice is done when its landing verify is green.
The campaign is done when a project generated from the template names the vault version of every format it writes, `make verify` checks those pins, and one change has gone each way through the sync (issue #39).

### Decisions

The owner made the first four on 2026-11-24; the fifth and sixth are issue #39's, and the seventh was a proposal the owner accepted with ADR K-0028.
The owner then handed the three decisions that were open to the run, and the last three record what the run ruled on 2026-11-24.

- Issue #39 is one campaign and issue #40 is the next, because the agent of #40 is built from playbooks that only this sync delivers.
- S1 is the sync and its gate, proven on one playbook, before the version stamps. Issue #39 orders formats, then rules, then playbooks; the sync comes first because every later slice delivers through it.
- A synced playbook may be public. Keel is a public repository, and the playbooks are shown as an example of how a playbook works in a project.
- `ci` never reaches the vault. The gate compares the copies with the lock file, and both are in the tree; only the sync reads the vault, and a person runs it.
- A sync copies only the files that a published card's `reveal` list names, and copies nothing from a draft card. Issue #39 names the public site's playbook sync as the model, and this is that sync's rule: only the vault's owner adds a file to a card, and a sync never does.
- The sync writes into keel and never into the vault. A change for the vault travels as a report the vault reviews before it changes anything (S5).
- The version name is `family/n`, such as `keel-doc/1`, and not a `schema` path with a separate `schema_version`: one value names the format and its version, and issue #39 gives it as the vault's style. S2 wrote it as a proposal in ADR K-0028, which the owner has since accepted.
- S1 syncs the `review` playbook and the `agent` playbook first. The `review` playbook opens a file of the `agent` playbook, so one without the other holds a dead path. The vault's rule package is not the first source: it has no card and no manifest of the shape the sync reads, so taking it is S4's own work.
- The copies live in a top-level `playbooks/` directory, one folder for each playbook, declared as a CONVENTIONS §2 row. A `structure.extra_toplevel` entry declares a directory only keel has, and this one ships to every generated project. A directory under `agents/` would settle a layout that issue #40 owns.
- A gate that enforces how keel's own files are written skips a path the lock file records, never the `playbooks/` prefix, and a gate that stops harm stays on it. A copy cannot be edited here to satisfy a keel rule, so the first kind can only fail; a copy that fails the second kind is refused at the sync. S1 fixes the list of skipped gates by running each gate over the two playbooks' files, and records the list in ADR-K-0029, which landed proposed and which the owner has since accepted.

### S1 as planned

- The pin names a playbook and the digest in the vault's manifest for it. The sync refuses a vault whose manifest carries another digest, so taking a new version is a change to the pin.
- A copy is the vault's file byte for byte. The site's sync rewrites paths inside one file; keel keeps the playbooks in sibling folders as the vault does, so the paths a playbook names resolve without a rewrite, and a copy's hash is the one the vault's manifest gives.
- The vault's digest covers every file of a playbook, revealed or not, so a gate that sees only the copies cannot recompute it. The sync checks the digest against the vault and records it in the lock file; the gate holds the pin to the lock file and the lock file to the copies.
- The vault's path is an argument of the sync and never a configured value, so no host path enters the tree.
- The gate fails when no playbook is pinned or the lock file records no copy, because a check of nothing is not a pass. S1 was planned to land with the first real sync for that reason. It landed before one, with the check kept out of `check-all` (see "What each landing leaves out").

### S3 as planned

- S3 closes its list to the eight formats issue #39 names: document frontmatter, module docstring header, tool spec, gate record, eval case, eval report, traceability matrix and agent surface.
- When S3 began, five of the eight had one owner file: the gate record (`evidence.schema`), the eval case and the eval report (`evals.case_schema` and `evals.report_schema`), the traceability matrix (`traceability.matrix_schema`) and the agent surface (`config/agent_surface/aad-v1.0.schema.json`, generated from the `AadDescriptor` model and named by no config key). Three had none: the tool spec, document frontmatter and the module header.
- The first cut adds the list-wide gate, `tests/integration/test_format_owners_gate.py`, and the tool spec's owner file. The second cut adds the module header's owner file. The gate reads `config/project.json` `format_owners`, where each of the eight formats names the config key that holds its owner file's path, or a written reason it has none, and it fails a format with both or neither, a file that does not parse and two formats that share a file.
- The tool spec's owner file is the one with the fewest readers: `check_F` in `scripts/check_structure.py` is the only one, and it reads the `tool_effect` vocabulary and the required keys from the file, never from a literal.
- The module header's owner file, `config/module_header/module-header.schema.json`, is named by `config/project.json` `module_header.schema`. It owns the nine header keys, the `effect` words and the `rerun` words, and `check_O` and `check_V` read it through the loader, so a missing or malformed file is one error naming the key. `scripts/corpus_level.py` does not import the config loader (of the project it imports only `scripts/module_identity.py`), so it does not read the file and keeps its own key list, which a test holds to a subset of the file's keys. The module header moved from `reasons` to `owners` in `format_owners`.
- Document frontmatter stays a row with a reason: queue row 225 says what keeps it from an owner file. The agent surface also stays a row with a reason (queue row 223). The `effect` words of a tool spec, a module header and a runtime step stay three lists (queue row 224).
- S3 names no version for the tool spec or the module header and renames no key of an existing record. ADR K-0028 is accepted and covers governed documents only, so how a record names its schema and version (`schema` beside `schema_version`, or the `family/n` value) is the owner's decision.
- The half of S3 that pins the vault's version of a format waits for a format manifest the vault publishes, which keel does not hold. The slice ends "implemented, except the pin and document frontmatter's owner file".

### What each landing leaves out

- CMP-29.S2 lands without the automatic stamp-line rule. A project that edited a document's first frontmatter key gets a conflict at the stamp line on update and resolves it by hand, as ADR K-0028 says. The rule is queued as row 212; the cases that pin today's behaviour are in `tests/integration/test_stamp_conflicts.py` and `tests/integration/test_copier_doc_stamp.py`.
- The limits of the date rule, the notes of the S2 review, the quoted spelling of other keys and the byte-order mark are queued as rows 213, 214, 218 and 219.
- CMP-29.S1 lands without `check-playbook-copies` in `check-all`. The wiring waits in a commit held back from main until the first playbook pin exists, because `check-all` would be red with no pin once the target is in it. The wiring edits `Makefile`, `docs/guides/deterministic-checks.md`, `docs/guides/limits-and-troubleshooting.md`, `docs/reference/features.md` and `src/backend/showcase/_data.py`, and adds the fragment `docs/reference/features.d/02-checker-scripts/000014-scripts%2Fplaybook_copies.py.part`. The commit that adds the wiring also turns two sentences back to the present tense: the "Check" entry of the playbook section in `docs/guides/deterministic-checks.md` and the first consequence of ADR K-0029, which both say today that `check-all` does not run the check yet.
- The S1 wording gap, the end-to-end case for a generated project, the copied runner scripts that check_X does not read and a copies directory inside `tests.cache_dir` are queued as rows 215, 216, 217 and 220.
- ADRs K-0028 and K-0029 landed proposed, and the owner has since accepted both. The two questions ADR K-0029 puts to the owner stay open.
- CMP-29.S3 lands without an owner file for document frontmatter and without the pin of the vault's version of a format. Queue row 225 says what keeps document frontmatter from an owner file, and the pin waits for a format manifest the vault publishes.
- Five more gaps found by S3 are queued: the `traceability` block that `scripts/traceability.py` does not read through the loader (row 222), the agent surface's owner file that no config key names (row 223), the three lists of `effect` words (row 224), the NUL byte in a repo path (row 226) and the layer note (row 227).
- CMP-29.S6 lands with eight findings queued and not built: rows 232, 233, 235 and 238 from the code review that named its four defects, and rows 236, 237, 239 and 247, which the repair itself found.

### What waits for the owner

- **The card edit in the vault.** The cards of the `review` and `agent` playbooks reveal no file today, and a sync copies only a revealed file. Only the vault's owner adds a file to a card. The proposed lists are every file of each playbook except its card: 11 files of `review` and 9 files of `agent`. S1 copies no vault file before the owner edits the two cards and confirms the lists by name and count.
- **The ADR for the skipped gates.** CONVENTIONS §9 rules out vendoring a tool, and the copies include check scripts that ship to every generated project. ADR K-0029 is accepted: it records the list of skipped jobs and leaves the section 9 exception as an open question for the owner. S1's sync and check are on main with no copy in the tree, and the first real sync waits for the owner to answer the ADR's open questions.

### What the measurements found

- The sync and the check ran against the vault's real manifests before any wiring, in a scratch tree that was never committed. Eight playbooks whose cards already reveal files gave 72 copies; every sync and the check passed, and a second sync left the lock file byte for byte the same.
- `scripts/jobs/restamp_docs.py` rewrites `updated:` in any Markdown file that carries one, and `copier.yml` runs it on every render, so a copied document with that key would stop matching the lock file in a generated project. Neither of the two playbooks holds such a file today, and the stamper skips a path the lock records.
- `scripts/check_structure.py` `IGNORE_DIRS` cannot carry the skip. It holds names and not paths, check_B refuses a declared top-level directory with such a name, and the exit, banned-API, swallowed-error, child-environment and committed-secrets gates read the tree through the same walk and would stop seeing the copied scripts.
- The wiring found that two jobs rewrite governed Markdown: `restamp_docs` and the S2 `stamp_docs`. Both now skip a path the lock records, and both stop with a usage failure on a lock they cannot read, writing nothing. Each skip is pinned from both sides on a temporary tree: the recorded file keeps its bytes and an unrecorded neighbour in the same folder is rewritten.
- A tree with no pin is red by design in `check-playbook-copies`, so the effect-proof sweep excuses that one target by name, and `make check-all` is red in such a tree only once the target joins it (see "What each landing leaves out").
- The exit gate's shell walk is not skipped, because no shell copy is known. The roster in `playbooks/README.md` is empty in the template and goes red after the first sync, when the lock and the copy folders become members.
