"""
title: Unit — preflight app argument boundary
summary: Invalid options and frontend app paths are refused before install checks or browser probing; help needs no project configuration.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import preflight
from exit_codes import ExitCode

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("browsers_only", [False, True])
@pytest.mark.parametrize(
    "argument", ["--bogus", "missing", "plain-file", "../outside", "absolute", "linked"]
)
def test_invalid_app_is_refused_before_any_install_check(
    tmp_path, monkeypatch, capsys, argument, browsers_only
):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "plain-file").write_text("data")
    (root / "linked").symlink_to(outside, target_is_directory=True)
    if argument == "absolute":
        argument = str(outside)
    calls = []
    monkeypatch.setattr(
        preflight.config_loader, "read", lambda root: calls.append(root)
    )
    args = (["--browsers"] if browsers_only else []) + [argument]
    assert preflight.main(args, root=str(root)) == ExitCode.USAGE
    assert calls == []
    assert "pass a frontend app directory" in capsys.readouterr().err


def test_an_escape_found_by_an_install_check_is_not_blamed_on_the_app_argument(
    tmp_path, monkeypatch, capsys
):
    (tmp_path / "app").mkdir()

    def escape(root):
        raise preflight.git_tree.PathEscape(".secret-scan leaves the project root")

    monkeypatch.setattr(preflight.config_loader, "read", escape)
    assert preflight.main(["app"], root=str(tmp_path)) == ExitCode.USAGE
    message = capsys.readouterr().err
    assert ".secret-scan" in message
    assert "app argument" not in message


def test_short_help_needs_no_configuration(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(
        preflight.config_loader, "read", lambda root: calls.append(root)
    )
    assert preflight.main(["-h"]) == ExitCode.OK
    assert calls == []
    assert "frontend app directories" in capsys.readouterr().out
