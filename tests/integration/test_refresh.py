"""
title: Derived files rebuild themselves when a source changes
kind: tests
layer: n/a
summary: Runs scripts/refresh.py in a scratch project and proves that a stale derived file is rebuilt and named, that CI only checks, that no text a person or a model wrote is lost, and that every gate judging a derived file runs it first.
"""

import concurrent.futures
import fcntl
import json
import os
import random
import shutil
import signal
import stat
import subprocess
import sys
import time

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
def test_an_unattended_run_fails_a_stale_committed_file_and_leaves_it(project, name):
    project.write("docs/source.txt", "three\n")
    # No gate judges a project's own entry, so this run has to say it.
    assert project.refresh("--before", "gate", **{name: "1"}).returncode == 1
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


def test_a_check_that_cannot_judge_is_an_error_and_builds_nothing(project):
    project.write("tools/upper.py", "import sys\nsys.exit(9)\n")
    assert project.refresh("--before", "gate").returncode == 1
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


# A builder whose body is given; `--check` always calls the file stale unless it is current.
def _tool(project, name, body, outputs, *, check="sys.exit(1)"):
    project.write(
        "tools/%s.py" % name,
        "import os, sys, time\nif '--check' in sys.argv:\n    %s\n%s"
        % (check or "pass", body),
    )
    entry = {"build": ["tools/%s.py" % name], "outputs": outputs}
    return {**entry, "check": [*entry["build"], "--check"]} if check else entry


def _entries(project, **entries):
    manifest = json.loads(project.read("config/project.json"))
    manifest["derived_files"] = entries
    project.write("config/project.json", json.dumps(manifest, indent=2))


def _limit(project, seconds):
    manifest = json.loads(project.read("config/project.json"))
    manifest["make_targets"]["refresh_timeout_seconds"] = seconds
    project.write("config/project.json", json.dumps(manifest, indent=2))


_WRITE_BOTH = "for n in 'ab':\n    open('docs/%s.txt' % n, 'w').write('NEW\\n')\n"
# Writes, says so, and works on; the grandchild would write again were it left running.
_SLOW = (
    "import subprocess\n"
    "open('docs/out.txt', 'w').write('HALF')\n"
    'late = \'import time; time.sleep(3); open("docs/late.txt", "w").write("x")\'\n'
    "subprocess.Popen([sys.executable, '-c', late])\n"
    "open('.git/wrote', 'w').close()\n"
    "time.sleep(60)\n"
)


def test_every_output_is_kept_and_named_when_one_would_lose_a_line(project):
    both = _tool(project, "both", _WRITE_BOTH, ["docs/a.txt", "docs/b.txt"])
    _entries(project, both=both)
    for name in "ab":
        project.write("docs/%s.txt" % name, "old\n")
    project.commit()
    for name in "ab":
        project.write("docs/%s.txt" % name, "old\nhand %s\n" % name)
    done = project.refresh()
    assert done.returncode == 1
    for name in "ab":
        assert project.read("docs/%s.txt" % name) == "old\nhand %s\n" % name
        assert "docs/%s.txt would drop" % name in done.stderr
    assert "put back docs/a.txt, docs/b.txt" in done.stderr
    assert "rebuilt" not in done.stdout


def test_a_hand_line_in_one_output_undoes_the_others_and_a_new_file(project):
    body = _WRITE_BOTH + "open('docs/c.txt', 'w').write('NEW\\n')\n"
    outputs = ["docs/%s.txt" % name for name in "abc"]
    _entries(project, three=_tool(project, "three", body, outputs))
    project.write("docs/a.txt", "old\n")
    project.write("docs/b.txt", "old\n")
    project.commit()
    project.write("docs/b.txt", "old\nhand\n")
    done = project.refresh()
    assert done.returncode == 1
    assert "put back docs/a.txt, docs/b.txt, docs/c.txt" in done.stderr
    assert project.read("docs/a.txt") == "old\n"
    assert not os.path.exists(project.path("docs/c.txt"))


def _start(project, *args, **extra):
    """A running refresh whose slow builder has written its output."""
    run = subprocess.Popen(
        [sys.executable, _REFRESH, *args],
        cwd=project.root,
        env=project.env(**extra),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    _until(lambda: os.path.exists(project.path(".git/wrote")))
    return run


def _until(holds):
    end = time.monotonic() + 30
    while not holds():
        assert time.monotonic() < end, "waited 30 s"
        time.sleep(0.02)


@pytest.fixture
def slow(project):
    _entries(project, slow=_tool(project, "slow", _SLOW, ["docs/out.txt"]))
    project.commit()
    project.write("docs/out.txt", "ONE\nTWO\nhand\n")
    return project


def _fast(project):
    """Swap the slow builder for the plain one, as a person's next run would see it."""
    os.remove(project.path(".git/wrote"))
    _entries(project, slow=_ENTRY)


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM])
def test_a_stopped_run_puts_the_files_back_and_ends_the_builder(slow, number):
    run = _start(slow, "--before", "gate")
    run.send_signal(number)
    out, err = run.communicate(timeout=30)
    assert run.returncode == 130, err
    assert slow.read("docs/out.txt") == "ONE\nTWO\nhand\n"
    assert "slow: the run was stopped; put back docs/out.txt" in err
    assert "rebuilt" not in out
    assert not os.path.exists(slow.path(".git/keel-refresh-saved.json"))
    time.sleep(3.5)
    assert not os.path.exists(slow.path("docs/late.txt"))


def _kept(project):
    folder = project.root / ".git" / "keel-refresh-found"
    return list(folder.glob("*"))


def _found(project):
    """The texts in keel-refresh-found/, joined."""
    return "".join(path.read_text() for path in _kept(project))


def _kill(project, body=_SLOW, outputs=("docs/out.txt",)):
    """Kill a run after its slow builder wrote, and give the project its plain one."""
    _entries(project, slow=_tool(project, "slow", body, list(outputs)))
    run = _start(project)
    run.kill()
    run.communicate(timeout=30)
    _fast(project)


@pytest.mark.parametrize(
    ("args", "extra", "status", "text"),
    [
        ((), {}, 0, "ONE\nTWO\n"),
        (("--before", "gate"), {}, 0, "ONE\nTWO\n"),
        (("--before", "commit"), {}, 1, "ONE\nTWO\n"),
        (("--before", "gate"), {"RALPH": "1"}, 1, "HALF"),
    ],
)
def test_after_a_kill_the_text_is_kept_aside_and_the_tree_judged(
    project, args, extra, status, text
):
    project.write("docs/out.txt", "ONE\nTWO\nhand\n")
    _kill(project)
    assert project.read("docs/out.txt") == "HALF"
    done = project.refresh(*args, **extra)
    assert done.returncode == status, done.stderr
    assert project.read("docs/out.txt") == text
    assert "ONE\nTWO\nhand\n" in _found(project)
    assert "docs/out.txt may have lost text you wrote, and a gate" in done.stdout
    named = [line.split("copy it back from ") for line in done.stdout.split("\n")]
    assert "hand" in "".join(project.read(n[1]) for n in named if n[1:])
    assert not os.path.exists(project.path(".git/keel-refresh-saved.json"))


