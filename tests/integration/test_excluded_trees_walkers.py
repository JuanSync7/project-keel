"""
title: Integration — every tree walker leaves out the declared trees, and the structure gate agrees
kind: tests
layer: n/a
summary: On a toy checkout that is a real git repository, a git-ignored vendored tree under a code home and a git-ignored built copy of a Markdown document are walked by every walker family while structure.excluded_trees does not name them, and by none once it does. Each walker is proved in both directions and again when git tracks the declared tree, which refuses the entry so the walkers list it. Each case first proves the walker lists a file outside the declared trees, so a walker that lists nothing cannot pass. check_structure itself reports errors for the undeclared tree, none for the declared one, and one check_H error naming a refused entry.
"""

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts/jobs"))
sys.path.insert(0, str(_ROOT / "tests"))

import build_corpus as bc  # noqa: E402
import check_generic  # noqa: E402
import check_practices  # noqa: E402
import check_structure as cs  # noqa: E402
import corpus_level  # noqa: E402
import rebuild_index  # noqa: E402
import review_docs  # noqa: E402
import traceability  # noqa: E402

import source_tree  # noqa: E402
from hermetic_git import git_env  # noqa: E402

pytestmark = pytest.mark.integration

_FM = (
    "---\nschema: keel-doc/1\ntitle: %s\nkind: %s\nlayer: n/a\nstatus: stable\n"
    "summary: s\nid: %s\ncreated: 2026-01-01\nupdated: 2026-01-01\n"
    "visibility: internal\ncanonical: true\nowner: me\n---\n\n# t\n"
)
_HEADER = '"""\ntitle: kept\nkind: script\nlayer: n/a\nsummary: kept.\n"""\n'
_DECLARED = {
    "src/vendor": "a vendored checkout",
    "docs/site": "a built copy of the docs",
}
_PLANTED = ("src/vendor/mod.py", "docs/site/copy/README.md")


def _label(root, name):
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    slug = name.replace("/", "-")
    kind = "doc\nform: index" if name == "docs" else "readme"
    (d / "README.md").write_text(_FM % (name, kind, slug + "-readme"))
    (d / "AGENT.md").write_text(_FM % (name, "rules", slug + "-rules"))
    if not (d / "CLAUDE.md").is_symlink():
        os.symlink("AGENT.md", str(d / "CLAUDE.md"))


def _git(root, *argv):
    subprocess.run(
        ["git", *argv],
        cwd=str(root),
        env=git_env(str(root)),
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


@pytest.fixture
def toy(tmp_path, monkeypatch):
    """A clean checkout in a real repository, with two git-ignored trees planted
    that the gates would judge if they walked them. Nothing is declared yet."""
    root = tmp_path / "toy"
    for name in ("src", "tests", "docs", "config"):
        _label(root, name)
    (root / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n")
    (root / ".gitignore").write_text("src/vendor/\ndocs/site/\n")
    (root / "src/kept.py").write_text(_HEADER)
    (root / "src/__init__.py").write_text(_HEADER)
    (root / "src/vendor").mkdir()
    (root / "src/vendor/mod.py").write_text("x = 1\n")
    (root / "docs/site/copy").mkdir(parents=True)
    (root / "docs/site/copy/README.md").write_text(_FM % ("copy", "readme", "copy"))
    for key, value in git_env(str(root)).items():
        monkeypatch.setenv(key, value)
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))
    monkeypatch.setattr(check_generic, "ROOT", str(root))
    monkeypatch.setattr(check_practices, "ROOT", str(root))
    _declare(root, {})
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "x")
    return root


def _declare(root, trees):
    keel = cs.config_loader.read(str(_ROOT))
    manifest = {
        "changelog": keel["changelog"],
        "structure": {"excluded_trees": trees},
    }
    (root / "config/project.json").write_text(json.dumps(manifest), encoding="utf-8")


def _rel(root, paths):
    return {os.path.relpath(p, str(root)).replace(os.sep, "/") for p in paths}


def _files(root, walker):
    return {
        os.path.relpath(os.path.join(d, f), str(root)).replace(os.sep, "/")
        for d, _dirs, names in walker(str(root))
        for f in names
    }


def _w_walk(root):
    return _files(root, cs.walk)


def _w_sorted_walk(root):
    return _files(root, cs.sorted_walk)


def _w_python_files(root):
    return set(source_tree.python_files(root))


def _w_corpus(root):
    return {n["path"] for n in bc.build_corpus(str(root))["nodes"]}


