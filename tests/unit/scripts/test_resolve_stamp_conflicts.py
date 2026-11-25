"""
title: Unit — resolve_stamp_conflicts (the rule that settles a stamp-only conflict)
kind: tests
layer: n/a
summary: The pure half of scripts/jobs/resolve_stamp_conflicts.py, pinned: `resolve_stamp_conflict` resolves a file copier left conflicted only when its markers make exactly one hunk, each side of it is one line, that line is the frontmatter `updated:` value on both sides (read through review_docs' `updated_span`), the two sides differ in nothing else, and both values are real calendar dates. It then returns the project's text with the later date, the base section ignored and the line endings kept. Every other shape -- a content hunk beside the stamp, a two-line side, a body line that reads `updated:`, CRLF on one side only, unbalanced markers, bytes that are not UTF-8, a date the regex admits but the calendar refuses -- is refused with a reason from the module's closed vocabulary, never half-resolved.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

import resolve_stamp_conflicts as rsc  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

# copier 9.x passes these labels to `git merge-file -L`; the job must not rely
# on them, which test_marker_labels_are_not_hardcoded holds it to.
# Spelled as repetitions so this file holds no marker text, which a tree scan
# for leftover conflicts (test_copier_update.py's) would read as one.
_LT, _BAR, _EQ, _GT = ("<" * 7, "|" * 7, "=" * 7, ">" * 7)
_OURS = _LT + " before updating\n"
_BASE = _BAR + " last update\n"
_SPLIT = _EQ + "\n"
_THEIRS = _GT + " after updating\n"

_HEAD = "---\ntitle: t\nowner: TBD\n"
_TAIL = "---\n\n# t\n\nbody line\n\nmore body\n"


def _doc(date):
    return _HEAD + "updated: %s\n" % date + _TAIL


def _hunk(ours, theirs, base=None):
    """One conflict hunk, each side a list of lines (with their newlines)."""
    out = _OURS + "".join(ours)
    if base is not None:
        out += _BASE + "".join(base)
    return out + _SPLIT + "".join(theirs) + _THEIRS


def _stamp_conflict(ours, theirs, base=None):
    return (
        _HEAD
        + _hunk(
            ["updated: %s\n" % ours],
            ["updated: %s\n" % theirs],
            None if base is None else ["updated: %s\n" % base],
        )
        + _TAIL
    )


def _b(text):
    return text.encode("utf-8")


def _run(text):
    data = text if isinstance(text, bytes) else _b(text)
    return rsc.resolve_stamp_conflict(data)


@pytest.mark.parametrize(
    "ours, theirs",
    [("2026-03-03", "2026-02-02"), ("2026-02-02", "2026-03-03")],
    ids=["ours_later", "theirs_later"],
)
def test_a_lone_stamp_hunk_resolves_to_the_later_date(ours, theirs):
    out, reason = _run(_stamp_conflict(ours, theirs))
    assert reason == rsc.RESOLVED
    assert out == _b(_doc("2026-03-03"))


def test_equal_dates_resolve_to_that_date():
    """The identical-sides shape a restamp inside a conflicted document left in
    the 7f0a68b rehearsal: no reader can pick a side, but both say the same."""
    out, reason = _run(_stamp_conflict("2026-10-08", "2026-10-08"))
    assert reason == rsc.RESOLVED
    assert out == _b(_doc("2026-10-08"))


@pytest.mark.parametrize(
    "base",
    [
        ["updated: 2026-01-01\n"],
        # zdiff3 moves common lines out of the hunk but keeps the whole base.
        ["owner: TBD\n", "updated: 2026-01-01\n", "---\n"],
        [],
    ],
    ids=["diff3", "zdiff3", "empty_base"],
)
def test_the_diff3_base_section_is_ignored(base):
    plain, _ = _run(_stamp_conflict("2026-02-02", "2026-03-03"))
    text = (
        _HEAD
        + _hunk(["updated: 2026-02-02\n"], ["updated: 2026-03-03\n"], base)
        + _TAIL
    )
    out, reason = _run(text)
    assert reason == rsc.RESOLVED
    assert out == plain


def test_crlf_on_both_sides_keeps_crlf():
    text = _stamp_conflict("2026-02-02", "2026-03-03").replace("\n", "\r\n")
    out, reason = _run(text)
    assert reason == rsc.RESOLVED
    assert out == _b(_doc("2026-03-03").replace("\n", "\r\n"))
    lines = out.split(b"\n")
    assert all(line.endswith(b"\r") for line in lines[:-1]), lines
    assert lines[-1] == b""


@pytest.mark.parametrize(
    "labels",
    [
        (_LT + " ours\n", _BAR + " base\n", _GT + " theirs\n"),
        (_LT + "\n", _BAR + "\n", _GT + "\n"),
    ],
    ids=["other_labels", "no_labels"],
)
def test_marker_labels_are_not_hardcoded(labels):
    """The markers are read as `git merge-file` writes them with any label (or
    none): copier's 'before updating' / 'after updating' are its choice."""
    open_, base, close = labels
    text = (
        _HEAD
        + open_
        + "updated: 2026-02-02\n"
        + base
        + "updated: 2026-01-01\n"
        + _SPLIT
        + "updated: 2026-03-03\n"
        + close
        + _TAIL
    )
    out, reason = _run(text)
    assert reason == rsc.RESOLVED
    assert out == _b(_doc("2026-03-03"))