def test_text_written_after_a_kill_is_kept_beside_the_text_before_it(project):
    project.write("docs/out.txt", "ONE\nTWO\nhand\n")
    _kill(project)
    project.write("docs/out.txt", "ONE\nnewer hand\n")
    assert project.refresh().returncode == 0
    assert "ONE\nTWO\nhand\n" in _found(project)
    assert "ONE\nnewer hand\n" in _found(project)


def test_a_rebuilt_file_committed_after_a_kill_stays_committed(project):
    project.write("docs/source.txt", "three\n")
    _kill(project, _SLOW.replace("HALF", "THREE\\n"))
    project.commit()
    done = project.refresh("--before", "gate")
    assert done.returncode == 0, done.stderr
    assert project.read("docs/out.txt") == "THREE\n"
    assert not _changes(project)


def _side(project, **files):
    """A branch `side` whose files are committed, and back to the first one."""
    project.git("checkout", "-qb", "side")
    for rel, text in files.items():
        project.write("docs/" + rel.replace("_", "."), text)
    project.commit()
    project.git("checkout", "-q", "-")


def _changes(project):
    return subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=project.root,
        env=project.env(),
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def test_another_branch_checked_out_after_a_kill_keeps_its_file(project):
    _side(project, source_txt="side\n", out_txt="SIDE\n")
    project.write("docs/source.txt", "three\n")
    _kill(project)
    project.git("stash", "-q", "--", "config", "tools")
    project.git("checkout", "-qf", "side")
    for _ in range(2):
        done = project.refresh("--before", "gate")
        assert done.returncode == 0, done.stderr
        assert project.read("docs/out.txt") == "SIDE\n"
        assert "docs/" not in _changes(project)


def test_a_file_only_the_new_branch_has_survives_in_a_folder_output(project):
    tool = _UPPER.replace("docs/out.txt", "gen/out.txt")
    project.write("tools/upper.py", tool)
    _entries(project, upper={**_ENTRY, "outputs": ["gen"]})
    project.write("gen/out.txt", "ONE\nTWO\n")
    project.commit()
    project.git("checkout", "-qb", "side")
    project.write("gen/hand.md", "from side\n")
    project.commit()
    project.git("checkout", "-q", "-")
    slow = _SLOW.replace("docs/out.txt", "gen/out.txt")
    _kill(project, slow, ["gen"])
    project.git("checkout", "-qf", "side")
    done = project.refresh("--before", "gate")
    assert done.returncode == 0, done.stderr
    assert project.read("gen/hand.md") == "from side\n"
    assert "docs/out.txt" not in done.stdout and not _changes(project).startswith(" D")


def test_a_folder_that_became_a_link_after_a_kill_is_not_written_through(
    project, tmp_path
):
    _kill(project)
    shutil.move(project.path("docs"), tmp_path / "outside")
    os.symlink(tmp_path / "outside", project.path("docs"))
    done = project.refresh("--before", "gate")
    assert done.returncode == 1 and "is a link or under one" in done.stderr
    assert (tmp_path / "outside" / "out.txt").read_text() == "HALF"


def test_an_ignored_file_a_killed_run_removed_is_built_again(project):
    body = _SLOW.replace(
        "open('docs/out.txt', 'w').write('HALF')", "os.remove('wiki/own.txt')"
    )
    _entries(project, slow=_tool(project, "slow", body, ["wiki/own.txt"], check=""))
    project.write("wiki/own.txt", "old\n")
    run = _start(project)
    run.kill()
    run.communicate(timeout=30)
    os.remove(project.path(".git/wrote"))
    _tool(project, "slow", "open('wiki/own.txt', 'w').write('new')\n", [], check="")
    assert project.refresh("--before", "gate").returncode == 0
    assert project.read("wiki/own.txt") == "new"
    assert "old\n" in _found(project)


@pytest.mark.parametrize("status", [0, 1])
def test_text_saved_while_the_builder_runs_is_kept(project, status):
    body = (
        "open('docs/out.txt', 'w').write('ONE\\nTWO\\n')\n"
        "open('docs/out.txt', 'a').write('PERSON\\n')\nsys.exit(%d)\n" % status
    )
    check = "sys.exit(open('docs/out.txt').read() != 'ONE\\nTWO\\n')"
    _entries(project, s=_tool(project, "s", body, ["docs/out.txt"], check=check))
    project.write("docs/out.txt", "ONE\n")
    done = project.refresh("--before", "gate")
    assert done.returncode == 1
    assert project.read("docs/out.txt") == "ONE\n"
    assert "ONE\nTWO\nPERSON\n" in _found(project)


def test_what_the_builder_wrote_is_not_kept_as_a_persons_text(project):
    project.write("docs/source.txt", "three\n")
    project.write("docs/out.txt", "hand\n")
    done = project.refresh()
    assert done.returncode == 1 and done.stdout == ""
    assert not _found(project)


def test_an_undo_gives_the_mode_back(project):
    body = "os.remove('docs/out.txt')\nsys.exit(1)\n"
    _entries(project, gone=_tool(project, "gone", body, ["docs/out.txt"]))
    os.chmod(project.path("docs/out.txt"), 0o755)
    project.refresh()
    assert os.stat(project.path("docs/out.txt")).st_mode & 0o777 == 0o755


# Checks only the line that holds its source's digest.
_DIGEST = """\
import hashlib, os, sys
source = open("docs/source.txt").read()
head = "# from " + hashlib.sha256(source.encode()).hexdigest() + "\\n"
if "--check" in sys.argv:
    sys.exit(not open("docs/out.txt").read().startswith(head))
open("docs/out.txt", "w").write(head + source.upper())
"""
# Checks and rewrites the text above its marker, and keeps what stands below.
_REGION = """\
import os, sys, time
want = open("docs/source.txt").read().upper() + "<!-- end -->\\n"
text = open("docs/out.txt").read()
if "--check" in sys.argv:
    sys.exit(not text.startswith(want))
out = open("docs/out.txt", "w")
out.write(want)
out.flush()
if os.path.exists(".git/slow"):
    open(".git/wrote", "w").close()
    time.sleep(60)
out.write(text.partition("<!-- end -->\\n")[2])
"""


def test_a_line_only_a_check_has_passed_is_not_a_builds(project):
    """The gate once took a passing check for a build, and the next one dropped it."""
    project.write("tools/upper.py", _DIGEST)
    build = [sys.executable, "tools/upper.py"]
    subprocess.run(build, cwd=project.root, env=project.env(), check=True)
    project.commit()
    project.write("docs/out.txt", project.read("docs/out.txt") + "PERSON\n")
    assert project.refresh("--before", "gate").returncode == 0
    project.write("docs/source.txt", "three\n")
    project.refresh("--before", "gate")
    assert "PERSON\n" in project.read("docs/out.txt") + _found(project)


