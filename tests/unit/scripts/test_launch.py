"""
title: Unit — launch (where a long script runs, decided from what is true now)
kind: tests
layer: n/a
summary: Tests how the launcher decides where a long command runs: on this host, here with limits, or on the farm. It also covers what is recorded about each run and the safe default when a fact is unknown.

Facts are injected and there is no network. An unknown host is shared, an unknown load
is not spare, and an unknown length is never taken for short. Only a run that succeeded
can prove a command short.

Printed lines and recorded keys name no host, no absolute path and no secret. A farm
status that equals any ExitCode member is refused. The launcher must also parse on the
oldest supported Python with the standard library alone.
"""

import ast
import copy
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "tests" / "integration"))

import launch
import test_gate_scope as gate_scope

pytestmark = pytest.mark.unit

_LAUNCHER = _ROOT / "scripts" / "launch.py"
# The bare-name siblings the launcher may import: each is stdlib-only and
# 3.6-safe, which _old_python_safe walks into and checks for itself.
_SIBLINGS = {"atomic_write", "child_env", "config_loader", "exit_codes", "git_tree"}
# A planted host name: placeholder only, never a real host.
_HOST = "h1.example.com"
_OWN = json.dumps({"own_hosts": ["*.example.com"]})
_ROOT_DIR = "/work/project"


def _manifest() -> dict[str, Any]:
    """keel's own config/project.json, read once per test, so the tests judge
    the block that ships."""
    data: dict[str, Any] = json.loads(
        (_ROOT / "config" / "project.json").read_text(encoding="utf-8")
    )
    return data


def _cfg(adapter=None, local_only=None, manifest=None):
    manifest = copy.deepcopy(manifest or _manifest())
    block = manifest["launcher"]
    if adapter is not None:
        block["farm"]["adapter"] = adapter
    if local_only is not None:
        block["local_only"] = local_only
    return launch.load_launcher_config(manifest)


def _argv_adapter(cfg):
    """The name of one shipped adapter of kind argv, read from config so the
    test names no vendor."""
    names = [n for n, a in sorted(cfg.adapters.items()) if a.kind == "argv"]
    assert names, "the shipped config has no argv adapter -- zero items"
    return names[0]


def _record(
    outcome: str, seconds: Any, status: Any = 0, where: str = "shared-host"
) -> dict[str, Any]:
    return {"outcome": outcome, "seconds": seconds, "status": status, "where": where}


# --- the decision table ---------------------------------------------------

_LISTED = "make verify"
_UNKNOWN = "make check-all"
_RECORDED = "pytest -m slow"
_SHORT = "make lint"


def _facts(host_case, length_case, cfg):
    """(host, length) as the pure functions derive them from planted facts."""
    host = {
        "in-farm-job": launch.host_kind(_HOST, None, inside_job=True),
        "own": launch.host_kind(_HOST, _OWN, inside_job=False),
        "shared": launch.host_kind(_HOST, None, inside_job=False),
    }[host_case]
    seconds = cfg.long_after_seconds
    durations = {
        _RECORDED: _record("succeeded", seconds + 1),
        _SHORT: _record("succeeded", seconds),
    }
    key = {
        "long-listed": _LISTED,
        "long-recorded": _RECORDED,
        "unknown": _UNKNOWN,
        "short": _SHORT,
    }[length_case]
    return key, host, launch.script_length(key, cfg, durations)


# (host, length, local-only?, adapter kind) -> (where, the exact line). The
# line's farm part is filled in per adapter name, read from config.
_TABLE = [
    (
        "in-farm-job",
        "unknown",
        False,
        "argv",
        "here",
        "launch: run here: host in-farm-job (already inside a farm job); script "
        '"make check-all" unknown (never recorded); farm {adapter} (not used)',
    ),
    (
        "in-farm-job",
        "long-listed",
        False,
        "none",
        "here",
        "launch: run here: host in-farm-job (already inside a farm job); script "
        '"make verify" long-listed (listed in launcher.long_scripts); farm none '
        "(no farm configured)",
    ),
    (
        "own",
        "long-listed",
        False,
        "argv",
        "here",
        "launch: run here: host own (an own_hosts pattern matches this host); "
        'script "make verify" long-listed (listed in launcher.long_scripts); farm '
        "{adapter} (not used)",
    ),
    (
        "own",
        "unknown",
        False,
        "none",
        "here",
        "launch: run here: host own (an own_hosts pattern matches this host); "
        'script "make check-all" unknown (never recorded); farm none (no farm '
        "configured)",
    ),
    (
        "shared",
        "short",
        False,
        "argv",
        "here",
        'launch: run here: host shared (no own-hosts file); script "make lint" '
        "short (last run succeeded in 600 s <= 600 s); farm {adapter} (not used)",
    ),
    (
        "shared",
        "long-listed",
        True,
        "argv",
        "here-limited",
        "launch: run here limited (nice 10): host shared (no own-hosts file); "
        'script "make verify" long-listed (listed in launcher.long_scripts); farm '
        "{adapter} (not used: local-only, needs the license server)",
    ),
    (
        "shared",
        "unknown",
        False,
        "none",
        "here-limited",
        "launch: run here limited (nice 10): host shared (no own-hosts file); "
        'script "make check-all" unknown (never recorded); farm none (no farm '
        "configured)",
    ),
    (
        "shared",
        "long-recorded",
        False,
        "argv",
        "farm",
        "launch: submit to farm {adapter}: host shared (no own-hosts file); script "
        '"pytest -m slow" long-recorded (last run took 601 s > 600 s); farm '
        "{adapter} (submitting, wait up to 900 s)",
    ),
]


def test_each_branch_of_the_decision_table_decides_and_explains_itself():
    assert len(_TABLE) >= 6, "the decision table has too few rows -- zero items"
    seen = set()
    for host_case, length_case, local, kind, where, line in _TABLE:
        probe = _cfg()
        adapter = _argv_adapter(probe) if kind == "argv" else "none"
        local_only = {_LISTED: "needs the license server"} if local else {}
        cfg = _cfg(adapter=adapter, local_only=local_only)
        key, host, length = _facts(host_case, length_case, cfg)
        assert host[0] == host_case and length[0] == length_case, (host, length)
        decision = launch.decide(host, length, cfg, key)
        assert decision.where == where, (host_case, length_case, local, kind)
        said = launch.explain(decision, host, length)
        assert said == line.format(adapter=adapter), said
        assert "\n" not in said and _HOST not in said and _ROOT_DIR not in said
        seen.add(where)
    assert seen == {"here", "here-limited", "farm"}, seen


def test_explain_keeps_one_line_for_a_key_with_a_newline_or_a_quote():
    cfg = _cfg()
    key = launch.script_key(["python3", "-c", 'print("a")\nprint(1)'], _ROOT_DIR)
    host = launch.host_kind(_HOST, None, inside_job=False)
    length = launch.script_length(key, cfg, {})
    said = launch.explain(launch.decide(host, length, cfg, key), host, length)
    assert "\n" not in said and "\r" not in said, said
    assert json.dumps(key) in said, said


def test_an_explicit_farm_state_replaces_the_derived_one():
    cfg = _cfg()
    host = launch.host_kind(_HOST, None, inside_job=False)
    length = launch.script_length(_UNKNOWN, cfg, {})
    decision = launch.decide(host, length, cfg, _UNKNOWN)
    said = launch.explain(decision, host, length, "did not allocate within 900 s")
    assert said.endswith("farm none (did not allocate within 900 s)"), said


# --- after the farm ---------------------------------------------------------


class _NeverAllocates:
    """A farm that never allocates: every submission ends with the status the
    adapter reserves for "not allocated within the wait"."""

    def __init__(self, adapter):
        self.adapter = adapter

    def submit(self):
        return self.adapter.not_allocated_status


def test_after_the_farm_status_passes_through_falls_back_when_spare_or_stops():
    cfg = _cfg()
    adapter = cfg.adapters[_argv_adapter(cfg)]
    reserved = {adapter.not_allocated_status, adapter.farm_error_status}
    spare = launch.spare((0.1, 0.1, 0.1), 8, cfg.max_load_per_cpu)
    busy = launch.spare((7.0, 7.0, 7.0), 8, cfg.max_load_per_cpu)
    assert spare[0] is True and busy[0] is False
    statuses = [s for s in (0, 1, 2, 3, 130, 137, 250, 253) if s not in reserved]
    assert statuses, "no ordinary status to pass through -- zero items"
    for status in statuses:
        for measured in (spare, busy):
            assert launch.after_farm(status, adapter, measured) == "passthrough"
    status = _NeverAllocates(adapter).submit()
    assert launch.after_farm(status, adapter, spare) == "here-limited"
    assert launch.after_farm(status, adapter, busy) == "stop-no-capacity"
    unknown = launch.spare(None, 8, cfg.max_load_per_cpu)
    assert launch.after_farm(status, adapter, unknown) == "stop-no-capacity"
    for measured in (spare, busy):
        refused = launch.after_farm(adapter.farm_error_status, adapter, measured)
        assert refused == "farm-refused"


