"""
title: Unit — check_toolchain (the configured Node major, and the versions CI installs)
kind: tests
layer: n/a
summary: Tests the command that checks the installed Node major against config/project.json `toolchain` and prints the Node and Python versions CI should install. Config and the node call are injected, so nothing is run.
@covers scripts/check_toolchain.py

A different major, a missing node or an answer that is no version is FAILED with a
message, never a traceback. A refused setting is CONFIG and an unknown mode is USAGE.
The versions are checked with values that are not the defaults, so a literal cannot
pass.
"""

import copy
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_toolchain  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def _config(node_major=24, python="3.11", images=("ubuntu-24.04",)):
    return {
        "toolchain": {
            "node_major": node_major,
            "python": python,
            "runner_images": list(images),
        }
    }


def _prints(text, status=0):
    calls = []

    def runner(argv):
        calls.append(list(argv))
        return status, text

    runner.calls = calls
    return runner


def _absent(argv):
    raise FileNotFoundError(2, "No such file or directory", argv[0])


def test_node_major_is_compared_to_config(capsys):
    runner = _prints("v24.15.0\n")
    assert check_toolchain.main(["node"], runner, _config(24)) is ExitCode.OK
    assert runner.calls == [["node", "--version"]]

    # A pre-release build still carries its major.
    nightly = _prints("v24.0.0-nightly20260101\n")
    assert check_toolchain.main(["node"], nightly, _config(24)) is ExitCode.OK

    capsys.readouterr()
    wrong = check_toolchain.main(["node"], _prints("v22.1.0\n"), _config(24))
    assert wrong is ExitCode.FAILED
    err = capsys.readouterr().err
    for contract in ("22", "24", "toolchain.node_major"):
        assert contract in err, err

    # The comparison follows the config, not a literal: 22 passes when 22 is set.
    assert (
        check_toolchain.main(["node"], _prints("v22.1.0\n"), _config(22)) is ExitCode.OK
    )

    for runner in (_absent, _prints("garbage\n"), _prints("", status=1)):
        capsys.readouterr()
        assert check_toolchain.main(["node"], runner, _config(24)) is ExitCode.FAILED
        err = capsys.readouterr().err
        assert err.strip(), "a refusal with no message"
        assert "Traceback" not in err


def test_versions_mode_prints_the_configured_node_and_python(capsys):
    def never(argv):
        raise AssertionError("versions mode ran %r" % (argv,))

    status = check_toolchain.main(["versions"], never, _config(20, "3.12"))
    assert status is ExitCode.OK
    assert capsys.readouterr().out == "node=20\npython=3.12\n"


def test_versions_can_print_either_end_of_the_supported_pythons(capsys, monkeypatch):
    monkeypatch.setattr(
        check_toolchain.check_python_version, "required_min", lambda root: (3, 12)
    )
    loaded = dict(_config(20, "3.13"), canary={"python_newest": "3.15"})
    for end, release in (("floor", "3.12"), ("newest", "3.15"), ("configured", "3.13")):
        argv = ["versions", "--python", end]
        assert check_toolchain.main(argv, None, loaded) is ExitCode.OK
        assert capsys.readouterr().out == "node=20\npython=%s\n" % release


def test_a_refused_value_is_a_config_fault_naming_the_key(capsys):
    for bad, key in (
        (_config(node_major="24"), "toolchain.node_major"),
        (_config(node_major=0), "toolchain.node_major"),
        (_config(python=""), "toolchain.python"),
        (_config(python="3.x"), "toolchain.python"),
        # str.isdigit is true for these; setup-python reads ASCII digits only.
        (_config(python="3.\u00b2"), "toolchain.python"),
        (_config(python="\uff13.\uff11\uff11"), "toolchain.python"),
    ):
        capsys.readouterr()
        status = check_toolchain.main(["versions"], _prints("v24.0.0\n"), bad)
        assert status is ExitCode.CONFIG, bad
        assert key in capsys.readouterr().err


def test_an_unknown_mode_is_a_usage_error(capsys):
    status = check_toolchain.main(["nod"], _prints("v24.0.0\n"), _config())
    assert status is ExitCode.USAGE
    assert check_toolchain.main(["--help"], _prints(""), _config()) is (ExitCode.OK)
    assert "node" in capsys.readouterr().out


@pytest.mark.parametrize("refusal", ["proxy", "manifest"])
def test_child_environment_refusal_is_config(refusal, monkeypatch, capsys):
    import config_loader

    manifest = copy.deepcopy(config_loader.read(str(_ROOT)))
    secret = "http://u:row174-secret@127.0.0.1:9"
    if refusal == "proxy":
        monkeypatch.setenv("HTTPS_PROXY", secret)
        expected = "HTTPS_PROXY"
    else:
        manifest["child_env"]["names"].append("GIT_DIR")
        expected = "GIT_DIR"

    monkeypatch.setattr(config_loader, "read", lambda *args: manifest)
    status = check_toolchain.main(["node"], loaded=_config())
    assert status is ExitCode.CONFIG
    err = capsys.readouterr().err
    assert expected in err
    assert secret not in err
    assert "row174-secret" not in err
    assert "Traceback" not in err
    assert ";" in err


@pytest.mark.parametrize("value", [None, "3.14", "3.15.1"])
def test_versions_mode_prints_python_next_only_when_set(value, capsys):
    loaded = _config(20, "3.12")
    loaded["toolchain"]["python_next"] = value
    assert check_toolchain.main(["versions"], loaded=loaded) is ExitCode.OK
    extra = "" if value is None else "python_next=%s\n" % value
    assert capsys.readouterr().out == "node=20\npython=3.12\n" + extra


@pytest.mark.parametrize("value", ["", "3.x", 314])
def test_versions_mode_refuses_invalid_python_next(value, capsys):
    loaded = _config()
    loaded["toolchain"]["python_next"] = value
    assert check_toolchain.main(["versions"], loaded=loaded) is ExitCode.CONFIG
    assert "toolchain.python_next" in capsys.readouterr().err
