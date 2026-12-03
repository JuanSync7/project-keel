"""
title: Integration — every tree walker leaves out the declared trees, and the structure gate agrees
kind: tests
layer: n/a
summary: On a toy checkout that is a real git repository, a git-ignored vendored tree under a code home and a git-ignored built copy of a Markdown document are walked by every walker family while structure.excluded_trees does not name them, and by none once it does. Each walker is proved in both directions and again when git tracks the declared tree, which refuses the entry so the walkers list it. Each case first proves the walker lists a file outside the declared trees, so a walker that lists nothing cannot pass. check_structure itself reports errors for the undeclared tree, none for the declared one, and one check_H error naming a refused entry.
"""

import ast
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
sys.path.insert(0, str(_ROOT / "tests/integration"))

import build_corpus as bc  # noqa: E402
import check_generic  # noqa: E402
import check_practices  # noqa: E402
import check_structure as cs  # noqa: E402
import corpus_level  # noqa: E402
import rebuild_index  # noqa: E402
import review_docs  # noqa: E402
import test_agent_tool_limits as t_limits  # noqa: E402
import test_e2e_coverage as t_e2e  # noqa: E402
import test_evals_gate as t_evals  # noqa: E402
import test_reference_drift as t_drift  # noqa: E402
import test_tool_card_drift as t_cards  # noqa: E402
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


# ---------------------------------------------------------------------------
# The test-side walkers of the code homes (agents/, mcp/, api/, tests/ and the
# skills folder): each lists what a gate test judges, so each leaves a declared
# tree out through source_tree.outside_left_out, which asks the one reader.

_HOMES_DECLARED = {
    "agents/vendored": "a vendored agent",
    "mcp/vendored": "a vendored server",
    "api/vendored": "a vendored transport",
    "tests/vendored": "a vendored suite",
    ".claude/skills/vendored": "a vendored skill",
}
_HOMES_PLANTED = (
    "agents/vendored/__init__.py",
    "agents/vendored/mod.py",
    "agents/vendored/vendored.tool.md",
    "mcp/vendored/mod.py",
    "api/vendored/routes.py",
    "api/vendored/svc.proto",
    "tests/vendored/test_x.py",
    ".claude/skills/vendored/SKILL.md",
)
_PROTO = 'syntax = "proto3";\npackage p;\nservice %s {\n  rpc %s (Q) returns (R);\n}\n'
_CARD = "---\nkind: tool\npublic_api: scripts/run.py\n---\n\n# card\n"


def _put(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def homes(tmp_path, monkeypatch):
    """A repository whose code homes each hold a kept file and a git-ignored
    vendored tree beside it. Nothing is declared yet."""
    root = tmp_path / "homes"
    for rel in (
        "agents/kept/__init__.py",
        "agents/kept/mod.py",
        "mcp/kept.py",
        "api/routes.py",
        "tests/test_kept.py",
    ):
        _put(root, rel, "x = 1\n")
    _put(root, "agents/kept/kept.tool.md", _CARD)
    _put(root, "api/kept.proto", _PROTO % ("Kept", "Ping"))
    _put(root, ".claude/skills/kept/SKILL.md", "# skill\n")
    (root / "config").mkdir()
    _put(root, ".gitignore", "".join(p + "/\n" for p in _HOMES_DECLARED))
    for rel in _HOMES_PLANTED:
        _put(root, rel, "x = 1\n")
    _put(root, "agents/vendored/vendored.tool.md", _CARD)
    _put(root, "api/vendored/svc.proto", _PROTO % ("Vendored", "Pong"))
    for key, value in git_env(str(root)).items():
        monkeypatch.setenv(key, value)
    _declare(root, {})
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "x")
    return root


def _h_agent_limits(root):
    return _rel(root, t_limits.agent_and_mcp_files(root))


def _h_e2e_api(root):
    return _rel(root, t_e2e._py_files(root, root / "api"))


def _h_e2e_tests(root):
    return _rel(root, t_e2e._py_files(root, root / "tests"))