# --- host kind --------------------------------------------------------------

_SHARED_CASES = [
    (None, {}),
    ("{", {}),
    ("[]", {}),
    (json.dumps({"own_hosts": []}), {}),
    (json.dumps({"own_hosts": [1]}), {}),
    (json.dumps({"own_hosts": "*.example.com"}), {}),
    (json.dumps({"own_hosts": ["other.example.org"]}), {}),
    (_OWN, {"unreadable": True}),
]


def test_host_kind_fails_closed_to_shared():
    reasons = []
    for text, kwargs in _SHARED_CASES:
        kind, reason = launch.host_kind(_HOST, text, inside_job=False, **kwargs)
        assert kind == "shared", (text, kwargs, reason)
        assert _HOST not in reason and "example" not in reason, reason
        reasons.append(reason)
    assert len(set(reasons)) >= 6, reasons
    assert launch.host_kind("", _OWN, inside_job=False)[0] == "shared"
    assert launch.host_kind("H1.Example.COM", _OWN, inside_job=False)[0] == "own"
    assert launch.host_kind("h1.example.com.", _OWN, inside_job=False)[0] == "own"
    upper = json.dumps({"own_hosts": ["*.EXAMPLE.com"]})
    assert launch.host_kind(_HOST, upper, inside_job=False)[0] == "own"
    assert launch.host_kind(_HOST, _OWN, inside_job=True)[0] == "in-farm-job"
    assert launch.host_kind(_HOST, None, inside_job=True)[0] == "in-farm-job"
    # A pattern language, chosen on purpose: `?` and `[...]` mean what fnmatch
    # says, and a pattern is never a substring search.
    assert (
        launch.host_kind(
            "box7.example.com", '{"own_hosts": ["box?.example.com"]}', inside_job=False
        )[0]
        == "own"
    )
    assert (
        launch.host_kind(
            "xbox7.example.com", '{"own_hosts": ["box7"]}', inside_job=False
        )[0]
        == "shared"
    )


# --- script length ----------------------------------------------------------


def test_script_length_keeps_unknown_distinct_from_short():
    cfg = _cfg()
    limit = cfg.long_after_seconds
    listed = sorted(cfg.long_scripts)
    assert listed, "no listed script -- zero items"
    over = {"k": _record("succeeded", limit + 1)}
    assert launch.script_length(listed[0], cfg, {})[0] == "long-listed"
    assert launch.script_length("k", cfg, over)[0] == "long-recorded"
    at = launch.script_length("k", cfg, {"k": _record("succeeded", limit)})
    assert at[0] == "short", at
    assert launch.script_length("k", cfg, {})[0] == "unknown"
    incomplete = {"k": _record("incomplete", None, None)}
    assert launch.script_length("k", cfg, incomplete)[0] == "unknown"
    zero = launch.script_length("k", cfg, {"k": _record("succeeded", 0)})
    assert zero[0] == "short", zero
    # A run that did not succeed only bounds the duration from below: under the
    # threshold it proves nothing, over it the script is long.
    for outcome in ("failed", "interrupted"):
        quick = launch.script_length("k", cfg, {"k": _record(outcome, 5, 3)})
        assert quick[0] == "unknown", quick
        slow = launch.script_length("k", cfg, {"k": _record(outcome, limit + 1, 3)})
        assert slow[0] == "long-recorded", slow
    waited = {"k": _record("no-capacity", limit + 1, None, "farm")}
    assert launch.script_length("k", cfg, waited)[0] == "unknown"
    for bad in (
        "x",
        {"outcome": "succeeded"},
        _record("succeeded", -1),
        _record("succeeded", seconds=True),
        _record("won", 1),
    ):
        assert launch.script_length("k", cfg, {"k": bad})[0] == "unknown", bad
    malformed = launch.script_length("k", cfg, None)
    assert malformed[0] == "unknown" and malformed[1] != "never recorded", malformed


# --- the launch key ---------------------------------------------------------


def test_script_key_drops_assignments_and_absolute_paths():
    key = launch.script_key
    assert (
        key(["make", "PY=.venv/bin/python", "check-all"], _ROOT_DIR) == "make check-all"
    )
    assert key(["/usr/bin/make", "verify"], _ROOT_DIR) == "make verify"
    assert "s3cret" not in key(["make", "TOKEN=s3cret", "x"], _ROOT_DIR)
    assert (
        key(["pytest", "--basetemp=/tmp/x", "-m", "unit"], _ROOT_DIR)
        == "pytest --basetemp -m unit"
    )
    assert (
        key(["python3", _ROOT_DIR + "/scripts/x.py"], _ROOT_DIR)
        == "python3 scripts/x.py"
    )
    assert key(["python3", "/elsewhere/tool.py", "a"], _ROOT_DIR) == "python3 tool.py a"
    assert key(["python3", _ROOT_DIR + "x/y.py"], _ROOT_DIR) == "python3 y.py"
    # An assignment-shaped first word is the program, not a variable.
    assert key(["A=1"], _ROOT_DIR) == "A=1"


# Built at run time: no word of this file reads as a credential to a scanner.
_VALUE = "SYNTH-" + "123456"
_RECORD = {"outcome": "failed", "seconds": 1, "status": 1, "where": "farm"}
_SECRET_FORMS = [
    (["tool", "--token", _VALUE], "tool --token <hidden>"),
    (["tool", "-password", _VALUE, "x"], "tool -password <hidden> x"),
    (["tool", "--api-key", "/home/me/" + _VALUE], "tool --api-key <hidden>"),
    (["tool", "--authToken", _VALUE], "tool --authToken <hidden>"),
    (["tool", "--token2", _VALUE], "tool --token2 <hidden>"),
    # Six digits is a one-time code, and a short number can be a password.
    (["tool", "--token", "123456"], "tool --token <hidden>"),
    (["tool", "--password", "1234"], "tool --password <hidden>"),
    (["tool", "--key", "12ab"], "tool --key <hidden>"),
    (["tool", "--token", "A=1", _VALUE], "tool --token <hidden>"),
    (["tool", "--client_secret=" + _VALUE, "x"], "tool --client_secret=<hidden> x"),
    (["tool", "--credentials", _VALUE], "tool --credentials <hidden>"),
    (["tool", "api-key=" + _VALUE], "tool api-key=<hidden>"),
    (["tool", "db.password=" + _VALUE], "tool db.password=<hidden>"),
    (
        ["tool", "https://h/x?a=1&token=" + _VALUE],
        "tool https://h/x?a=1&token=<hidden>",
    ),
    (["tool", "https://user:%s@h/x" % _VALUE], "tool <hidden>"),
    (["tool", "user:%s@h:80" % _VALUE], "tool <hidden>"),
    (["tool", "--index-url=https://user:%s@h/x" % _VALUE], "tool --index-url"),
    (
        ["curl", "-H", "Authorization: Bearer " + _VALUE],
        "curl -H Authorization:<hidden>",
    ),
    (["curl", "-HAuthorization: Bearer a=" + _VALUE], "curl -HAuthorization:<hidden>"),
    (["curl", "-H", "X-Api-Key:" + _VALUE], "curl -H X-Api-Key:<hidden>"),
    (["curl", "-H", "X-Api-Key:", _VALUE], "curl -H X-Api-Key: <hidden>"),
    (["curl", "--header=X-Api-Key:" + _VALUE], "curl --header"),
    (["curl", "-d", '{"token": "%s"}' % _VALUE], 'curl -d {"token":<hidden>'),
    (["curl", "-d", '{"token":"%s"}' % _VALUE], 'curl -d {"token":<hidden>'),
    (["sh", "-c", "tool --token %s x" % _VALUE], "sh -c tool --token <hidden>"),
    (["sh", "-c", "cd x; TOKEN=%s tool" % _VALUE], "sh -c cd x; TOKEN=<hidden>"),
    (
        ["sh", "-c", "curl -H 'X-Api-Key:%s' h" % _VALUE],
        "sh -c curl -H 'X-Api-Key:<hidden>",
    ),
    (["tool", "Bearer " + _VALUE], "tool Bearer <hidden>"),
    (["tool", "Bearer", _VALUE], "tool Bearer <hidden>"),
    (["tool", "password:" + _VALUE], "tool password:<hidden>"),
    (["tool", "db.passwd:" + _VALUE, "x"], "tool db.passwd:<hidden> x"),
    (["curl", "-u", "me:" + _VALUE, "h"], "curl -u me:<hidden> h"),
    (["curl", "--user", "me@h.org:" + _VALUE], "curl --user me@h.org:<hidden>"),
    (["curl", "--proxy-user", "me:" + _VALUE], "curl --proxy-user me:<hidden>"),
    (["sh", "-c", "curl -u 'me:%s' h" % _VALUE], "sh -c curl -u 'me:<hidden>"),
    (["sh", "-c", "curl --user=me:%s h" % _VALUE], "sh -c curl --user=me:<hidden>"),
]