def test_a_keel_file_built_by_hand_is_no_persons_text(project):
    """The first `make openapi` is a person's, and its next rebuild must not stop."""
    _with_changelog(project)
    part = "changelog.d/fixed/000002-%032x.part" % 2
    project.write(part, "- built by hand\n")
    subprocess.run(
        [sys.executable, "scripts/assemble_fragments.py"],
        cwd=project.root,
        env=project.env(),
        check=True,
    )
    assert project.refresh("--before", "gate").returncode == 0
    project.write(part, "- said another way\n")
    done = project.refresh("--before", "gate")
    assert done.returncode == 0 and "would drop" not in done.stderr, done.stderr
    assert "- said another way\n" in project.read("docs/internals/CHANGELOG.md")


def test_a_line_only_a_check_has_passed_survives_a_kill(project):
    project.write("tools/upper.py", _REGION)
    project.write("docs/out.txt", "ONE\nTWO\n<!-- end -->\nintro\n")
    project.commit()
    project.write("docs/out.txt", project.read("docs/out.txt") + "PERSON\n")
    assert project.refresh("--before", "gate").returncode == 0
    project.write("docs/source.txt", "three\n")
    project.write(".git/slow", "")
    run = _start(project)
    run.kill()
    run.communicate(timeout=30)
    os.remove(project.path(".git/slow"))
    assert project.refresh("--before", "gate").returncode == 0
    assert "PERSON\n" in project.read("docs/out.txt") + _found(project)


def test_a_hand_edit_to_an_ignored_file_is_kept_and_a_plain_rebuild_is_not(project):
    body = "open('wiki/own.txt', 'w').write(open('docs/source.txt').read())\n"
    _entries(project, own=_tool(project, "own", body, ["wiki/own.txt"], check=""))
    project.write("wiki/own.txt", "whose is this?\n")
    project.refresh("--before", "gate")
    assert _found(project) == "whose is this?\n"
    for number in range(3):
        project.write("docs/source.txt", "v%d\n" % number)
        done = project.refresh("--before", "gate")
        assert "rebuilt own" in done.stdout and "copy it back" not in done.stdout
        assert _found(project) == "whose is this?\n"
    project.write("wiki/own.txt", "v2\nPERSON\n")
    done = project.refresh("--before", "gate")
    assert project.read("wiki/own.txt") == "v2\n"
    assert "wiki/own.txt may have lost text you wrote" in done.stdout
    assert "v2\nPERSON\n" in _found(project)


@pytest.mark.parametrize("target", ["../docs", "nowhere"])
def test_a_link_inside_a_folder_output_is_refused_and_stays(project, target):
    clear = "import shutil\nshutil.rmtree('gen')\nos.mkdir('gen')\n"
    _entries(project, tree=_tool(project, "tree", clear, ["gen"]))
    project.write("gen/sub/x", "OLD\n")
    os.symlink(target, project.path("gen/link"))
    done = project.refresh()
    assert done.returncode == 1
    assert "gen/link is a link or under one" in done.stderr
    assert os.readlink(project.path("gen/link")) == target


def test_a_file_name_that_is_not_utf8_does_not_stop_recovery(project):
    name = os.path.join(os.fsencode(project.path("gen")), b"\xff.txt")
    project.write("gen/x", "OLD\n")
    with open(name, "w") as fh:
        fh.write("PERSON\n")
    body = "os.remove(b'gen/\\xff.txt')\n" + _SLOW.replace("docs/out.txt", "gen/x")
    _kill(project, body, ["gen"])
    done = project.refresh("--before", "gate", PYTHONIOENCODING="utf-8:strict")
    assert done.returncode == 0, done.stderr
    assert "gen/\\udcff.txt may have lost text" in done.stdout
    assert "PERSON\n" in _found(project)
    assert not os.path.exists(project.path(".git/keel-refresh-saved.json"))


def test_every_file_that_holds_text_is_private(project):
    project.write(".git/keel-refresh.json", "{}")
    os.chmod(project.path(".git/keel-refresh.json"), 0o644)
    project.write("docs/out.txt", "ONE\nTWO\nhand\n")
    _kill(project)
    held = [project.root / ".git" / "keel-refresh-saved.json"]
    assert [stat.S_IMODE(path.stat().st_mode) for path in held] == [0o600]
    project.refresh()
    held = [project.root / ".git" / "keel-refresh.json", *_kept(project)]
    assert len(held) > 1
    assert {stat.S_IMODE(path.stat().st_mode) for path in held} == {0o600}


_CHANGELOG = "docs/internals/CHANGELOG.md"
_SAVE = """
_write = write_atomic
def write_atomic(path, data, **kw):
    if path.endswith("CHANGELOG.md") and os.path.exists(".git/person"):
        with open(path, "a") as fh, open(".git/person") as line:
            fh.write(line.read())
    _write(path, data, **kw)
"""


def _with_changelog(project):
    """Give *project* keel's changelog builder, and a person who saves the changelog
    just before each write of it while .git/person exists."""
    script_copy.copy_with_imports(
        project.root, _ROOT, ["scripts/assemble_fragments.py"]
    )
    manifest = json.loads(project.read("config/project.json"))
    manifest["reference_fragments"]["sets"] = []
    project.write("config/project.json", json.dumps(manifest, indent=2))
    config = manifest["changelog_fragments"]
    for name in [config["unsectioned"], *config["categories"]]:
        part = "changelog.d/%s/000001-%032x.part" % (name, 0)
        project.write(part, "- first %s\n" % name)
    os.makedirs(project.path("docs/reference"), exist_ok=True)
    released = "## [Unreleased]\n\n## [0.1.0] — 2020-01-01\n\n- old\n"
    project.write(_CHANGELOG, "# Changelog\n\n" + released)
    build = [sys.executable, "scripts/assemble_fragments.py"]
    subprocess.run(build, cwd=project.root, env=project.env(), check=True)
    shared = "scripts/atomic_write.py"
    project.write(shared, project.read(shared) + _SAVE)
    project.commit()


# What a person, or a kill, does between two runs, drawn at random. `save` is a save
# while keel's own changelog builder runs.
_STEPS = ["edit", "source", "commit", "checkout", "kill", "during", "run", "gate", "ci"]
_STEPS += ["save"] * 2