def _h_e2e_proto(root):
    return t_e2e.derive_proto(root, root / "api")


def _h_cards(root):
    return set(t_cards.cards(root))


def _h_agent_dirs(root):
    return _rel(root, t_drift.listed_homes(root)["agent"])


def _h_skill_dirs(root):
    return _rel(root, t_drift.listed_homes(root)["skill"])


def _h_evals_agents(root):
    return set(t_evals._agents(root))


# walker -> (lister, an entry it lists whatever is declared, the planted entry it
# lists only while the tree is not left out)
_HOME_WALKERS = {
    "agent_tool_limits": (
        _h_agent_limits,
        "agents/kept/mod.py",
        "agents/vendored/mod.py",
    ),
    "agent_tool_limits under mcp": (
        _h_agent_limits,
        "mcp/kept.py",
        "mcp/vendored/mod.py",
    ),
    "e2e _py_files of the transport": (
        _h_e2e_api,
        "api/routes.py",
        "api/vendored/routes.py",
    ),
    "e2e _py_files of tests": (
        _h_e2e_tests,
        "tests/test_kept.py",
        "tests/vendored/test_x.py",
    ),
    "e2e derive_proto": (_h_e2e_proto, "grpc /p.Kept/Ping", "grpc /p.Vendored/Pong"),
    "tool cards": (
        _h_cards,
        "agents/kept/kept.tool.md",
        "agents/vendored/vendored.tool.md",
    ),
    "reference agent directories": (_h_agent_dirs, "agents/kept", "agents/vendored"),
    "reference skill directories": (
        _h_skill_dirs,
        ".claude/skills/kept",
        ".claude/skills/vendored",
    ),
    "evals agents": (_h_evals_agents, "kept", "vendored"),
}


@pytest.fixture(params=sorted(_HOME_WALKERS))
def home_walker(request):
    return _HOME_WALKERS[request.param]


def test_an_undeclared_home_tree_is_listed(homes, home_walker):
    walk, kept, planted = home_walker
    seen = walk(homes)
    assert kept in seen, "the walker lists nothing kept: the proof would be vacuous"
    assert planted in seen


def test_a_declared_home_tree_is_left_out(homes, home_walker):
    walk, kept, planted = home_walker
    _declare(homes, _HOMES_DECLARED)
    seen = walk(homes)
    assert kept in seen
    assert planted not in seen


def test_a_declared_but_tracked_home_tree_is_listed_again(homes, home_walker):
    walk, kept, planted = home_walker
    _declare(homes, _HOMES_DECLARED)
    _git(homes, "add", "-f", *_HOMES_PLANTED)
    seen = walk(homes)
    assert kept in seen
    assert planted in seen


# Every call that lists a directory tree: an os or glob function, check_structure's
# shared walk (imported here as cs), or a Path method. ast.walk is not one.
_LISTING_FUNCTIONS = {
    ("os", "walk"),
    ("os", "fwalk"),
    ("os", "listdir"),
    ("os", "scandir"),
    ("glob", "glob"),
    ("glob", "iglob"),
    ("cs", "walk"),
    ("check_structure", "walk"),
}
_LISTING_METHODS = {"iterdir", "glob", "rglob"}
_INVENTORY_TOPS = ("scripts", "tests")
_INVENTORY_SKIPPED = "tests/unit/"

