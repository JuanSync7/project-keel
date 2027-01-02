"""
title: Integration — keel's own CI runs the whole suite in shares, and a lost case fails it
summary: Runs a small suite in shares through tests/suite_shards.py and proves the shares hold every case once, that each way to lose one is caught, and that .github/workflows/suite-shards.yml prepares a share as ci.yml prepares `make test` and reports green only when every share passed.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import config_loader
import pytest
import test_make_target_effects as sweep
from child_env import build_child_env
from exit_codes import ExitCode

import optional_deps
import suite_shards

yaml = optional_deps.importorskip("yaml", extra="template")

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_WORKFLOWS = _ROOT / ".github/workflows"
_SUITE = {
    "test_a.py": "import pytest\n"
    "@pytest.mark.parametrize('n', range(7))\n"
    "def test_n(n): assert n >= 0\n",
    "test_b.py": "import pytest\n"
    "@pytest.mark.skip\ndef test_skipped(): pass\n"
    "def test_ran(): assert True\n",
    "test_c.py": "def test_alone(): assert True\n",
}


def _child(argv, cwd, **extra):
    return subprocess.run(
        [str(a) for a in argv],
        cwd=cwd,
        env=build_child_env(extra={"PYTEST_XDIST_AUTO_NUM_WORKERS": "2", **extra}),
        capture_output=True,
        text=True,
        timeout=300,
    )


def _suite(root, files):
    root.mkdir()
    (root / "pytest.ini").write_text("[pytest]\n")
    for name, text in files.items():
        (root / name).write_text(text)
    return root


def _share(root, number, of, **extra):
    script = _ROOT / "tests/suite_shards.py"
    out = root / "records" / ("%d.json" % number)
    out.parent.mkdir(exist_ok=True)
    share = "%d/%d" % (number, of)
    return _child([sys.executable, script, "run", share, out], root, **extra)


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    """The records of a suite of ten cases run in two shares."""
    root = _suite(tmp_path_factory.mktemp("shares") / "suite", _SUITE)
    for number in (1, 2):
        ran = _share(root, number, 2)
        assert ran.returncode == 0, ran.stdout + ran.stderr
    return root / "records"


def test_the_shares_hold_every_case_once_and_the_judge_says_so(shared, capsys):
    assert suite_shards.main(["judge", str(shared)]) == ExitCode.OK
    assert "share 1/2: 8 cases" in capsys.readouterr().out
    records = _records(shared)
    done = [nodeid for record in records for nodeid in record["done"]]
    assert len(done) == len(set(done)) == 10
    assert "test_b.py::test_skipped" in done


def _records(folder):
    return [json.loads(p.read_text()) for p in sorted(folder.iterdir())]


def _lose_a_case(records):
    records[0]["done"].pop()


def _run_a_case_twice(records):
    records[1]["done"].append(records[0]["done"][0])


def _swap_a_case_for_another(records):
    records[0]["done"][0] = records[1]["done"][0]


def _lose_a_share(records):
    records.pop()


def _repeat_a_share(records):
    records[1]["share"] = records[0]["share"]


def _collect_something_else(records):
    records[1]["whole"] = suite_shards.digest(["test_z.py::test_new"])


def _never_say_what_was_collected(records):
    records[0]["whole"] = records[1]["whole"] = None


def _have_no_records(records):
    records.clear()


@pytest.mark.parametrize(
    "plant",
    [
        _lose_a_case,
        _run_a_case_twice,
        _swap_a_case_for_another,
        _lose_a_share,
        _repeat_a_share,
        _collect_something_else,
        _never_say_what_was_collected,
        _have_no_records,
    ],
)
def test_the_judge_fails_records_that_are_not_the_whole_suite(
    shared, tmp_path, capsys, plant
):
    records = _records(shared)
    assert suite_shards.judge(records) is None
    plant(records)
    for number, record in enumerate(records):
        (tmp_path / ("%d.json" % number)).write_text(json.dumps(record))
    assert suite_shards.main(["judge", str(tmp_path)]) == ExitCode.FAILED
    assert str(tmp_path) in capsys.readouterr().err


@pytest.mark.parametrize("body", ["assert False", "import os; os._exit(0)"])
def test_a_failing_or_dying_case_fails_its_share(tmp_path, body):
    root = _suite(tmp_path / "suite", {"test_a.py": "def test_x():\n    %s\n" % body})
    ran = _share(root, 1, 1)
    assert ran.returncode == 1, ran.stdout + ran.stderr


def test_a_narrowed_share_is_refused(tmp_path):
    root = _suite(tmp_path / "suite", _SUITE)
    ran = _share(root, 1, 2, PYTEST_ADDOPTS="-k test_ran")
    assert ran.returncode == ExitCode.USAGE, ran.stdout + ran.stderr
    assert not (root / "records/1.json").exists()


def test_unknown_arguments_are_a_usage_error():
    assert suite_shards.main(["judge"]) == ExitCode.USAGE


def test_the_deal_keeps_a_module_whole_and_splits_a_renderer_by_its_fixtures():
    light = [("light.py", ("m",)), ("light.py", ())]
    held = [("ship.py", ("built",))] * 3
    free = [("ship.py", ())] * 4
    common = [("ship.py", ("common",))] * (suite_shards._TOGETHER + 1)
    share = suite_shards.deal(light + held + free + common, {"ship.py"}, 3)
    assert share[:5] == [1, 1, 2, 2, 2]
    assert share[5:9] == [3, 1, 2, 3]
    assert set(share[9:]) == {1, 2, 3}
    assert suite_shards.deal(light + held, {"ship.py"}, 1) == [1] * 5


def test_the_longest_modules_are_dealt_out_case_by_case() -> None:
    """One case of the sweep of make targets runs the whole unit tier, so that module
    in one share would hold the share back with every other target behind it."""
    assert all((_ROOT / name).is_file() for name in suite_shards._BY_CASE)
    assert suite_shards.split_modules() == {
        *suite_shards._BY_CASE,
        *config_loader.read(str(_ROOT))["tests"]["ship_set"],
    }
    # The id the deal starts first is one pytest collects.
    name, _, target = suite_shards._FIRST.split("::")[1].partition("[")
    assert hasattr(sweep, name)
    assert target[:-1] in sweep._cases(_ROOT)


def test_a_share_starts_the_case_that_runs_every_unit_test_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Where it falls in file order changes with every test added, and begun late it
    alone would set the share's time."""
    path, case = suite_shards._FIRST.split("::")
    ids = [path + "::a", path + "::b", "%s::%s" % (path, case), path + "::c"]
    items = [
        SimpleNamespace(
            nodeid=nodeid,
            path=_ROOT / path,
            _fixtureinfo=SimpleNamespace(name2fixturedefs={}),
        )
        for nodeid in ids
    ]
    config = SimpleNamespace(rootpath=_ROOT, getoption=lambda _name: "1/1")
    monkeypatch.setattr(suite_shards, "_seen", {})
    suite_shards.pytest_collection_modifyitems(config, items)
    assert [item.nodeid for item in items] == [ids[2], ids[0], ids[1], ids[3]]


