"""
title: Integration — the canary's answer sets, launchers and one real render
kind: tests
layer: n/a
summary: Holds the canary, which generates and updates sample projects before a release, to the files around it: its answers must be ones copier.yml accepts, its workflow must keep the logs of a failure, and the guides must name its steps and messages.

One answer set is really rendered and updated with copier, git and a make that always
passes. It skips without copier, naming the extra. The canary is never part of `make
verify`.

upload-artifact skips hidden folders by default and the scratch root is one, so the
workflow must ask for them. While the newest release tag lacks a make target that the
Quickstart runs, its `copier copy` commands must carry `--vcs-ref HEAD`; after that,
none may.
"""

import ast
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import canary
import child_env
import config_loader
import template_snapshot
from exit_codes import ExitCode

import hermetic_git
import optional_deps
import script_copy

pytestmark = pytest.mark.integration

_WORKFLOWS = _ROOT / ".github" / "workflows"
_LAUNCH_KEY = "make canary"


def _answer_sets():
    loaded = config_loader.read(str(_ROOT))
    rows = config_loader.rows(("canary", "answer_sets"))
    return config_loader.resolve(loaded, rows, config_loader.CONFIG_FILE)[
        ("canary", "answer_sets")
    ]


def _questions(yaml):
    data = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


def answer_faults(name, answers, questions, jinja2):
    """One line per way *answers* is not an answer copier.yml accepts."""
    faults = []
    if not isinstance(answers, dict):
        return ["%s: an answer set is an object, not %r" % (name, answers)]
    merged = {}
    for key, spec in questions.items():
        if isinstance(spec, dict) and "default" in spec:
            merged[key] = spec["default"]
    for key, value in sorted(answers.items()):
        spec = questions.get(key)
        if not isinstance(spec, dict) or spec.get("when") is False:
            faults.append("%s: %s is not a question copier.yml asks" % (name, key))
            continue
        merged[key] = value
        kind = spec.get("type", "str")
        choices = spec.get("choices")
        if spec.get("multiselect"):
            if not isinstance(value, list) or not set(value) <= set(choices or ()):
                faults.append(
                    "%s: %s=%r is not a subset of %r" % (name, key, value, choices)
                )
        elif kind == "bool" and not isinstance(value, bool):
            faults.append("%s: %s=%r is not true or false" % (name, key, value))
        elif kind == "str" and not isinstance(value, str):
            faults.append("%s: %s=%r is not a string" % (name, key, value))
        elif choices is not None and value not in choices:
            faults.append("%s: %s=%r is not one of %r" % (name, key, value, choices))
    for key, spec in sorted(questions.items()):
        validator = spec.get("validator") if isinstance(spec, dict) else None
        if validator:
            said = jinja2.Template(validator).render(**merged).strip()
            if said:
                faults.append("%s: copier.yml %s refuses it: %s" % (name, key, said))
    return faults


def test_each_canary_answer_set_is_a_valid_copier_answer():
    yaml = optional_deps.importorskip("yaml", extra="template")
    jinja2 = optional_deps.importorskip("jinja2", extra="template")
    questions = _questions(yaml)
    sets = _answer_sets()
    # The canary's own reader of copier.yml, which refuses an unasked key at
    # run time, agrees with this one: every asked question, and no computed one.
    asked = canary.asked_questions(str(_ROOT))
    computed = {
        k
        for k, v in questions.items()
        if isinstance(v, dict) and v.get("when") is False
    }
    assert computed, "copier.yml has no computed question to tell apart -- zero items"
    assert asked == set(questions) - computed, sorted(
        asked ^ (set(questions) - computed)
    )
    assert len(sets) >= 2, "canary.answer_sets holds %d set(s): %s" % (len(sets), sets)
    faults = [
        f
        for name, answers in sorted(sets.items())
        for f in answer_faults(name, answers, questions, jinja2)
    ]
    assert faults == [], faults
    default_stack = questions["frontend_stack"]["default"]
    stacks = {answers.get("frontend_stack", default_stack) for answers in sets.values()}
    assert len(stacks) >= 2, "every canary set renders the frontend stack %s" % stacks
    # A yes/no answer no set turns the other way is a project nothing renders:
    # `shell: no` was one, and its own suite was red (issue #73).
    one_sided = {
        key
        for key, spec in questions.items()
        if key in asked
        and spec.get("type") == "bool"
        and len({answers.get(key, spec["default"]) for answers in sets.values()}) < 2
    }
    assert one_sided == set(), "no canary set flips: %s" % sorted(one_sided)
    # The check can fail: copier.yml's own validator refuses this pair.
    refused = answer_faults(
        "fixture", {"frontend_stack": "astro", "showcase": False}, questions, jinja2
    )
    assert any("frontend_stack refuses it" in f for f in refused), refused
    assert answer_faults("fixture", {"no_such_question": 1}, questions, jinja2)
    assert answer_faults(
        "fixture", {"transports": ["carrier-pigeon"]}, questions, jinja2
    )


