"""
title: Jobs roster documentation
summary: The rendered jobs twin and source roster agree and name the actual trigger boundaries.
"""

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests"))

import optional_deps  # noqa: E402
import source_tree  # noqa: E402

_TEMPLATE_ONLY = "not a copier template — this is a generated project"
pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(not (ROOT / "copier.yml").is_file(), reason=_TEMPLATE_ONLY),
]


def test_jobs_roster_twin_matches_with_showcase():
    jinja2 = optional_deps.importorskip("jinja2", extra="template")
    source = (ROOT / "scripts/jobs/README.md").read_text("utf-8")
    twin = (ROOT / "scripts/jobs/README.md.jinja").read_text("utf-8")
    rendered = (
        jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
        .from_string(twin)
        .render(showcase=True)
    )
    assert rendered == source


def _trigger_cells(root=ROOT):
    text = (root / "scripts/jobs/README.md").read_text("utf-8")
    return {
        line.split("|")[1].strip().strip("`"): line.split("|")[-2]
        for line in text.splitlines()
        if line.startswith("| `")
    }


def _listed(base, pattern, root=ROOT):
    return source_tree.glob_outside_left_out(root, root / base, pattern)


def _jobs_without_a_row(root):
    """The shipped job scripts the roster at *root* has no row for."""
    jobs = {path.name for path in _listed("scripts/jobs", "*.py", root)}
    assert jobs
    return sorted(jobs - set(_trigger_cells(root)))


def test_every_shipped_job_has_a_row():
    assert _jobs_without_a_row(ROOT) == []


def test_a_job_with_no_row_is_named(tmp_path):
    folder = tmp_path / "scripts" / "jobs"
    folder.mkdir(parents=True)
    for name in ("listed.py", "unlisted.py"):
        (folder / name).write_text("", encoding="utf-8")
    (folder / "README.md").write_text("| `listed.py` | manual |\n", encoding="utf-8")
    assert _jobs_without_a_row(tmp_path) == ["unlisted.py"]


def _runs(path, jobs):
    """The jobs the module at *path* calls: it names the script by its path, to
    spawn it or to print its command, or imports the function named after the job
    module. Importing a helper of a job calls no job."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.update(j for j in jobs if node.value == "scripts/jobs/%s" % j)
        elif (
            isinstance(node, ast.ImportFrom)
            and "%s.py" % node.module in jobs
            and any(alias.name == node.module for alias in node.names)
        ):
            found.add("%s.py" % node.module)
    return found


def test_each_module_that_runs_a_job_is_named_in_its_row():
    triggers = _trigger_cells()
    expected = set()
    for base in ("agents", "mcp", "scripts/jobs"):
        for path in _listed(base, "**/*.py"):
            for job in _runs(path, triggers):
                relative = path.relative_to(ROOT)
                if relative.parts[0] == "agents":
                    caller = "/".join(relative.parts[:2])
                elif relative.parts[0] == "mcp":
                    caller = relative.as_posix()
                else:
                    caller = path.name
                if caller != job:
                    expected.add((job, "`%s`" % caller))
    assert {caller.split("/")[0].strip("`") for _, caller in expected} >= {
        "agents",
        "mcp",
        "check_corpus.py",
    }
    assert not sorted((j, c) for j, c in expected if c not in triggers[j])


def test_each_tool_spec_of_a_job_is_named_in_its_row():
    triggers = _trigger_cells()
    expected = set()
    for spec in _listed("agents/tools", "*.tool.md"):
        for line in spec.read_text("utf-8").splitlines():
            key, _, value = line.partition(":")
            if key == "public_api" and value.strip().startswith("scripts/jobs/"):
                expected.add((Path(value.strip()).name, spec.name))
    assert expected
    assert not sorted((j, s) for j, s in expected if s not in triggers[j])


def test_each_recipe_hook_and_schedule_of_a_job_is_named_in_its_row():
    triggers = _trigger_cells()
    expected = set()
    target = ""
    for line in (ROOT / "Makefile").read_text("utf-8").splitlines():
        if line[:1].isalpha() and ":" in line:
            target = line.split(":")[0]
        elif line.startswith("\t"):
            for job in triggers:
                if "scripts/jobs/%s" % job in line:
                    expected.add((job, "make %s" % target))
    adapters = [ROOT / ".pre-commit-config.yaml"]
    adapters += _listed(".github/workflows", "*.yml")
    adapters += _listed("ops/scheduled", "*.example")
    for path in adapters:
        for line in path.read_text("utf-8").splitlines():
            if line.lstrip().startswith("#"):
                continue
            for job in triggers:
                if "scripts/jobs/%s" % job in line:
                    expected.add((job, path.name))
    assert expected
    assert not sorted((j, c) for j, c in expected if c not in triggers[j])


def test_copier_triggers_and_guard_importers_match_the_roster():
    yaml = optional_deps.importorskip("yaml", extra="template")
    text = (ROOT / "scripts/jobs/README.md").read_text("utf-8")
    triggers = {
        line.split("|")[1].strip().strip("`"): line.split("|")[-2]
        for line in text.splitlines()
        if line.startswith("| `")
    }
    copier = yaml.safe_load((ROOT / "copier.yml").read_text("utf-8"))
    jobs = set()
    for step in copier["_tasks"] + copier["_migrations"]:
        command = step["command"] if isinstance(step, dict) else step
        if isinstance(command, list) and len(command) > 1:
            script = command[1]
            if script.startswith("scripts/jobs/"):
                jobs.add(Path(script).name)
    assert jobs
    for name in sorted(jobs):
        assert "copier" in triggers[name].lower(), name
    # finish_update replays every migration of a stopped update.
    replayed = {
        Path(step["command"][1]).name
        for step in copier["_migrations"]
        if step["command"][1].startswith("scripts/jobs/")
    }
    assert replayed
    for name in sorted(replayed):
        assert "`finish_update.py`" in triggers[name], name

    importers = set()
    for path in source_tree.glob_outside_left_out(ROOT, ROOT / "scripts/jobs", "*.py"):
        tree = ast.parse(path.read_text("utf-8"))
        if any(
            isinstance(node, ast.Import)
            and any(alias.name == "conflict_guard" for alias in node.names)
            for node in ast.walk(tree)
        ):
            importers.add(path.name)
    assert importers
    for name in sorted(importers):
        assert "`%s`" % name in triggers["conflict_guard.py"], name