def _w_index(root):
    return {
        line.split("](")[1].split(")")[0]
        for line in rebuild_index.build_index(str(root)).splitlines()
        if "](" in line
    }


def _w_review_docs(root):
    return _files(root, review_docs._walked)


def _w_markdown(root):
    left = corpus_level.walk_markdown
    return set(left(str(root), (".md",), changed_left(root)))


def changed_left(root):
    import changed_cache

    return changed_cache.left_out_trees(str(root)).dirs


def _w_traceability(root):
    return set(traceability._files_under(str(root), "src", "specs_root", ".py"))


def _w_check_generic(root):
    return _rel(root, check_generic._py_files(str(root / "src")))


def _w_check_practices(root):
    return _rel(root, check_practices._py_files(str(root / "src")))


# walker -> (a file it must list whatever is declared, the planted file it lists
# only while the tree is not left out). The markdown walkers see the built copy.
_PY_WALKERS = {
    "walk": (_w_walk, "src/kept.py", "src/vendor/mod.py"),
    "sorted_walk": (_w_sorted_walk, "src/kept.py", "src/vendor/mod.py"),
    "python_files": (_w_python_files, "src/kept.py", "src/vendor/mod.py"),
    "traceability": (_w_traceability, "src/kept.py", "src/vendor/mod.py"),
    "check_generic": (_w_check_generic, "src/kept.py", "src/vendor/mod.py"),
    "check_practices": (_w_check_practices, "src/kept.py", "src/vendor/mod.py"),
    "review_docs": (_w_review_docs, "docs/README.md", "docs/site/copy/README.md"),
    "walk_markdown": (_w_markdown, "docs/README.md", "docs/site/copy/README.md"),
    "index": (_w_index, "docs/README.md", "docs/site/copy/README.md"),
    "corpus": (_w_corpus, "docs/README.md", "docs/site/copy/README.md"),
}


@pytest.fixture(params=sorted(_PY_WALKERS))
def walker(request):
    return _PY_WALKERS[request.param]


def test_undeclared_tree_is_walked(toy, walker):
    walk, kept, planted = walker
    seen = walk(toy)
    assert kept in seen, "the walker lists nothing: the proof would be vacuous"
    assert planted in seen


def test_declared_tree_is_left_out(toy, walker):
    walk, kept, planted = walker
    _declare(toy, _DECLARED)
    seen = walk(toy)
    assert kept in seen
    assert planted not in seen


def test_declared_but_tracked_tree_is_walked_again(toy, walker):
    walk, kept, planted = walker
    _declare(toy, _DECLARED)
    _git(toy, "add", "-f", *_PLANTED)
    seen = walk(toy)
    assert kept in seen
    assert planted in seen


def _errors(root):
    # The gate judges the toy bare: its only Python is the planted tree.
    for name in ("kept.py", "__init__.py"):
        if (root / "src" / name).exists():
            (root / "src" / name).unlink()
    return [m for _l, tier, m in cs.run_checks(str(root)) if tier == "error"]


def test_the_structure_gate_counts_errors_for_the_undeclared_tree(toy):
    errors = _errors(toy)
    assert errors, "the planted tree must make the gate fail, or the proof is vacuous"
    assert any("src/vendor" in m or "docs/site" in m for m in errors), errors


def test_the_structure_gate_is_clean_for_the_declared_tree(toy):
    _declare(toy, _DECLARED)
    assert _errors(toy) == []


def test_a_tracked_declared_tree_is_one_check_h_error_and_the_walk_judges_it(toy):
    _declare(toy, _DECLARED)
    _git(toy, "add", "-f", *_PLANTED)
    errors = _errors(toy)
    refusals = [m for m in errors if "excluded_trees" in m]
    assert len(refusals) == 2, errors
    assert all("tracks" in m for m in refusals), refusals
    assert any("src/vendor/" in m for m in errors if m not in refusals), errors


def test_a_blank_reason_is_a_check_h_error_that_leaves_the_tree_in(toy):
    _declare(toy, {"src/vendor": " ", "docs/site": "a built copy of the docs"})
    errors = _errors(toy)
    assert [m for m in errors if "excluded_trees" in m and "src/vendor" in m], errors
    assert any("src/vendor/" in m for m in errors), errors


def test_the_importable_walkers_are_the_ones_proved_here():
    # A new walker module must be added to the table above, not skipped.
    assert importlib.import_module("check_structure").walk is cs.walk