def _rel(module):
    return Path(module.__file__).resolve().relative_to(_ROOT).as_posix()


def _canary_workflows(yaml):
    found = {}
    for path in sorted(_WORKFLOWS.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        runs = [
            step.get("run", "")
            for job in (data.get("jobs") or {}).values()
            for step in job.get("steps") or ()
        ]
        if any(re.search(r"(^|\s)make canary\b", run) for run in runs):
            found[path] = data
    return found


def _release_steps():
    text = (_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    section = text.split("\n## Release\n", 1)[1].split("\n## ", 1)[0]
    steps = re.findall(r"^(\d+)\. (.*(?:\n   .*)*)", section, re.MULTILINE)
    return [(int(n), body) for n, body in steps]


def _recipe(target):
    """The prerequisites and recipe lines of *target* in the root Makefile."""
    lines = (_ROOT / "Makefile").read_text(encoding="utf-8").split("\n")
    for i, line in enumerate(lines):
        if re.match(r"^%s:" % re.escape(target), line):
            body = [line.split("##", 1)[0]]
            for nxt in lines[i + 1 :]:
                if not nxt.startswith("\t"):
                    break
                body.append(nxt)
            return "\n".join(body)
    raise AssertionError("the Makefile has no %s target" % target)


def test_the_canary_is_launched_by_schedule_dispatch_and_release_and_never_by_verify():
    yaml = optional_deps.importorskip("yaml", extra="template")
    workflows = _canary_workflows(yaml)
    assert workflows, "no workflow under %s runs `make canary`" % _WORKFLOWS
    for path, data in workflows.items():
        # YAML 1.1 reads the bare key `on` as true.
        triggers = data.get(True, data.get("on")) or {}
        assert "schedule" in triggers and "workflow_dispatch" in triggers, path
        checkouts = [
            step
            for job in data["jobs"].values()
            for step in job.get("steps") or ()
            if str(step.get("uses", "")).startswith("actions/checkout@")
        ]
        assert checkouts and all(
            (s.get("with") or {}).get("fetch-depth") == 0 for s in checkouts
        ), "%s: the canary needs the tags a full-history checkout carries" % path

    assert "canary" not in re.findall(r"[\w-]+", _recipe("verify"))
    assert "canary.py" not in _recipe("verify")

    steps = _release_steps()
    canary_steps = [n for n, body in steps if "make canary" in body]
    push_steps = [n for n, body in steps if "git push" in body]
    assert canary_steps and push_steps, steps
    assert max(canary_steps) < min(push_steps), steps

    manifest = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    assert _LAUNCH_KEY in manifest["launcher"]["long_scripts"]

    excluded = set(
        yaml.safe_load((_ROOT / "copier.yml").read_text("utf-8"))["_exclude"]
    )
    keel_only = {_rel(canary), _rel(template_snapshot)} | {
        p.relative_to(_ROOT).as_posix() for p in workflows
    }
    assert keel_only - excluded == set(), sorted(keel_only - excluded)


def test_the_unit_tests_run_weekly_on_the_oldest_python():
    """The floor comes from pyproject.toml, so raising it moves the job."""
    yaml = optional_deps.importorskip("yaml", extra="template")
    data = yaml.safe_load((_WORKFLOWS / "canary.yml").read_text(encoding="utf-8"))
    assert sorted(data.get(True, data.get("on"))) == ["schedule", "workflow_dispatch"]
    job = data["jobs"]["python-floor"]
    assert "strategy" not in job
    assert "permissions" not in job and data["permissions"] == {"contents": "read"}
    runs = [step.get("run", "") for step in job["steps"]]
    assert "make unit" in runs
    # The proofs a project no longer runs on its own Python (ADR K-0033).
    proofs = [run.split() for run in runs if run.startswith("python -m pytest ")]
    assert len(proofs) == 1, runs
    named = [word for word in proofs[0] if word.startswith("tests/")]
    assert "tests/integration/test_*_proof.py" in named, named
    assert "tests/integration/test_model_call_deadline.py" in named, named
    chosen = [run for run in runs if "check_toolchain.py versions" in run]
    assert len(chosen) == 1 and "--python floor" in chosen[0], runs
    argv = [sys.executable, "scripts/check_toolchain.py", "versions"]
    ran = subprocess.run(
        argv + ["--python", "floor"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        env=child_env.build_child_env(),
        check=True,
    )
    printed = dict(line.split("=") for line in ran.stdout.splitlines())
    floor = tuple(int(part) for part in printed["python"].split("."))
    configured = config_loader.read(str(_ROOT))["toolchain"]["python"]
    assert floor <= tuple(int(part) for part in configured.split("."))


def test_projects_are_updated_weekly_with_the_oldest_copier(tmp_path: Path) -> None:
    """The step that reads the version really runs: it is copier.yml's own, so
    raising that moves the job."""
    yaml = optional_deps.importorskip("yaml", extra="template")
    data = yaml.safe_load((_WORKFLOWS / "canary.yml").read_text(encoding="utf-8"))
    job = data["jobs"]["copier-floor"]
    for part in (job, *job["steps"]):
        assert not {"if", "continue-on-error", "shell"} & set(part), part
    chosen, install, tests = job["steps"][-3:]
    assert chosen["id"] == "copier"
    assert install["env"] == {"FLOOR": "${{ steps.copier.outputs.floor }}"}
    assert 'pip install "copier==$FLOOR"' in install["run"]
    assert tests["run"].startswith("python -m pytest "), tests
    named = [word for word in tests["run"].split() if word.startswith("tests/")]
    assert {
        "tests/integration/test_copier_generation.py",
        "tests/integration/test_copier_update.py",
    } <= set(named), named
    assert [name for name in named if not (_ROOT / name).is_file()] == []

    output = tmp_path / "output"
    stub = tmp_path / "python"
    stub.write_text('#!/bin/sh\nexec "%s" "$@"\n' % sys.executable, encoding="utf-8")
    stub.chmod(0o755)
    env = child_env.build_child_env(extra={"GITHUB_OUTPUT": str(output)})
    env["PATH"] = "%s:%s" % (tmp_path, env["PATH"])
    subprocess.run(["bash", "-e", "-c", chosen["run"]], cwd=_ROOT, env=env, check=True)
    copier = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    want = "floor=%s\n" % copier["_min_copier_version"]
    assert output.read_text(encoding="utf-8") == want


def test_a_pull_request_that_changes_what_compares_the_pages_is_compared() -> None:
    """The list in the workflow is each module the script loads, the pages, the lock
    and the workflow itself."""
    text = (_WORKFLOWS / "pinned-pages.yml").read_text(encoding="utf-8")
    listed = text.partition('judged="')[2].partition('"')[0].split()
    loaded = script_copy.imports_closure(str(_ROOT), ["scripts/agent_kit.py"])
    assert len(loaded) > 1, loaded
    own = ".github/workflows/pinned-pages.yml"
    assert sorted(listed) == sorted([".agents", ".agent-kit-lock.json", own, *loaded])


@pytest.mark.parametrize(
    "event, changed, status, green, said",
    [
        ("pull_request", "README.md", 1, True, "no pinned page changed"),
        ("pull_request", ".agents/skills/x/SKILL.md", 0, True, "compared"),
        ("pull_request", ".agents/skills/x/SKILL.md", 1, False, "compared"),
        ("pull_request", ".agent-kit-lock.json", 2, False, "compared"),
        ("pull_request", "scripts/agent_kit.py", 5, True, "::warning::agent-kit"),
        ("pull_request", "scripts/git_tree.py", 1, False, "compared"),
        ("schedule", "README.md", 1, False, "compared"),
        ("schedule", "README.md", 4, True, "::warning::a page"),
    ],
)
def test_the_pinned_pages_are_compared_where_one_changed_and_weekly(
    tmp_path: Path, event: str, changed: str, status: int, green: object, said: str
) -> None:
    """The step really runs, over a merge commit, with a stub for python3."""
    yaml = optional_deps.importorskip("yaml", extra="template")
    text = (_WORKFLOWS / "pinned-pages.yml").read_text(encoding="utf-8")
    own = yaml.safe_load(text)
    on = own.get(True, own.get("on"))
    assert on["pull_request"] == {} and on["schedule"], on
    [job] = own["jobs"].values()
    checkout, step = job["steps"]
    assert checkout["with"]["fetch-depth"] == 2 and "if" not in step

    repo = tmp_path / "repo"
    repo.mkdir()
    env = hermetic_git.git_env(tmp_path)

    def git(*argv: str) -> None:
        subprocess.run(["git", *argv], cwd=repo, env=env, check=True)

    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "base")
    git("checkout", "-q", "-b", "topic")
    (repo / changed).parent.mkdir(parents=True, exist_ok=True)
    (repo / changed).write_text("x\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "topic")
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "merge", "topic")
    stub = tmp_path / "bin" / "python3"
    stub.parent.mkdir()
    stub.write_text("#!/bin/sh\necho compared\nexit %d\n" % status, encoding="utf-8")
    stub.chmod(0o755)
    env = dict(env, GITHUB_EVENT_NAME=event)
    env["PATH"] = "%s:%s" % (stub.parent, os.environ["PATH"])
    ran = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    assert (ran.returncode == 0) is green, ran.stdout + ran.stderr
    assert said in ran.stdout


_UPLOAD = "actions/upload-artifact"
_SILENT = "ignore"


def upload_faults(name, data, scratch_root, variable):
    """One line per way the canary workflow *data* could upload nothing for a
    red run: a step or job or the workflow sets *variable* (the canary then
    renders somewhere the paths do not name), an upload path outside
    *scratch_root*, a hidden *scratch_root* without `include-hidden-files: true`
    (the action then skips it whole), no upload step, or `if-no-files-found:
    ignore`."""
    faults = []
    root = scratch_root.rstrip("/") + "/"
    scopes = [("the workflow", data)]
    for job_id, job in sorted((data.get("jobs") or {}).items()):
        scopes.append(("job %s" % job_id, job))
        for i, step in enumerate(job.get("steps") or ()):
            scopes.append(("job %s step %d" % (job_id, i), step))
    uploads = []
    for where, scope in scopes:
        if variable in (scope.get("env") or {}):
            faults.append("%s: %s sets %s" % (name, where, variable))
        if str(scope.get("uses", "")).split("@", 1)[0] == _UPLOAD:
            uploads.append((where, scope.get("with") or {}))
    if not uploads:
        faults.append("%s: no %s step keeps a red run's projects" % (name, _UPLOAD))
    for where, given in uploads:
        paths = [
            p.strip() for p in str(given.get("path", "")).splitlines() if p.strip()
        ]
        if not [p for p in paths if not p.startswith("!")]:
            faults.append("%s: %s uploads no path" % (name, where))
        faults += [
            "%s: %s uploads %r, outside canary.scratch_root %r"
            % (name, where, p, scratch_root)
            for p in paths
            if not p.lstrip("!").startswith(root)
        ]
        if (
            any(part.startswith(".") for part in root.split("/"))
            and given.get("include-hidden-files") is not True
        ):
            faults.append("%s: %s skips the hidden %r" % (name, where, scratch_root))
        if given.get("if-no-files-found") == _SILENT:
            faults.append("%s: %s says nothing when it finds no file" % (name, where))
    return faults


def test_the_workflow_uploads_what_the_canary_keeps_under_its_scratch_root():
    yaml = optional_deps.importorskip("yaml", extra="template")
    workflows = _canary_workflows(yaml)
    assert workflows, "no workflow under %s runs `make canary`" % _WORKFLOWS
    loaded = config_loader.read(str(_ROOT))
    row = config_loader.rows(("canary", "scratch_root"))[0]
    scratch = config_loader.resolve(loaded, [row], config_loader.CONFIG_FILE)[row.path]
    for path, data in workflows.items():
        assert upload_faults(path.name, data, scratch, row.env) == []
    # The check can fail: another scratch root, the variable set, a silent upload,
    # an upload that skips hidden folders.
    path, data = sorted(workflows.items())[0]
    assert upload_faults(path.name, data, scratch + "-moved", row.env)
    job = dict(sorted(data["jobs"].items())[0][1], env={row.env: "/elsewhere"})
    assert upload_faults(path.name, dict(data, jobs={"j": job}), scratch, row.env)
    silent = [
        dict(s, **{"with": dict(s["with"], **{"if-no-files-found": _SILENT})})
        if str(s.get("uses", "")).startswith(_UPLOAD)
        else s
        for s in job["steps"]
    ]
    quiet = dict(data, jobs={"j": dict(job, env={}, steps=silent)})
    assert upload_faults(path.name, quiet, scratch, row.env)
    skipping = [
        dict(s, **{"with": {k: v for k, v in s["with"].items() if "hidden" not in k}})
        if str(s.get("uses", "")).startswith(_UPLOAD)
        else s
        for s in job["steps"]
    ]
    unseen = dict(data, jobs={"j": dict(job, env={}, steps=skipping)})
    assert upload_faults(path.name, unseen, scratch, row.env) == [
        "%s: job j step %d skips the hidden %r"
        % (path.name, len(skipping) - 1, scratch)
    ]


def _git_out(cwd, *args):
    return subprocess.run(
        ["git"] + list(args),
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        env=child_env.build_child_env(),
    ).stdout.strip()


def test_one_set_renders_and_updates_with_real_copier_and_a_stub_make(
    tmp_path, monkeypatch, capsys
):
    """The `skeleton` set only: the farm's window holds one real render pair,
    and the full run, every set, is the canary itself on the farm."""
    optional_deps.importorskip("copier", extra="template")
    sets = _answer_sets()
    assert "skeleton" in sets, sorted(sets)
    systemp = tmp_path / "systemp"
    systemp.mkdir()
    # pytest's tmp_path lies under the system temporary directory, which the
    # canary refuses as a scratch root; this moves the refusal, not the check.
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(systemp))
    # As in a checkout: the scratch root is an ignored folder of a git work tree,
    # whose ignore rules must not reach the projects.
    _git_out(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text("canary/\n", encoding="utf-8")
    scratch = tmp_path / "canary"
    monkeypatch.setenv("KEEL_CANARY_SCRATCH", str(scratch))
    seen = {}
    verdicts = {}
    # The project's own rules on what the canary itself did: how it dated the
    # documents and how it named its commits. The rest of verify is not run here.
    judged = [
        "tests/integration/test_doc_freshness.py::"
        "test_every_governed_document_is_fresh",
        "tests/integration/test_work_trailers.py::"
        "test_every_commit_subject_matches_policy",
    ]

    def make(args, cwd, log):
        if args[-1] == "verify":
            answers = Path(cwd, ".copier-answers.yml").read_text(encoding="utf-8")
            commit = re.search(r"^_commit: (.+)$", answers, re.MULTILINE).group(1)
            src = re.search(r"^_src_path: (.+)$", answers, re.MULTILINE).group(1)
            seen[os.path.basename(cwd)] = (
                _git_out(src, "rev-parse", commit.strip("'\"") + "^{commit}"),
                _git_out(src, "rev-parse", "HEAD"),
            )
            run = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-n", "0"]
                + ["-p", "no:cacheprovider"]
                + judged,
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                env=child_env.build_child_env(),
            )
            verdicts[os.path.basename(cwd)] = (run.returncode, run.stdout[-3000:])
        return 0, log

    real_spawn = canary._spawn

    def spawn(argv, cwd, log, extra, timeout):
        # The README's make commands are stubbed too; its git commands run.
        if "make" in argv[:4]:
            return make(argv[argv.index("make") + 1 :], cwd, log)
        return real_spawn(argv, cwd, log, extra, timeout)

    monkeypatch.setattr(canary, "_spawn", spawn)
    rc = canary.main(
        ["--set", "skeleton"], runner=canary.Runner(copier=None, git=None, make=make)
    )
    out = capsys.readouterr().out
    lines = [ln.split(" ") for ln in out.splitlines() if ln.strip()]
    assert rc == ExitCode.OK, out
    assert sorted((ln[0], ln[1], ln[2], ln[3]) for ln in lines) == [
        ("skeleton", "fresh", "verify", "pass"),
        ("skeleton", "update", "verify", "pass"),
    ], out
    assert sorted(verdicts) == ["skeleton-fresh", "skeleton-update"]
    for name, (status, output) in sorted(verdicts.items()):
        assert status == 0 and "2 passed" in output, "%s: %s" % (name, output)
    recorded, head = seen["skeleton-update"]
    assert recorded and recorded == head, seen
    projects = {"skeleton-fresh", "skeleton-update"}
    assert sorted(p.name for p in scratch.rglob("*") if p.name in projects) == []


_GUIDES = _ROOT / "docs" / "guides"
_ELAPSED = re.compile(r"^\d+s$")


def _sections(path):
    """Each `## ` section of *path*: (heading, body) in file order."""
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)
    return list(zip(parts[1::2], parts[2::2], strict=True))