def test_a_setext_underline_outside_the_hunk_is_content():
    """A Markdown heading underlined with exactly seven `=` is a line of the
    document, not a marker, when no hunk is open."""
    tail = "---\n\nTitle\n" + _EQ + "\n\nbody\n"
    text = _HEAD + _hunk(["updated: 2026-02-02\n"], ["updated: 2026-03-03\n"]) + tail
    out, reason = _run(text)
    assert reason == rsc.RESOLVED
    assert out == _b(_HEAD + "updated: 2026-03-03\n" + tail)


_STAMP = _hunk(["updated: 2026-02-02\n"], ["updated: 2026-03-03\n"])
_CONTENT = _hunk(["body line ours\n"], ["body line theirs\n"])

_NOT_STAMP_ONLY = [
    (
        "stamp_plus_content_hunk",
        _HEAD + _STAMP + "---\n\n# t\n\n" + _CONTENT + "\nmore body\n",
        rsc.MORE_THAN_ONE_HUNK,
    ),
    (
        "two_hunks",
        _doc("2026-01-01")
        .replace("body line\n", _CONTENT)
        .replace("more body\n", _hunk(["more ours\n"], ["more theirs\n"])),
        rsc.MORE_THAN_ONE_HUNK,
    ),
    (
        "stamp_and_adjacent_line",
        "---\ntitle: t\n"
        + _hunk(
            ["owner: us\n", "updated: 2026-02-02\n"],
            ["owner: TBD\n", "updated: 2026-03-03\n"],
        )
        + _TAIL,
        rsc.SIDE_NOT_ONE_LINE,
    ),
    (
        "empty_side",
        _HEAD + _hunk([], ["updated: 2026-03-03\n"]) + _TAIL,
        rsc.SIDE_NOT_ONE_LINE,
    ),
    (
        "multi_line_side",
        _HEAD
        + _hunk(
            ["updated: 2026-02-02\n"],
            ["updated: 2026-03-03\n", "status: draft\n", "tags: [x]\n"],
        )
        + _TAIL,
        rsc.SIDE_NOT_ONE_LINE,
    ),
    (
        "body_updated_line",
        _HEAD
        + "updated: 2026-01-01\n---\n\n# t\n\n"
        + _hunk(["updated: 2026-02-02\n"], ["updated: 2026-03-03\n"])
        + "\nmore body\n",
        rsc.NOT_THE_STAMP_LINE,
    ),
    (
        "one_line_content_hunk",
        _doc("2026-01-01").replace("body line\n", _CONTENT),
        rsc.NOT_THE_STAMP_LINE,
    ),
    (
        "second_updated_key_after_the_hunk",
        _HEAD + _STAMP + "reviewed: x\nupdated: 2020-01-01\n" + _TAIL,
        rsc.DUPLICATE_UPDATED,
    ),
    (
        "stamp_spacing",
        _HEAD + _hunk(["updated:   2026-02-02\n"], ["updated: 2026-03-03\n"]) + _TAIL,
        rsc.DIFFERS_OUTSIDE_STAMP,
    ),
    (
        "crlf_one_side",
        _HEAD + _hunk(["updated: 2026-02-02\r\n"], ["updated: 2026-03-03\n"]) + _TAIL,
        rsc.LINE_ENDINGS_DIFFER,
    ),
    (
        "unbalanced_markers",
        _HEAD
        + _OURS
        + "updated: 2026-02-02\n"
        + _SPLIT
        + "updated: 2026-03-03\n"
        + _TAIL,
        rsc.UNBALANCED,
    ),
    (
        "stray_close_marker",
        _doc("2026-01-01") + _THEIRS,
        rsc.UNBALANCED,
    ),
    (
        "non_utf8",
        _b(_stamp_conflict("2026-02-02", "2026-03-03")).replace(
            b"body line", b"body \xff line"
        ),
        rsc.NOT_UTF8,
    ),
    ("no_markers", _doc("2026-01-01"), rsc.NO_HUNK),
    (
        "no_frontmatter",
        _hunk(["updated: 2026-02-02\n"], ["updated: 2026-03-03\n"]) + "body\n",
        rsc.NO_FIELD,
    ),
    (
        "bare_updated_key",
        _HEAD + _hunk(["updated:\n"], ["updated: 2026-03-03\n"]) + _TAIL,
        rsc.NO_FIELD,
    ),
]


