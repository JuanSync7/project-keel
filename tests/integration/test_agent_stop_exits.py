"""
title: A stopped agent loop ends its command through the exit helper
kind: tests
layer: n/a
summary: The real doc review and practice refactor commands report a blocked or unrestored apply and a reached step cap as FAILED, in three parts and with no traceback.
"""

import functools
import importlib
import json

import pytest
from models import ModelBackend
from scripts import doc_review, refactor_practice
from scripts.hooks import on_stop_doc_review

pytestmark = pytest.mark.integration


class _Edits(ModelBackend):
    name = "edits"

    def run(self, prompt, **opts):
        return json.dumps(
            {"edits": [{"file": "docs/a.md", "find": "a", "replace": "b"}]}
        )


def _checkout(tmp_path, max_steps):
    config = {
        "agents": {"max_model_calls": 8},
        "corpus": {"served_visibilities": ["internal"]},
        "runtimes": {"max_steps": max_steps},
    }
    paths = ["docs/a.md", "docs/guides/doc-style.md"]
    nodes = [
        {"node_id": path, "path": path, "visibility": "internal", "tags": []}
        for path in paths
    ]
    files = {
        "config/project.json": json.dumps(config),
        "config/practices.json": '{"practices": [{"id": "practice"}]}',
        "wiki/corpus.json": json.dumps({"nodes": nodes}),
        **dict.fromkeys(paths, "---\nvisibility: internal\n---\na\n"),
    }
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    return nodes


def _command(name, tmp_path, monkeypatch, *, apply, max_steps, execute=True):
    """The command's real main over its real agent; only tools and model are faked."""
    nodes = _checkout(tmp_path, max_steps)
    agent = "practice_refactor" if name == "refactor_practice" else "doc_reviewer"
    brain = importlib.import_module("agents.%s._brain" % agent)
    findings = {
        "findings": [],
        "unresolved_mentions": [{"path": "docs/a.md", "line": 4, "mention": "gone"}],
        "rosters": [],
        "change_openers": None,
    }
    replies = {
        "scripts/query_corpus.py": nodes[:1]
        if name == "refactor_practice"
        else nodes[1:],
        "scripts/jobs/review_docs.py": findings,
        "scripts/run_make_target.py": {"ok": True},
        "scripts/apply_refactor.py": apply,
    }
    monkeypatch.setattr(
        brain, "_run", lambda args, **kwargs: (0, json.dumps(replies[args[0]]), "")
    )
    monkeypatch.setattr(brain, "get_model", lambda *args, **kwargs: _Edits())
    root = ["--root", str(tmp_path)]
    if name == "doc_review":
        return doc_review.main(root + ["--execute"])
    if name == "refactor_practice":
        return refactor_practice.main(["practice", "--execute"] + root)
    hook = on_stop_doc_review
    monkeypatch.setattr(hook.model_budget, "cap", lambda root: 8)
    monkeypatch.setattr(
        hook, "review", functools.partial(hook.review, root=str(tmp_path))
    )
    return hook.main(["payload"] + (["--execute"] if execute else []))


_APPLIED = {"applied": True, "files": ["docs/a.md"], "recovered": []}
_STOPS = {
    "journal": (
        {"applied": False, "journal_conflict": True, "error": "the journal differs"},
        10000,
        ("journal conflict or a busy lock", ": the journal differs", "then rerun"),
    ),
    "lock": (
        {"applied": False, "lock_busy": True},
        10000,
        ("journal conflict or a busy lock", ": no error text", "then rerun"),
    ),
    "unrestored": (
        {"error": "RollbackError: docs/a.md"},
        10000,
        ("tree may be unrestored", "RollbackError: docs/a.md", "retained journal"),
    ),
    "step cap": (
        _APPLIED,
        1,
        ("exceeded 1 steps", "plan '", "runtimes.max_steps"),
    ),
}


@pytest.mark.parametrize("stop", sorted(_STOPS))
@pytest.mark.parametrize(
    "command", ["doc_review", "on_stop_doc_review", "refactor_practice"]
)
def test_a_stopped_loop_is_reported_and_not_a_traceback(
    command, stop, tmp_path, monkeypatch, capsys
):
    apply, max_steps, parts = _STOPS[stop]
    apply = {"files": [], "recovered": [], **apply}
    result = _command(command, tmp_path, monkeypatch, apply=apply, max_steps=max_steps)
    assert result == doc_review.exit_codes.ExitCode.FAILED
    said = capsys.readouterr().err
    for part in (command + ": ",) + parts:
        assert part in said
    assert "Traceback" not in said


def test_a_hook_dry_run_past_the_step_cap_is_reported(tmp_path, monkeypatch, capsys):
    result = _command(
        "on_stop_doc_review",
        tmp_path,
        monkeypatch,
        apply=_APPLIED,
        max_steps=1,
        execute=False,
    )
    assert result == doc_review.exit_codes.ExitCode.FAILED
    said = capsys.readouterr().err
    assert "on_stop_doc_review: the run exceeded 1 steps" in said
    assert "Traceback" not in said