@pytest.mark.parametrize("seed", range(12))
def test_no_sequence_loses_a_line(project, seed):
    """Every line a person wrote is in the tree, in a commit or in keel-refresh-found/;
    a run that may not build changes nothing; one that may, only by a build it names."""
    rng, lines, committed = random.Random(seed), [], ""
    slow = _UPPER + "open('.git/wrote', 'w').close()\nimport time\ntime.sleep(60)\n"
    meddle = _UPPER + "open('docs/out.txt', 'a').write(open('.git/line').read())\n"
    _with_changelog(project)
    _side(project, source_txt="side\n", out_txt="SIDE\n")
    steps = [rng.choice(_STEPS) for _ in range(12)] + ["kill", "ci", "gate"]
    for number, step in enumerate(steps):
        line = "PERSON %02d" % number
        before = project.read("docs/out.txt")
        if step == "edit":
            lines.append(line)
            project.write("docs/out.txt", before + line + "\n")
        elif step == "source":
            project.write("docs/source.txt", "v%d\n" % number)
        elif step in ("commit", "checkout"):
            committed += before + project.read(_CHANGELOG)
            project.git("add", "-A")
            project.git("commit", "-qm", "chore: step", "--allow-empty")
            if step == "checkout":
                there = rng.choice(["side", "HEAD~1"])
                project.git("checkout", "-q", "--detach", there)
        elif step == "kill":
            project.write("docs/source.txt", "v%d\n" % number)
            project.write("tools/upper.py", slow)
            run = _start(project)
            run.kill()
            run.communicate(timeout=30)
            os.remove(project.path(".git/wrote"))
            project.write("tools/upper.py", _UPPER)
        elif step == "during":
            lines.append(line)
            project.write(".git/line", line + "\n")
            project.write("docs/source.txt", "v%d\n" % number)
            project.write("tools/upper.py", meddle)
            project.refresh()
            project.write("tools/upper.py", _UPPER)
        elif step == "save":
            lines.append(line)
            part = "changelog.d/fixed/%06d-%032x.part" % (number + 2, number)
            project.write(part, "- entry %d\n" % number)
            project.write(".git/person", line + "\n")
            project.refresh()
            os.remove(project.path(".git/person"))
            assert line in project.read(_CHANGELOG) + _found(project)
        else:
            changes = _changes(project)
            args = () if step == "run" else ("--before", "gate")
            done = project.refresh(*args, **({"CI": "1"} if step == "ci" else {}))
            if step == "ci" or "rebuilt docs/out.txt" not in done.stdout:
                assert project.read("docs/out.txt") == before, (step, number)
                if "rebuilt" not in done.stdout:
                    assert _changes(project) == changes
            else:
                source = project.read("docs/source.txt")
                assert project.read("docs/out.txt") == source.upper()
        saved = project.root / ".git" / "keel-refresh-saved.json"
        held = committed + project.read("docs/out.txt") + _found(project)
        held += project.read(_CHANGELOG)
        held += saved.read_text() if saved.exists() else ""
        assert not [each for each in lines if each not in held], (step, number)


def test_a_second_signal_loses_nothing(slow):
    run = _start(slow)
    for _ in range(5):
        run.send_signal(signal.SIGTERM)
    run.communicate(timeout=30)
    _fast(slow)
    slow.refresh()
    assert "ONE\nTWO\nhand\n" in slow.read("docs/out.txt") + _found(slow)


# Runs refresh.py and sends it one signal just before a file is put back, or, when the
# build is accepted, before the save is removed.
_STOPPED = """\
import os, runpy, signal, sys
sys.path.insert(0, "scripts")
import atomic_write
number = int(sys.argv[1])
write, unlink, sent = atomic_write.write_atomic, os.unlink, []
def stop(path, ends):
    if path.endswith(ends) and not sent:
        sent.append(path)
        os.kill(os.getpid(), number)
        for _ in range(1000):
            pass
def put(path, data, **kw):
    stop(path, "docs/out.txt")
    write(path, data, **kw)
def remove(path):
    stop(path, "-saved.json")
    unlink(path)
atomic_write.write_atomic, os.unlink = put, remove
sys.argv = ["scripts/refresh.py"]
runpy.run_path("scripts/refresh.py", run_name="__main__")
"""


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM])
@pytest.mark.parametrize("hand", ["", "hand\n"])
def test_a_stop_during_an_undo_or_an_acceptance_waits_for_its_end(
    project, number, hand
):
    """An interrupt that fell into the undo left the builder's text in the tree."""
    project.write("docs/source.txt", "three\n")
    project.write("docs/out.txt", "ONE\nTWO\n" + hand)
    argv = [sys.executable, "-c", _STOPPED, str(int(number))]
    done = subprocess.run(
        argv, cwd=project.root, env=project.env(), capture_output=True, text=True
    )
    assert done.returncode == 130, done.stderr
    assert project.read("docs/out.txt") == ("ONE\nTWO\nhand\n" if hand else "THREE\n")
    assert not os.path.exists(project.path(".git/keel-refresh-saved.json"))
    assert not _found(project)