@pytest.mark.parametrize(
    "text, reason",
    [(t, r) for _, t, r in _NOT_STAMP_ONLY],
    ids=[i for i, _, _ in _NOT_STAMP_ONLY],
)
def test_a_conflict_that_is_not_stamp_only_is_left(text, reason):
    out, got = _run(text)
    assert out is None
    assert got == reason
    assert got in rsc.REFUSALS


@pytest.mark.parametrize("side", ["ours", "theirs"])
@pytest.mark.parametrize(
    "bad",
    ["2026-13-40", "TBD", "2026-02-30", '""'],
    ids=["2026-13-40", "TBD", "2026-02-30", "empty"],
)
def test_a_malformed_date_is_left_and_named(bad, side):
    """Never the parsable side: a stamp that is not a date is the operator's.
    2026-02-30 passes ISO_DATE and fails the calendar, so the check is not the
    regex alone."""
    good = "2026-03-03"
    ours, theirs = (bad, good) if side == "ours" else (good, bad)
    out, reason = _run(_stamp_conflict(ours, theirs))
    assert out is None
    assert reason == rsc.UNPARSABLE_DATE


def test_the_field_is_read_through_review_docs(monkeypatch):
    """The field grammar is review_docs' `updated_span`, the reader the restamp
    writer and check_Q share; the job carries no regex of its own for it."""
    monkeypatch.setattr(rsc.review_docs, "updated_span", lambda text: None)
    out, reason = _run(_stamp_conflict("2026-02-02", "2026-03-03"))
    assert out is None
    assert reason == rsc.NO_FIELD


_STAMP_INSERT = "schema: keel-doc/1\n"


def _insert_sides(title="title: t\n", updated="2026-01-01", base_title="title: t\n"):
    """(base, template) bytes: the template is the base plus the stamp line as
    the first key and a later `updated:`."""
    base = "---\n" + base_title + "updated: " + updated + "\n" + _TAIL
    template = "---\n" + _STAMP_INSERT + base_title + "updated: 2026-03-03\n" + _TAIL
    return _b(base), _b(template)


def _insert_conflict(ours_lines, theirs_lines, updated="2026-02-02"):
    return _b(
        "---\n" + _hunk(ours_lines, theirs_lines) + "updated: " + updated + "\n" + _TAIL
    )


def _project(ours_lines, updated="2026-02-02"):
    """Stage 2: the project's text, which the hunk's project side is part of."""
    return _b("---\n" + "".join(ours_lines) + "updated: " + updated + "\n" + _TAIL)


_MINE = ["title: mine\n"]


def _insert(ours_lines=_MINE, theirs_lines=(_STAMP_INSERT, "title: t\n"), **kw):
    """(data, base, template, project) for the ordinary stamp-insert conflict."""
    base, template = _insert_sides()
    return (
        _insert_conflict(ours_lines, list(theirs_lines), **kw),
        base,
        template,
        _project(ours_lines, **kw),
    )


def test_a_template_stamp_beside_an_edited_first_key_resolves_to_stage_two_plus_the_stamp():
    out, reason = rsc.resolve_stamp_insert_conflict(*_insert())
    assert reason == rsc.RESOLVED
    assert out == _b(
        "---\n" + _STAMP_INSERT + "title: mine\nupdated: 2026-03-03\n" + _TAIL
    )


def test_the_result_is_built_from_stage_two_not_from_the_work_tree_text():
    """Only the hunk's count and the project side's equality come from the
    markers; the bytes written are stage 2's."""
    data, base, template, project = _insert(["title: mine\n", "owner: me\n"])
    out, reason = rsc.resolve_stamp_insert_conflict(data, base, template, project)
    assert reason == rsc.RESOLVED
    assert out.decode() == (
        "---\n"
        + _STAMP_INSERT
        + "title: mine\nowner: me\nupdated: 2026-03-03\n"
        + _TAIL
    )