def _section_naming(path, needle):
    """The body of the one `## ` section of *path* whose text holds *needle*."""
    found = [body for _, body in _sections(path) if needle in body]
    assert len(found) == 1, "%s: %d sections name %s" % (path, len(found), needle)
    return found[0]


class _FailAt(object):
    """copier, git and make for one canary run whose *k*-th call into a
    project fails; questions about the template checkout itself are answered
    so the previous release resolves."""

    def __init__(self, k):
        self.k = k
        self.n = 0

    def _query(self, args):
        if args[:2] == ["merge-base", "--is-ancestor"]:
            return 0 if args[3] == "HEAD" and args[2] != "HEAD" else 1
        if args[:2] == ["ls-files", "--error-unmatch"]:
            return 1
        return 0

    def __call__(self, args, cwd, log):
        if os.path.realpath(cwd) == os.path.realpath(canary.ROOT):
            return self._query(args), log
        if args[0] == "copy":
            Path(args[-1]).mkdir(parents=True, exist_ok=True)
        index, self.n = self.n, self.n + 1
        return (1 if index == self.k else 0), log


def _steps_a_line_can_report(monkeypatch, tmp_path, capsys, name):
    """Every step a canary line names as failed, found by failing each call
    into a project in turn until a run passes, and the lines printed."""
    systemp = tmp_path / "systemp"
    systemp.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(systemp))
    monkeypatch.setenv("KEEL_CANARY_SCRATCH", str(tmp_path / "canary"))

    def fake_snapshot(template, scratch, extra, skip=(), label="snapshot"):
        snap = os.path.join(scratch, "template")
        os.makedirs(snap)
        return snap, []

    monkeypatch.setattr(canary, "snapshot_working_tree", fake_snapshot)
    failed, lines = set(), []
    for k in range(100):
        fake = _FailAt(k)
        rc = canary.main(
            ["--set", name],
            runner=canary.Runner(copier=fake, git=fake, make=fake, command=fake),
        )
        out = [ln.split(" ") for ln in capsys.readouterr().out.splitlines() if ln]
        lines.extend(out)
        failed.update(ln[2] for ln in out if ln[3] == "fail")
        if rc == ExitCode.OK:
            return failed, lines
        assert rc == ExitCode.FAILED, (k, rc, out)
    raise AssertionError("no canary run passed in 100 runs with one failing call")


