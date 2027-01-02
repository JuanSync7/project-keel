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
updated: 2027-01-02
visibility: internal
canonical: true
---

## CMP-16 — document checks read tables through one GFM grammar

CMP-16 brings every reader to one table grammar, the one in `scripts/markdown_reader.py`.
keel serves engineers who start from the Copier template and keep it healthy with `make verify`; every document check reads a Markdown table through one GFM table grammar, so an escaped pipe, a borderless row or an indented table is read as a GFM renderer reads it, or a user gets a false or a missed finding.
The cap is three passes, one per slice, with three review fix rounds each. The campaign ends at CMP-16.S2, because CMP-16.S3 is dropped.

| Slice | Gap | Status |
|-------|-----|--------|
| CMP-16.S1 | `check_S` and `check_R` read tables through the GFM table reader in `scripts/markdown_reader.py`, so a borderless, indented or continuation row is judged and a table with a mismatched delimiter row is not read. No new module, no change to `_anchors` and no empty-column rule: each was measured on c497eea1 and dropped. | done |
| CMP-16.S2 | `thought_openers`, `roster_rows` and `parse_plan` use shared table rows and cell spans. | done |
| CMP-16.S3 | Document gates and their mutation selectors use the shared grammar. Name comparisons decode escaped pipes in cell source. | dropped |

CMP-16.S1 owns the table reader in `scripts/markdown_reader.py`: `_tables` finds each table's lines and `_text_tables` returns them with their line numbers, outside fences and without quote or list markers. `_row_cells` is the one rule that splits a row, for finding a table and for reading its cells: a pipe splits after an even run of backslashes. `_pipe_table` in `scripts/check_structure.py` gives every row the header's width, and its `widths` argument keeps the written cell count for a caller that reports a short or long row.
The reader takes optional outer pipes and zero to three leading spaces, needs a delimiter row as wide as the header, and ends a table at a blank line, a new block or a line indented as code. `tests/unit/scripts/test_check_s.py`, `test_check_r.py` and `test_markdown_reader.py` pin those shapes. `tests/integration/test_defence_record_gate.py` still requires edge pipes on every defence record line.
S3 must know three things. The S3 text below names `iter_tables` from a separate helper module that S1 does not build, so re-read it against `_text_tables` and `_row_cells`. The reader removes no `.jinja` tag, so a tag line under a table is read as a row, and so is prose that follows that tag line with no blank line. A table header indented more than three spaces after the markers on its own line, as under a nested list item, is not read.

CMP-16.S2 starts from S1's commit. It owns the table readers in `scripts/jobs/review_docs.py`, `_slice_tables` and `parse_plan` in `scripts/check_structure.py`, and `tests/unit/scripts/test_review_docs.py` and `test_check_z.py`. All three readers take their tables from `_text_tables` and split rows with `_row_cells`: outside a fence, outer pipes optional, inside a quote or list item, and only under a delimiter row as wide as the header.
`thought_openers` splits each table row as written and then reads a code span as one word, so a pipe inside a code span splits the row. A table row is judged on as many cells as its header has, and a row that a template tag opens on every cell. A line that starts with a pipe outside any table is judged on each of its cells. `roster_rows` reads the first table whose header stands after the `## What ships here` line and before the next `## ` line, neither of them inside a fence. A row of dashes under the delimiter row is a member row, and `not_for` is the cell's source, escaped pipes included. `parse_plan` masks only the first cell of each body row from the prose it scans for mentions, and reads an escaped pipe in that cell as a pipe. It reads a campaign heading indented by up to three spaces or inside a quote; a quoted heading scopes only a table its quote still holds, and closes no heading quoted less than itself.
`_line_scan_slices` in `test_check_z.py` stays a second reader that takes the first field of every line, after blanks, quote marks and one leading pipe, so a plan doc line that opens with a slice id and that `parse_plan` does not declare fails `test_this_tree_is_z_clean_and_declares_what_a_line_scan_finds`.
Not covered: backticks that pair across two cells of a plan row still hide a slice reference.
Not covered: an HTML comment that holds a pipe inside a roster row shifts the later cells.
Not covered: in a quoted plan, a paragraph line without its quote mark between the campaign heading and the table is read as the end of the quote, so check_Z reports the table as under no campaign. A tab after the quote mark does the same.
On the tree S2 starts from, the `check_structure.py` output, the `roster_rows` rows, the change openers and each document's `parse_plan` result are the same before and after. `thought_openers` differs in three `.md.jinja` files only: rows that open with a template tag split into cells, and tag lines and the prose under one table are read as rows.

The owner dropped CMP-16.S3, so its test-side readers keep their own table splits and the text below records the plan that was not built.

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

Each base verdict in the S3 text is read from the code at `0796377`; none was run. CMP-10 and CMP-12.S1 own both Markdown scanners. CMP-12.S1 also owns doc-drift fence tests, review-docs tests and doc-style prose. CMP-13.S1 and CMP-13.S2 own deterministic-checks and feature rows. The coordinator merges shared entries. CMP-11 has a committed plan and unbuilt slices. CMP-11.S1 owns the slice-row read in `tests/integration/test_copier_generation.py`. CMP-11.S2 owns the feature rows in `docs/reference/features.md`. CMP-11.S3 owns `CHANGELOG.md`. CMP-16.S3 starts after CMP-11.S1 lands. CMP-16.S1 and S2 write their changelog entry and feature row the way the tree each starts from records one. They may land before or after CMP-11. Each rebase rechecks citations.
This plan adds row 76, KEEL-TABLE-PIPE-1, to `Queued after Campaign 6`.