# file -> (listing sites, kind, why). reader: the walk leaves out the declared
# trees (the one reader, scripts/changed_cache.py left_out_trees, directly or
# through check_structure.walk or tests/source_tree.py). not-source: it lists
# something that is not the checkout's source (a generated project, a temporary
# fixture, process state, one named folder of data). unrouted: it walks source and
# does not ask the reader yet; the file is queued, not excused.
_INVENTORY = {
    "scripts/apply_refactor.py": (
        1,
        "not-source",
        "lists one temp-file directory to clean its own leftovers",
    ),
    "scripts/assemble_fragments.py": (
        5,
        "not-source",
        "lists the named fragment folders it assembles, which hold change entries, not code",
    ),
    "scripts/audit_project.py": (
        2,
        "reader",
        "check_structure.walk, the shared walk, lists a destination checkout",
    ),
    "scripts/canary.py": (
        1,
        "not-source",
        "looks for conflict markers in a destination it just generated",
    ),
    "scripts/check_generic.py": (
        1,
        "reader",
        "_py_files asks left_out_trees once and skips what it names",
    ),
    "scripts/check_practices.py": (
        1,
        "reader",
        "_py_files asks left_out_trees once and skips what it names",
    ),
    "scripts/check_structure.py": (
        8,
        "unrouted",
        "walk is the reader own walk and _entries lists one directory for it; _spawn_roots and check_X belong to check_X, owned by slice S3; _project_check_files, check_G, _area_findings and adr_inventory each list one named directory",
    ),
    "scripts/corpus_level.py": (
        1,
        "reader",
        "walk_markdown takes the left-out set from its caller and skips it",
    ),
    "scripts/jobs/rebuild_index.py": (
        1,
        "reader",
        "build_index asks left_out_trees once and skips what it names",
    ),
    "scripts/jobs/review_docs.py": (
        1,
        "reader",
        "_walked asks left_out_trees once and skips what it names",
    ),
    "scripts/playbook_copies.py": (
        2,
        "not-source",
        "lists the one named copies directory a playbook records",
    ),
    "scripts/resource_limits.py": (
        3,
        "not-source",
        "reads /proc, which is process state and not a source tree",
    ),
    "scripts/traceability.py": (
        1,
        "reader",
        "_files_under asks left_out_trees once and skips what it names",
    ),
    "tests/doc_stamps.py": (1, "reader", "check_structure.walk, the shared walk"),
    "tests/e2e/test_showcase_journey.py": (
        1,
        "not-source",
        "lists the static site the test just built",
    ),
    "tests/integration/test_agent_tool_limits.py": (
        1,
        "reader",
        "agent_and_mcp_files filters the listing through source_tree.outside_left_out",
    ),
    "tests/integration/test_canary_wiring.py": (
        2,
        "not-source",
        "lists the named workflows folder and a scratch directory the test made",
    ),
    "tests/integration/test_changelog_fragments.py": (
        2,
        "not-source",
        "lists fragment files in a temporary project",
    ),
    "tests/integration/test_check_structure_manifest_refusal.py": (
        1,
        "not-source",
        "lists a populated temporary tree",
    ),
    "tests/integration/test_committed_secrets_gate.py": (
        1,
        "reader",
        "cs.walk, the shared walk",
    ),
    "tests/integration/test_config_reads_gate.py": (
        1,
        "reader",
        "cs.walk, the shared walk",
    ),
    "tests/integration/test_conflict_entry_points.py": (
        1,
        "unrouted",
        "_files falls back to a plain rglob of the checkout when git is missing",
    ),
    "tests/integration/test_copier_audit.py": (
        4,
        "not-source",
        "walks generated projects and lists a named ADR folder for its numbers",
    ),
    "tests/integration/test_copier_finish_update.py": (
        1,
        "not-source",
        "snapshots a temporary generated project",
    ),
    "tests/integration/test_copier_generation.py": (
        12,
        "not-source",
        "lists generated destinations; the one listing of the checkout tests directory names the template-only meta-test modules",
    ),
    "tests/integration/test_copier_generator_contract.py": (
        3,
        "unrouted",
        "rglobs the checkout tests directory for test modules and lists the checkout top level",
    ),
    "tests/integration/test_copier_job_conflict_refusal.py": (
        1,
        "not-source",
        "walks a generated project",
    ),
    "tests/integration/test_copier_ship_set.py": (
        1,
        "unrouted",
        "renderer_modules rglobs the tests directory of the root it is given",
    ),
    "tests/integration/test_copier_shipping.py": (
        1,
        "unrouted",
        "copy_allowance_inputs rglobs the checkout tests directory",
    ),
    "tests/integration/test_copier_update.py": (
        3,
        "not-source",
        "lists a generated project for reject files",
    ),
    "tests/integration/test_corpus_completeness.py": (
        1,
        "reader",
        "cs.walk, the shared walk",
    ),
    "tests/integration/test_doc_drift.py": (
        7,
        "unrouted",
        "four cs.walk sites are the shared walk; shipping_toplevel_dirs lists the checkout top level when git is missing and derived_waivers globs the checker scripts",
    ),
    "tests/integration/test_doc_index.py": (
        1,
        "not-source",
        "source_paths lists a fixture root the test built",
    ),
    "tests/integration/test_doc_restamp.py": (
        1,
        "not-source",
        "lists a temporary directory for a left-over file",
    ),
    "tests/integration/test_e2e_coverage.py": (
        6,
        "unrouted",
        "_py_files, derive_proto and _rpc_names filter through source_tree.outside_left_out; _mcp_servers globs one named directory; two listings are test fixtures",
    ),
    "tests/integration/test_edited_retired_files.py": (
        1,
        "not-source",
        "snapshots a temporary project",
    ),
    "tests/integration/test_evals_gate.py": (
        3,
        "reader",
        "_agents filters through source_tree.outside_left_out; _dataset_files lists the evals dataset folder and _tree snapshots a temporary tree",
    ),
    "tests/integration/test_evals_live_stub.py": (
        2,
        "not-source",
        "lists the evals dataset folder and a report folder, which hold cases and results",
    ),
    "tests/integration/test_evals_schema.py": (
        1,
        "not-source",
        "lists the evals dataset folder, which holds cases",
    ),
    "tests/integration/test_exit_codes_cli.py": (
        1,
        "not-source",
        "lists the evals dataset folder of a temporary project",
    ),
    "tests/integration/test_exit_gate.py": (1, "reader", "cs.walk, the shared walk"),
    "tests/integration/test_finish_update.py": (
        1,
        "not-source",
        "snapshots a temporary project",
    ),
    "tests/integration/test_gate_evidence_record.py": (
        2,
        "reader",
        "_documents uses cs.walk; _listing snapshots a temporary tree",
    ),
    "tests/integration/test_gate_scope.py": (
        6,
        "unrouted",
        "_test_modules rglobs the checkout tests directory; the frontend-app listings read one named pattern; one site is cs.walk and one lists a temporary root",
    ),
    "tests/integration/test_idempotence.py": (
        6,
        "reader",
        "_modules_proved_here uses cs.walk; the rest list generated outputs",
    ),
    "tests/integration/test_index_enforcer_durability.py": (
        2,
        "not-source",
        "lists a temporary directory",
    ),
    "tests/integration/test_install_sources_gate.py": (
        1,
        "not-source",
        "lists the named workflows folder",
    ),
    "tests/integration/test_isolation_docs.py": (
        3,
        "unrouted",
        "markdown_docs globs the checkout root, docs and tests for Markdown",
    ),
    "tests/integration/test_isolation_gate.py": (
        3,
        "not-source",
        "lists directories the test made",
    ),
    "tests/integration/test_launcher.py": (
        2,
        "not-source",
        "lists directories the test made",
    ),
    "tests/integration/test_make_target_effects.py": (
        2,
        "not-source",
        "snapshots a temporary home",
    ),
    "tests/integration/test_makefile_copy.py": (
        3,
        "not-source",
        "snapshots a temporary directory",
    ),
    "tests/integration/test_one_liveness_helper.py": (
        1,
        "unrouted",
        "rglobs the checkout tests directory for a /proc stat path",
    ),
    "tests/integration/test_playbook_copies_rung.py": (
        1,
        "not-source",
        "snapshots a temporary tree",
    ),
    "tests/integration/test_playbook_lock_gate.py": (
        1,
        "not-source",
        "snapshots a temporary tree",
    ),
    "tests/integration/test_preflight.py": (
        3,
        "not-source",
        "lists a temporary install tree",
    ),
    "tests/integration/test_reference_drift.py": (
        6,
        "unrouted",
        "_py_files and env_readers are cs.walk; the workflow, job, mcp and flow listings read one named directory each",
    ),
    "tests/integration/test_reference_fragments.py": (
        3,
        "not-source",
        "snapshots a temporary tree and its fragment files",
    ),
    "tests/integration/test_requirement_traceability.py": (
        6,
        "unrouted",
        "build_scratch rglobs the checkout tests directory; the rest list a temporary repository",
    ),
    "tests/integration/test_scratch_root_gate.py": (
        4,
        "not-source",
        "globs a scratch directory the test made",
    ),
    "tests/integration/test_script_copy.py": (
        2,
        "unrouted",
        "_consumer_modules rglobs the tests directory of the root it is given; _bytes snapshots a tree",
    ),
    "tests/integration/test_stamp_conflicts.py": (
        1,
        "not-source",
        "snapshots a temporary project",
    ),
    "tests/integration/test_test_package_imports.py": (
        3,
        "unrouted",
        "rglobs the checkout tests directory twice and lists import roots in _import_names",
    ),
    "tests/integration/test_tool_card_drift.py": (
        1,
        "reader",
        "cards filters through source_tree.outside_left_out",
    ),
    "tests/integration/test_toolchain_gate.py": (
        1,
        "not-source",
        "lists the named workflows folder",
    ),
    "tests/makefile_copy.py": (
        1,
        "not-source",
        "expands an include pattern the Makefile names",
    ),
    "tests/render_cache.py": (
        3,
        "not-source",
        "freezes and thaws a render cache directory",
    ),
    "tests/source_tree.py": (
        2,
        "reader",
        "python_files is the shared test-side walk and _is_project_head probes one base",
    ),
    "tests/integration/test_excluded_trees_walkers.py": (
        1,
        "not-source",
        "lists the checkout to count the listing calls this table covers",
    ),
}
_KINDS = ("reader", "not-source", "unrouted")


