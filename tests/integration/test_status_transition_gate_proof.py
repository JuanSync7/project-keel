"""
title: Integration — the document-status history gate catches each planted fault
kind: tests
layer: n/a
summary: The self-test of tests/integration/test_status_transition_gate.py, kept in the template (docs/adr/keel/K-0033-tests-of-keel-s-own-scripts-stay-in-the-template.md): each lifecycle move, rename, merge, shallow or absent history and exemption, on throwaway repositories. It imports the readers it proves from that file, which ships. Not a writer: it writes only under pytest's tmp_path.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, cast

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
import child_env  # noqa: E402
import config_loader  # noqa: E402
import git_tree  # noqa: E402
from test_status_transition_gate import (  # noqa: E402
    _STATUSES,
    status_findings,
)

from hermetic_git import git_env_vars  # noqa: E402

pytestmark = pytest.mark.integration


@pytest.fixture
def toy(tmp_path: Path) -> Any:
    env = child_env.build_child_env(
        extra=cast(Callable[[Path], dict[str, str]], git_env_vars)(tmp_path)
    )
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]

    def git(*args: str) -> bytes:
        proc = subprocess.run(
            cast(Callable[..., list[str]], git_tree.read_only_argv)(
                str(tmp_path), *args, filter_drivers=()
            ),
            cwd=tmp_path,
            env=child_env.build_child_env(extra=env),
            capture_output=True,
            timeout=timeout,
        )
        assert proc.returncode == 0, "toy git failed: " + " ".join(args)
        return proc.stdout

    git("init", "-q")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        json.dumps(
            {
                "status_transitions": {"exempt": {}},
                "tests": {"child_timeout_seconds": timeout},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "docs").mkdir()

    def write(
        status: str,
        kind: str = "adr",
        name: str = "record.md",
        identity: str = "decision",
    ) -> Path:
        path = tmp_path / "docs" / name
        path.write_text(
            "---\nid: %s\nkind: %s\nstatus: %s\n---\n" % (identity, kind, status),
            encoding="utf-8",
        )
        return path

    def commit() -> None:
        git("add", ".")
        git("commit", "-q", "-m", "test: record document")

    return tmp_path, git, write, commit


def test_committed_rollback_stays_red_and_correction_goes_green(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    write("proposed")
    commit()
    assert status_findings(root)["findings"]
    write("accepted")
    assert status_findings(root)["findings"] == []


@pytest.mark.parametrize("kind", ["adr", "doc"])
@pytest.mark.parametrize("before", sorted(_STATUSES))
@pytest.mark.parametrize("after", sorted(_STATUSES))
def test_each_vocabulary_move(toy: Any, kind: str, before: str, after: str) -> None:
    root, _git, write, commit = toy
    write(before, kind)
    commit()
    write(after, kind)
    result = status_findings(root)
    refused = {
        "superseded": {"draft", "stable", "template", "proposed", "accepted"},
        "deprecated": {"draft", "stable", "template", "proposed", "accepted"},
    }
    if kind == "adr":
        refused["accepted"] = {"draft", "stable", "template", "proposed"}
    assert bool(result["findings"]) == (after in refused.get(before, set()))
    assert result["skip"] is None


def test_rename_follows_id_not_path(toy: Any) -> None:
    root, git, write, commit = toy
    write("accepted")
    commit()
    git("mv", "docs/record.md", "docs/moved.md")
    write("proposed", name="moved.md")
    assert "docs/moved.md" in "\n".join(status_findings(root)["findings"])


@pytest.mark.parametrize(
    ("name", "judged"),
    [("build/record.md", False), ("nested/build/record.md", False), ("build.md", True)],
)
def test_walk_skip_scope_matches_history_and_current(
    toy: Any, name: str, *, judged: bool
) -> None:
    root, git, write, commit = toy
    write("stable", kind="doc", name="anchor.md", identity="anchor")
    (root / "docs" / name).parent.mkdir(parents=True, exist_ok=True)
    write("accepted", name=name)
    commit()
    write("proposed", name=name)
    assert bool(status_findings(root)["findings"]) == judged
    git("mv", "docs/" + name, "docs/record.md")
    result = status_findings(root)
    assert bool(result["findings"]) == judged
    assert result["past_documents"] == 1 + judged


def test_blob_replacement_cannot_hide_a_rollback(toy: Any) -> None:
    root, git, write, commit = toy
    write("accepted")
    commit()
    old_blob = git("rev-parse", "HEAD:docs/record.md").decode("ascii").strip()
    write("proposed")
    expected = status_findings(root)["findings"]
    assert expected
    replacement = git("hash-object", "-w", "docs/record.md").decode("ascii").strip()
    git("replace", old_blob, replacement)
    assert status_findings(root)["findings"] == expected


def test_new_and_deleted_documents_have_no_transition(toy: Any) -> None:
    root, git, write, commit = toy
    write("superseded")
    commit()
    git("mv", "docs/record.md", "docs/record.txt")
    write("draft", name="new.md", identity="new-document")
    assert status_findings(root)["findings"] == []


@pytest.mark.parametrize(
    "data", [b"not frontmatter", b"---\nstatus: accepted\n---\n", b"\xff"]
)
def test_unreadable_history_is_counted_not_judged(toy: Any, data: bytes) -> None:
    root, _git, write, commit = toy
    path = write("accepted")
    path.write_bytes(data)
    commit()
    write("proposed")
    commit()
    result = status_findings(root)
    assert result["findings"] == []
    assert result["ignored_blobs"] == 1


def test_unreadable_current_document_belongs_to_check_a(toy: Any) -> None:
    root, _git, write, commit = toy
    path = write("accepted")
    commit()
    path.write_bytes(b"\xff")
    result = status_findings(root)
    assert result["findings"] == [] and result["comparisons"] == 0


def test_no_commit_is_stated_skip(toy: Any) -> None:
    root, _git, write, _commit = toy
    write("accepted")
    assert "no commit" in status_findings(root)["skip"]


def test_history_children_use_house_timeout(
    toy: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]
    observed = []
    run = subprocess.run

    def measured(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        observed.append(kwargs["timeout"])
        return run(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", measured)
    assert status_findings(root)["findings"] == []
    assert observed and all(bound == timeout for bound in observed)


def test_corrupt_head_is_not_an_empty_history_skip(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    (root / ".git/refs/heads/main").write_text("broken ref\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="HEAD|branch"):
        status_findings(root)


def test_no_repository_is_stated_skip(
    toy: Any, tmp_path_factory: pytest.TempPathFactory
) -> None:
    root, _git, _write, _commit = toy
    outside = tmp_path_factory.mktemp("outside")
    (outside / "config").mkdir()
    (outside / "config/project.json").write_bytes(
        (root / "config/project.json").read_bytes()
    )
    result = status_findings(outside)
    assert "no git repository" in result["skip"]


def test_no_git_is_stated_skip(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    assert (
        "no git on PATH"
        in status_findings(root, env={"PATH": str(root / "absent")})["skip"]
    )


def test_shallow_history_is_stated_skip(toy: Any) -> None:
    root, git, write, commit = toy
    write("accepted")
    commit()
    (root / ".git/shallow").write_bytes(git("rev-parse", "HEAD"))
    assert "shallow history" in status_findings(root)["skip"]


def test_zero_past_documents_is_a_finding(toy: Any) -> None:
    root, _git, write, commit = toy
    path = write("accepted")
    path.write_text("no readable past document\n", encoding="utf-8")
    commit()
    write("proposed")
    result = status_findings(root)
    assert "zero past governed documents" in "\n".join(result["findings"])
    assert result["ignored_blobs"] == 1


@pytest.mark.parametrize("reason", ["", " ", 3])
def test_exempt_requires_a_reason(toy: Any, reason: Any) -> None:
    root, _git, _write, _commit = toy
    (root / "config/project.json").write_text(
        json.dumps({"status_transitions": {"exempt": {"decision": reason}}}),
        encoding="utf-8",
    )
    with pytest.raises(config_loader.ConfigError, match="status_transitions.exempt"):
        status_findings(root)


def test_exemption_excuses_only_a_real_finding(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    write("proposed")
    config = root / "config/project.json"
    policy = config_loader.read(str(root))
    policy["status_transitions"] = {
        "exempt": {"decision": "Mistaken acceptance in branch history."}
    }
    config.write_text(
        json.dumps(policy),
        encoding="utf-8",
    )
    assert status_findings(root)["findings"] == []
    write("accepted")
    assert "excuses nothing" in "\n".join(status_findings(root)["findings"])


def test_identical_blobs_are_read_once(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    write("accepted", name="copy.md")
    commit()
    result = status_findings(root)
    assert result["blobs"] == 1 and result["past_documents"] == 1


def test_other_branch_is_not_an_ancestor(toy: Any) -> None:
    root, git, write, commit = toy
    write("proposed")
    commit()
    git("checkout", "-q", "-b", "other")
    write("accepted")
    commit()
    git("checkout", "-q", "main")
    assert status_findings(root)["findings"] == []


def test_nested_project_uses_project_relative_history(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    project = root / "proj"
    project.mkdir()
    (root / "config").rename(project / "config")
    (root / "docs").rename(project / "docs")
    commit()
    (project / "docs/record.md").write_text(
        "---\nid: decision\nkind: adr\nstatus: proposed\n---\n", encoding="utf-8"
    )
    result = status_findings(project)
    assert result["past_documents"] == 1
    assert "docs/record.md (decision): accepted -> proposed" in "\n".join(
        result["findings"]
    )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("log.showRoot", "false"),
        ("log.diffMerges", "combined"),
        ("log.follow", "true"),
        ("log.showSignature", "true"),
        ("log.abbrevCommit", "true"),
        ("log.decorate", "full"),
        ("log.mailmap", "true"),
        ("i18n.logOutputEncoding", "UTF-16"),
        ("diff.relative", "true"),
        ("core.quotePath", "false"),
        ("diff.orderFile", "missing-order-file"),
        ("diff.ignoreSubmodules", "all"),
        ("diff.renames", "copies"),
        ("color.ui", "always"),
        ("diff.external", "missing-diff-command"),
    ],
)
def test_hostile_git_config_does_not_change_findings(
    toy: Any, key: str, value: str
) -> None:
    root, git, write, commit = toy
    write("accepted")
    commit()
    write("proposed")
    expected = status_findings(root)["findings"]
    git("config", key, value)
    assert status_findings(root)["findings"] == expected
    git("config", "--unset", key)
    git("checkout", "-q", "-b", "other")
    write("superseded")
    commit()
    git("checkout", "-q", "main")
    write("deprecated")
    commit()
    git("merge", "-q", "--no-commit", "-s", "ours", "other")
    write("proposed")
    commit()
    expected = status_findings(root)["findings"]
    assert expected
    git("config", key, value)
    assert status_findings(root)["findings"] == expected


@pytest.mark.parametrize("historical_copy", [False, True])
def test_excluded_tree_is_not_judged_in_either_version(
    toy: Any, *, historical_copy: bool
) -> None:
    root, git, write, commit = toy
    path = write("stable" if historical_copy else "superseded", kind="doc")
    commit()
    git("mv", "docs/record.md", "docs/record.txt")
    (root / "copies").mkdir()
    copy = root / "copies/record.md"
    copy.write_text(path.with_suffix(".txt").read_text(), encoding="utf-8")
    copy.write_text(
        copy.read_text().replace(
            "stable" if historical_copy else "superseded",
            "superseded" if historical_copy else "proposed",
        ),
        encoding="utf-8",
    )
    (root / ".gitignore").write_text("copies/\n", encoding="utf-8")
    config = config_loader.read(str(root))
    config["structure"] = {"excluded_trees": {"copies": "Ignored copy."}}
    (root / "config/project.json").write_text(
        json.dumps(config),
        encoding="utf-8",
    )
    if not historical_copy:
        assert status_findings(root)["findings"] == []
        return
    # A formerly tracked copy must not impose its lifecycle on a live document.
    git("add", "-f", "copies/record.md")
    git("commit", "-q", "-m", "test: historical copy")
    git("rm", "--cached", "copies/record.md")
    commit()
    write("stable", kind="doc")
    result = status_findings(root)
    assert result["findings"] == []
    assert result["past_documents"] == 1


@pytest.mark.parametrize("stale_exemption", [False, True])
def test_no_committed_governed_documents_is_stated_skip(
    toy: Any, *, stale_exemption: bool
) -> None:
    root, git, write, _commit = toy
    (root / "x.txt").write_text("Only a text file.\n", encoding="utf-8")
    git("add", "x.txt")
    git("commit", "-q", "-m", "test: text only")
    write("proposed")
    if stale_exemption:
        config = config_loader.read(str(root))
        config["status_transitions"] = {"exempt": {"decision": "No past status."}}
        (root / "config/project.json").write_text(json.dumps(config), encoding="utf-8")
    result = status_findings(root)
    if stale_exemption:
        assert result["skip"] is None
        assert "excuses nothing" in "\n".join(result["findings"])
        return
    assert result["findings"] == []
    assert "no committed governed documents" in result["skip"]


def test_second_merge_parent_lifecycle_is_judged(toy: Any) -> None:
    root, git, write, commit = toy
    write("proposed")
    commit()
    git("checkout", "-q", "-b", "other")
    write("accepted")
    commit()
    git("checkout", "-q", "main")
    (root / "x.txt").write_text("First parent.\n", encoding="utf-8")
    commit()
    git("merge", "-q", "--no-ff", "-s", "ours", "other", "-m", "test: merge")
    assert "accepted -> proposed" in "\n".join(status_findings(root)["findings"])


def test_swapped_ids_follow_identity(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted", identity="first")
    write("proposed", name="second.md", identity="second")
    commit()
    write("accepted", identity="second")
    write("proposed", name="second.md", identity="first")
    findings = status_findings(root)["findings"]
    assert len(findings) == 1
    assert "docs/second.md (first): accepted -> proposed" in findings[0]


@pytest.mark.parametrize("name", ["tab\tfile.md", "line\nfile.md", "byte\udcff.md"])
def test_odd_paths_preserve_identity(toy: Any, name: str) -> None:
    root, _git, write, commit = toy
    write("accepted", name=name)
    commit()
    write("proposed", name=name)
    findings = status_findings(root)["findings"]
    assert len(findings) == 1
    assert "docs/" + name + " (decision): accepted -> proposed" in findings[0]


def test_undeclared_status_belongs_to_check_a(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    write("undeclared")
    result = status_findings(root)
    assert result["findings"] == [] and result["comparisons"] == 0
    commit()
    write("accepted")
    result = status_findings(root)
    assert result["findings"] == [] and result["ignored_blobs"] == 1


def test_a_project_kind_cannot_reopen_a_retired_document(toy: Any) -> None:
    root, _git, write, commit = toy
    config = json.loads((root / "config/project.json").read_text(encoding="utf-8"))
    config["document_kinds"] = {
        "extra": {"note": {"homes": ["docs"], "statuses": ["deprecated", "open"]}}
    }
    (root / "config/project.json").write_text(json.dumps(config), encoding="utf-8")
    write("deprecated", kind="note")
    commit()
    write("open", kind="note")
    assert "deprecated -> open" in "\n".join(status_findings(root)["findings"])


@pytest.mark.parametrize(
    "kinds,kind,after",
    [
        (
            {
                "extra": {
                    "note": {"homes": ["notes"], "statuses": ["deprecated", "open"]}
                }
            },
            "note",
            "open",
        ),
        ({"extra_homes": {"design": ["notes"]}}, "design", "draft"),
    ],
)
def test_a_retired_document_in_an_added_folder_stays_retired(
    toy: Any, kinds: Any, kind: str, after: str
) -> None:
    root, git, write, commit = toy
    config = json.loads((root / "config/project.json").read_text(encoding="utf-8"))
    config["document_kinds"] = kinds
    (root / "config/project.json").write_text(json.dumps(config), encoding="utf-8")
    write("stable")
    text = "---\nid: n\nkind: %s\nstatus: %s\n---\n# N\n"
    note = root / "notes/a.md"
    note.parent.mkdir()
    note.write_text(text % (kind, "deprecated"), encoding="utf-8")
    commit()
    note.write_text(text % (kind, after), encoding="utf-8")
    assert "notes/a.md (n): deprecated -> %s" % after in "\n".join(
        status_findings(root)["findings"]
    )


def test_a_status_written_only_in_a_merge_commit_is_judged(toy: Any) -> None:
    root, git, write, commit = toy
    write("draft", kind="doc")
    commit()
    git("checkout", "-q", "-b", "other")
    (root / "y.txt").write_text("Second parent.\n", encoding="utf-8")
    commit()
    git("checkout", "-q", "main")
    (root / "x.txt").write_text("First parent.\n", encoding="utf-8")
    commit()
    git("merge", "-q", "--no-commit", "other")
    write("deprecated", kind="doc")
    commit()
    write("draft", kind="doc")
    assert "deprecated -> draft" in "\n".join(status_findings(root)["findings"])
