"""
title: Integration — the install-source gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate test_install_sources_gate.py can fail: an install command that skips the configured mirror, unwired or hidden, is reported. The gate itself, test_install_sources_gate.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import optional_deps

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import test_install_sources_gate as gate  # noqa: E402
from test_install_sources_gate import (  # noqa: E402
    _SET,
    _WORKFLOWS,
    _commands,
    _escapes_stubs,
    _faults,
    _install_kind,
    _run_step,
    _workflow_steps,
)

pytestmark = pytest.mark.integration


def _workflows_copy(folder):
    """(a copy of the workflows under *folder*, its ci.yml). A project whose CI
    is GitLab's alone ships no ci.yml, so there the copy's is one bare job."""
    workflows = folder / "workflows"
    ci = workflows / "ci.yml"
    if (_WORKFLOWS / "ci.yml").is_file():
        shutil.copytree(str(_WORKFLOWS), str(workflows))
    else:
        workflows.mkdir(parents=True)
        ci.write_text("jobs: {test: {steps: [{run: make fe-install}]}}\n")
    return workflows, ci


@pytest.mark.parametrize(
    "run",
    [
        "pip3 install requests",
        "python -m pip install requests",
        "python3 -m pip install -e .",
        "/usr/bin/pip install requests",
        "cd . && pip -q install requests",
        "npm i left-pad",
        "npm add left-pad",
        "npx playwright install chromium",
        "npx -y playwright@1.49 install",
        "npm exec playwright install",
        "pnpm install",
        "yarn install",
        "yarn",
        "echo start\nyarn add left-pad",
        "sudo pip install requests",
        "PIP_NO_CACHE_DIR=1 pip install requests",
        # A literal mirror passes the set check and is caught with the source null.
        "pip install requests --index-url https://pypi.mirror.example.invalid/simple/",
        "npm ci --registry https://npm.mirror.example.invalid/registry/",
    ],
    ids=lambda run: run.replace("\n", " / "),
)
def test_an_unwired_install_step_put_in_a_copy_of_ci_yml_is_a_fault(tmp_path, run):
    yaml = optional_deps.importorskip("yaml", extra="template")
    workflows, ci = _workflows_copy(tmp_path)
    doc = yaml.safe_load(ci.read_text("utf-8"))
    next(iter(doc["jobs"].values()))["steps"].append({"run": run})
    ci.write_text(yaml.safe_dump(doc))
    judged, faults = _faults(tmp_path, workflows)
    assert faults and all(run.strip() in f for f in faults), faults


def test_a_wired_pip3_step_put_in_a_copy_of_ci_yml_is_no_fault(tmp_path):
    """The differential: the injected cases are faults because they are
    unwired, not because the judge refuses any new install."""
    yaml = optional_deps.importorskip("yaml", extra="template")
    workflows, ci = _workflows_copy(tmp_path)
    before, _ = _faults(tmp_path / "a", workflows)
    doc = yaml.safe_load(ci.read_text("utf-8"))
    run = 'index=$(python scripts/install_sources.py python_index) && pip3 install x ${index:+--index-url "$index"}'
    next(iter(doc["jobs"].values()))["steps"].append({"run": run})
    ci.write_text(yaml.safe_dump(doc))
    judged, faults = _faults(tmp_path / "b", workflows)
    assert judged == before + 1 and faults == [], faults


@pytest.mark.parametrize(
    "run",
    [
        "if true; then pip install sample; fi",
        "for x in a; do pip install sample; done",
        "! pip install sample",
        "{ pip install sample; }",
        'bash -c "pip install sample"',
        "xargs pip install sample",
        "uv pip install sample",
        'echo "$(pip install sample)"',
        'X="$(cd sub && pip install sample)"',
    ],
)
def test_nested_installers_are_never_skipped(run):
    assert any(_install_kind(words) for words in _commands(run)), run


@pytest.mark.parametrize(
    "run, kinds",
    [
        ("pip --index-url=${U:-bad} install x", ["pip"]),
        ("pip install a!=1 -r req.txt", ["pip"]),
        ("if npm ci; then echo ok; fi", ["npm"]),
        ("while npm install; do break; done", ["npm"]),
        ("until pip install x; do sleep 1; done", ["pip"]),
        ("# install deps\npip install x", ["pip"]),
        ("echo a # it's a note\npip install x", ["pip"]),
        ('echo "two\nlines"\npip install x', ["pip"]),
        ('bash -ec "cd . && pip install x"', ["unwired"]),
        ("eval 'npm ci'", ["unwired"]),
        ("timeout 60 npm install", ["unwired"]),
        ("sudo -E pip install x", ["unwired"]),
        ("xargs python3 -m pip install", ["unwired"]),
        ("command -v npm", []),
        ("command -v yarn", []),
        ("apt-get install -y npm", []),
        ("sudo apt-get install -y npm", []),
        ("if npm test; then echo ok; fi", []),
        ('git commit -m "bump npm"', []),
        ('bash -c "npm test"', []),
        ('echo "do" npm ci', []),
        ('xargs -I{} echo "it\'s done"', []),
        ("echo a#b; pip install x", ["pip"]),
        ("echo ${#LIST}; pip install x", ["pip"]),
        ("echo $((1)) #b; pip install x", []),
        ('cat <<<"$X"; pip install x', ["pip"]),
    ],
)
def test_only_commands_that_install_are_install_kinds(run, kinds):
    assert [k for k in map(_install_kind, _commands(run)) if k] == kinds


@pytest.mark.parametrize(
    "run",
    [
        "sudo X=$(date) pip install x",
        'sudo X="$(date)" pip install x',
        "sudo X=$(echo $(date)) pip install x",
        "(sudo X=$(date) pip install x)",
    ],
)
def test_a_substitution_does_not_hide_the_wrapper_before_it(run):
    installs = [words for words in _commands(run) if _install_kind(words)]
    assert [words[0] for words in installs] == ["sudo"], installs
    assert _escapes_stubs(installs[0])


def test_a_word_is_never_split_at_a_brace_or_bang():
    assert _commands("pip install a!=1 ${U:-x}") == [
        ["pip", "install", "a!=1", "${U:-x}"]
    ]


def test_an_unclosed_quote_is_refused_not_skipped():
    with pytest.raises(ValueError):
        _commands('echo "open\npip install x')


def test_yaml_workflows_are_judged(tmp_path):
    (tmp_path / "probe.yaml").write_text(
        "jobs:\n  probe:\n    steps:\n      - run: pip install sample\n",
        encoding="utf-8",
    )
    assert _workflow_steps(tmp_path) == [("probe.yaml", {"run": "pip install sample"})]


@pytest.mark.parametrize(
    "run",
    [
        "if true; then pip install sample; fi",
        "for x in a; do pip install sample; done",
        "! pip install sample",
        "{ pip install sample; }",
        'bash -c "pip install sample"',
        "xargs pip install sample",
        "uv pip install sample",
    ],
)
def test_hidden_installers_are_faults(tmp_path, monkeypatch, run):
    monkeypatch.setattr(
        gate,
        "_workflow_steps",
        lambda *args: [("probe.yaml", {"run": run})],
    )
    judged, faults = _faults(tmp_path, tmp_path)
    assert judged and faults, (judged, faults)


def test_a_workflow_install_runs_from_its_declared_directory(tmp_path, monkeypatch):
    resolved = []
    real_run = subprocess.run

    def record(*args, **kwargs):
        result = real_run(*args, **kwargs)
        resolved.append(result.stdout.strip())
        return result

    monkeypatch.setattr(subprocess, "run", record)
    calls = _run_step(
        tmp_path,
        {
            "working-directory": "src/frontend/astro",
            "run": "command -v npm",
        },
        _SET,
        "nested",
    )
    assert calls == []
    assert resolved == [str(tmp_path / "bin-nested" / "npm")]


def test_quotes_nested_in_a_quoted_substitution_are_refused():
    with pytest.raises(AssertionError, match="split the step"):
        _commands('X="$(cd "$(pwd)" && pip install sample)"')


@pytest.mark.parametrize(
    "run",
    [
        'X="$(case a in a) pip install sample;; esac)"',
        'X="$(echo a # )\npip install sample)"',
        'X="$(echo \\) ; pip install sample)"',
        "X=\"$(echo ')' ; pip install sample)\"",
        'X="$(cat <<E\n)\nE\npip install sample)"',
        'echo "`echo \\`pip install sample\\``"',
        'echo "$(echo `pip install sample`)"',
        'echo "$(echo ${X:-)}; pip install sample)"',
        "echo `pip install sample`",
        'echo "a `pip install sample` b"',
        'echo "\\` `pip install sample`"',
        "sudo X=`date` pip install x",
        "cat <<E\nit's\nE\npip install sample\necho 'x'",
        "cat <<-E\n\tit's\n\tE\npip install sample\necho 'x'",
        "npm test `date`",
    ],
)
def test_a_substitution_the_gate_cannot_read_is_a_fault_with_its_line(tmp_path, run):
    workflow = tmp_path / "probe.yml"
    step = "".join("          %s\n" % line for line in run.split("\n"))
    workflow.write_text(
        "jobs:\n  probe:\n    steps:\n      - run: |\n          echo start\n" + step,
        encoding="utf-8",
    )
    _judged, faults = _faults(tmp_path / "ws", tmp_path)
    assert len(faults) == 1, faults
    # Line 6 of the file: the run block's second line.
    assert faults[0].startswith("probe.yml line 6: "), faults
    assert run.split("\n")[0] in faults[0], faults
    assert "assign it unquoted" in faults[0], faults


def test_an_unreadable_step_that_names_no_installer_is_no_fault(tmp_path):
    (tmp_path / "probe.yml").write_text(
        "jobs:\n  probe:\n    steps:\n"
        "      - run: echo '\\`make verify\\` passed' >> summary\n",
        encoding="utf-8",
    )
    assert _faults(tmp_path / "ws", tmp_path) == (0, [])
