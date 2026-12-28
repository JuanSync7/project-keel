---
schema: keel-doc/1
title: CMP-16 — document checks read tables through one GFM grammar
kind: design
layer: n/a
status: draft
owner: TBD
tags: [plan, template, downstream, freshness, taxonomy, effects, credentials, audit, convergence]
summary: The convergence record, slices and decisions for CMP-16.
id: docs-internals-campaigns-cmp-16
created: 2026-10-06
updated: 2026-12-28
visibility: internal
canonical: true
---

## CMP-16 — document checks read tables through one GFM grammar

`562c5c5` (CMP-10.S4) already splits `scripts/jobs/review_docs.py` `table_cells` at unescaped pipes. CMP-16 brings every reader to one table grammar, the one in `scripts/markdown_reader.py`.
keel serves engineers who start from the Copier template and keep it healthy with `make verify`; every document check reads a Markdown table through one GFM table grammar, so an escaped pipe, a borderless row or an indented table is read as a GFM renderer reads it, or a user gets a false or a missed finding.
The cap is three passes, one per slice, with three review fix rounds each. Stop at CMP-16.S3 green or the cap.

| Slice | Gap | Status |
|-------|-----|--------|
| CMP-16.S1 | `check_S` and `check_R` read tables through the GFM table reader in `scripts/markdown_reader.py`, so a borderless, indented or continuation row is judged and a table with a mismatched delimiter row is not read. No new module, no change to `_anchors` and no empty-column rule: each was measured on c497eea1 and dropped. | planned |
| CMP-16.S2 | `thought_openers`, `roster_rows` and `parse_plan` use shared table rows and cell spans. | planned |
| CMP-16.S3 | Document gates and their mutation selectors use the shared grammar. Name comparisons decode escaped pipes in cell source. | planned |

CMP-16.S1 owns the table reader in `scripts/markdown_reader.py`: `_tables` finds each table's lines and `_text_tables` returns them with their line numbers, outside fences and without quote or list markers. `_row_cells` is the one rule that splits a row, for finding a table and for reading its cells: a pipe splits after an even run of backslashes. `_pipe_table` in `scripts/check_structure.py` gives every row the header's width, and its `widths` argument keeps the written cell count for a caller that reports a short or long row.
The reader takes optional outer pipes and zero to three leading spaces, needs a delimiter row as wide as the header, and ends a table at a blank line, a new block or a line indented as code. `tests/unit/scripts/test_check_s.py`, `test_check_r.py` and `test_markdown_reader.py` pin those shapes. `tests/integration/test_defence_record_gate.py` still requires edge pipes on every defence record line.
S2 and S3 must know four things. The S2 and S3 text below names `iter_tables` and `table_cells` from a separate helper module that S1 does not build, so re-read it against `_text_tables` and `_row_cells`. `review_docs._CELL_BORDER` is still a second split rule. The reader removes no `.jinja` tag, so a tag line under a table is read as a row. A table header indented more than three spaces after the markers on its own line, as under a nested list item, is not read.

