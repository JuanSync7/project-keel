"""
title: Derived files rebuild themselves when a source changes
kind: tests
layer: n/a
summary: Runs scripts/refresh.py in a scratch project and proves that a stale derived file is rebuilt and named, that CI only checks, that no text a person or a model wrote is lost, and that every gate judging a derived file runs it first.
"""

import concurrent.futures
import json
import os
import subprocess
import sys

import pytest
from child_env import build_child_env

import hermetic_git
import script_copy

pytestmark = pytest.mark.integration

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_REFRESH = "scripts/refresh.py"
_CORPUS = "scripts/jobs/build_corpus.py"
# A builder that logs each start, so a test can tell "nothing to do" from "checked".
_UPPER = """\
import os, sys
text = open("docs/source.txt").read().upper()
open(".git/log", "a").write(" ".join(sys.argv[1:]) + ".")
now = open("docs/out.txt").read() if os.path.exists("docs/out.txt") else None
if "--check" in sys.argv:
    sys.exit(now != text)
open("docs/out.txt", "w").write(text)
"""
_ENTRY = {
    "build": ["tools/upper.py"],
    "check": ["tools/upper.py", "--check"],
    "outputs": ["docs/out.txt"],
}


class Project:
    """A scratch repository that holds refresh.py and what it imports."""

    def __init__(self, root, entries):
        self.root = root
        script_copy.copy_with_imports(root, _ROOT, [_REFRESH, _CORPUS])
        with open(os.path.join(_ROOT, "config", "project.json")) as fh:
            manifest = json.load(fh)
        manifest["derived_files"] = entries
        self.write("config/project.json", json.dumps(manifest, indent=2))
        self.write("pyproject.toml", '[project]\nrequires-python = ">=3.10"\n')
        self.write("tools/upper.py", _UPPER)
        self.write("docs/source.txt", "one\ntwo\n")
        self.write("docs/out.txt", "ONE\nTWO\n")
        self.write(".gitignore", "/wiki/\n__pycache__/\n")
        self.git("init", "-q")
        self.commit()

    def path(self, rel):
        return os.path.join(str(self.root), rel)

    def write(self, rel, text):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        with open(self.path(rel), "w", encoding="utf-8") as fh:
            fh.write(text)

    def read(self, rel):
        with open(self.path(rel), encoding="utf-8") as fh:
            return fh.read()

    def env(self, **extra):
        names = hermetic_git.git_env_vars(self.path(".."))
        env = build_child_env(extra={**names, **extra})
        # This suite may itself run inside a gate; the scratch project's does not.
        return {k: v for k, v in env.items() if k in extra or k not in ("CI", "RALPH")}

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, env=self.env(), check=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "chore: state")

    def refresh(self, *args, **extra):
        return subprocess.run(
            [sys.executable, _REFRESH, *args],
            cwd=self.root,
            env=self.env(**extra),
            capture_output=True,
            text=True,
        )

    def log(self):
        return self.read(".git/log") if os.path.exists(self.path(".git/log")) else ""


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project", {"upper": _ENTRY})


def test_a_stale_committed_file_is_rebuilt_and_named(project):
    project.write("docs/source.txt", "three\n")
    done = project.refresh("--before", "gate")
    assert done.returncode == 0, done.stderr
    assert "refresh: rebuilt docs/out.txt; it goes in your commit" in done.stdout
    assert project.read("docs/out.txt") == "THREE\n"


def test_nothing_changed_starts_no_builder_and_no_check(project):
    assert project.refresh("--before", "gate").returncode == 0
    before = project.log()
    assert before == "--check."
    done = project.refresh("--before", "gate")
    assert (done.returncode, done.stdout) == (0, "")
    assert project.log() == before


@pytest.mark.parametrize("name", ["CI", "RALPH"])
def test_an_unattended_run_leaves_a_committed_file_for_its_gate(project, name):
    project.write("docs/source.txt", "three\n")
    assert project.refresh("--before", "gate", **{name: "1"}).returncode == 0
    assert project.read("docs/out.txt") == "ONE\nTWO\n"
    judged = project.refresh("--before", "commit", **{name: "1"})
    assert judged.returncode == 1, judged.stdout + judged.stderr
    assert project.read("docs/out.txt") == "ONE\nTWO\n"


def test_a_commit_stops_once_and_then_passes(project):
    project.write("docs/source.txt", "three\n")
    project.git("add", "-A")
    first = project.refresh("--before", "commit")
    assert first.returncode == 1
    assert "docs/out.txt" in first.stdout
    assert "`git add` them and commit again" in first.stderr
    project.git("add", "-A")
    again = project.refresh("--before", "commit")
    assert again.returncode == 0, again.stderr


def test_a_line_a_person_wrote_stops_the_rebuild_and_is_kept(project):
    edited = "ONE\nTWO\nwritten by hand\n"
    project.write("docs/out.txt", edited)
    done = project.refresh()
    assert done.returncode == 1
    assert "written by hand" in done.stderr and "docs/out.txt" in done.stderr
    assert project.read("docs/out.txt") == edited


