"""
title: Integration — durable runs via the file checkpointer
kind: tests
layer: backend
summary: FileCheckpointer survives a crash on disk; a resumed run continues from the cursor; a checkpointer names a saved run for a message, a FileCheckpointer by the file a user removes to start afresh.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from runtimes import (  # noqa: E402
    COMPLETED,
    END,
    WRITES,
    Edge,
    FileCheckpointer,
    MemoryCheckpointer,
    Plan,
    Step,
    get_runtime,
)

pytestmark = pytest.mark.integration

_REQUEST = {"root": ".", "plan": "d"}  # the request a resume must repeat


def _plan(spy, fail_once):
    def s1(s):
        spy.append("s1")
        return {"a": 1}

    def s2(s):
        spy.append("s2")
        if fail_once and spy.count("s2") == 1:
            raise RuntimeError("crash before s2 commits")
        return {"b": 2}

    def s3(s):
        spy.append("s3")
        return {"c": 3}

    return Plan(
        "d",
        "s1",
        (Step("s1", WRITES, s1), Step("s2", WRITES, s2), Step("s3", WRITES, s3)),
        (Edge("s1", "s2"), Edge("s2", "s3"), Edge("s3", END)),
    )


def test_file_checkpointer_survives_a_crash_and_resumes(tmp_path):
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    spy = []
    # First attempt crashes inside s2; the snapshot from after s1 is on disk.
    with pytest.raises(RuntimeError):
        get_runtime("inprocess").run(
            _plan(spy, fail_once=True),
            {},
            execute=True,
            checkpointer=cp,
            run_key="job",
            identity=_REQUEST,
        )
    snap = cp.load("job")
    assert snap is not None and snap["cursor"] == "s2"
    assert snap["state"] == {"a": 1}  # JSON-persisted partial state

    # A brand-new checkpointer over the same dir = "another process" resuming.
    cp2 = FileCheckpointer(str(tmp_path / "ckpt"))
    spy2 = []
    res = get_runtime("inprocess").run(
        _plan(spy2, fail_once=False),
        {},
        execute=True,
        checkpointer=cp2,
        run_key="job",
        resume=None,
        identity=_REQUEST,
    )
    assert res.state == {"a": 1, "b": 2, "c": 3} and res.status == COMPLETED
    assert spy2 == ["s2", "s3"]  # s1 not re-run; resumed at the cursor
    assert cp2.load("job") is None  # cleared on completion


@pytest.mark.parametrize(
    "one, other",
    [
        ("a_b", "a b"),
        ("a_b", "a/b"),
        ("a_b", "a:b"),
        ("x", "x.json"),
        ("job", "Job"),
    ],
    ids=["space", "slash", "punctuation", "suffix", "case"],
)
def test_two_distinct_keys_never_share_a_snapshot_file(tmp_path, one, other):
    """The key was rewritten to a safe name, so "a b" and "a_b" were one file:
    saving one overwrote the other and clearing one removed both; "Job" and
    "job" are one file on a case-insensitive filesystem. The first key is a valid
    one and must save, so the test cannot pass when both saves raise; the
    second either is refused or names a file of its own."""
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    snap_one = {"cursor": "s1", "state": {"who": "one"}, "trace": []}
    snap_other = {"cursor": "s2", "state": {"who": "other"}, "trace": []}
    cp.save(one, snap_one)
    assert cp.load(one) == snap_one
    try:
        cp.save(other, snap_other)
    except ValueError:
        # refused: nothing written under the first key's name
        assert cp.load(one) == snap_one
        return
    assert cp.where(one).lower() != cp.where(other).lower()
    assert cp.load(one) == snap_one and cp.load(other) == snap_other
    cp.clear(one)
    assert cp.load(other) == snap_other


@pytest.mark.parametrize(
    "key", ["a b", "a/b", "../x", "", "a\x00b", "é", "Job", "A_b-C", "x" * 129]
)
def test_a_key_outside_the_safe_alphabet_is_refused_saying_what_to_pass(tmp_path, key):
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    for call in (
        lambda: cp.save(key, {"cursor": "s", "state": {}, "trace": []}),
        lambda: cp.load(key),
        lambda: cp.clear(key),
        lambda: cp.where(key),
    ):
        with pytest.raises(ValueError, match="a-z0-9") as raised:
            call()
        assert repr(key) in str(raised.value)
    # The old rewrite of this key must not have been written either.
    rewritten = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in key)
    assert not (tmp_path / "ckpt" / (rewritten + ".json")).exists()


@pytest.mark.parametrize("key", ["job", "practice_refactor", "run-1.2", "x" * 128])
def test_a_key_in_the_safe_alphabet_names_its_own_file(tmp_path, key):
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    cp.save(key, {"cursor": "s", "state": {}, "trace": []})
    assert cp.where(key) == str(tmp_path / "ckpt" / (key + ".json"))
    assert cp.load(key) is not None


def test_a_file_snapshot_names_the_file_a_user_removes_to_start_afresh(tmp_path):
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    cp.save("job", {"cursor": "s2", "state": {}, "trace": []})
    path = cp.where("job")
    assert path == str(tmp_path / "ckpt" / "job.json") and Path(path).is_file()
    assert MemoryCheckpointer().where("job") == "the checkpoint 'job'"


def test_checkpoint_save_does_not_follow_a_fixed_temporary_symlink(tmp_path):
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    target = tmp_path / "keep.txt"
    target.write_text("keep these bytes", encoding="utf-8")
    scratch = Path(cp.where("job") + ".tmp")
    scratch.symlink_to(target)
    snapshot = {"cursor": "s2", "state": {}, "trace": []}

    cp.save("job", snapshot)

    assert target.read_text(encoding="utf-8") == "keep these bytes"
    assert scratch.is_symlink()
    assert cp.load("job") == snapshot