CMP-16.S2 starts from S1's commit. It owns `scripts/jobs/review_docs.py` table readers and `tests/unit/scripts/test_review_docs.py`. It owns `_cells`, `_slice_tables` and `parse_plan` in `scripts/check_structure.py`, plus `tests/unit/scripts/test_check_z.py`.
`tests/unit/scripts/test_review_docs.py` pins `review_docs.table_cells` to the shared callable. `thought_openers` splits raw cells before replacing inline code. The base order at `scripts/jobs/review_docs.py:468` hides pipe boundaries. `thought_openers` takes cells from `iter_tables` rows, so a borderless row's second cell opens its own thought, where the base reads the row as one prose line at 472. A `Removed | x` body-row regression pins separate cell thoughts. `roster_rows` takes iterator rows instead of the border predicate at 628.
Its Jinja-twin test feeds `scripts/jobs/README.md.jinja` through `shipped_markdown` and `thought_openers` and pins the cells of the `check_corpus.py` (43) and `link_corpus.py` (45) rows. The base reads each as one prose line at 472. The `review_docs.py` row (46) is the control. It tests tag-prefixed rows in `docs/guides/README.md.jinja`.
`tests/unit/scripts/test_check_z.py` pins `parse_plan` masking source spans of declaring first cells before masking prose. A borderless `CMP-1.S1 | mentions CMP-9.S9 | planned` row declares only CMP-1.S1. The base `_slice_tables` at `scripts/check_structure.py:7503` misses it. Selection alone leaves `parse_plan` at 7564 blanking Gap. `_line_scan_slices` keeps its independent regex, widened to ``^ {0,3}\|?\s*([^|`]*?)\s*\|``. `test_this_tree_is_z_clean_and_declares_what_a_line_scan_finds` compares the two readers. The module preserves escaped-pipe parity cases, fenced examples and campaign heading scope.
S2 reports every difference between the base and S2 in the tree's `run_checks` findings, `roster_rows` results and `thought_openers` results. S2 runs its owned unit tests, `tests/integration/test_gate_scope.py` and `tests/integration/test_copier_job_conflict_refusal.py` before its `make verify` gate.

CMP-16.S3 starts from S2's commit and rebases on landed CMP-11.S1.

| Owned file | Owned changes |
|---|---|
| `tests/integration/test_doc_drift.py` | It owns `shipped_docs`, `citable_docs`, `_without_tables`, `waiver_rows`, `_backticked`, `_blank_first_audience`, `_table_line_numbers` and waiver, exit, upgrade and task mutations. |
| `tests/integration/test_reference_drift.py` | It owns `_row_line` and cell-name decoding through `_first_span`. |
| `tests/integration/test_config_default_lines_docs.py` | It owns `_key_cell` and the settings-row filter. |
| `tests/integration/test_gate_evidence_record.py` | It owns `_documents`, `_text_units`, `_table_rows` and the script-roster selector at 577. |
| `tests/integration/test_canary_wiring.py` | It owns the canary-step regex at 406. |
| `tests/integration/test_copier_generation.py` | It owns the slice-row read at 501–503 after CMP-11.S1, settings deletion at 3392, feature deletion at 3406 and allowlist selection at 3624. |
| `tests/integration/test_copier_shipping.py` | It owns `_replace_row` at 322. |
| `tests/integration/test_tool_card_drift.py` | It owns `_a_card_with_a_default` at 152. |
| `tests/unit/scripts/test_corpus_owner.py` | It owns the script-roster selector at 607. |
| `tests/unit/backend/test_showcase.py` | It owns `_pillar_findings`' key regex at 215. |

S3 tests source-preserving cells and decoded names. `tests/integration/test_config_default_lines_docs.py:93–94` `_key_cell` reads source `` `config.a\|b` `` as `config.a|b`. `tests/integration/test_reference_drift.py:1458` selects that row through `_first_span` using key `config.a|b`. `tests/integration/test_doc_drift.py:835` `waiver_rows` reads source `` `waiver\|name` `` through `_backticked` as `waiver|name`. Each base reader truncates the escaped key.
`tests/integration/test_gate_evidence_record.py` pins escaped-pipe two-column rows that `_table_rows` splits or drops at 800–801. Its `_text_units` regression keeps borderless rows separate where 362 and 368 merge them. Every selector tests optional borders and zero to three spaces. Doc-drift mutations replace indexed borders at 1650, 1707 and 1793–1800 with iterator spans. Doc-drift tests cover `shipped_docs` twins. Evidence tests cover `_documents` and roster twins. Corpus-owner tests cover roster twins. Doc-drift keeps the clean and one-finding assertions at 1602, 1619, 1714 and 1717. Tool-card tests keep those assertions at 162 and 174. S3 runs every owned test module and the Copier update scenario in `tests/integration/test_update_without_app.py` before its `make verify` gate.

Each slice uses `rg` on `scripts/`, `tests/`, `agents/` and `src/` for splits, pipe regexes, border predicates and mutations. It excludes non-Markdown splits and fixture cell removal that tests malformed rows. `src/frontend/astro/src/lib/md.ts` retains its marked GFM renderer. `rg` found no Python table reader in `agents/` or `src/`. Each slice records KEEL-TABLE-PIPE-1 in the changelog. `tests/integration/test_work_trailers.py` gates its `Slice:` trailer.

`make doc-review` retains judgment of Not for truth. No test compares the table reader with a renderer's output. A hand comparison with micromark's GFM table extension and with marked left these differences. Both renderers read a table nested under a list item, and a header without a pipe above a delimiter row with pipes; the reader reads neither. The renderers disagree with each other on a list item line under a table, on a delimiter row that starts like a list item, and on an unindented line under a table inside a list item, where the reader keeps the line as a row, as marked does, because a continuation line carries no list container. The versions were micromark-extension-gfm-table 2.1.1 and marked 18.0.5. cmark-gfm itself was not run, so parity with GitHub is unverified.

Each base verdict in the S2 and S3 text is read from the code at `0796377`; none was run. CMP-10 and CMP-12.S1 own both Markdown scanners. CMP-12.S1 also owns doc-drift fence tests, review-docs tests and doc-style prose. CMP-13.S1 and CMP-13.S2 own deterministic-checks and feature rows. The coordinator merges shared entries. CMP-11 has a committed plan and unbuilt slices. CMP-11.S1 owns the slice-row read in `tests/integration/test_copier_generation.py`. CMP-11.S2 owns the feature rows in `docs/reference/features.md`. CMP-11.S3 owns `CHANGELOG.md`. CMP-16.S3 starts after CMP-11.S1 lands. CMP-16.S1 and S2 write their changelog entry and feature row the way the tree each starts from records one. They may land before or after CMP-11. Each rebase rechecks citations.
This plan adds row 76, KEEL-TABLE-PIPE-1, to `Queued after Campaign 6`.