def test_text_an_earlier_build_wrote_is_no_edit(project):
    project.write("docs/source.txt", "three\n")
    assert project.refresh().returncode == 0
    project.write("docs/source.txt", "four\n")
    done = project.refresh()
    assert done.returncode == 0, done.stderr
    assert project.read("docs/out.txt") == "FOUR\n"


def test_a_check_that_cannot_judge_is_left_to_its_gate(project):
    project.write("tools/upper.py", "import sys\nsys.exit(9)\n")
    assert project.refresh("--before", "gate").returncode == 0
    assert project.refresh("--before", "commit").returncode == 1
    assert project.read("docs/out.txt") == "ONE\nTWO\n"


def test_two_runs_at_once_build_one_whole_file(project):
    project.write("docs/source.txt", "three\n" * 1000)
    with concurrent.futures.ThreadPoolExecutor() as pool:
        runs = [pool.submit(project.refresh) for _ in range(4)]
    assert [run.result().returncode for run in runs] == [0] * 4
    assert project.read("docs/out.txt") == "THREE\n" * 1000
    built = [mode for mode in project.log().split(".")[:-1] if not mode]
    assert len(built) == 1


@pytest.mark.parametrize(
    "entry", [[], {"build": []}, {"build": ["x.py"], "outputs": 3}]
)
def test_a_malformed_entry_is_refused_by_name(tmp_path, entry):
    project = Project(tmp_path / "project", {"mine": entry})
    done = project.refresh()
    assert done.returncode != 0
    assert "derived_files" in done.stderr


@pytest.fixture
def corpus(tmp_path):
    made = Project(tmp_path / "project", {})
    for name in ("alpha", "beta"):
        made.write(
            "docs/%s.md" % name,
            "---\ntitle: %s\nkind: doc\nid: %s\n---\n\n# %s\n\nText of %s.\n"
            % (name, name, name, name),
        )
    return made


def _nodes(project):
    return {
        n["node_id"]: n for n in json.loads(project.read("wiki/corpus.json"))["nodes"]
    }


def test_an_absent_corpus_is_not_built(corpus):
    assert corpus.refresh("--before", "gate").returncode == 0
    assert not os.path.exists(corpus.path("wiki/corpus.json"))


@pytest.mark.parametrize("name", ["", "CI"])
def test_a_stale_corpus_is_rebuilt_and_keeps_model_text(corpus, name):
    build = [sys.executable, _CORPUS, "--refresh"]
    subprocess.run(build, cwd=corpus.root, env=corpus.env(), check=True)
    old = json.loads(corpus.read("wiki/corpus.json"))
    ids = [n["node_id"] for n in old["nodes"] if n["path"].startswith("docs/")]
    link = {"to": ids[1], "kind": "semantic", "source": "generated", "score": 1.0}
    for node in old["nodes"]:
        if node["path"].startswith("docs/"):
            node.update(summary="MODEL " + node["path"], summary_source="generated")
        if node["node_id"] == ids[0]:
            node["links"] = [link]
    corpus.write("wiki/corpus.json", json.dumps(old))
    corpus.write(
        "docs/beta.md", corpus.read("docs/beta.md") + "\n## New heading\n\nHi.\n"
    )
    done = corpus.refresh("--before", "gate", **({name: "1"} if name else {}))
    assert "refresh: rebuilt corpus (ignored by git)" in done.stdout, done.stderr
    nodes = _nodes(corpus)
    assert any("New heading" in n["title"] for n in nodes.values())
    assert nodes[ids[0]]["summary"] == "MODEL docs/alpha.md"
    assert link in nodes[ids[0]]["links"]


def test_an_unreadable_corpus_with_model_text_is_left_alone(corpus):
    damaged = '{"nodes": [{"summary_source": "generated"'
    corpus.write("wiki/corpus.json", damaged)
    done = corpus.refresh()
    assert done.returncode == 1
    assert "would lose the generated text" in done.stderr
    assert corpus.read("wiki/corpus.json") == damaged
    corpus.write("wiki/corpus.json", '{"nodes": [')
    assert corpus.refresh().returncode == 0
    assert _nodes(corpus)


def test_every_gate_that_judges_a_derived_file_rebuilds_first():
    with open(os.path.join(_ROOT, "Makefile"), encoding="utf-8") as fh:
        rules = fh.read().replace("\\\n", " ").split("\n")
    gates = [
        "corpus",
        "openapi",
        "aad",
        "exit-codes",
        "child-env-copy",
        "fragments",
        "docs",
    ]
    for target in ["check-" + gate for gate in gates] + ["test", "verify"]:
        [rule] = [line for line in rules if line.startswith(target + ": ")]
        assert "before-gate" in rule.split("##")[0].split(), rule
