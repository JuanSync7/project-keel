"""
title: Unit — check_structure check_S (roster parity)
kind: tests
layer: n/a
summary: Tests check_S, which keeps the member table of a README in step with its folder: every member has a row, every row names a real member, and the `Not for` column is filled in.

The READMEs it judges are listed in config/project.json `rosters.readmes`. The list and
the READMEs with the heading `What ships here` must agree, so renaming a heading cannot
switch the check off, and a missing list fails. A heading that only looks alike, or one
inside a code block, does not count.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit

_MEMBERS = {"build_corpus.py", "link_corpus.py", "jobs/"}

_README = """# Scripts

Prose.

## What ships here

| Member | Purpose | Not for |
|--------|---------|---------|
| `build_corpus.py` | builds the graph | linking it (that is `link_corpus.py`) |
| `jobs/` | scheduled doers | anything a human runs by hand (that is the top level) |
| `link_corpus.py` | adds edges | building nodes (that is `build_corpus.py`) |

## Later

More prose.
"""


def _find(text=_README, members=_MEMBERS, path="scripts/README.md"):
    return cs._roster_findings(path, text, members)


def test_a_roster_that_matches_its_directory_passes():
    assert _find() == []


@pytest.mark.parametrize("start", ["<details>", "<x-panel>"])
def test_a_roster_after_blank_line_html_is_checked(start):
    text = _README.replace("| linking it (that is `link_corpus.py`) |", "| |")
    assert len(_MEMBERS) == 3
    errs = _find(start + "\n```\n\n" + text)
    assert len(errs) == 1, errs
    assert "build_corpus.py" in errs[0] and "Not for" in errs[0], errs


_QUOTED = {
    "quote": "> ",
    "quote and tab": ">\t",
    "tab in a nested quote": "> >\t",
    "tab and spaces in a nested quote": "> >\t  ",
}


@pytest.mark.parametrize("mark", sorted(_QUOTED.values()))
def test_a_quoted_roster_is_judged(mark):
    text = "\n".join(
        mark + line if line.startswith("|") else line for line in _README.split("\n")
    )
    assert text != _README
    assert _find(text) == []
    errs = _find(text, members=_MEMBERS | {"new_thing.py"})
    assert len(errs) == 1 and "new_thing.py" in errs[0], errs


@pytest.mark.parametrize("slashes", [1, 2])
def test_a_header_pipe_splits_after_an_even_run_of_backslashes(slashes):
    """One rule finds the table and splits its cells: an escaped backslash
    leaves the pipe after it a border, an escaped pipe does not."""
    mark = chr(92) * slashes
    columns = 3 if slashes == 2 else 2
    text = "## What ships here\n\nMember | Purpose %s| Not for\n%s\n" % (
        mark,
        "|".join(["---"] * columns),
    )
    text += "`a.py` | does a | b.py\n" if slashes == 2 else "`a.py` | b.py\n"
    header, rows = cs._roster_table(text)
    assert len(header) == len(rows[0]) == columns
    assert header[0] == "member"
    assert ("not for" in header) == (slashes == 2)


def test_a_row_deeper_than_its_header_in_a_list_item_is_a_row():
    """The header's line carries no list marker, so only its own indent says
    how deep the list item is."""
    row = "| `link_corpus.py` |"
    text = _README.replace("\n|", "\n  |").replace("\n  |", "\n- Roster\n\n  |", 1)
    text = text.replace("  " + row, "    " + row)
    assert "\n    " + row in text
    assert _find(text) == []


def test_a_line_indented_as_code_ends_the_roster():
    row = "| `link_corpus.py` |"
    text = _README.replace(row, "    " + row)
    assert text != _README
    errs = _find(text)
    assert len(errs) == 1 and "does not name link_corpus.py" in errs[0], errs


def test_a_readme_without_the_heading_is_not_a_roster():
    """Opt-in: a README that never claims to list its directory is not held to it."""
    assert _find("# Scripts\n\nProse only.\n") == []


def test_a_member_the_roster_does_not_name_errors():
    errs = _find(members=_MEMBERS | {"new_thing.py"})
    assert (
        len(errs) == 1 and "new_thing.py" in errs[0] and "does not name" in errs[0]
    ), errs


def test_a_row_naming_a_non_member_errors():
    errs = _find(members=_MEMBERS - {"jobs/"})
    assert len(errs) == 1 and "jobs/" in errs[0] and "not" in errs[0], errs


def test_a_directory_member_matches_with_or_without_its_slash():
    text = _README.replace("| `jobs/` |", "| `jobs` |")
    assert _find(text) == []


def _reshaped(text, shape):
    """`text` with every pipe row redrawn as another GFM spelling of it."""
    rows = [shape(line) if line.startswith("|") else line for line in text.split("\n")]
    assert rows != text.split("\n")
    return "\n".join(rows)


_SHAPES = {
    "borderless": lambda line: line.strip("|").strip(),
    "indented": lambda line: "  " + line,
}


@pytest.mark.parametrize("shape", sorted(_SHAPES))
def test_a_roster_table_reads_in_every_gfm_shape(shape):
    assert _find(_reshaped(_README, _SHAPES[shape])) == []


def test_a_borderless_wrong_header_names_the_first_column():
    text = _reshaped(_README.replace("| Member |", "| Name |"), _SHAPES["borderless"])
    errs = _find(text)
    assert len(errs) == 1, errs
    assert "must be 'Member' (got 'Name')" in errs[0], errs


@pytest.mark.parametrize("shape", sorted(_SHAPES))
def test_a_continuation_row_without_the_border_is_judged(shape):
    last = "| adds edges | building nodes (that is `build_corpus.py`) |"
    row = _SHAPES[shape]("| `ghost.py` | haunts | nothing |")
    text = _README.replace(last, last + "\n" + row)
    assert text != _README
    errs = _find(text)
    assert len(errs) == 1, errs
    assert "names 'ghost.py', which is not a member" in errs[0], errs


def test_a_delimiter_of_another_width_makes_no_table():
    text = _README.replace("|--------|---------|---------|", "|--------|---------|")
    assert text != _README
    errs = _find(text)
    assert len(errs) == 1 and "no table follows it" in errs[0], errs


def test_a_member_named_twice_errors():
    text = _README.replace(
        "| `link_corpus.py` |", "| `jobs/` | again | again |\n| `link_corpus.py` |"
    )
    errs = _find(text)
    assert len(errs) == 1 and "jobs/" in errs[0] and "twice" in errs[0], errs


def test_the_heading_with_no_table_under_it_errors():
    text = _README.split("| Member")[0] + "\nProse instead of a table.\n"
    errs = _find(text)
    assert len(errs) == 1 and "no table" in errs[0], errs


def test_a_first_column_not_named_member_errors():
    errs = _find(_README.replace("| Member |", "| File |"))
    assert len(errs) == 1 and "Member" in errs[0] and "File" in errs[0], errs


def test_a_missing_not_for_column_errors():
    text = _README.replace("| Not for |", "| Notes |")
    errs = _find(text)
    assert len(errs) == 1 and "Not for" in errs[0], errs


@pytest.mark.parametrize("empty", ["", "—", "-", "n/a", "N/A", "none"])
def test_an_empty_not_for_cell_errors_naming_the_row(empty):
    text = _README.replace(
        "| linking it (that is `link_corpus.py`) |", "| %s |" % empty
    )
    errs = _find(text)
    assert len(errs) == 1 and "build_corpus.py" in errs[0] and "Not for" in errs[0], (
        errs
    )


def test_a_table_in_a_later_section_is_not_the_roster():
    text = (
        _README.split("| Member")[0]
        + "\nProse.\n\n## Later\n\n| Member | Not for |\n|---|---|\n| `x` | y |\n"
    )
    errs = _find(text)
    assert len(errs) == 1 and "no table" in errs[0], errs


def test_members_are_computed_from_a_directory_listing():
    """Boilerplate labels and packaging are not members; hidden and ignored
    directories are not members; a directory member carries a slash."""
    listing = [
        "README.md",
        "AGENTS.md",
        "CLAUDE.md",
        "__init__.py",
        "__pycache__",
        ".hidden",
        "node_modules",
        "a.py",
        "b.pyc",
        "sub",
    ]
    isdir = {"__pycache__", ".hidden", "node_modules", "sub"}
    assert cs._roster_members(listing, lambda n: n in isdir) == {"a.py", "sub/"}


# --- which READMEs are rosters: config/project.json rosters.readmes --------
#
# The heading is the roster's content, not its switch: a README edit that drops
# the heading must not silence the check. The switch is a protected config list.

_ROSTERS = ["scripts/README.md", "agents/README.md"]


def _registry(
    declared=_ROSTERS,
    headed=("scripts/README.md", "agents/README.md"),
    present=("scripts/README.md", "agents/README.md"),
):
    return cs._roster_registry_findings(
        declared, set(headed), lambda p: p in set(present)
    )


def test_a_registry_that_matches_the_headed_readmes_passes():
    assert _registry() == []


def test_a_listed_readme_without_the_heading_errors():
    """The F5 repro: renaming the heading (to '## Contents') no longer turns
    the check off for that README."""
    errs = _registry(headed=("agents/README.md",))
    assert (
        len(errs) == 1
        and "scripts/README.md" in errs[0]
        and "rosters.readmes" in errs[0]
    ), errs


def test_a_headed_readme_the_registry_does_not_list_errors():
    errs = _registry(declared=["agents/README.md"])
    assert (
        len(errs) == 1 and "scripts/README.md" in errs[0] and "not listed" in errs[0]
    ), errs


def test_a_listed_readme_that_is_absent_errors():
    errs = _registry(
        declared=_ROSTERS + ["gone/README.md"],
    )
    assert len(errs) == 1 and "gone/README.md" in errs[0] and "no such" in errs[0], errs


@pytest.mark.parametrize(
    "entry", [7, "", "/abs/README.md", "../x/README.md", "scripts/notes.md"]
)
def test_an_entry_that_is_not_a_readme_path_errors(entry):
    errs = _registry(declared=_ROSTERS + [entry])
    assert len(errs) == 1 and "rosters.readmes" in errs[0], errs


def test_an_entry_listed_twice_errors():
    errs = _registry(declared=_ROSTERS + ["agents/README.md"])
    assert len(errs) == 1 and "twice" in errs[0], errs


def test_no_registry_holds_every_headed_readme_unlisted():
    """Fail closed: an absent key lists nothing, so every roster README errors
    rather than every roster going unchecked."""
    errs = _registry(declared=[])
    assert len(errs) == 2, errs


def _tree(tmp_path, monkeypatch, rosters, readme):
    import json

    (tmp_path / "config").mkdir()
    manifest = {"structure": {"extra_toplevel": []}}
    if rosters is not None:
        manifest["rosters"] = {"readmes": rosters}
    (tmp_path / "config" / "project.json").write_text(json.dumps(manifest))
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "README.md").write_text(readme)
    for name in sorted(_MEMBERS):
        if name.endswith("/"):
            (tmp_path / "scripts" / name).mkdir()
        else:
            (tmp_path / "scripts" / name).write_text("")
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    cs.check_S()
    return cs.errors


def test_check_s_reads_the_registry_from_the_manifest(tmp_path, monkeypatch):
    assert _tree(tmp_path, monkeypatch, ["scripts/README.md"], _README) == []


def test_renaming_the_heading_of_a_listed_roster_fails_check_s(tmp_path, monkeypatch):
    """The F5 repro through check_S itself: an agent renames the heading so a
    stale roster would go unchecked; the registry still names the README."""
    errs = _tree(
        tmp_path,
        monkeypatch,
        ["scripts/README.md"],
        _README.replace("## What ships here", "## Contents"),
    )
    assert len(errs) == 1 and "rosters.readmes" in errs[0], errs


def test_check_s_without_the_key_fails_closed(tmp_path, monkeypatch):
    errs = _tree(tmp_path, monkeypatch, None, _README)
    assert len(errs) == 1 and "not listed" in errs[0], errs


# --- the roster is the parsed section, the same one the table reader uses --------


@pytest.fixture
def _tree_state(monkeypatch):
    """run_checks rebinds module state; monkeypatch restores keel's afterwards."""
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))
    monkeypatch.setattr(cs, "CHECKS", (("S", cs.check_S),))


