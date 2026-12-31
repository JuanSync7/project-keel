"""
title: Integration — the documents say of the Makefile what the Makefile does
kind: tests
layer: n/a
summary: Fails a document that misquotes the Makefile: a wrong list or order of the goals `make verify` runs, or a recipe line that no longer matches. It also fails a claim that the suite runs without parallel workers while the recipe uses them.

It reads every Markdown document, a project's own included. A decided ADR is left out,
because it keeps the recipe of its day. Finding no list, no quote or no document fails.
"""

import re
import sys
from pathlib import Path

import pytest

import source_tree

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.integration


def _rel(path, root=_ROOT):
    return Path(path).resolve().relative_to(root).as_posix()


def _keel_verify():
    """The Makefile's `verify` rule."""
    text = (_ROOT / "Makefile").read_text("utf-8")
    (rule,) = [r for r in cs.make_target_rules(text) if r.target == "verify"]
    return rule


# What a document's goal list is made of. A list item is one make target, bare or
# backticked (`make lint` too); a separator is `+`, a comma, `and` or `or`, so the
# `+`-joined code comment, a table cell's comma list and a prose sentence read
# the same way. A target name that is also an English word ("test", "lint") is
# only an item beside a separator, so a sentence names a list only where it
# joins two targets.
_LIST_SEP = r"(?:\s*\+\s*|\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+)"
# A unit of text names verify when it says `make verify`, `` `verify` `` or
# verify's recipe or goals; only a list in such a unit is a claim about verify.
_NAMES_VERIFY = re.compile(r"make verify\b|`verify`|\bverify(?:'s)? (?:recipe|goals)\b")
# A quote of verify's recipe line: one backticked span that runs the driver
# over `$(MAKE)` goals; it must be the Makefile's line, word for word.
_RECIPE_QUOTE = re.compile(r"`([^`]*scripts/gate_evidence\.py[^`]*\$\(MAKE\)[^`]*)`")
_FENCE = "```"


def _make_targets():
    """Every plain target keel's Makefile defines (no pattern or variable rule)."""
    text = (_ROOT / "Makefile").read_text("utf-8")
    return sorted(
        {
            r.target
            for r in cs.make_target_rules(text)
            if re.fullmatch(r"[\w-]+", r.target)
        }
    )


def _text_units(text):
    """Yield `(line, text)` for each unit a list cannot cross: a table row, a line
    of a fenced block, a list item, or a prose paragraph joined across its line
    breaks and numbered by its first line. Blank lines, fences, rows and item
    markers end a paragraph."""
    para, start, fenced = [], 0, False
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        item = bool(re.match(r"(?:[-*]|\d+\.)\s", line))
        ends = fenced or item or not line or line.startswith((_FENCE, "|"))
        if ends and para:
            yield start, " ".join(para)
            para = []
        if line.startswith(_FENCE):
            fenced = not fenced
        elif line and (fenced or line.startswith("|")):
            yield number, line
        elif line:
            if not para:
                start = number
            para.append(line)
    if para:
        yield start, " ".join(para)


# The form a list takes right after `make verify (` or `make verify #`: its place
# says it is verify's list, so it is judged at any length and any `+`-joined word
# is an item, a renamed goal or a tool name included (the a7f6760 reader's form).
_ANCHORED_LIST = re.compile(
    r"make verify`?[ \t]*(?:\(|#)\s*(`?[\w-]+`?(?:\s*\+\s*`?[\w-]+`?)+)"
)


def _verify_goal_lists(text, targets, goals):
    """Yield `(line, named)` for each list of make targets in `text` that sits in
    a unit naming verify and claims to be verify's list. A list right after
    `make verify (` or `make verify #` claims it by its place, at any length.
    Elsewhere a list claims it by naming more than half of verify's goals, so a
    stale one, missing a goal or two, is still read, while an example of a few
    (`such as a, b or c`) is not. A backticked word is an item whether or not a
    target has its name, so a list carrying a renamed goal is read whole; a bare
    word is an item only when it names a target, so English prose is not a
    list."""
    names = "|".join(re.escape(t) for t in sorted(targets, key=len, reverse=True))
    item = r"(?:`(?:make )?[\w-]+`|(?<![\w`/.-])(?:%s)(?![\w`/-]))" % names
    run = re.compile(r"%s(?:%s%s)+" % (item, _LIST_SEP, item))
    for line, unit in _text_units(text):
        if not _NAMES_VERIFY.search(unit):
            continue
        anchored = []
        for m in _ANCHORED_LIST.finditer(unit):
            anchored.append(m.span(1))
            yield line, [n.strip("`") for n in re.split(r"\s*\+\s*", m.group(1))]
        for m in run.finditer(unit):
            if any(a < m.end() and m.start() < b for a, b in anchored):
                continue
            named = [
                n.strip("`").replace("make ", "", 1)
                for n in re.findall(item, m.group(0))
            ]
            if 2 * len(set(named) & set(goals)) > len(goals):
                yield line, named


def _frozen_record(frontmatter):
    """Whether a document is a decided ADR, whose text records a past recipe."""
    return frontmatter.get("kind") == "adr" and frontmatter.get("status") in {
        "accepted",
        "superseded",
        "deprecated",
    }


