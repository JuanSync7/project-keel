"""
title: Unit — the document rewriters leave a playbook copy the lock records alone
kind: tests
layer: n/a
summary: scripts/jobs/restamp_docs.py and scripts/jobs/stamp_docs.py rewrite governed Markdown, and a copy under playbooks/ is byte-exact by contract, so neither may rewrite a file the playbook lock records. Pinned from both sides on a tmp_path tree with an invented lock: a recorded stale document keeps its bytes under restamp_docs and a recorded unstamped one under stamp_docs, while an unrecorded document beside it, in the same directory, is still rewritten. The skip is keyed to the lock's records, never to the directory prefix.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import corpus_level  # noqa: E402
import restamp_docs  # noqa: E402
import stamp_docs  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

import source_tree  # noqa: E402

pytestmark = pytest.mark.unit

_FM = "---\ntitle: T\nkind: doc\nform: reference\nupdated: 2026-01-01\n---\n# T\n"
_COPY = "playbooks/demo/rules.md"
_OTHER = "playbooks/demo/other.md"
_LINE = "%s: %s" % (corpus_level.DOC_FORMAT_KEY, corpus_level.doc_stamp())


def _tree(root):
    for rel in (_COPY, _OTHER):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_FM, encoding="utf-8")
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text("{}", encoding="utf-8")
    source_tree.record_copies(root, [_COPY])


def test_restamp_docs_does_not_rewrite_a_recorded_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(restamp_docs, "_inside_work_tree", lambda root: False)
    _tree(tmp_path)
    rc = restamp_docs.main(["--root", str(tmp_path), "--today", "2026-09-02"])
    assert rc == ExitCode.SUCCESS
    assert (tmp_path / _COPY).read_text(encoding="utf-8") == _FM
    assert "updated: 2026-09-02" in (tmp_path / _OTHER).read_text(encoding="utf-8")


def test_restamp_docs_check_does_not_list_a_recorded_copy(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(restamp_docs, "_inside_work_tree", lambda root: False)
    _tree(tmp_path)
    restamp_docs.main(["--root", str(tmp_path), "--today", "2026-09-02", "--check"])
    listed = capsys.readouterr().out.split()
    assert _OTHER in listed and _COPY not in listed


def test_stamp_docs_does_not_rewrite_a_recorded_copy(tmp_path):
    _tree(tmp_path)
    assert stamp_docs.main(["--root", str(tmp_path)]) == ExitCode.SUCCESS
    assert (tmp_path / _COPY).read_text(encoding="utf-8") == _FM
    assert _LINE in (tmp_path / _OTHER).read_text(encoding="utf-8")


def test_a_lock_that_cannot_be_read_stops_both_rewriters_and_writes_nothing(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(restamp_docs, "_inside_work_tree", lambda root: False)
    _tree(tmp_path)
    (tmp_path / "playbooks" / "playbooks.lock.json").write_text("{", encoding="utf-8")
    before = {rel: (tmp_path / rel).read_bytes() for rel in (_COPY, _OTHER)}
    assert restamp_docs.main(["--root", str(tmp_path), "--today", "2026-09-02"]) == (
        ExitCode.USAGE
    )
    assert stamp_docs.main(["--root", str(tmp_path)]) == ExitCode.USAGE
    assert {rel: (tmp_path / rel).read_bytes() for rel in before} == before