def test_the_upgrade_guide_names_every_step_a_canary_line_can_report(
    tmp_path, monkeypatch, capsys
):
    """docs/guides/generate-and-upgrade.md's canary section names each step a
    line can report as failed, no other, and its example lines have the shape
    the canary prints; it names the answer-set key and the scratch variable."""
    sets = _answer_sets()
    failed, lines = _steps_a_line_can_report(
        monkeypatch, tmp_path, capsys, sorted(sets)[0]
    )
    assert "verify" in failed, failed
    section = _section_naming(_GUIDES / "generate-and-upgrade.md", "canary.answer_sets")
    documented = set(re.findall(r"^\| `([a-z-]+)` \|", section, re.MULTILINE))
    assert documented == failed, "documented %s, the canary reports %s" % (
        sorted(documented),
        sorted(failed),
    )
    assert "canary.answer_sets" in section
    assert config_loader.rows(("canary", "scratch_root"))[0].env in section

    fences = re.findall(r"^```text\n(.*?)^```", section, re.MULTILINE | re.DOTALL)
    examples = [ln.split() for f in fences for ln in f.splitlines() if ln.strip()]
    assert examples, "the canary section shows no example line in a text fence"
    width = {len(ln) for ln in lines}
    assert len(width) == 1, lines
    verdicts = {ln[3] for ln in lines}
    for ex in examples:
        assert len(ex) in width, ex
        assert ex[0] in sets and ex[1] in canary.PATHS, ex
        assert ex[2] in failed and ex[3] in verdicts, ex
        assert _ELAPSED.match(ex[5]) and all(_ELAPSED.match(ln[5]) for ln in lines)