def test_the_project_keeps_a_later_updated_than_the_templates():
    out, _ = rsc.resolve_stamp_insert_conflict(*_insert(updated="2026-05-05"))
    assert b"updated: 2026-05-05\n" in out


def test_crlf_in_the_project_gives_the_stamp_a_crlf():
    data, base, template, project = _insert()
    out, reason = rsc.resolve_stamp_insert_conflict(
        data.replace(b"\n", b"\r\n"), base, template, project.replace(b"\n", b"\r\n")
    )
    assert reason == rsc.RESOLVED
    assert out.startswith(b"---\r\n" + _b(_STAMP_INSERT).rstrip() + b"\r\n")


def _case(name, data, base, template, project, reason):
    return (name, data, base, template, project, reason)


_NOT_STAMP_INSERT = [
    _case(
        "template_changed_a_line_too",
        _insert_conflict(_MINE, [_STAMP_INSERT, "title: new\n"]),
        _insert_sides()[0],
        _insert_sides()[1].replace(b"title: t", b"title: new"),
        _project(_MINE),
        rsc.NOT_THE_STAMP_INSERT,
    ),
    _case(
        "template_inserted_another_key",
        _insert()[0],
        _insert_sides()[0],
        _insert_sides()[1].replace(b"title: t", b"owner: x\ntitle: t"),
        _project(_MINE),
        rsc.NOT_THE_STAMP_INSERT,
    ),
    _case(
        "template_adds_no_stamp",
        _insert_conflict(_MINE, ["title: new\n"]),
        _insert_sides()[0],
        _insert_sides()[0].replace(b"title: t", b"title: new"),
        _project(_MINE),
        rsc.NOT_THE_STAMP_INSERT,
    ),
    _case(
        "stamp_line_with_a_trailing_character",
        _insert()[0],
        _insert_sides()[0],
        _insert_sides()[1].replace(b"keel-doc/1", b"keel-doc/1 x"),
        _project(_MINE),
        rsc.NOT_THE_STAMP_INSERT,
    ),
    _case(
        "base_already_has_a_schema_key",
        _insert()[0],
        _insert_sides()[0].replace(b"---\ntitle", b"---\nschema: keel-doc/1\ntitle", 1),
        _insert_sides()[1],
        _project(_MINE),
        rsc.NOT_THE_STAMP_INSERT,
    ),
    _case(
        "project_already_has_a_schema_key",
        _insert_conflict(["schema: other/9\n", "title: mine\n"], [_STAMP_INSERT]),
        *_insert_sides(),
        _project(["schema: other/9\n", "title: mine\n"]),
        rsc.ALREADY_STAMPED,
    ),
    _case(
        "project_has_a_double_quoted_schema_key",
        _insert_conflict(['"schema": keel-doc/1\n', "title: mine\n"], [_STAMP_INSERT]),
        *_insert_sides(),
        _project(['"schema": keel-doc/1\n', "title: mine\n"]),
        rsc.QUOTED_SCHEMA_KEY,
    ),
    _case(
        "project_has_a_single_quoted_schema_key",
        _insert_conflict(["'schema': keel-doc/1\n", "title: mine\n"], [_STAMP_INSERT]),
        *_insert_sides(),
        _project(["'schema': keel-doc/1\n", "title: mine\n"]),
        rsc.QUOTED_SCHEMA_KEY,
    ),
    _case(
        "work_tree_differs_from_stage_two",
        _insert()[0],
        *_insert_sides(),
        _project(["title: by hand\n"]),
        rsc.PROJECT_SIDE_DIFFERS,
    ),
    _case(
        "project_has_no_updated_field",
        _insert_conflict(_MINE, [_STAMP_INSERT, "title: t\n"]).replace(
            b"updated: 2026-02-02\n", b""
        ),
        *_insert_sides(),
        _project(_MINE).replace(b"updated: 2026-02-02\n", b""),
        rsc.NO_FIELD,
    ),
    _case(
        "project_date_is_not_a_date",
        _insert_conflict(_MINE, [_STAMP_INSERT, "title: t\n"], updated="TBD"),
        *_insert_sides(),
        _project(_MINE, updated="TBD"),
        rsc.UNPARSABLE_DATE,
    ),
    _case(
        "project_has_a_second_updated_key",
        _insert()[0].replace(b"---\n\n# t", b"updated: 2020-01-01\n---\n\n# t"),
        *_insert_sides(),
        _project(_MINE).replace(b"---\n\n# t", b"updated: 2020-01-01\n---\n\n# t"),
        rsc.DUPLICATE_UPDATED,
    ),
    _case(
        "two_hunks",
        _insert_conflict(_MINE, [_STAMP_INSERT, "title: t\n"]).replace(
            b"more body", _b(_hunk(["a\n"], ["b\n"]))
        ),
        *_insert_sides(),
        _project(_MINE),
        rsc.MORE_THAN_ONE_HUNK,
    ),
    _case(
        "non_utf8_template",
        _insert()[0],
        _insert_sides()[0],
        _insert_sides()[1] + b"\xff",
        _project(_MINE),
        rsc.NOT_UTF8,
    ),
]