# --- the workflow ------------------------------------------------------------


def _workflow(name):
    return yaml.safe_load((_WORKFLOWS / name).read_text(encoding="utf-8"))


def _bash(script, cwd, **extra):
    # GitHub runs a `run:` with `bash -e`.
    return _child(["bash", "-e", "-c", script], cwd, **extra)


def test_a_share_is_prepared_as_ci_prepares_the_suite():
    ci, own = _workflow("ci.yml"), _workflow("suite-shards.yml")
    for key in (True, "permissions", "concurrency"):  # YAML 1.1 reads `on` as true
        assert own[key] == ci[key], key
    theirs = ci["jobs"]["test"]["steps"]
    steps = own["jobs"]["shard"]["steps"]
    at = next(i for i, step in enumerate(theirs) if step.get("run") == "make test")
    runs = next(i for i, step in enumerate(steps) if "suite_shards" in str(step))
    # These four judge the tree and leave nothing the suite reads.
    judges = {"make secret-scan", "make check-all", "make lint", "make typecheck"}
    before = [step for step in theirs[:at] if step.get("run") not in judges]
    assert steps[:runs] == before
    assert steps[runs]["env"] == theirs[at]["env"]
    assert own["jobs"]["shard"]["runs-on"] == ci["jobs"]["test"]["runs-on"]


