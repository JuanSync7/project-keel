"""
title: Unit — markdown_reader (the gate scripts' one Markdown grammar)
kind: tests
layer: n/a
summary: Tests that the scripts share one Markdown reader: scripts/check_structure.py hands on its functions unchanged and defines none of them again, and the reader imports nothing back.

During a run of the structure check each text is scanned once; outside a run nothing is
kept. The grammar itself is tested in test_check_structure_fences.py, test_check_q.py
and test_review_docs.py.
"""

import ast
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import markdown_reader  # noqa: E402
from jobs import conflict_guard  # noqa: E402

pytestmark = pytest.mark.unit


def _defined(name):
    """The names scripts/<name> binds itself at module level, imports left out."""
    tree = ast.parse((_ROOT / "scripts" / name).read_text(encoding="utf-8"))
    out = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out.add(node.name)
        elif isinstance(node, ast.Assign):
            out.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out.add(node.target.id)
    return out


# Each module has its own: the store a run binds, the path setup every script
# opens with, and the conflict guard's declaration.
_OWN = {"_RUN_MEMO", "_HERE", "PROJECT_PATHS_NOT_READ"}
_MADE_PUBLIC = {
    "INLINE_CODE",
    "MD_LINK",
    "URL_SCHEME",
    "heading_slug",
    "link_document",
    "markdown_headings",
    "prose_lines",
    "resolve_link",
    "unfenced_lines",
}


def test_check_structure_hands_on_every_name_as_the_same_object():
    names = _defined("markdown_reader.py") - _OWN
    assert "_fence_scan" in names, "the reader's own names were not found"
    assert not names & _defined("check_structure.py")
    for name in sorted(names):
        # A name another script reads is public here and kept its old,
        # underscored spelling on check_structure.
        old = "_" + name if name in _MADE_PUBLIC else name
        assert getattr(cs, old) is getattr(markdown_reader, name), name


@pytest.mark.parametrize("end", ["", "## Next", "```\nx\n```"])
def test_a_table_is_read_with_its_line_numbers_up_to_the_block_after_it(end):
    text = "Prose.\n\n- A | B\n  ---|---\n  1 | 2\n" + end + "\n3 | 4\n"
    assert markdown_reader._text_tables(text) == [
        [(3, "A | B"), (4, "  ---|---"), (5, "  1 | 2")]
    ]


@pytest.mark.parametrize("prefix", ["", "> ", "> > "])
@pytest.mark.parametrize("border", ["", "|"])
@pytest.mark.parametrize(
    "row, expected",
    [
        ("` | visible | `", "` | visible | `"),
        ("`` | visible | ``", "`` | visible | ``"),
        ("` | `hidden` | `", "` |          | `"),
        (
            r"left | `hidden\|still hidden` | right",
            "left | " + " " * len(r"`hidden\|still hidden`") + " | right",
        ),
        (r"`hidden\\|visible | `", r"`hidden\\|visible | `"),
    ],
)
def test_table_code_spans_stay_in_their_cells(prefix, border, row, expected):
    header = prefix + border + "Left ` | Middle | ` Right" + border
    delimiter = prefix + border + "---|---|---" + border
    text = "\n".join([header, delimiter, prefix + border + row + border, ""])
    wanted = "\n".join([header, delimiter, prefix + border + expected + border, ""])
    prose = markdown_reader.prose_lines(text)
    assert prose == wanted.split("\n")
    assert [len(line) for line in prose] == [len(line) for line in text.split("\n")]


@pytest.mark.parametrize("prefix", ["", "> "])
def test_table_rows_cannot_pair_backticks_with_other_rows_or_prose(prefix):
    lines = [
        "Before `outside",
        prefix + "Left|Right",
        prefix + "---|---",
        prefix + "`first|visible",
        prefix + "last`",
        "",
        "after` prose",
    ]
    assert markdown_reader.prose_lines("\n".join(lines)) == lines


@pytest.mark.parametrize(
    "text, expected",
    [
        ("before `left | right` after", "before                after"),
        ("before `left\nright` after", "before      \n       after"),
        ("> before `left\n> right` after", "> before      \n         after"),
        ("Left|Right\n---\n`left | right`", "Left|Right\n---\n              "),
    ],
)
def test_code_spans_outside_tables_keep_their_scope(text, expected):
    assert markdown_reader.prose_lines(text) == expected.split("\n")


def test_the_corpus_build_takes_every_reader_name_from_the_reader():
    tree = ast.parse((_ROOT / "scripts/jobs/build_corpus.py").read_text("utf-8"))
    taken = {
        node.module: {alias.name for alias in node.names}
        for node in tree.body
        if isinstance(node, ast.ImportFrom)
    }
    reader = _defined("markdown_reader.py")
    assert taken["markdown_reader"] <= {n for n in reader if not n.startswith("_")}
    assert not taken["check_structure"] & (reader | {"_" + n for n in _MADE_PUBLIC})


def test_the_reader_reaches_no_check_structure():
    closure = conflict_guard.job_closure(
        str(_ROOT / "scripts/markdown_reader.py"), str(_ROOT)
    )
    names = {Path(relpath).name for relpath, _path in closure}
    assert "corpus_level.py" in names, names
    assert "check_structure.py" not in names


def _counted(monkeypatch):
    """Every text _fence_scan is asked for, in order."""
    calls = []
    real = markdown_reader._fence_scan

    def spy(text):
        calls.append(text)
        return real(text)

    monkeypatch.setattr(markdown_reader, "_fence_scan", spy)
    return calls


def test_a_run_scans_each_text_once_and_keeps_none(tmp_path, monkeypatch):
    calls = _counted(monkeypatch)
    texts = ["# One\n", "# Two\n"]

    def check():
        for text in texts * 2:
            cs._unfenced_lines(text)
            cs._prose_lines(text)
        assert markdown_reader._RUN_MEMO is cs._RUN_MEMO

    monkeypatch.setattr(cs, "CHECKS", (("A", check),))
    for _ in range(2):
        del calls[:]
        assert cs.run_checks(str(tmp_path), project_checks=False) == []
        assert calls == texts
        assert markdown_reader._RUN_MEMO is None
    del calls[:]
    cs._unfenced_lines(texts[0])
    cs._unfenced_lines(texts[0])
    assert calls == [texts[0]] * 2, "a call outside a run was answered from a store"


@pytest.mark.parametrize(
    "exc", [KeyError("kaboom"), cs.config_loader.ConfigError(None, ["refused"])]
)
def test_the_reader_gives_the_store_back_whatever_ends_the_run(
    tmp_path, monkeypatch, exc
):
    seen = []

    def check():
        seen.append(markdown_reader._RUN_MEMO)
        raise exc

    monkeypatch.setattr(cs, "CHECKS", (("A", check),))
    try:
        cs.run_checks(str(tmp_path), project_checks=False)
    except cs.config_loader.ConfigError:
        assert isinstance(exc, cs.config_loader.ConfigError)
    assert seen[0] is not None, "the check ran with no store, so nothing is shared"
    assert markdown_reader._RUN_MEMO is None