@pytest.mark.parametrize("argv, expected", _SECRET_FORMS)
def test_script_key_hides_a_value_named_as_a_secret(argv, expected):
    key = launch.script_key(argv, _ROOT_DIR)
    assert key == expected
    assert _VALUE not in key
    # What it wrote is not hidden again, so a recorded entry is kept.
    assert launch.hidden_key(key) == key
    assert key in json.loads(launch.durations_text({key: _RECORD}, "other", None))


@pytest.mark.parametrize(
    "argv",
    [
        ["pytest", "tests/test_token.py::test_key", "-k", "secret"],
        ["pytest", "test_token.py::test_key"],
        ["npm", "run", "token:refresh"],
        ["tool", "--no-auth", "path"],
        ["tool", "--token", "--verbose"],
        ["tool", "--keyword", "word", "--monkey", "1", "--author", "me"],
        ["sort", "--key", "2", "data.txt"],
        ["tool", "--max-tokens", "10000", "x"],
        ["make", "basic", "tests"],
        ["python3", "-c", "import sys; sys.exit(3)"],
        ["tool", "localhost:8080", "pkg.app:main"],
        ["tool", "src/password.py:12", "src/password:12"],
        ["pytest", "test_password::test_it"],
        ["python3", "-c", "def f(password:str): pass"],
        ["docker", "run", "-u", "1000:1000", "img:tag"],
        ["tool", "-u", "localhost:8080"],
        ["tool", "-u", "https://h/x"],
        ["pytest", "-u", "a::b"],
        ["git", "push", "-u", "origin", "a:b"],
    ],
)
def test_script_key_keeps_a_word_that_names_no_secret_value(argv):
    key = " ".join(argv)
    assert launch.script_key(argv, _ROOT_DIR) == launch.hidden_key(key) == key


@pytest.mark.parametrize(
    "old",
    [
        "tool --token " + _VALUE,
        "curl -H Authorization: Bearer " + _VALUE,
        "curl https://user:%s@h/x" % _VALUE,
        'curl -d {"token": "%s"}' % _VALUE,
    ],
)
def test_a_write_drops_a_record_whose_key_shows_a_secret(old):
    text = launch.durations_text({old: _RECORD, "make x": _RECORD}, "make y", _RECORD)
    assert sorted(json.loads(text)) == ["make x", "make y"]


def test_a_configured_key_that_shows_a_secret_is_refused_without_printing_it():
    manifest = _manifest()
    size = manifest["launcher"]["default_size"]
    manifest["launcher"]["long_scripts"] = {"tool --token " + _VALUE: size}
    with pytest.raises(launch.LauncherConfigError) as refused:
        launch.load_launcher_config(manifest)
    text = str(refused.value) + refused.value.fix
    assert "tool --token <hidden>" in text and _VALUE not in text
    manifest["launcher"]["long_scripts"] = {"tool --token <hidden>": size}
    assert "tool --token <hidden>" in launch.load_launcher_config(manifest).long_scripts


@pytest.mark.parametrize(
    "current", [None, _record("succeeded", 1), _record("succeeded", 900)]
)
def test_placeholder_uses_only_the_record_read_under_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    current: dict[str, Any] | None,
) -> None:
    manifest = _manifest()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    path = tmp_path / manifest["launcher"]["durations_file"]
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"probe": _record("succeeded", 900)}))
    save = launch._save
    changed: list[bool] = []

    def replace_before_lock(*args: Any, **kwargs: Any) -> Any:
        if not changed:
            path.write_text(json.dumps({"probe": current} if current else {}))
            changed.append(True)
        return save(*args, **kwargs)

    monkeypatch.setattr(launch, "_save", replace_before_lock)

    def run(*args: Any, **kwargs: Any) -> SimpleNamespace:
        pending = json.loads(path.read_text())["probe"]
        assert pending.pop("launch_id")
        expected = (
            current
            if current
            and current["seconds"] > manifest["launcher"]["long_after_seconds"]
            else _record("incomplete", None, status=None)
        )
        assert pending == expected
        return SimpleNamespace(returncode=0)

    assert (
        launch.main(
            ["--root", str(tmp_path), "--", "probe"], runner=run, nicer=lambda n: None
        )
        == 0
    )


# --- the cpus this process may use ------------------------------------------


def _host(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    affinity: int,
    own: str = "",
    files: dict[str, str] | None = None,
) -> tuple[int | None, str]:
    """A host whose affinity is *affinity*, with the cgroup *files* ({path below the
    cgroup mount: text}) and *own* as /proc/self/cgroup."""
    monkeypatch.setattr(
        launch.os, "sched_getaffinity", lambda _pid: set(range(affinity)), raising=False
    )
    monkeypatch.setattr(launch.os, "process_cpu_count", lambda: affinity, raising=False)
    record = tmp_path / "own-cgroup"
    record.write_text(own, encoding="utf-8")
    mount = tmp_path / "cgroup"
    mount.mkdir()
    for rel, text in (files or {}).items():
        path = mount / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    found: tuple[int | None, str] = launch.usable_cpus(str(mount), str(record))
    return found


@pytest.mark.parametrize("cpus", [1, 2, 4, 8, 16])
def test_without_a_quota_the_affinity_is_the_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cpus: int
) -> None:
    got, why = _host(tmp_path, monkeypatch, cpus, "0::/\n")
    assert got == cpus
    assert "affinity" in why


_V2 = "0::/a/b\n"
_SPACED = {"a b/c/cpu.max": "200000 100000"}
_V1 = "5:cpuset:/other\n4:cpu,cpuacct:/a/b\n0::/\n"


@pytest.mark.parametrize(
    "own, files, count",
    [
        # v2: the cgroup's own limit, an ancestor's, and the smaller of two.
        (_V2, {"a/b/cpu.max": "200000 100000\n"}, 2),
        (_V2, {"a/cpu.max": "300000 100000", "a/b/cpu.max": "max 100000"}, 3),
        (_V2, {"cpu.max": "100000 100000", "a/b/cpu.max": "400000 100000"}, 1),
        # a container whose own path is not visible below the mount.
        ("0::/../../kube\n", {"cpu.max": "200000 100000"}, 2),
        # a name with a space in it, which a systemd unit may have.
        ("0::/a b/c\n", _SPACED, 2),
        # a part of a CPU counts as one, and a run has at least one worker.
        (_V2, {"a/b/cpu.max": "250000 100000"}, 3),
        (_V2, {"a/b/cpu.max": "10000 100000"}, 1),
        # a quota above the affinity changes nothing.
        (_V2, {"a/b/cpu.max": "1600000 100000"}, 8),
        # v1, and -1 is its word for no quota.
        (
            _V1,
            {
                "cpu/a/b/cpu.cfs_quota_us": "150000",
                "cpu/a/b/cpu.cfs_period_us": "50000",
                # the group of another controller: not a limit on the CPU.
                "cpu/other/cpu.cfs_quota_us": "50000",
                "cpu/other/cpu.cfs_period_us": "50000",
            },
            3,
        ),
        (
            _V1,
            {"cpu/a/b/cpu.cfs_quota_us": "-1", "cpu/a/b/cpu.cfs_period_us": "100000"},
            8,
        ),
        # v1 mounted under its controllers' names, with no `cpu` link beside it.
        (
            _V1,
            {
                "cpu,cpuacct/a/b/cpu.cfs_quota_us": "200000",
                "cpu,cpuacct/a/b/cpu.cfs_period_us": "100000",
            },
            2,
        ),
        # text that is no quota says nothing.
        (_V2, {"a/b/cpu.max": "many\n"}, 8),
        (_V2, {"a/b/cpu.max": "100000 0\n"}, 8),
        ("", {}, 8),
    ],
)
def test_a_cgroup_quota_lowers_the_count(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    own: str,
    files: dict[str, str],
    count: int,
) -> None:
    got, why = _host(tmp_path, monkeypatch, 8, own, files)
    assert got == count
    assert ("quota" in why) is (count < 8)