def test_the_shares_are_numbered_and_every_job_reaches_the_last_one():
    jobs = _workflow("suite-shards.yml")["jobs"]
    shard, last = jobs["shard"], jobs["suite"]
    numbers = shard["strategy"]["matrix"]["shard"]
    assert numbers == list(range(1, len(numbers) + 1))
    assert shard["strategy"]["fail-fast"] is False
    assert last["if"] == "always()"
    assert set(last["needs"]) == set(jobs) - {"suite"}
    assert last["steps"][-1]["run"] == "python3 tests/suite_shards.py judge shards"
    assert not any("continue-on-error" in str(job) for job in jobs.values())


@pytest.mark.parametrize(
    "answer, green",
    [
        ("true success success", True),
        ("false success skipped", True),
        ("true success failure", False),
        ("true success cancelled", False),
        ("true success skipped", False),
        ("false success success", False),
        (" failure skipped", False),
        (" cancelled skipped", False),
        ("  ", False),
    ],
)
def test_the_last_job_is_green_only_when_every_job_did_its_part(
    tmp_path, answer, green
):
    step = _workflow("suite-shards.yml")["jobs"]["suite"]["steps"][0]
    parts = ("plan.outputs.run", "plan.result", "shard.result")
    script = step["run"]
    for part, value in zip(parts, answer.split(" "), strict=True):
        assert script.count("${{ needs.%s }}" % part) == 1
        script = script.replace("${{ needs.%s }}" % part, value)
    ran = _bash(script, tmp_path)
    assert (ran.returncode == 0) is green, ran.stdout + ran.stderr


@pytest.mark.parametrize(
    "answers, run",
    [
        (["1"], "false"),
        (["0", "0", "1"], "false"),
        (["0", "0", "0"], "true"),
        (["error", "error", "error"], "true"),
    ],
)
def test_a_push_stands_aside_only_for_a_pull_request_run_it_has_seen(
    tmp_path, answers, run
):
    """`gh` is a stub that gives *answers* in turn, and `sleep` one that does
    not wait; a call past the last answer fails, as no answer does."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "answers").write_text("".join(a + "\n" for a in answers))
    stub = (
        "#!/bin/bash\nread -r a < answers || exit 1\nsed -i 1d answers\n"
        'echo call >> calls\n[ "$a" != error ] || exit 1\necho "$a"\n'
    )
    for name, text in (("gh", stub), ("sleep", "#!/bin/bash\n")):
        (bin_dir / name).write_text(text)
        (bin_dir / name).chmod(0o755)
    plan = _workflow("suite-shards.yml")["jobs"]["plan"]
    (ask,) = plan["steps"]
    # Any other event skips the question, and no answer means: run the suite.
    assert ask["if"] == (
        "github.event_name == 'push' && "
        "github.ref_name != github.event.repository.default_branch"
    )
    assert plan["outputs"]["run"] == "${{ steps.ask.outputs.run || 'true' }}"
    ran = _bash(
        ask["run"],
        tmp_path,
        PATH="%s:%s" % (bin_dir, os.environ["PATH"]),
        GITHUB_REPOSITORY="o/r",
        GITHUB_SHA="0" * 40,
        GITHUB_OUTPUT=str(tmp_path / "output"),
    )
    assert ran.returncode == 0, ran.stderr
    assert (tmp_path / "output").read_text() == "run=%s\n" % run
    calls = tmp_path / "calls"
    asked = len(calls.read_text().splitlines()) if calls.exists() else 0
    assert asked == len(answers)