@pytest.mark.parametrize(
    "data, base, template, project, reason",
    [c[1:] for c in _NOT_STAMP_INSERT],
    ids=[c[0] for c in _NOT_STAMP_INSERT],
)
def test_a_conflict_that_is_not_the_stamp_insert_is_left(
    data, base, template, project, reason
):
    out, got = rsc.resolve_stamp_insert_conflict(data, base, template, project)
    assert out is None
    assert got == reason


def test_a_project_with_no_closed_block_has_its_own_reason():
    """The hunk sits in a body the project never closed its block above."""
    text = (
        "no frontmatter\n" + _hunk(["a\n"], [_STAMP_INSERT]) + "updated: 2026-02-02\n"
    )
    base, template = _insert_sides()
    project = _b("no frontmatter\na\nupdated: 2026-02-02\n")
    out, got = rsc.resolve_stamp_insert_conflict(_b(text), base, template, project)
    assert (out, got) == (None, rsc.NO_FRONTMATTER)


def test_the_reasons_are_a_closed_vocabulary():
    """Every reason the job can print is a member of REASONS, once."""
    assert isinstance(rsc.REASONS, tuple)
    assert len(set(rsc.REASONS)) == len(rsc.REASONS)
    assert rsc.RESOLVED in rsc.REASONS
    assert set(rsc.REFUSALS) | set(rsc.SKIPS) | {rsc.RESOLVED} == set(rsc.REASONS)
    used = (
        {r for _, _, r in _NOT_STAMP_ONLY}
        | {rsc.UNPARSABLE_DATE}
        | {c[-1] for c in _NOT_STAMP_INSERT}
        | {rsc.NO_FRONTMATTER}
    )
    assert used == set(rsc.REFUSALS), "a refusal no test reaches"


@pytest.mark.parametrize(
    "first", [False, True], ids=["parent_escape", "abort_before_write"]
)
def test_parent_escape(escaped, monkeypatch, first):
    root, outside = escaped
    before = (
        "---\n"
        + "<" * 7
        + " ours\nupdated: 2020-01-01\n"
        + "=" * 7
        + "\nupdated: 2021-01-01\n"
        + ">" * 7
        + " theirs\n---\n"
    ).encode()
    sentinel = outside / "z.md"
    sentinel.write_bytes(before)
    paths = ["linked/z.md"]
    if first:
        (root / "a.md").write_bytes(before)
        paths.insert(0, "a.md")
    monkeypatch.setattr(
        rsc,
        "unmerged",
        lambda root: {
            p: {"2": ("100644", "a" * 40), "3": ("100644", "b" * 40)} for p in paths
        },
    )
    monkeypatch.setattr(rsc, "_git", lambda *args: b"")
    rc = rsc.main(["--root", str(root)])
    assert sentinel.read_bytes() == before
    if first:
        assert (root / "a.md").read_bytes() == before
    assert rc == ExitCode.USAGE


def test_internal_parent_link(tmp_path, monkeypatch):
    root = tmp_path / "project"
    real = root / "real"
    real.mkdir(parents=True)
    (root / "alias").symlink_to(real, target_is_directory=True)
    before = (
        "---\n"
        + "<" * 7
        + " ours\nupdated: 2020-01-01\n"
        + "=" * 7
        + "\nupdated: 2021-01-01\n"
        + ">" * 7
        + " theirs\n---\n"
    ).encode()
    doc = real / "a.md"
    doc.write_bytes(before)
    monkeypatch.setattr(
        rsc,
        "unmerged",
        lambda root: {
            "alias/a.md": {"2": ("100644", "a" * 40), "3": ("100644", "b" * 40)}
        },
    )
    monkeypatch.setattr(rsc, "_git", lambda *args: b"")
    assert rsc.main(["--root", str(root)]) == ExitCode.SUCCESS
    assert doc.read_bytes() == b"---\nupdated: 2021-01-01\n---\n"