def _report_messages():
    """The literal words of each `report(...)` *what failed* part in
    scripts/canary.py: a format string gives its runs of two or more words."""
    tree = ast.parse(Path(canary.__file__).read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "report"
            and len(node.args) >= 2
        ):
            continue
        what = node.args[1]
        if isinstance(what, ast.BinOp) and isinstance(what.op, ast.Mod):
            what = what.left
        assert isinstance(what, ast.Constant) and isinstance(what.value, str), (
            "line %d: a report message the test cannot read" % node.lineno
        )
        for chunk in re.split(r"%[-0-9.]*[sdr]", what.value):
            chunk = chunk.strip(" :;,()")
            if len(chunk.split()) >= 2:
                out.append(chunk)
    return out


def test_the_troubleshooting_guide_names_every_refusal_the_canary_prints():
    """docs/guides/limits-and-troubleshooting.md's symptom table quotes the
    words of every failure scripts/canary.py reports, and says what a kept
    project is."""
    messages = _report_messages()
    assert len(messages) >= 5, messages
    table = _section_naming(_GUIDES / "limits-and-troubleshooting.md", "| Symptom |")
    missing = [m for m in messages if m not in table]
    assert missing == [], "no symptom row quotes: %s" % missing
    assert "make canary" in table and "kept" in table