def _roster_tree(tmp_path, text, listed=("scripts/README.md",)):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "build_corpus.py").write_text("", encoding="utf-8")
    (scripts / "README.md").write_text(text, encoding="utf-8")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"rosters": {"readmes": list(listed)}}), encoding="utf-8"
    )
    return [m for _l, _t, m in cs.run_checks(str(tmp_path), project_checks=False)]


_ONE_ROW = (
    "| Member | Purpose | Not for |\n|---|---|---|\n"
    "| `build_corpus.py` | builds | linking it (that is `link_corpus.py`) |\n"
)


def test_a_registered_readme_with_the_exact_heading_and_table_passes(
    tmp_path, _tree_state
):
    assert _roster_tree(tmp_path, "# S\n\n## What ships here\n\n" + _ONE_ROW) == []


@pytest.mark.parametrize(
    "heading",
    [
        "## What ships here (old)",
        "## What ships here now",
        "### What ships here",
        "## what ships here",
    ],
)
def test_a_registered_readme_whose_heading_is_not_the_exact_one_is_an_error(
    tmp_path, _tree_state, heading
):
    errs = _roster_tree(tmp_path, "# S\n\n" + heading + "\n\n" + _ONE_ROW)
    assert len(errs) == 1, errs
    assert "scripts/README.md" in errs[0] and "What ships here" in errs[0], errs
    assert "rosters.readmes" in errs[0], errs


def test_a_registered_readme_whose_only_heading_sits_in_a_code_fence_is_an_error(
    tmp_path, _tree_state
):
    text = "# S\n\n```\n## What ships here\n\n" + _ONE_ROW + "```\n"
    errs = _roster_tree(tmp_path, text)
    assert len(errs) == 1 and "rosters.readmes" in errs[0], errs


def test_an_unlisted_readme_with_a_lookalike_heading_is_not_a_roster(
    tmp_path, _tree_state
):
    text = "# S\n\n## What ships here (old)\n\n" + _ONE_ROW
    assert _roster_tree(tmp_path, text, listed=()) == []


def test_an_unlisted_readme_with_the_exact_heading_is_still_an_error(
    tmp_path, _tree_state
):
    errs = _roster_tree(tmp_path, "# S\n\n## What ships here\n\n" + _ONE_ROW, listed=())
    assert len(errs) == 1 and "not listed" in errs[0], errs
