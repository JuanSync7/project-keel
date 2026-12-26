"""
title: Unit — one check that raises never ends the run
kind: tests
layer: n/a
summary: Proves that one structure check that crashes does not stop the others: the crash becomes an error finding under that check's letter, the findings made before it are kept, and the command still fails.

A ConfigError is no crash. It is the loader's refusal, and it still reaches `main`. The
two faults that once crashed a check are held here as well: a non-string in
`tokens.stdlib_exception_modules`, and a catalogue row whose Script cell is only spaces
in backticks. Each is now one named error.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    """run_checks rebinds module state; monkeypatch restores keel's afterwards."""
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))
    monkeypatch.setattr(cs, "_PARSE_REPORTED", set(cs._PARSE_REPORTED))
    monkeypatch.setattr(cs, "_CONFIG_REFUSALS", {})


def _boom(exc):
    def check():
        cs.warn("A warned before it raised")
        cs.err("A found one thing before it raised")
        raise exc

    return check


def _later():
    cs.err("C still ran")


def _rooted(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}", encoding="utf-8")
    return tmp_path


def test_a_check_that_raises_is_one_error_and_the_rest_still_run(tmp_path, monkeypatch):
    monkeypatch.setattr(
        cs,
        "CHECKS",
        (
            ("A", _boom(KeyError("kaboom"))),
            ("B", lambda: None),
            ("C", _later),
        ),
    )
    found = cs.run_checks(str(_rooted(tmp_path)), project_checks=False)
    crash = [f for f in found if "KeyError" in f[2]]
    assert len(crash) == 1, found
    letter, tier, message = crash[0]
    assert (letter, tier) == ("A", "error"), crash
    assert "check_A" in message and "kaboom" in message, message
    assert "did not complete" in message, message
    assert ("A", "error", "A found one thing before it raised") in found, found
    assert ("A", "warning", "A warned before it raised") in found, found
    assert ("C", "error", "C still ran") in found, found


def test_a_crash_makes_the_command_fail_and_prints_every_finding(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(
        cs, "CHECKS", (("A", _boom(ValueError("kaboom"))), ("C", _later))
    )
    code = cs.main(["--root", str(_rooted(tmp_path))])
    out = capsys.readouterr().out
    assert code == cs.exit_codes.ExitCode.FAILED, out
    assert "ValueError" in out and "kaboom" in out, out
    assert "A found one thing before it raised" in out and "C still ran" in out, out
    assert "3 error(s)" in out, out


def test_a_clean_run_of_the_same_checks_is_unchanged(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cs, "CHECKS", (("B", lambda: None),))
    assert cs.main(["--root", str(_rooted(tmp_path))]) == cs.exit_codes.ExitCode.OK
    assert "0 error(s), 0 warning(s)" in capsys.readouterr().out


def test_a_config_refusal_is_still_the_loaders_not_a_crash_finding(
    tmp_path, monkeypatch
):
    def refuse():
        raise cs.config_loader.ConfigError("config/project.json", ["refused value"])

    monkeypatch.setattr(cs, "CHECKS", (("A", refuse), ("C", _later)))
    with pytest.raises(cs.config_loader.ConfigError):
        cs.run_checks(str(_rooted(tmp_path)), project_checks=False)


@pytest.mark.parametrize("member", [["os"], {"os": 1}, 3, None, ["a", ["b"]]])
def test_a_non_string_stdlib_exception_module_is_one_error_naming_the_key(
    tmp_path, monkeypatch, member
):
    root = _rooted(tmp_path)
    (root / "config" / "practices.json").write_text(
        json.dumps({"tokens": {"stdlib_exception_modules": ["json", member]}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(cs, "CHECKS", (("J", cs.check_J),))
    found = cs.run_checks(str(root), project_checks=False)
    assert len(found) == 1, found
    letter, tier, message = found[0]
    assert (letter, tier) == ("J", "error"), found
    assert "tokens.stdlib_exception_modules" in message, message
    assert "did not complete" not in message, message


@pytest.mark.parametrize("cell", ["` `", "`\t`", "`  `"])
def test_a_catalogue_row_with_only_whitespace_in_backticks_is_one_error(
    tmp_path, monkeypatch, cell
):
    root = _rooted(tmp_path)
    (root / "docs" / "guides").mkdir(parents=True)
    (root / "docs" / "guides" / "deterministic-checks.md").write_text(
        "| Script | Gate? |\n|---|---|\n| %s | report |\n" % cell, encoding="utf-8"
    )
    monkeypatch.setattr(cs, "CHECKS", (("R", cs.check_R),))
    found = cs.run_checks(str(root), project_checks=False)
    errors = [f for f in found if f[1] == "error"]
    assert len(errors) == 1, found
    assert "names no script" in errors[0][2], errors
    assert "did not complete" not in errors[0][2], errors
