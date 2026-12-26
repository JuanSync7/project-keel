"""
title: Blank path arguments
summary: A blank or whitespace-only root or selector argument is refused with USAGE and the flag named, never read as the current directory or ended on a traceback.
"""

import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import review_docs  # noqa: E402
import setup_machine  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode, path_argument  # noqa: E402

pytestmark = pytest.mark.unit

# (script, arguments ahead of the flag, the flag; None for a positional)
_SITES = [
    ("assemble_fragments", ["--check"], "--root"),
    ("jobs/resolve_stamp_conflicts", [], "--root"),
    ("jobs/declare_no_app", [], "--root"),
    ("jobs/check_corpus", [], "--corpus"),
    ("jobs/check_corpus", [], "--root"),
    ("jobs/build_corpus", [], "--root"),
    ("jobs/build_corpus", [], "--out"),
    ("jobs/rebuild_index", [], "--root"),
    ("jobs/rebuild_index", [], "--out"),
    ("jobs/build_llms_txt", [], "--root"),
    ("jobs/build_llms_txt", [], "--out-dir"),
    ("jobs/export_showcase_static", [], "--root"),
    ("jobs/export_showcase_static", [], "--out-dir"),
    ("jobs/link_corpus", [], "--corpus"),
    ("accountability_report", [], "--corpus"),
    ("standard_checks", [], "--root"),
    ("standard_checks", [], "--roots"),
    ("audit_project", [], None),
    ("audit_dependencies", [], None),
    ("jobs/finish_update", [], "--template"),
    ("jobs/keep_edited_retired", [], "--template"),
    ("long_scripts", [], "--root"),
    ("trace_requirements", [], "--root"),
    ("run_evals", [], "--root"),
    ("launch", ["--dry-run"], "--root"),
    ("apply_refactor", ["--recover"], "--root"),
    ("jobs/review_docs", [], "--root"),
    ("query_corpus", ["word"], "--root"),
    ("doc_review", [], "--root"),
    ("refactor_practice", ["x"], "--root"),
    ("refactor_practice", ["x"], "--corpus"),
    ("query_corpus", ["word"], "--corpus"),
    ("apply_refactor", [], "--spec"),
    ("agent_surface/generate_aad_schema", ["--check"], "--out"),
    ("../api/rest_fastapi/export_openapi", ["--check"], "--out"),
    ("cdmon_sync", [], "--config"),
    ("commit_subject", [], "--message-file"),
    ("audit_dependencies", [], "--report"),
    ("check_structure", [], "--root"),
    ("make_help", [], None),
    ("jobs/keep_edited_retired", [], "--answers"),
    ("jobs/rebuild_index", [], "--link-base"),
    ("jobs/stamp_docs", [], "--root"),
    ("jobs/restamp_docs", [], "--root"),
    ("run_make_target", ["check"], "--dir"),
    ("preflight", [], None),
    ("preflight", ["--browsers"], None),
    ("doctor", [], None),
]


_POSITIONALS = {
    "audit_project": "DEST",
    "audit_dependencies": "APP_DIR",
    "make_help": "makefiles",
    "preflight": "app argument",
    "doctor": "app argument",
}

# copier.yml _exclude leaves some of these scripts out of a generated project:
# a row runs where its script exists, and no project has fewer than this many.
_ROWS_IN_EVERY_PROJECT = 43
_PRESENT = [r for r in _SITES if (_ROOT / "scripts" / (r[0] + ".py")).is_file()]

# The words of a refusal, none of them in a usage line: argparse's first, then
# those of the scripts that word their own.
_REFUSALS = (
    "invalid non-blank path value",
    "the root is not an existing directory",
    "is not a directory",
    "--root is empty",
    "the root named is empty",
    "the checkout directory is empty",
    "an app argument is blank",
)


# In process, with every step refused: run as a child from this checkout, a
# setup that lets a blank argument through would install into it.
@pytest.mark.parametrize(
    "apps", [[""], ["  "], ["app", ""]], ids=["empty", "spaces", "after-an-app"]
)
def test_setup_refuses_a_blank_app_argument_before_any_step(monkeypatch, capsys, apps):
    def started(*_args, **_kwargs):
        raise AssertionError("setup started a step before refusing the argument")

    monkeypatch.setattr(setup_machine.check_python_version, "fault", started)
    monkeypatch.setattr(setup_machine.config_loader, "read", started)
    monkeypatch.setattr(setup_machine, "_run", started)
    assert setup_machine.main(apps) == ExitCode.USAGE
    said = capsys.readouterr().err
    assert "setup: an app argument is blank" in said, said


def test_a_path_object_is_taken_as_its_path(tmp_path):
    assert path_argument(tmp_path) == tmp_path
    checked = corpus_level.checkout(
        tmp_path, None, _ROOT, name=config_loader.checkout_name
    )
    assert checked[0] == str(tmp_path)
    assert config_loader.checkout_name(tmp_path) == tmp_path.name
    assert review_docs.resolve_today("2026-01-02", {}, tmp_path)


def test_a_blank_path_object_is_refused():
    blank = Path("  ")
    with pytest.raises(ValueError):
        path_argument(blank)
    with pytest.raises(corpus_level.NotACheckout, match="root named is empty"):
        corpus_level.checkout(blank, None, _ROOT, name=config_loader.checkout_name)
    with pytest.raises(review_docs.DateSourceError, match="root directory is empty"):
        review_docs.resolve_today("2026-01-02", {}, blank)
    assert config_loader.checkout_name(blank) == repr("  ")


def test_a_whitespace_checkout_is_named_without_its_host_path(tmp_path):
    assert config_loader.checkout_name(str(tmp_path / "  ")) == repr("  ")


def test_the_rows_every_project_has_are_run():
    assert len(_PRESENT) >= _ROWS_IN_EVERY_PROJECT


@pytest.mark.parametrize("blank", ["", "  "], ids=["empty", "spaces"])
@pytest.mark.parametrize(
    ("script", "before", "flag"),
    _PRESENT,
    ids=["%s:%s" % (s, f) for s, _, f in _PRESENT],
)
def test_a_blank_path_argument_is_refused_by_name(
    tmp_path, script, before, flag, blank
):
    argv = list(before) + ([blank] if flag is None else [flag, blank])
    if script == "launch":
        argv += ["--", "true"]
    proc = subprocess.run(
        [sys.executable, "-B", str(_ROOT / "scripts" / (script + ".py"))] + argv,
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=120,
        env=build_child_env(root=str(_ROOT)),
    )
    said = proc.stdout + proc.stderr
    assert "Traceback" not in said, said
    assert proc.returncode == ExitCode.USAGE, said
    named = flag or _POSITIONALS[script]
    # argparse's usage block lists every flag, so only the refusal itself counts.
    refusal = proc.stderr.split(": error: ")[-1]
    # launch would pass a whitespace root on to its not-a-directory refusal.
    wanted = ("--root is empty",) if script == "launch" else _REFUSALS
    assert any(words in refusal for words in wanted), said
    assert named in refusal, said
    assert list(tmp_path.iterdir()) == []