def _documents():
    """Yield `(path, text)` for each document a goal list can sit in, walked as
    check_structure walks the tree, not listed by git: a generated project runs
    this suite before it has a repository. A decided ADR (accepted, superseded
    or deprecated) is left out: its decision text is never edited
    (docs/guides/doc-style.md §8), so a goal list in it records the recipe on
    the day it was decided. A proposed ADR is still read."""
    for dirpath, _dirs, files in sorted(cs.walk(str(_ROOT))):
        for name in sorted(files):
            if not name.endswith((".md", ".md.jinja")):
                continue
            path = Path(dirpath) / name
            if _frozen_record(cs.parse_frontmatter(str(path)) or {}):
                continue
            yield path, path.read_text("utf-8")


def test_every_document_that_spells_the_verify_goals_spells_the_makefiles():
    """CMP-4.S5 added `test-fe` to verify while CONVENTIONS.md and two guides
    still listed four goals, and KEEL-SHELL-1 added `test-sh` while the
    dev-loops full-gate row, a comma list no `+` reader saw, kept eight. Every
    list of make targets that sits in a table row, a code line, a list item or
    a prose paragraph naming verify, and either follows `make verify (` or
    `make verify #` or names most of verify's goals, must name exactly the
    goals keel's recipe runs, in its order; every quote of the recipe line must
    be the Makefile's line."""
    recipe = _keel_verify().recipe[0]
    goals, _unresolved = cs._recursions(recipe)
    targets = _make_targets()
    seen, quotes, stale = 0, 0, []
    for path, text in _documents():
        where = path.relative_to(_ROOT)
        for line, named in _verify_goal_lists(text, targets, goals):
            seen += 1
            if named != goals:
                stale.append("%s:%d lists %s" % (where, line, named))
        for m in _RECIPE_QUOTE.finditer(text):
            quotes += 1
            if " ".join(m.group(1).split()) != recipe:
                line = text.count("\n", 0, m.start()) + 1
                stale.append("%s:%d quotes %r" % (where, line, m.group(1)))
    assert seen, "no document spells verify's goals: the reader matches nothing"
    assert quotes, "no document quotes verify's recipe line: the reader matches nothing"
    assert stale == [], "verify runs %r, but\n%s" % (recipe, "\n".join(stale))


def test_the_evidence_writers_roster_row_quotes_verifys_recipe_line():
    """The `gate_evidence.py` row of scripts/README.md and its template twin
    quotes verify's recipe line, which named seven goals after `secret-scan`
    and `test-sh` joined it; each row must quote the Makefile's line, so it
    names every goal. A generated project has no twin and judges its own."""
    recipe = _keel_verify().recipe[0]
    judged = []
    for name in ("scripts/README.md", "scripts/README.md.jinja"):
        path = _ROOT / name
        if not path.is_file():
            continue
        rows = [
            r
            for r in path.read_text("utf-8").splitlines()
            if r.startswith("| `gate_evidence.py` |")
        ]
        assert len(rows) == 1, "%s: %d gate_evidence.py rows" % (name, len(rows))
        quoted = [" ".join(q.split()) for q in _RECIPE_QUOTE.findall(rows[0])]
        assert quoted == [recipe], "%s: the row quotes %s" % (name, quoted)
        judged.append(name)
    assert "scripts/README.md" in judged, judged


# A present-tense claim that the suite runs without pytest-xdist workers; a
# past-tense account of what an earlier slice chose is history and stands.
_UNUSED_XDIST = re.compile(
    r"pytest-xdist\s+is\s+not\s+used|(?:does|do)\s+not\s+use\s+pytest-xdist",
    re.IGNORECASE,
)
_TEST_TARGET = "test:"
# A pytest-xdist count on a recipe line: `-n auto`, `-n 4`.
_WORKERS_FLAG = re.compile(r"(?:^|\s)-n\s+\S+")


def make_test_recipe(makefile_text):
    """The recipe lines of the Makefile's `test` target."""
    lines = makefile_text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith(_TEST_TARGET)]
    assert len(starts) == 1, "%d Makefile rules open %r" % (len(starts), _TEST_TARGET)
    recipe = []
    for line in lines[starts[0] + 1 :]:
        if not line.startswith("\t"):
            break
        recipe.append(line)
    assert recipe, "the Makefile's test target has no recipe -- zero items"
    return recipe


def markdown_docs(root=_ROOT):
    """{relpath: text} for every markdown file at the root of the checkout *root*,
    under docs/ and under tests/."""
    paths = sorted(
        set(root.glob("*.md"))
        | set(source_tree.glob_outside_left_out(root, root / "docs", "**/*.md"))
        | set(source_tree.glob_outside_left_out(root, root / "tests", "**/*.md"))
    )
    assert paths, "no markdown document found -- zero items"
    return {_rel(p, root): p.read_text(encoding="utf-8") for p in paths}


def unused_xdist_findings(docs, runs_workers):
    if not runs_workers:
        return []
    return [
        "%s:%d: says pytest-xdist is unused, but `make test` passes -n"
        % (doc, text.count("\n", 0, m.start()) + 1)
        for doc, text in sorted(docs.items())
        for m in _UNUSED_XDIST.finditer(text)
    ]


def _runs_workers():
    recipe = make_test_recipe((_ROOT / "Makefile").read_text(encoding="utf-8"))
    return any(_WORKERS_FLAG.search(line) for line in recipe)


def test_no_document_says_the_suite_runs_without_xdist_while_make_test_uses_it():
    findings = unused_xdist_findings(markdown_docs(), _runs_workers())
    assert not findings, "\n".join(findings)