_HEAD_FLAG = "--vcs-ref HEAD"


def quickstart_faults(name, text, targets):
    """One line per `copier copy` command of document *text* that renders a
    release without a make target the document's own shell blocks run: *targets*
    are the newest release tag's, which copier renders without `--vcs-ref HEAD`.
    The flag is a fault too once that release has every target."""
    lines = text.splitlines()
    commands = [
        line
        for line in lines
        if line.startswith("copier copy ") and " gh:JuanSync7/project-keel " in line
    ]
    if not commands:
        return ["%s: no `copier copy` command to judge" % name]
    listed, shell = set(), False
    for line in lines:
        if line.startswith("```"):
            shell = line == "```bash"
        elif shell and line.startswith("make "):
            listed.add(line.split()[1])
    missing = sorted(listed - targets)
    if missing:
        why = "add %s: the newest release has no make target %s" % (
            _HEAD_FLAG,
            ", ".join(missing),
        )
    else:
        why = "drop %s: the newest release has every target listed" % _HEAD_FLAG
    return [
        "%s: `%s`: %s" % (name, command, why)
        for command in commands
        if (_HEAD_FLAG in command) != bool(missing)
    ]


@pytest.mark.parametrize(
    "name",
    [
        "README.md",
        "README.md.jinja",
        "docs/guides/generate-and-upgrade.md",
        "docs/guides/generate-and-upgrade.md.jinja",
    ],
)
def test_the_quickstart_generates_a_project_that_has_the_targets_it_lists(name):
    tags = {}
    for tag in _git_out(_ROOT, "tag", "--list", "v*").split():
        numbers = tag[1:].split(".")
        if len(numbers) == 3 and all(n.isdecimal() for n in numbers):
            tags[tuple(int(n) for n in numbers)] = tag
    if not tags:
        pytest.skip("this checkout has no release tag, so none can be judged")
    makefile = _git_out(_ROOT, "show", "%s:Makefile" % tags[max(tags)])
    targets = {line.partition(":")[0] for line in makefile.splitlines() if ":" in line}
    assert "verify" in targets, sorted(targets)
    text = (_ROOT / name).read_text(encoding="utf-8")
    assert quickstart_faults(name, text, targets) == []


def test_the_quickstart_judge_asks_for_the_flag_and_then_for_its_removal():
    plain = (
        "```bash\ncopier copy --trust gh:JuanSync7/project-keel p\nmake setup\n```\n"
    )
    flagged = plain.replace("--trust", "--trust " + _HEAD_FLAG)
    assert quickstart_faults("doc", plain, {"setup"}) == []
    assert quickstart_faults("doc", flagged, {"verify"}) == []
    (fault,) = quickstart_faults("doc", plain, {"verify"})
    assert "add --vcs-ref HEAD" in fault and "make target setup" in fault
    (fault,) = quickstart_faults("doc", flagged, {"setup"})
    assert "drop --vcs-ref HEAD" in fault
    assert quickstart_faults("doc", "no command\n", {"setup"})