@pytest.mark.parametrize("delay", [0.05, 0.15, 0.3, 0.45, 0.6, 0.8, 1.0, 1.3])
@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM, signal.SIGKILL])
def test_a_signal_at_any_time_loses_no_text(project, number, delay):
    project.write("docs/out.txt", "ONE\nTWO\nhand\n")
    run = subprocess.Popen(
        [sys.executable, _REFRESH],
        cwd=project.root,
        env=project.env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(delay)
    run.send_signal(number)
    run.wait(timeout=30)
    done = project.refresh()
    if _found(project):  # killed while its builder's text stood there
        assert "ONE\nTWO\nhand\n" in _found(project)
        assert number == signal.SIGKILL and done.returncode == 0
    else:
        assert project.read("docs/out.txt") == "ONE\nTWO\nhand\n"
        assert done.returncode == 1 and "`hand`" in done.stderr


def test_a_command_past_its_limit_is_ended_and_undone(slow):
    _limit(slow, 2)
    done = slow.refresh()
    assert done.returncode == 1
    assert "did not finish within 2 seconds" in done.stderr
    assert "make_targets.refresh_timeout_seconds" in done.stderr
    assert slow.read("docs/out.txt") == "ONE\nTWO\nhand\n"
    time.sleep(3)
    assert not os.path.exists(slow.path("docs/late.txt"))


def test_a_check_past_its_limit_is_an_error(project):
    entry = _tool(project, "hung", "", ["docs/out.txt"], check="time.sleep(60)")
    _entries(project, hung=entry)
    _limit(project, 1)
    done = project.refresh()
    assert done.returncode == 1
    assert "hung: " in done.stderr and "within 1 seconds" in done.stderr


def test_a_file_the_builder_removes_is_put_back(project):
    clear = (
        "import shutil\nshutil.rmtree('gen')\nos.mkdir('gen')\n"
        "open('gen/x', 'w').write('NEW\\n')\n"
    )
    _entries(project, tree=_tool(project, "tree", clear, ["gen"]))
    project.write("gen/x", "OLD\n")
    project.commit()
    project.write("gen/sub/notes.md", "by hand\n")
    done = project.refresh()
    assert done.returncode == 1
    assert "a rebuild of gen/sub/notes.md would drop 1 line(s)" in done.stderr
    assert project.read("gen/sub/notes.md") == "by hand\n"
    assert project.read("gen/x") == "OLD\n"


def test_a_file_a_failed_builder_removed_is_put_back_with_a_reason(project):
    body = "os.remove('docs/out.txt')\nsys.exit(1)\n"
    _entries(project, gone=_tool(project, "gone", body, ["docs/out.txt"]))
    done = project.refresh()
    assert done.returncode == 1
    assert "gone: its builder exited 1; put back docs/out.txt" in done.stderr
    assert project.read("docs/out.txt") == "ONE\nTWO\n"


def test_a_removed_file_is_called_removed(project):
    check = "sys.exit(os.path.exists('docs/out.txt'))"
    entry = _tool(
        project, "gone", "os.remove('docs/out.txt')", ["docs/out.txt"], check=check
    )
    _entries(project, gone=entry)
    done = project.refresh()
    assert done.returncode == 0, done.stderr
    assert "refresh: removed docs/out.txt; it goes in your commit" in done.stdout


def test_a_source_changed_during_the_build_is_built_again(project):
    body = (
        "text = open('docs/source.txt').read()\n"
        "if 'v2' in text:\n    open('docs/source.txt', 'w').write('v3')\n"
        "open('wiki/own.txt', 'w').write(text)\n"
    )
    _entries(project, own=_tool(project, "own", body, ["wiki/own.txt"], check=""))
    project.write("wiki/own.txt", "v1")
    project.commit()
    project.write("docs/source.txt", "v2")
    assert project.refresh().returncode == 0
    assert project.read("wiki/own.txt") == "v2"
    assert project.refresh().returncode == 0
    assert project.read("wiki/own.txt") == "v3"


def test_a_tracked_file_with_no_check_is_refused_by_name(project):
    body = "open('docs/out.txt', 'w').write('NEW')\n"
    _entries(project, mine=_tool(project, "mine", body, ["docs/out.txt"], check=""))
    done = project.refresh("--before", "gate", CI="1")
    assert done.returncode == 1
    assert "mine: git tracks docs/out.txt: it needs a `check`" in done.stderr
    assert project.read("docs/out.txt") == "ONE\nTWO\n"


def test_builders_that_undo_each_other_are_both_named(project):
    entries = {}
    for name in "pq":
        entries[name] = _tool(
            project,
            name,
            "open('docs/out.txt', 'w').write('%s')\n" % name,
            ["docs/out.txt"],
            check="sys.exit(open('docs/out.txt').read() != '%s')" % name,
        )
    _entries(project, **entries)
    done = project.refresh()
    assert done.returncode == 1
    assert "stale: p, q;" in done.stderr
    assert "refresh: rebuilt docs/out.txt" in done.stdout


def test_a_chain_as_long_as_the_list_settles(project):
    entries, names = {}, "fedcba"
    for name in names:
        source = (
            "docs/%s.txt" % chr(ord(name) - 1) if name != "a" else "docs/source.txt"
        )
        entries[name] = _tool(
            project,
            name,
            "open('docs/%s.txt', 'w').write(open('%s').read())\n" % (name, source),
            ["docs/%s.txt" % name],
            check="sys.exit(open('docs/%s.txt').read() != open('%s').read())"
            % (name, source),
        )
        project.write("docs/%s.txt" % name, "one\ntwo\n")
    _entries(project, **entries)
    project.commit()
    project.write("docs/source.txt", "three\n")
    done = project.refresh()
    assert done.returncode == 0, done.stderr
    assert project.read("docs/f.txt") == "three\n"


@pytest.mark.parametrize(
    "text", ["[]", '{"committed": "x"}', '{"built": {"a": 1}}', "{"]
)
def test_a_state_file_of_the_wrong_shape_is_judged_again(project, text):
    project.write(".git/keel-refresh.json", text)
    project.write("docs/source.txt", "three\n")
    assert project.refresh().returncode == 0
    assert project.read("docs/out.txt") == "THREE\n"
    assert json.loads(project.read(".git/keel-refresh.json"))["built"]


_LINES = ["line %d\n" % number for number in range(20)]
_HOOK = """\
repos:
  - repo: local
    hooks:
      - id: derived-files
        name: derived files
        entry: '"%s" scripts/refresh.py --before commit'
        language: system
        pass_filenames: false
        always_run: true
        verbose: true
"""


def _conflict(project, start, style="merge"):
    """Bring the branch `side` in by the git command *start*, so that source and
    output conflict, and write the source as a person who keeps both sides would."""
    _side(project, source_txt="base\nside\n", out_txt="BASE\nSIDE\n")
    project.write("docs/source.txt", "main\n")
    project.write("docs/out.txt", "MAIN\n")
    project.commit()
    project.git("config", "merge.conflictStyle", style)
    done = subprocess.run(["git", *start], cwd=project.root, env=project.env())
    assert done.returncode, "both sides changed the output"
    assert "\n>>>>>>> " in project.read("docs/out.txt")
    project.write("docs/source.txt", "main\nside\n")


_STARTS = [["merge", "side"], ["cherry-pick", "side"], ["rebase", "side"]]


@pytest.mark.parametrize("style", ["merge", "diff3"])
@pytest.mark.parametrize("start", _STARTS)
def test_a_conflicted_output_is_rebuilt_when_its_source_is_resolved(
    project, start, style
):
    _conflict(project, start, style)
    done = project.refresh("--before", "gate")
    assert done.returncode == 0, done.stderr
    assert project.read("docs/out.txt") == "MAIN\nSIDE\n", done.stderr


def test_a_reverts_conflict_is_rebuilt_too(project):
    for text in ("one\nmore\n", "three\n"):
        project.write("docs/source.txt", text)
        project.write("docs/out.txt", text.upper())
        project.commit()
    revert = ["git", "revert", "HEAD~1"]
    assert subprocess.run(revert, cwd=project.root, env=project.env()).returncode
    project.write("docs/source.txt", "four\n")
    project.refresh("--before", "gate")
    assert project.read("docs/out.txt") == "FOUR\n"


@pytest.mark.parametrize(
    ("style", "line"),
    [
        ("merge", "PERSON"),
        ("merge", "<<<<<<< mine"),
        ("merge", "||||||| mine"),
        ("merge", ">>>>>>> mine"),
        ("diff3", "||||||| mine"),
        ("diff3", "======="),
    ],
)
def test_a_line_a_person_wrote_among_conflict_markers_is_kept(project, style, line):
    """Whatever it looks like, and wherever it stands, a line git did not put there
    stops the rebuild."""
    _conflict(project, ["merge", "side"], style)
    lines = project.read("docs/out.txt").splitlines(keepends=True)
    for number in range(len(lines) + 1):
        text = "".join([*lines[:number], line + "\n", *lines[number:]])
        project.write("docs/out.txt", text)
        done = project.refresh("--before", "gate")
        assert "would drop" in done.stderr, text
        assert project.read("docs/out.txt") == text


def test_markers_in_a_file_that_git_does_not_call_unmerged_are_a_persons(project):
    text = "<<<<<<< a\nONE\n=======\nTWO\n>>>>>>> b\n"
    project.write("docs/out.txt", text)
    assert "would drop 3 line(s)" in project.refresh().stderr
    assert project.read("docs/out.txt") == text


@pytest.mark.parametrize("by_hand", [False, True])
def test_a_part_staged_commit_passes_when_you_do_what_it_says(project, by_hand):
    """`git add -p`: the hook builds from the staged part, pre-commit rolls that back
    over the unstaged rebuild, and the file again holds a build of the whole."""
    project.write(".pre-commit-config.yaml", _HOOK % sys.executable)
    project.write("docs/source.txt", "".join(_LINES))
    project.write("docs/out.txt", "".join(_LINES).upper())
    project.commit()
    env = project.env(PRE_COMMIT_HOME=project.path("../pre-commit"))
    tool = [sys.executable, "-m", "pre_commit", "install"]
    subprocess.run(tool, cwd=project.root, env=env, check=True, capture_output=True)
    staged = "".join(["staged\n", *_LINES])
    unstaged = "".join("unstaged %d\n" % number for number in range(4))
    project.write("docs/source.txt", staged)
    project.git("add", "docs/source.txt")
    project.write("docs/source.txt", staged + unstaged)
    build = ["tools/upper.py"] if by_hand else [_REFRESH]
    subprocess.run([sys.executable, *build], cwd=project.root, env=env, check=True)
    commit = ["git", "commit", "-qm", "chore: a part"]
    said = []
    for _ in range(4):
        done = subprocess.run(
            commit, cwd=project.root, env=env, capture_output=True, text=True
        )
        said.append(done.stdout + done.stderr)
        if not done.returncode:
            break
        if "delete them from the file" in said[-1]:
            assert by_hand and "`git add` it" in said[-1], said[-1]
            named = [line.strip(" `") for line in said[-1].splitlines()]
            lines = project.read("docs/out.txt").splitlines()
            kept = [line for line in lines if line not in named]
            project.write("docs/out.txt", "\n".join(kept) + "\n")
        else:
            assert "`git add` them and commit again" in said[-1], said[-1]
        project.git("add", "docs/out.txt")
    assert "Rolling back fixes" in said[0], "the case this test is for"
    assert not done.returncode, said[-1]
    assert len(said) == 3
    show = ["git", "show", "HEAD:docs/out.txt"]
    held = subprocess.run(
        show, cwd=project.root, env=env, capture_output=True, text=True
    )
    assert held.stdout == staged.upper()
    assert project.read("docs/source.txt") == staged + unstaged


def test_doing_what_a_stopped_rebuild_says_keeps_the_prose(project):
    """A guide with one generated part: the advice may cost its generated line only."""
    project.write("tools/upper.py", _REGION)
    project.write("docs/out.txt", "ONE\nTWO\n<!-- end -->\nintro\n")
    project.commit()
    prose = "<!-- end -->\nintro\nPROSE\n"
    project.write("docs/out.txt", "ONE\nTWO, edited\n" + prose)
    said = project.refresh().stderr
    assert "would drop 1 line(s)" in said and "\n    `TWO, edited`\n" in said
    assert "or delete them from the file" in said and "git checkout" not in said, said
    project.write("docs/out.txt", "ONE\n" + prose)
    assert project.refresh().returncode == 0
    assert project.read("docs/out.txt") == "ONE\nTWO\n" + prose


@pytest.mark.parametrize(("count", "more"), [(20, ""), (23, "and 3 more")])
def test_every_line_a_rebuild_would_drop_is_named_up_to_a_bound(project, count, more):
    hand = ["PERSON %02d" % number for number in range(count)]
    project.write("docs/out.txt", "\n".join(["ONE", "TWO", *hand, ""]))
    said = [line.strip(" `") for line in project.refresh().stderr.splitlines()]
    assert [line for line in said if line in hand] == hand[:20]
    assert [line for line in said if line.endswith(" more")] == [more] * bool(more)


def test_a_named_line_is_cut_and_its_control_characters_are_written_out(project):
    hand = "PERSON \x1b[2J" + "x" * 3000
    project.write("docs/out.txt", "ONE\nTWO\n%s\n" % hand)
    said = project.refresh().stderr
    assert "`PERSON \\x1b[2Jxxx" in said and "xxx...`" in said
    assert "\x1b" not in said and max(map(len, said.splitlines())) < 400


def _stash_a_build(project, builds=1):
    """Build a line, stash it, build other lines, and bring the first one back."""
    project.write("docs/source.txt", "one\ntwo\nstashed\n")
    assert project.refresh().returncode == 0
    project.git("stash", "-q")
    for number in range(builds):
        project.write("docs/source.txt", "other %d\n" % number)
        assert project.refresh().returncode == 0
    project.git("checkout", "-q", "--", "docs")
    project.git("stash", "pop", "-q")
    assert project.read("docs/out.txt") == "ONE\nTWO\nSTASHED\n"


def test_a_build_that_comes_back_from_a_stash_is_no_persons_text(project):
    _stash_a_build(project, builds=5)
    project.write("docs/source.txt", "one\ntwo\nrenamed\n")
    done = project.refresh()
    assert done.returncode == 0, done.stderr
    assert project.read("docs/out.txt") == "ONE\nTWO\nRENAMED\n"


def test_a_persons_line_in_a_stashed_build_is_still_a_persons(project):
    _stash_a_build(project)
    edited = project.read("docs/out.txt") + "PERSON\n"
    project.write("docs/out.txt", edited)
    project.write("docs/source.txt", "one\ntwo\nrenamed\n")
    for _ in range(2):
        assert "would drop 1 line(s)" in project.refresh().stderr
        assert project.read("docs/out.txt") == edited


def test_a_persons_line_in_a_stash_that_conflicts_is_kept(project):
    """The stash is the only thing that holds it, and it is dropped next."""
    project.write("docs/out.txt", "PERSON\n")
    project.git("stash", "-q")
    project.write("docs/source.txt", "three\n")
    assert project.refresh().returncode == 0
    project.commit()
    pop = ["git", "stash", "pop"]
    assert subprocess.run(pop, cwd=project.root, env=project.env()).returncode
    project.git("stash", "drop", "-q")
    assert "would drop 1 line(s)" in project.refresh().stderr
    assert "PERSON\n" in project.read("docs/out.txt")


def test_a_line_copied_back_after_a_kill_is_not_taken_for_an_earlier_build(project):
    """A killed run's text may be dropped once, because it was kept aside; it never
    joins what builds wrote, so the line a person copies back stays guarded."""
    project.write("docs/out.txt", "ONE\nTWO\nPERSON\n")
    _kill(
        project, body="import time\nopen('.git/wrote', 'w').close()\ntime.sleep(60)\n"
    )
    project.write("docs/out.txt", "ONE\nTWO\nPERSON\nMORE\n")
    project.write("docs/source.txt", "three\n")
    assert project.refresh().returncode == 0
    assert "MORE\n" in _found(project)
    project.write("docs/source.txt", "four\n")
    project.write("docs/out.txt", "THREE\nPERSON\nMORE\n")
    assert "would drop 2 line(s)" in project.refresh().stderr


def test_a_line_a_builder_only_kept_is_not_taken_for_an_earlier_build(project):
    project.write("tools/upper.py", _REGION)
    project.write("docs/out.txt", "ONE\nTWO\n<!-- end -->\nPERSON\n")
    project.write("docs/source.txt", "three\n")
    assert project.refresh().returncode == 0
    for source in ("four\n", "five\n"):
        project.write("docs/out.txt", "THREE\n<!-- end -->\n")
        project.write("docs/source.txt", source)
        assert project.refresh().returncode == 0
    project.write("docs/out.txt", "FIVE\nPERSON\n<!-- end -->\n")
    assert "would drop 1 line(s)" in project.refresh().stderr


@pytest.mark.parametrize("text", ['{"built": {}}', '{"built": {}, "earlier": [1]}'])
def test_a_state_without_usable_earlier_builds_only_asks_more(project, text):
    _stash_a_build(project)
    project.write(".git/keel-refresh.json", text)
    project.write("docs/source.txt", "three\n")
    assert "would drop 1 line(s)" in project.refresh().stderr
    project.git("checkout", "HEAD", "--", "docs/out.txt")
    assert project.refresh().returncode == 0


def test_the_lines_kept_of_earlier_builds_are_bounded(project):
    for part in "ab":
        numbers = range(800)
        project.write("docs/source.txt", "".join("%s%d\n" % (part, n) for n in numbers))
        assert project.refresh().returncode == 0
    held = json.loads(project.read(".git/keel-refresh.json"))["earlier"]
    lines = held["docs/out.txt"].split("\n")
    assert len(lines) == 1000
    assert {"B0", "B799", "A0"} <= set(lines), "the newest lines are kept"


def test_an_unreadable_save_stops_and_names_itself(project):
    project.write(".git/keel-refresh-saved.json", "{")
    project.write("docs/source.txt", "three\n")
    done = project.refresh()
    assert done.returncode == 2
    assert "keel-refresh-saved.json cannot be read" in done.stderr
    assert project.read("docs/out.txt") == "ONE\nTWO\n"


# Runs refresh.py with every atomic write to a name that ends in argv[1] refused.
_FULL = """\
import errno, os, runpy, sys
sys.path.insert(0, "scripts")
import atomic_write
real, refused = atomic_write.write_atomic, sys.argv.pop(1)
def write(path, data, **kw):
    if path.endswith(refused):
        raise OSError(errno.ENOSPC, "No space left on device")
    real(path, data, **kw)
atomic_write.write_atomic = write
sys.argv = ["scripts/refresh.py", *sys.argv[1:]]
runpy.run_path("scripts/refresh.py", run_name="__main__")
"""


def _with_full_disk(project, refused, *args):
    return subprocess.run(
        [sys.executable, "-c", _FULL, refused, *args],
        cwd=project.root,
        env=project.env(),
        capture_output=True,
        text=True,
    )


def test_no_builder_runs_when_its_files_cannot_be_saved(project):
    project.write("docs/source.txt", "three\n")
    done = _with_full_disk(project, "-saved.json", "--before", "gate")
    assert done.returncode == 1
    assert "upper: not rebuilt, its files cannot be saved first" in done.stderr
    assert project.read("docs/out.txt") == "ONE\nTWO\n"


def test_an_unwritable_state_file_hides_no_rebuild(project):
    project.write("docs/source.txt", "three\n")
    done = _with_full_disk(project, "keel-refresh.json", "--before", "gate")
    assert done.returncode == 0, done.stderr
    assert "refresh: rebuilt docs/out.txt" in done.stdout
    assert "cannot record what is current" in done.stderr
    assert project.read("docs/out.txt") == "THREE\n"


def test_a_failed_undo_leaves_its_text_to_the_next_run(project):
    project.write("docs/source.txt", "three\n")
    project.write("docs/out.txt", "hand\n")
    done = _with_full_disk(project, "out.txt")
    assert done.returncode == 2, done.stderr
    assert "refresh: rebuilt docs/out.txt" in done.stdout
    assert "would drop 1 line(s)" in done.stderr
    project.refresh()
    assert "hand\n" in _found(project)


def test_a_second_run_says_that_it_waits(project):
    said = "refresh: waiting for another run to end\n"
    folder = os.open(project.path(".git"), os.O_RDONLY)
    fcntl.flock(folder, fcntl.LOCK_EX)
    try:
        with open(project.path(".git/said"), "w") as fh:
            run = subprocess.Popen(
                [sys.executable, _REFRESH],
                cwd=project.root,
                env=project.env(),
                stderr=fh,
            )
        _until(lambda: said in project.read(".git/said"))
        assert run.poll() is None
    finally:
        os.close(folder)
    assert run.wait(timeout=30) == 0


def test_a_builder_holds_the_lock_so_no_run_starts_before_it_is_dead(project):
    """A waiting run once undid a killed run's build while the builder still wrote."""
    body = (
        "held = []\nfor fd in range(3, 64):\n"
        "    try:\n        same = os.path.samestat(os.fstat(fd), os.stat('.git'))\n"
        "    except OSError:\n        continue\n"
        "    held += [fd] * same\n"
        "open('docs/out.txt', 'w').write('held' if held else 'free')\n"
    )
    check = "sys.exit(open('docs/out.txt').read() not in ('held', 'free'))"
    _entries(project, s=_tool(project, "s", body, ["docs/out.txt"], check=check))
    assert project.refresh().returncode == 0
    assert project.read("docs/out.txt") == "held"


@pytest.mark.parametrize("outside", [False, True])
def test_an_output_behind_a_link_is_refused_and_untouched(project, tmp_path, outside):
    real = tmp_path / "real.txt" if outside else project.root / "docs" / "real.txt"
    real.write_text("by hand\n")
    os.remove(project.path("docs/out.txt"))
    os.symlink(real, project.path("docs/out.txt"))
    project.commit()
    done = project.refresh()
    assert done.returncode == 1
    assert "docs/out.txt is a link" in done.stderr
    assert real.read_text() == "by hand\n"
    assert os.path.islink(project.path("docs/out.txt"))


def test_an_output_outside_the_project_is_refused(tmp_path):
    entry = {**_ENTRY, "outputs": ["../elsewhere.txt"]}
    done = Project(tmp_path / "project", {"upper": entry}).refresh()
    assert done.returncode == 14
    assert "derived_files" in done.stderr


def test_with_no_commit_yet_a_stale_file_is_kept(project):
    shutil.rmtree(project.path(".git"))
    project.git("init", "-q")
    project.write("docs/source.txt", "three\n")
    done = project.refresh()
    assert done.returncode == 1
    assert "no commit or earlier build holds" in done.stderr
    assert project.read("docs/out.txt") == "ONE\nTWO\n"


def test_a_linked_worktree_saves_beside_its_own_state(project, tmp_path):
    project.git("worktree", "add", "-q", str(tmp_path / "linked"))
    linked = object.__new__(Project)
    linked.root = tmp_path / "linked"
    # The plain builder logs into .git, which is a file here.
    linked.write("tools/upper.py", _UPPER.replace(".git/log", "wiki/log"))
    linked.write("wiki/log", "")
    linked.write("docs/source.txt", "three\n")
    linked.write("docs/out.txt", "hand\n")
    done = linked.refresh()
    assert done.returncode == 1 and "put back docs/out.txt" in done.stderr
    assert linked.read("docs/out.txt") == "hand\n"
    assert os.path.exists(project.path(".git/worktrees/linked/keel-refresh.json"))
    assert not os.path.exists(project.path(".git/keel-refresh.json"))


def test_text_kept_in_a_linked_worktree_outlives_it(project, tmp_path):
    project.git("worktree", "add", "-q", str(tmp_path / "linked"))
    linked = object.__new__(Project)
    linked.root = tmp_path / "linked"
    body = "open('docs/out.txt', 'w').write('x\\nPERSON\\n')\nsys.exit(1)\n"
    _entries(linked, s=_tool(linked, "s", body, ["docs/out.txt"]))
    assert linked.refresh().returncode == 1
    assert "PERSON\n" in _found(project)
    project.git("worktree", "remove", "--force", str(tmp_path / "linked"))
    assert "PERSON\n" in _found(project)


_GUIDE = "---\ntitle: %s\nkind: doc\nupdated: 2020-01-0%d\n---\n\n%s\n"


@pytest.fixture
def sides(tmp_path):
    """Two branches: `side` changed guide a, the current one guide b; both, guide c."""
    made = Project(tmp_path / "project", {})
    made.dated = lambda *args: subprocess.run(
        ["git", *args],
        cwd=made.root,
        env=made.env(
            GIT_AUTHOR_DATE="2020-01-05T00:00:00",
            GIT_COMMITTER_DATE="2020-01-05T00:00:00",
        ),
        check=False,
        capture_output=True,
        text=True,
    )
    script_copy.copy_with_imports(made.root, _ROOT, ["scripts/jobs/restamp_docs.py"])
    for name in "abc":
        made.write("docs/%s.md" % name, _GUIDE % (name, 5, "Base."))
    made.dated("add", "-A")
    made.dated("commit", "-qm", "chore: base")
    made.dated("branch", "main-line")
    made.dated("checkout", "-qb", "side")
    made.write("docs/a.md", _GUIDE % ("a", 5, "Side."))
    made.write("docs/new.md", _GUIDE % ("new", 5, "Side."))
    made.write("docs/c.md", _GUIDE % ("c", 5, "Side."))
    made.dated("add", "-A")
    made.dated("commit", "-qm", "docs: side")
    made.dated("checkout", "-q", "main-line")
    made.write("docs/b.md", _GUIDE % ("b", 5, "Main."))
    made.write("docs/c.md", _GUIDE % ("c", 5, "Main."))
    made.dated("add", "-A")
    made.dated("commit", "-qm", "docs: main")
    return made


def _diff(project):
    return project.dated("diff", "--name-only").stdout.split()


@pytest.mark.parametrize(
    ("start", "abort"),
    [
        (("merge", "side"), ("merge", "--abort")),
        (("cherry-pick", "side"), ("cherry-pick", "--abort")),
        (("rebase", "main-line", "side"), ("rebase", "--abort")),
    ],
)
def test_documents_the_other_side_wrote_keep_their_dates(sides, start, abort):
    assert sides.dated(*start).returncode, "the guide both sides changed conflicts"
    assert set(_diff(sides)) == {"docs/c.md"}
    for args in ((), ("--before", "gate"), ("--before", "commit")):
        done = sides.refresh(*args)
        assert "rebuilt docs/" not in done.stdout, done.stdout + done.stderr
    assert "2020-01-05" in sides.read("docs/a.md")
    assert set(_diff(sides)) == {"docs/c.md"}
    done = sides.dated(*abort)
    assert done.returncode == 0, done.stderr


def test_a_document_edited_during_a_merge_is_stamped(sides):
    sides.dated("merge", "side")
    sides.write("docs/a.md", sides.read("docs/a.md") + "\nMore.\n")
    done = sides.refresh()
    assert "refresh: rebuilt docs/a.md" in done.stdout, done.stderr
    assert "2020-01-05" in sides.read("docs/new.md")


def test_the_other_sides_older_document_is_left_until_the_merge_ends(sides):
    sides.dated("merge", "side")
    sides.write("docs/c.md", _GUIDE % ("c", 1, "Other."))
    sides.dated("checkout", "--theirs", "docs/c.md")
    sides.dated("add", "docs/c.md")
    sides.refresh()
    assert _diff(sides) == []
    sides.dated("commit", "-qm", "chore: merge")
    done = sides.refresh("--before", "commit")
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_revert_in_progress_is_stamped_as_a_change(sides):
    sides.dated("revert", "--no-commit", "HEAD")
    done = sides.refresh()
    assert "refresh: rebuilt docs/b.md" in done.stdout, done.stderr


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
    for target in ["check-" + gate for gate in gates] + ["test"]:
        [rule] = [line for line in rules if line.startswith(target + ": ")]
        assert "before-gate" in rule.split("##")[0].split(), rule


def _make(project, *args, **extra):
    return subprocess.run(
        ["make", "PY=" + sys.executable, *args],
        cwd=project.root,
        env=project.env(**extra),
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("name", ["", "CI"])
def test_a_gate_answers_the_same_at_every_make_level(project, name):
    with open(os.path.join(_ROOT, "Makefile"), encoding="utf-8") as fh:
        [recipe] = [
            line for line in fh.read().split("\n") if "refresh.py --before gate" in line
        ]
    rule = "before-gate:\n%s\nabove:\n\t$(MAKE) before-gate\n" % recipe
    project.write("Makefile", rule)
    project.commit()
    extra = {name: "1"} if name else {}
    project.write("docs/out.txt", "ONE\nTWO\nhand\n")
    for target in ("before-gate", "above"):
        done = _make(project, target, **extra)
        assert done.returncode, (target, done.stdout + done.stderr)
        assert "upper: " in done.stderr
    project.write("docs/out.txt", "ONE\nTWO\n")
    project.write("docs/source.txt", "three\n")
    log = project.log()
    assert bool(_make(project, "above", **extra).returncode) == bool(name)
    assert project.log()[len(log) :].count(".") == (1 if name else 4)