@pytest.mark.skipif(sys.version_info < (3, 13), reason="Python 3.13 reads it first")
def test_python_told_of_fewer_cpus_lowers_the_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PYTHON_CPU_COUNT, which Python 3.13 answers os.process_cpu_count with."""
    _host(tmp_path, monkeypatch, 8)
    monkeypatch.setattr(launch.os, "process_cpu_count", lambda: 3, raising=False)
    got, why = launch.usable_cpus(str(tmp_path / "no"), str(tmp_path / "none"))
    assert (got, "PYTHON_CPU_COUNT" in why) == (3, True)


def test_a_host_without_affinity_or_cgroups_falls_back_to_its_cpu_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(launch.os, "sched_getaffinity", raising=False)
    monkeypatch.setattr(launch.os, "process_cpu_count", lambda: None, raising=False)
    monkeypatch.setattr(launch.os, "cpu_count", lambda: 6)
    absent = (str(tmp_path / "no"), str(tmp_path / "none"))
    assert launch.usable_cpus(*absent)[0] == 6
    monkeypatch.setattr(launch.os, "cpu_count", lambda: None)
    assert launch.usable_cpus(*absent)[0] is None


# --- spare compute ----------------------------------------------------------


def test_spare_treats_unknown_load_as_not_spare():
    spare = launch.spare
    for load, ncpu in (
        (None, 8),
        ((0.1, 0.1, 0.1), None),
        ((0.1, 0.1, 0.1), 0),
        ((0.1,), 8),
    ):
        verdict = spare(load, ncpu, 0.25)
        assert verdict == (False, "load unknown"), (load, ncpu, verdict)
    at, reason = spare((0.5, 2.0, 0), 8, 0.25)
    assert at is True, reason
    assert "0.25" in reason and "<=" in reason, reason
    over, reason = spare((0.5, 2.1, 0), 8, 0.25)
    assert over is False and "0.26" in reason and "0.25" in reason, reason


# --- placeholders -----------------------------------------------------------


def test_render_substitutes_only_the_closed_placeholder_set():
    values = {"cpus": 8}
    assert launch.render("--cpus-per-task={cpus}", values) == "--cpus-per-task=8"
    assert launch.render("--", values) == "--"
    for bad in ("{cpu}", "{0}", "{cpus.__class__}", "{}", "{cpus", "cpus}"):
        with pytest.raises(launch.LauncherConfigError) as refused:
            launch.render(bad, values, loaded={})
        assert bad.strip("{}") in str(refused.value) or "brace" in str(refused.value), (
            refused.value
        )
    # The set is closed even when the caller holds a value for another name, so
    # a value passed by mistake cannot open a new placeholder.
    with pytest.raises(launch.LauncherConfigError, match="not one of"):
        launch.render("{home}", {"cpus": 8, "home": "/somewhere"})
    with pytest.raises(launch.LauncherConfigError, match="no value"):
        launch.render("{minutes}", values)


# --- the config loader ------------------------------------------------------


def _set(path, value):
    def edit(block):
        node = block
        for part in path[:-1]:
            node = node[part]
        node[path[-1]] = value

    return edit


def _drop(path):
    def edit(block):
        node = block
        for part in path[:-1]:
            node = node[part]
        del node[path[-1]]

    return edit


def _slurm(field, value):
    def edit(block):
        name = [
            n
            for n, a in sorted(block["farm"]["adapters"].items())
            if a["kind"] == "argv"
        ][0]
        block["farm"]["adapters"][name][field] = value

    return edit


_REFUSALS = [
    ("niceness 0", _set(("limited", "niceness"), 0), "limited.niceness"),
    ("niceness 20", _set(("limited", "niceness"), 20), "limited.niceness"),
    ("threshold 0", _set(("spare", "max_load_per_cpu"), 0), "spare.max_load_per_cpu"),
    (
        "threshold 65",
        _set(("spare", "max_load_per_cpu"), 65.0),
        "spare.max_load_per_cpu",
    ),
    ("wait 0", _set(("farm", "wait_seconds"), 0), "farm.wait_seconds"),
    (
        "long_after bool",
        _set(("long_after_seconds",), value=True),
        "long_after_seconds",
    ),
    ("adapter not listed", _set(("farm", "adapter"), "nowhere"), "farm.adapter"),
    (
        "unknown kind",
        _set(("farm", "adapters", "none", "kind"), "poll"),
        "farm.adapters.none.kind",
    ),
    ("empty submit", _slurm("submit", []), "submit"),
    ("non-str submit", _slurm("submit", ["srun", 3]), "submit"),
    ("unknown placeholder", _slurm("submit", ["srun", "--x={user}"]), "submit"),
    ("unknown env placeholder", _slurm("env", {"X": "{home}"}), "env"),
    ("reserved statuses equal", _slurm("farm_error_status", 251), "farm_error_status"),
    (
        "reserved status 130",
        _slurm("not_allocated_status", 130),
        "not_allocated_status",
    ),
    ("reserved status 255", _slurm("farm_error_status", 255), "farm_error_status"),
    ("inside_env not a name", _slurm("inside_env", ["JOB ID"]), "inside_env"),
    (
        "size missing cpus",
        _drop(("long_scripts", "make verify", "cpus")),
        "long_scripts.make verify",
    ),
    ("size zero", _set(("default_size", "minutes"), 0), "default_size"),
    (
        "unknown model_adapter",
        _set(("credentials",), {"make eval": {"model_adapter": "nope", "names": []}}),
        "credentials.make eval.model_adapter",
    ),
    (
        "credential name shape",
        _set(
            ("credentials",), {"make eval": {"model_adapter": None, "names": ["A-B"]}}
        ),
        "credentials.make eval.names",
    ),
    (
        "blank local_only reason",
        _set(("local_only",), {"make eval": "  "}),
        "local_only.make eval",
    ),
    (
        "local_only reason on two lines",
        _set(("local_only",), {"make eval": "a\nb"}),
        "local_only.make eval",
    ),
    ("state path climbs out", _set(("durations_file",), "../d.json"), "durations_file"),
    (
        "state path absolute",
        _set(("own_hosts_file",), "/etc/hosts.json"),
        "own_hosts_file",
    ),
    ("missing key", _drop(("spare",)), "spare"),
    ("unknown key", _set(("spares",), {}), "spares"),
]


@pytest.mark.parametrize("name, edit, where", _REFUSALS, ids=[r[0] for r in _REFUSALS])
def test_load_launcher_config_refuses_each_malformed_key(name, edit, where):
    manifest = _manifest()
    edit(manifest["launcher"])
    with pytest.raises(launch.LauncherConfigError) as refused:
        launch.load_launcher_config(manifest)
    assert where in str(refused.value), (name, str(refused.value))


@pytest.mark.parametrize(
    "edit,where",
    [
        (_set(("limited", "niceness"), "SYNTH-123456"), "limited.niceness"),
        (_set(("local_only",), {"make eval": ["SYNTH-123456"]}), "local_only"),
        (_set(("durations_file",), "/x/SYNTH-123456.json"), "durations_file"),
        (
            _set(
                ("credentials",),
                {"make eval": {"model_adapter": None, "names": ["SYNTH-123456"]}},
            ),
            "credentials",
        ),
        (_set(("spare", "max_load_per_cpu"), "SYNTH-123456"), "max_load_per_cpu"),
        (_set(("farm", "adapter"), "SYNTH-123456"), "farm.adapter"),
        (_set(("farm", "adapters", "none", "kind"), "SYNTH-123456"), "kind"),
        (
            _set(
                ("credentials",),
                {"make eval": {"model_adapter": "SYNTH-123456", "names": []}},
            ),
            "model_adapter",
        ),
        (_set(("SYNTH-123456",), None), "launcher"),
        (_slurm("submit", ["{SYNTH-123456}"]), "submit"),
        (_slurm("submit", ["SYNTH-123456{"]), "submit"),
        (_slurm("submit", [["SYNTH-123456"]]), "submit"),
    ],
)
def test_launcher_refusals_screen_configured_values(edit, where):
    manifest = _manifest()
    manifest["child_env"]["credential_value_patterns"] = {"test": "^SYNTH-[0-9]+$"}
    edit(manifest["launcher"])
    with pytest.raises(launch.LauncherConfigError) as refused:
        launch.load_launcher_config(manifest)
    message = str(refused.value)
    assert where in message
    assert "SYNTH-123456" not in message
    assert "hidden" in message


@pytest.mark.parametrize(
    "edit,shown",
    [
        (_set(("limited", "niceness"), "harmless"), "harmless"),
        (_set(("farm", "adapter"), "harmless"), "harmless"),
        (_set(("farm", "adapters", "none", "kind"), "harmless"), "harmless"),
        (_set(("local_only",), {"make eval": ["harmless"]}), "harmless"),
        (
            _set(
                ("credentials",),
                {"make eval": {"model_adapter": "harmless", "names": []}},
            ),
            "harmless",
        ),
        (_set(("harmless",), None), "harmless"),
        (_slurm("submit", ["{harmless}"]), "harmless"),
    ],
)
def test_launcher_refusals_show_a_value_no_pattern_matches(edit, shown):
    """A refusal that lost the loaded patterns would hide every value."""
    manifest = _manifest()
    edit(manifest["launcher"])
    with pytest.raises(launch.LauncherConfigError) as refused:
        launch.load_launcher_config(manifest)
    assert shown in str(refused.value)
    assert "hidden" not in str(refused.value)


def test_missing_git_inside_repository_refuses_before_writing(
    tmp_path, monkeypatch, capsys
):
    manifest = _manifest()
    (tmp_path / ".git").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    empty_path = tmp_path / "bin"
    empty_path.mkdir()
    monkeypatch.setenv("PATH", str(empty_path))
    calls = []

    def run(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0)

    assert (
        launch.main(
            ["--root", str(tmp_path), "--", "probe"],
            runner=run,
            nicer=lambda n: None,
        )
        == launch.ExitCode.USAGE
    )
    assert calls == []
    assert not (tmp_path / ".launch").exists()
    assert not (tmp_path / manifest["launcher"]["durations_file"]).exists()
    err = capsys.readouterr().err
    assert "git" in err and "not installed" in err and "install git" in err


def test_missing_git_outside_repository_keeps_state_paths_safe(tmp_path, monkeypatch):
    empty_path = tmp_path / "bin"
    empty_path.mkdir()
    monkeypatch.setenv("PATH", str(empty_path))
    assert launch._unsafe_state(str(tmp_path), _cfg()) is None


def test_a_git_failure_keeps_gits_words_and_screens_the_state_path(monkeypatch):
    token = "aB3" * 12

    class Cfg:
        durations_file = ".launch/%s.json" % token
        own_hosts_file = "config/own-hosts.local.json"

    def is_ignored(_root, path):
        raise launch.git_tree.GitFailedError(
            128, "fatal: %s: %s the end" % (path, "a long reason " * 20)
        )

    monkeypatch.setattr(launch.git_tree, "through_symlink", lambda _root, _p: [])
    monkeypatch.setattr(launch.git_tree, "is_ignored", is_ignored)
    said = launch._unsafe_state(str(_ROOT), Cfg(), loaded=_manifest())[0]
    assert token not in said
    assert "the end" in said


def test_a_git_failure_screens_a_state_path_inside_another(monkeypatch):
    outer, inner = "aB3" * 12, "xY7" * 12

    class Cfg:
        durations_file = ".launch/" + outer
        own_hosts_file = ".launch/%s/%s" % (outer, inner)

    def is_ignored(_root, _path):
        raise launch.git_tree.GitFailedError(128, "fatal: " + Cfg.own_hosts_file)

    monkeypatch.setattr(launch.git_tree, "through_symlink", lambda _root, _p: [])
    monkeypatch.setattr(launch.git_tree, "is_ignored", is_ignored)
    said = launch._unsafe_state(str(_ROOT), Cfg(), loaded=_manifest())[0]
    assert outer not in said and inner not in said


def test_launcher_nested_wrong_type_refusal_stays_bounded():
    value: object = "leaf"
    for _ in range(1200):
        value = [value]
    manifest = _manifest()
    manifest["launcher"]["limited"]["niceness"] = value
    with pytest.raises(launch.LauncherConfigError) as refused:
        launch.load_launcher_config(manifest)
    assert "limited.niceness" in str(refused.value)
    assert "hidden" in str(refused.value)


@pytest.mark.parametrize(
    "threshold",
    [
        10**400,
        -(10**400),
        True,
        False,
        float("nan"),
        float("inf"),
        -float("inf"),
        0,
        -1,
        65,
    ],
    ids=[
        "huge-positive",
        "huge-negative",
        "true",
        "false",
        "nan",
        "inf",
        "negative-inf",
        "zero",
        "negative",
        "above-range",
    ],
)
def test_load_threshold_faults_are_named_refusals(threshold):
    manifest = _manifest()
    manifest["launcher"]["spare"]["max_load_per_cpu"] = threshold
    with pytest.raises(launch.LauncherConfigError) as refused:
        launch.load_launcher_config(manifest)
    assert "launcher.spare.max_load_per_cpu" in str(refused.value)
    assert "above 0 and at most 64" in str(refused.value)


@pytest.mark.parametrize("threshold", [0.25, 1, 64, 64.0])
def test_ordinary_load_thresholds_keep_their_value(threshold):
    manifest = _manifest()
    manifest["launcher"]["spare"]["max_load_per_cpu"] = threshold
    cfg = launch.load_launcher_config(manifest)
    assert cfg.max_load_per_cpu == threshold
    assert type(cfg.max_load_per_cpu) is float


def test_the_shipped_block_loads_and_an_absent_block_is_refused():
    cfg = launch.load_launcher_config(_manifest())
    block = _manifest()["launcher"]
    assert cfg.farm_adapter == block["farm"]["adapter"] == "none"
    assert cfg.niceness == block["limited"]["niceness"]
    assert set(cfg.adapters) == set(block["farm"]["adapters"])
    manifest = _manifest()
    del manifest["launcher"]
    with pytest.raises(launch.LauncherConfigError) as refused:
        launch.load_launcher_config(manifest)
    assert "launcher" in str(refused.value)
    for bad in (None, [], "x"):
        with pytest.raises(launch.LauncherConfigError):
            launch.load_launcher_config(bad)


# --- the farm interface and the run record ----------------------------------


def _rendered(word, values):
    """*word* with each `{name}` replaced from *values*: the expectation, built
    from the config dict so no adapter value is repeated here as a literal."""
    for name, value in values.items():
        word = word.replace("{%s}" % name, str(value))
    return word


def test_the_slurm_adapter_builds_its_argv_and_env_from_config_only():
    name = _argv_adapter(_cfg())
    cfg = _cfg(adapter=name)
    farm = launch.make_farm(cfg)
    assert isinstance(farm, launch.Farm) and isinstance(farm, launch.ArgvFarm)
    assert farm.name == name
    raw = _manifest()["launcher"]["farm"]["adapters"][name]
    size = launch.size_for("make verify", cfg)
    assert size == cfg.long_scripts["make verify"]
    values = dict(size._asdict(), wait_seconds=cfg.wait_seconds)
    values.update(
        not_allocated_status=raw["not_allocated_status"],
        farm_error_status=raw["farm_error_status"],
    )
    argv = farm.submit_argv(size, cfg)
    assert type(argv) is list and all(isinstance(w, str) for w in argv), argv
    assert argv == [_rendered(w, values) for w in raw["submit"]]
    env = farm.submit_env_extra(size, cfg)
    assert env == {k: _rendered(v, values) for k, v in raw["env"].items()}
    # The one golden example, written out: the shipped entry at the size
    # launcher.long_scripts gives `make verify`.
    if name == "slurm":
        assert argv == [
            "srun",
            "--export=ALL",
            "--immediate=900",
            "--cpus-per-task=8",
            "--mem=16G",
            "--time=180",
            "--",
        ]
        assert env == {"SLURM_EXIT_IMMEDIATE": "251", "SLURM_EXIT_ERROR": "252"}

    # What a runner is handed: one list, the submit words then the command, and
    # never a shell string.
    host = launch.host_kind(_HOST, None, inside_job=False)
    length = launch.script_length(_LISTED, cfg, {})
    decision = launch.decide(host, length, cfg, _LISTED)
    assert decision.where == "farm"
    handed = launch.command_for(decision, farm, cfg, ["make", "verify"])
    assert type(handed) is list and handed == argv + ["make", "verify"]
    here = decision._replace(where="here-limited")
    assert launch.command_for(here, farm, cfg, ["make", "verify"]) == [
        "make",
        "verify",
    ]
    assert launch.size_for(_UNKNOWN, cfg) == cfg.default_size

    adapter = cfg.adapters[name]
    assert farm.classify(0) == "ran" and farm.classify(-9) == "ran"
    assert farm.classify(adapter.not_allocated_status) == "not-allocated"
    assert farm.classify(adapter.farm_error_status) == "refused"
    assert set(launch.FARM_STATES) == {"ran", "not-allocated", "refused"}

    none = launch.make_farm(_cfg())
    assert isinstance(none, launch.NoFarm) and none.name == "none"
    for ask in (
        lambda: none.submit_argv(size, cfg),
        lambda: none.submit_env_extra(size, cfg),
        lambda: none.classify(0),
    ):
        with pytest.raises(ValueError):
            ask()


def test_a_run_record_is_made_and_read_by_one_rule():
    assert launch.run_outcome(0) == ("succeeded", 0)
    assert launch.run_outcome(3) == ("failed", 3)
    # A child killed by SIGINT reports -2, which the shell spells 130.
    assert launch.run_outcome(-2) == ("interrupted", 130)
    assert launch.run_outcome(130) == ("interrupted", 130)
    assert launch.run_outcome(-9) == ("failed", 137)
    for outcome in ("succeeded", "failed", "interrupted"):
        assert launch.recorded_seconds(_record(outcome, 0)) == 0
        assert launch.recorded_seconds(_record(outcome, 701)) == 701
    for unmeasured in (
        _record("incomplete", None, status=None),
        _record("no-capacity", None, status=None),
        _record("succeeded", None),
        {"outcome": "succeeded", "seconds": 5},
        _record("succeeded", -1),
        _record("succeeded", 1.5),
        None,
    ):
        assert launch.recorded_seconds(unmeasured) is None, unmeasured
    assert launch.run_where("here", "own") == "own-host"
    assert launch.run_where("here", "shared") == "shared-host"
    assert launch.run_where("here-limited", "shared") == "shared-host"
    assert launch.run_where("farm", "shared") == "farm"
    assert launch.run_where("here", "in-farm-job") == "farm"


def test_the_durations_text_is_whole_canonical_and_one_entry_per_key():
    old = {"make lint": _record("succeeded", 3), "make odd": {"x": 1}}
    new = _record("failed", 700, status=3)
    text = launch.durations_text(old, "make lint", new)
    data = json.loads(text)
    # The unreadable entry is dropped and the key's entry replaced, not appended.
    assert data == {"make lint": new}, data
    assert text == json.dumps(data, indent=2, sort_keys=True) + "\n"
    assert launch.durations_text(data, "make lint", new) == text
    both = json.loads(launch.durations_text(data, _UNKNOWN, _record("succeeded", 1)))
    assert sorted(both) == [_UNKNOWN, "make lint"]
    with pytest.raises(ValueError, match="unreadable or malformed"):
        launch.durations_text(None, _UNKNOWN, new)
    # None drops the key: what restoring "no previous record" writes.
    assert json.loads(launch.durations_text(both, _UNKNOWN, None)) == data
    with pytest.raises(ValueError):
        launch.durations_text({}, _UNKNOWN, {"outcome": "won"})


def test_an_attempt_that_measured_nothing_keeps_a_record_that_proves_the_script_long():
    cfg = _cfg()
    limit = cfg.long_after_seconds
    proving = [
        _record("succeeded", limit + 1),
        _record("failed", limit + 1, status=3, where="farm"),
        _record("interrupted", limit + 1, status=130),
    ]
    not_proving = [
        None,
        _record("succeeded", limit),
        _record("failed", 5, status=3),
        _record("incomplete", None, status=None),
        _record("no-capacity", None, status=None, where="farm"),
        _record("succeeded", None),
        {"outcome": "succeeded", "seconds": limit + 1},
    ]
    for outcome in ("incomplete", "no-capacity"):
        for previous in proving:
            kept = launch.unmeasured_record(previous, cfg, outcome, "farm")
            # Kept as it was, so the measured duration still makes the script
            # long for the launcher and still reaches long_scripts.py.
            assert kept == previous, (outcome, previous, kept)
            assert launch.recorded_seconds(kept) == limit + 1
            assert launch.script_length("k", cfg, {"k": kept})[0] == "long-recorded"
        for unproven in not_proving:
            made = launch.unmeasured_record(unproven, cfg, outcome, "farm")
            assert made == _record(outcome, None, status=None, where="farm"), (
                outcome,
                unproven,
                made,
            )
            assert launch.script_length("k", cfg, {"k": made})[0] == "unknown"
    for measured in ("succeeded", "failed", "interrupted", "won"):
        with pytest.raises(ValueError):
            launch.unmeasured_record(None, cfg, measured, "farm")


def test_a_credential_reaches_a_launch_only_when_config_names_it_for_that_key():
    known = {"OPENAI_API_KEY", "PROXY_URL"}
    env = ["HOME", "OPENAI_API_KEY", "PATH", "PROXY_URL"]
    assert launch.unlisted_credentials(env, known, ()) == [
        "OPENAI_API_KEY",
        "PROXY_URL",
    ]
    assert launch.unlisted_credentials(env, known, ("OPENAI_API_KEY",)) == ["PROXY_URL"]
    assert launch.unlisted_credentials(env, known, tuple(known)) == []
    assert launch.unlisted_credentials(["HOME", "PATH"], known, ()) == []


# --- the interpreter floor --------------------------------------------------


_LONG = _ROOT / "scripts" / "long_scripts.py"


@pytest.mark.parametrize(
    "path, siblings",
    [(_LAUNCHER, _SIBLINGS), (_LONG, _SIBLINGS | {"launch"})],
    ids=["launch", "long_scripts"],
)
def test_the_launcher_parses_on_the_oldest_supported_python_and_imports_only_the_stdlib(
    path, siblings
):
    assert path.is_file(), path
    assert gate_scope._too_new_syntax(path) == []
    assert gate_scope._old_python_safe(path)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.JoinedStr)]
    local = {
        name
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for name in (
            [a.name for a in node.names]
            if isinstance(node, ast.Import)
            else [node.module]
        )
        if (_ROOT / "scripts" / (name + ".py")).is_file()
    }
    assert local and local <= siblings, local
    assert launch.__all__ and all(hasattr(launch, n) for n in launch.__all__)


@pytest.mark.parametrize("extra", [0, 1])
def test_own_hosts_json_depth_boundary(extra):
    depth = launch.config_loader.JSON_MAX_DEPTH + extra
    text = (
        '{"own_hosts":["*.example.com"],"pad":'
        + "[" * (depth - 1)
        + "0"
        + "]" * (depth - 1)
        + "}"
    )
    assert launch.host_kind(_HOST, text, inside_job=False) == (
        ("shared", "own-hosts file is not JSON")
        if extra
        else ("own", "an own_hosts pattern matches this host")
    )


@pytest.mark.parametrize("extra", [0, 1])
def test_durations_json_depth_boundary(tmp_path, extra):
    depth = launch.config_loader.JSON_MAX_DEPTH + extra
    text = '{"pad":' + "[" * (depth - 1) + "0" + "]" * (depth - 1) + "}"
    path = tmp_path / "durations.json"
    path.write_text(text)
    assert launch._durations(str(path)) == (None if extra else json.loads(text))


def test_concurrent_duration_saves_preserve_both_launch_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = str(tmp_path / "state" / "durations.json")
    lock = launch._duration_lock(str(tmp_path), path)
    first_writing = threading.Event()
    second_saved = threading.Event()
    write = launch._write_whole

    def delayed_write(destination: str, text: str) -> None:
        if "first" in json.loads(text) and "second" not in json.loads(text):
            first_writing.set()
            second_saved.wait(0.5)
            write(destination, text)
        else:
            write(destination, text)
            second_saved.set()

    monkeypatch.setattr(launch, "_write_whole", delayed_write)
    record = {"outcome": "succeeded", "seconds": 1, "status": 0, "where": "shared-host"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(launch._save, path, "first", record, lock)
        assert first_writing.wait(5)
        second = pool.submit(launch._save, path, "second", record, lock)
        first.result(timeout=5)
        second.result(timeout=5)
    expected = {"first": record, "second": record}
    assert launch._durations(path) == expected
    before = Path(path).read_bytes()
    launch._save(path, "first", record, lock)
    assert Path(path).read_bytes() == before


@pytest.mark.parametrize("fault", ["linked", "listed"])
def test_duration_lock_gets_the_state_path_checks(
    monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    cfg = SimpleNamespace(
        durations_file=".launch/durations.json", own_hosts_file=".launch/own.json"
    )
    lock = os.path.relpath(
        launch._duration_lock(str(_ROOT), str(_ROOT / cfg.durations_file)), str(_ROOT)
    )
    monkeypatch.setattr(
        launch.git_tree,
        "through_symlink",
        lambda _root, paths: [p for p in paths if p == lock and fault == "linked"],
    )
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda _root, path: path != lock)
    problem = launch._unsafe_state(str(_ROOT), cfg, loaded={})
    assert problem is not None
    assert lock in problem[0]


def test_custom_duration_name_needs_no_sibling_ignore_rule(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = SimpleNamespace(
        durations_file="custom.json", own_hosts_file=".launch/own.json"
    )
    monkeypatch.setattr(
        launch.git_tree,
        "is_ignored",
        lambda root, path: path == "custom.json" or path.startswith(".launch/"),
    )
    assert launch._unsafe_state(str(tmp_path), cfg) is None


def test_duration_locks_use_the_resolved_record_path(tmp_path: Path) -> None:
    one = str(tmp_path / "one.json")
    alias = str(tmp_path / "folder" / ".." / "one.json")
    lock = launch._duration_lock(str(tmp_path), one)
    assert lock == launch._duration_lock(str(tmp_path), alias)
    assert lock != launch._duration_lock(str(tmp_path), str(tmp_path / "two.json"))
    assert Path(lock).parent == tmp_path / ".launch"


@pytest.mark.parametrize("interleave", ["before-placeholder", "before-restore"])
def test_a_refused_launch_preserves_a_concurrent_launch_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interleave: str
) -> None:
    manifest = _manifest()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    path = str(tmp_path / manifest["launcher"]["durations_file"])
    lock = launch._duration_lock(str(tmp_path), path)
    old, newer = _record("succeeded", 1), _record("succeeded", 900)
    launch._save(path, "probe", old, lock)
    paused, resume = threading.Event(), threading.Event()
    real_save = launch._save
    first_thread: list[int] = []

    def save(*args: Any, **kwargs: Any) -> Any:
        if threading.get_ident() in first_thread and not paused.is_set():
            paused.set()
            assert resume.wait(10)
        return real_save(*args, **kwargs)

    if interleave == "before-placeholder":
        monkeypatch.setattr(launch, "_save", save)

    def absent(*args: Any, **kwargs: Any) -> None:
        if interleave == "before-restore":
            paused.set()
            assert resume.wait(10)
        raise FileNotFoundError("missing command")

    def first() -> int:
        first_thread.append(threading.get_ident())
        return int(
            launch.main(
                ["--root", str(tmp_path), "--", "probe"],
                runner=absent,
                nicer=lambda n: None,
            )
        )

    with ThreadPoolExecutor(max_workers=1) as pool:
        refused = pool.submit(first)
        try:
            assert paused.wait(10)
            assert (
                launch.main(
                    ["--root", str(tmp_path), "--", "probe"],
                    runner=lambda *args, **kwargs: SimpleNamespace(returncode=0),
                    clock=iter([0, 900]).__next__,
                    nicer=lambda n: None,
                )
                == 0
            )
        finally:
            resume.set()
        assert refused.result(timeout=10) == launch.ExitCode.USAGE
    assert launch._durations(path)["probe"] == newer


@pytest.mark.parametrize("fault", ["absent", "nice"])
def test_farm_fallback_that_never_starts_restores_the_original_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    manifest = _manifest()
    cfg = _cfg()
    adapter = _argv_adapter(cfg)
    manifest["launcher"]["farm"]["adapter"] = adapter
    manifest["launcher"]["long_scripts"]["probe"] = manifest["launcher"]["default_size"]
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    monkeypatch.setattr(launch, "host_kind", lambda *args, **kwargs: ("shared", "test"))
    monkeypatch.setattr(launch.os, "sched_getaffinity", lambda _pid: range(8))
    path = str(tmp_path / manifest["launcher"]["durations_file"])
    lock = launch._duration_lock(str(tmp_path), path)
    original = _record("succeeded", 1)
    launch._save(path, "probe", original, lock)
    attempts: list[list[str]] = []

    def run(argv: list[str], **kwargs: Any) -> SimpleNamespace:
        attempts.append(argv)
        if len(attempts) == 1:
            return SimpleNamespace(
                returncode=cfg.adapters[adapter].not_allocated_status
            )
        raise FileNotFoundError("missing command")

    def nicer(n: int) -> None:
        if fault == "nice":
            raise PermissionError("priority refused")

    assert (
        launch.main(
            ["--root", str(tmp_path), "--", "probe"],
            runner=run,
            nicer=nicer,
            loadavg=lambda: (0, 0, 0),
        )
        != launch.ExitCode.OK
    )
    assert len(attempts) == (2 if fault == "absent" else 1)
    assert launch._durations(path)["probe"] == original


def test_restore_preserves_another_launch_with_the_same_placeholder_contents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = _manifest()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    path = str(tmp_path / manifest["launcher"]["durations_file"])
    second_started, first_restored = threading.Event(), threading.Event()
    second_record: list[dict[str, Any]] = []
    second_runs: list[Any] = []

    def second_runner(*args: Any, **kwargs: Any) -> SimpleNamespace:
        second_record.append(launch._durations(path)["probe"])
        second_started.set()
        assert first_restored.wait(10)
        return SimpleNamespace(returncode=0)

    def second() -> int:
        return launch.main(
            ["--root", str(tmp_path), "--", "probe"],
            runner=second_runner,
            nicer=lambda n: None,
        )

    with ThreadPoolExecutor(max_workers=1) as pool:

        def absent(*args: Any, **kwargs: Any) -> None:
            second_runs.append(pool.submit(second))
            assert second_started.wait(10)
            raise FileNotFoundError("missing command")

        try:
            assert (
                launch.main(
                    ["--root", str(tmp_path), "--", "probe"],
                    runner=absent,
                    nicer=lambda n: None,
                )
                == launch.ExitCode.USAGE
            )
            assert launch._durations(path).get("probe") == second_record[0]
        finally:
            first_restored.set()
        assert second_runs[0].result(timeout=10) == 0


def test_a_real_duration_lock_times_out_without_changing_the_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "custom.json"
    path.write_text("{}\n")
    lock_path = Path(launch._duration_lock(str(tmp_path), str(path)))
    lock_path.parent.mkdir()
    monkeypatch.setattr(launch, "_LOCK_WAIT_S", 0.02)
    with lock_path.open("a") as held:
        launch.fcntl.flock(held.fileno(), launch.fcntl.LOCK_EX | launch.fcntl.LOCK_NB)
        start = time.monotonic()
        with pytest.raises(TimeoutError):
            launch._save(str(path), "probe", None, str(lock_path))
        assert time.monotonic() - start < 1
    assert path.read_text() == "{}\n"


@pytest.mark.parametrize("when", ["dry", "before", "after", "retry"])
def test_duration_lock_contention_is_bounded_and_preserves_a_finished_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    when: str,
) -> None:
    manifest = _manifest()
    manifest["launcher"]["durations_file"] = "custom.json"
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(json.dumps(manifest))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    ticks = iter(i * (0.01 if when == "retry" else 100) for i in range(1000))
    monkeypatch.setattr(launch.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(launch.time, "sleep", lambda seconds: None)
    acquired: list[bool] = []
    ran: list[bool] = []

    def flock(fd: int, operation: int) -> None:
        if operation == launch.fcntl.LOCK_UN:
            return
        assert operation & launch.fcntl.LOCK_NB, "a blocking lock has no deadline"
        acquired.append(True)
        if when == "before" or (when == "after" and ran):
            raise BlockingIOError("held")
        if when == "retry" and len(acquired) == 1:
            raise BlockingIOError("held briefly")

    monkeypatch.setattr(launch.fcntl, "flock", flock)

    def runner(*args: object, **kwargs: object) -> SimpleNamespace:
        ran.append(True)
        return SimpleNamespace(returncode=7)

    flags = ["--dry-run"] if when == "dry" else []
    rc = launch.main(
        ["--root", str(tmp_path), *flags, "--", "probe"],
        runner=runner,
        clock=lambda: 0,
        nicer=lambda n: None,
    )
    if when == "dry":
        assert rc == launch.ExitCode.OK
        assert not acquired and not ran
        assert sorted(p.name for p in tmp_path.iterdir()) == ["config"]
    elif when == "before":
        assert rc == launch.ExitCode.USAGE and not ran
        assert not (tmp_path / "custom.json").exists()
    else:
        assert rc == 7 and ran == [True]
        record = launch._durations(str(tmp_path / "custom.json"))["probe"]
        assert record["outcome"] == ("incomplete" if when == "after" else "failed")
        if when == "after":
            assert "could not be written" in capsys.readouterr().err
    assert not (tmp_path / "custom.json.lock").exists()


@pytest.mark.parametrize("adapter", [[], {}, ["none"]])
def test_nontext_active_adapter_is_a_configuration_refusal(adapter: object) -> None:
    manifest = _manifest()
    manifest["launcher"]["farm"]["adapter"] = adapter
    with pytest.raises(launch.LauncherConfigError, match="launcher.farm.adapter"):
        launch.load_launcher_config(manifest)


@pytest.mark.parametrize("number", [8, 7, 24, 13, 2])
@pytest.mark.parametrize("previous", [None, _record("succeeded", 1)])
def test_unstartable_command_restores_its_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    number: int,
    previous: dict[str, Any] | None,
) -> None:
    manifest = _manifest()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    path = str(tmp_path / manifest["launcher"]["durations_file"])
    lock = launch._duration_lock(str(tmp_path), path)
    launch._save(path, "probe", previous, lock)
    before = Path(path).read_bytes()

    def refused(*args: Any, **kwargs: Any) -> None:
        raise OSError(number, "cannot start")

    assert (
        launch.main(
            ["--root", str(tmp_path), "--", "probe"],
            runner=refused,
            nicer=lambda n: None,
        )
        == launch.ExitCode.USAGE
    )
    assert Path(path).read_bytes() == before
    assert "could not be started" in capsys.readouterr().err


@pytest.mark.parametrize("field", ["not_allocated_status", "farm_error_status"])
@pytest.mark.parametrize("member", list(launch.ExitCode))
def test_farm_status_refuses_every_script_exit_code(
    field: str, member: launch.ExitCode
) -> None:
    manifest = _manifest()
    adapter = _argv_adapter(_cfg())
    manifest["launcher"]["farm"]["adapters"][adapter][field] = int(member)
    with pytest.raises(launch.LauncherConfigError) as refused:
        launch.load_launcher_config(manifest)
    message = str(refused.value)
    assert "launcher.farm.adapters.%s.%s" % (adapter, field) in message
    assert str(int(member)) in message
    assert "ExitCode.%s" % member.name in message


@pytest.mark.parametrize(
    "ending", ["keyboard", -2, -9, -15, 124, 128, 130, 137, 143, 255]
)
@pytest.mark.parametrize(
    ("previous_seconds", "partial_seconds"),
    [
        (5, 3600),
        (3600, 3),
        (5, None),
        (5, 3),
        (None, 3),
        (3600, 3601),
        (3600, 3600),
        (3600, None),
        (_cfg().long_after_seconds, 3),
        (_cfg().long_after_seconds + 1, 3),
    ],
)
def test_partial_run_records_its_bound_unless_a_longer_long_record_exists(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ending: str | int,
    previous_seconds: int | None,
    partial_seconds: int | None,
) -> None:
    manifest = _manifest()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    path = str(tmp_path / manifest["launcher"]["durations_file"])
    cfg = launch.load_launcher_config(manifest)
    now = 100.25
    duration = previous_seconds
    mode: str | int = 0

    class LauncherKilled(BaseException):
        """Stop the injected runner without returning to the launch recorder."""

    def runner(*args: Any, **kwargs: Any) -> SimpleNamespace:
        nonlocal now
        now += duration if duration is not None else 3
        if duration is None:
            raise LauncherKilled
        if mode == "keyboard":
            raise KeyboardInterrupt
        return SimpleNamespace(returncode=mode)

    def run() -> Any:
        return launch.main(
            ["--root", str(tmp_path), "--", "probe"],
            runner=runner,
            clock=lambda: now,
            nicer=lambda n: None,
        )

    previous = None
    if previous_seconds is not None:
        assert run() == 0
        previous = _record("succeeded", previous_seconds)
        assert launch._durations(path)["probe"] == previous
    duration, mode = partial_seconds, ending
    capsys.readouterr()
    if partial_seconds is None:
        with pytest.raises(LauncherKilled):
            run()
        pending = launch._durations(path)["probe"].copy()
        assert pending.pop("launch_id")
        expected = (
            previous
            if previous_seconds is not None
            and previous_seconds > cfg.long_after_seconds
            else _record("incomplete", None, status=None)
        )
        assert pending == expected
    else:
        status = 130 if ending == "keyboard" else int(launch.passthrough(ending))
        outcome = "interrupted" if status == 130 else "failed"
        expected = _record(outcome, partial_seconds, status=status)
        preserved = (
            previous_seconds is not None
            and previous_seconds > cfg.long_after_seconds
            and previous_seconds > partial_seconds
        )
        if preserved:
            expected = previous
        for _ in range(2):
            assert run() == status
            assert launch._durations(path)["probe"] == expected
            if ending == "keyboard":
                message = capsys.readouterr().err
                assert (
                    "preserved longer record"
                    if preserved
                    else "recorded as interrupted"
                ) in message
    assert expected is not None
    length = (
        "long-recorded"
        if expected["seconds"] is not None
        and expected["seconds"] > cfg.long_after_seconds
        else "unknown"
    )
    assert launch.script_length("probe", cfg, launch._durations(path))[0] == length
    capsys.readouterr()
    assert launch.main(["--root", str(tmp_path), "--dry-run", "--", "probe"]) == 0
    assert 'script "probe" ' + length in capsys.readouterr().err


@pytest.mark.parametrize("member", [[], {}, None, 1, True, ""])
def test_available_model_names_are_checked_before_hashing(member: object) -> None:
    manifest = _manifest()
    manifest["models"]["available"] = [member]
    with pytest.raises(launch.LauncherConfigError, match=r"models.available\[0\]"):
        launch.load_launcher_config(manifest)


@pytest.mark.parametrize("contents", ["{", "[]", '{"kept": {},'])
def test_broken_duration_file_refuses_startup_without_replacing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contents: str
) -> None:
    manifest = _manifest()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    path = tmp_path / manifest["launcher"]["durations_file"]
    path.parent.mkdir(parents=True)
    path.write_text(contents)
    ran: list[bool] = []

    def run(*args: Any, **kwargs: Any) -> SimpleNamespace:
        ran.append(True)
        return SimpleNamespace(returncode=0)

    assert (
        launch.main(
            ["--root", str(tmp_path), "--", "probe"],
            runner=run,
            nicer=lambda n: None,
        )
        == launch.ExitCode.USAGE
    )
    assert not ran
    assert path.read_text() == contents


def test_durations_text_refuses_an_unreadable_file_and_reports_dropped_entries(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(ValueError, match="unreadable or malformed"):
        launch.durations_text(None, "probe", _record("succeeded", 1))
    launch.durations_text({"broken": {}}, "probe", _record("succeeded", 1))
    assert "1 malformed duration entry" in capsys.readouterr().err


@pytest.mark.parametrize("result", ["ran", "refused", "busy", "spare"])
def test_main_uses_the_after_farm_decision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, result: str
) -> None:
    manifest = _manifest()
    cfg = _cfg()
    name = _argv_adapter(cfg)
    adapter = cfg.adapters[name]
    manifest["launcher"]["farm"]["adapter"] = name
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    monkeypatch.setattr(launch, "host_kind", lambda *a, **kw: ("shared", "test"))
    # The load is the whole host's, so this process's quota must not divide it.
    monkeypatch.setattr(launch.os, "sched_getaffinity", lambda _pid: range(64))
    monkeypatch.setattr(launch, "usable_cpus", lambda: (2, "quota"))
    calls: list[tuple[Any, ...]] = []
    after_farm = launch.after_farm

    def decide(*args: Any) -> str:
        calls.append(args)
        return str(after_farm(*args))

    monkeypatch.setattr(launch, "after_farm", decide)
    status = {
        "ran": 7,
        "refused": adapter.farm_error_status,
        "busy": adapter.not_allocated_status,
        "spare": adapter.not_allocated_status,
    }[result]
    statuses = iter([status, 3])
    runs: list[list[str]] = []

    def runner(argv: list[str], **kwargs: Any) -> SimpleNamespace:
        runs.append(argv)
        return SimpleNamespace(returncode=next(statuses))

    code = launch.main(
        ["--root", str(tmp_path), "--", "probe"],
        runner=runner,
        clock=iter([0, 705, 705, 708]).__next__,
        nicer=lambda n: None,
        loadavg=lambda: (8, 8, 8) if result == "spare" else None,
    )
    assert len(calls) == 1
    assert calls[0][0:2] == (status, adapter)
    assert (
        code
        == {
            "ran": 7,
            "refused": launch.ExitCode.USAGE,
            "busy": launch.ExitCode.NO_CAPACITY,
            "spare": 3,
        }[result]
    )
    assert len(runs) == (2 if result == "spare" else 1)
    if result in ("ran", "spare"):
        path = tmp_path / manifest["launcher"]["durations_file"]
        record = launch._durations(str(path))["probe"]
        assert record["seconds"] == (3 if result == "spare" else None)


@pytest.mark.parametrize(
    "previous",
    [
        None,
        _record("succeeded", 900),
        _record("succeeded", 10),
        _record("failed", 10, status=3),
    ],
    ids=["no-record", "long", "short", "short-failed"],
)
@pytest.mark.parametrize("status", [0, 7, 130, 124, "keyboard"])
def test_farm_submission_wait_is_not_a_command_duration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    status: int | str,
    previous: dict[str, Any] | None,
) -> None:
    manifest = _manifest()
    manifest["launcher"]["farm"]["adapter"] = _argv_adapter(_cfg())
    # Listed long, so it is submitted even over a short success.
    manifest["launcher"]["long_scripts"]["probe"] = dict(
        manifest["launcher"]["default_size"]
    )
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    monkeypatch.setattr(launch, "host_kind", lambda *a, **kw: ("shared", "test"))

    def run(*args: Any, **kwargs: Any) -> SimpleNamespace:
        if status == "keyboard":
            raise KeyboardInterrupt
        return SimpleNamespace(returncode=status)

    path = tmp_path / manifest["launcher"]["durations_file"]
    if previous is not None:
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"probe": previous}))
    assert launch.main(
        ["--root", str(tmp_path), "--", "probe"],
        runner=run,
        clock=iter([0, 705]).__next__,
    ) == (130 if status == "keyboard" else status)
    record = launch._durations(str(path))["probe"]
    if previous is not None:
        # The whole entry: a lower bound must never read as a success.
        assert record == previous
        return
    assert record["seconds"] is None
    assert launch.recorded_seconds(record) is None
    assert launch.script_length("probe", _cfg(), {"probe": record})[0] == "unknown"


def test_a_direct_run_inside_a_job_measures_only_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = _manifest()
    manifest["launcher"]["farm"]["adapter"] = _argv_adapter(_cfg())
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    monkeypatch.setattr(launch, "host_kind", lambda *a, **kw: ("in-farm-job", "test"))
    assert (
        launch.main(
            ["--root", str(tmp_path), "--", "probe"],
            runner=lambda *a, **kw: SimpleNamespace(returncode=0),
            clock=iter([0, 3]).__next__,
        )
        == 0
    )
    path = tmp_path / manifest["launcher"]["durations_file"]
    record = launch._durations(str(path))["probe"]
    assert record["seconds"] == 3
    assert launch.recorded_seconds(record) == 3


@pytest.mark.parametrize("spelling", [["--root", ""], ["--root="]])
def test_empty_root_is_refused_before_reading_any_checkout(
    monkeypatch: pytest.MonkeyPatch, spelling: list[str]
) -> None:
    reads: list[str] = []

    def read(root: str, *args: Any) -> dict[str, Any]:
        reads.append(root)
        return _manifest()

    monkeypatch.setattr(launch.config_loader, "read", read)
    monkeypatch.setattr(launch.git_tree, "is_ignored", lambda *args: True)
    assert launch.main(spelling + ["--dry-run", "--", "probe"]) == launch.ExitCode.USAGE
    assert not reads