def _listing_sites(path):
    """The number of listing calls in one Python file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = 0
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        func = node.func
        named = isinstance(func.value, ast.Name) and (
            (func.value.id, func.attr) in _LISTING_FUNCTIONS
        )
        if named or func.attr in _LISTING_METHODS:
            found += 1
    return found


def _inventory_scan():
    counts = {}
    for top in _INVENTORY_TOPS:
        for path in sorted((_ROOT / top).rglob("*.py")):
            rel = path.relative_to(_ROOT).as_posix()
            if rel.startswith(_INVENTORY_SKIPPED):
                continue
            sites = _listing_sites(path)
            if sites:
                counts[rel] = sites
    return counts


_TEMPLATE_ONLY = pytest.mark.skipif(
    not (_ROOT / "copier.yml").is_file(),
    reason="not a copier template — this is a generated project",
)


@_TEMPLATE_ONLY
def test_every_listing_call_is_a_reader_or_named_not_a_source_walk():
    scanned = _inventory_scan()
    assert scanned, "the scan found no listing call at all -- zero items"
    unlisted = sorted(set(scanned) - set(_INVENTORY))
    stale = sorted(set(_INVENTORY) - set(scanned))
    changed = {
        rel: (scanned[rel], _INVENTORY[rel][0])
        for rel in sorted(set(scanned) & set(_INVENTORY))
        if scanned[rel] != _INVENTORY[rel][0]
    }
    bad = sorted(
        rel
        for rel, (_n, kind, why) in _INVENTORY.items()
        if kind not in _KINDS or not why.strip()
    )
    assert not unlisted, "a file lists directories and has no row: %s" % unlisted
    assert not stale, "a row names a file with no listing call: %s" % stale
    assert not changed, "listing calls differ (scanned, row): %s" % changed
    assert not bad, "a row has an unknown kind or a blank reason: %s" % bad
