"""
title: Integration — the committed-secrets gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate against committed secrets finds a value planted in a JSON or dotenv file, on disk, in git's index, behind a link or after a byte-order mark. It also catches a secret setting that has a default.

The gate itself, test_committed_secrets_gate.py, ships to projects; its proof stays in
the template (ADR K-0033).
"""

import copy
import json
import os
import random
import shutil
import string
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))
import config_loader  # noqa: E402
import git_tree  # noqa: E402
from test_committed_secrets_gate import (  # noqa: E402
    _LOADER,
    SecretGateError,
    format_finding,
    judge,
    judge_dotenv,
    judge_json,
    policy,
    rule_findings,
    secret_names,
)

import hermetic_git  # noqa: E402

pytestmark = pytest.mark.integration


def findings(root, keys=config_loader.KEYS):
    """Every red under *root*, as judge gives it."""
    return judge(root, keys)[0]


def test_a_secret_row_with_a_default_is_red():
    planted = _planted()
    victim = next(k for k in config_loader.KEYS if k.secret)
    keys = [
        k._replace(default=planted) if k is victim else k for k in config_loader.KEYS
    ]
    reds = rule_findings(policy(_ROOT), keys)
    assert [(f.file, f.key) for f in reds] == [(_LOADER, ".".join(victim.path))], reds
    assert planted not in "\n".join(format_finding(f) for f in reds)


# --- the judges on planted text ----------------------------------------------


def _planted(seed=7):
    """A value built at run time, so no committed literal looks like a key."""
    rng = random.Random(seed)
    return "".join(rng.choice(string.ascii_letters) for _ in range(32))


@pytest.mark.parametrize(
    "line",
    ["KEY=", 'KEY=""', "KEY=''", "export KEY=", "KEY = ", "  KEY=  ", "# KEY=x", ""],
)
def test_only_the_empty_value_is_a_placeholder_green(line):
    assert judge_dotenv(".env", line + "\nOTHER=value\n", {"KEY"}) == []


@pytest.mark.parametrize(
    "line",
    ["KEY=x", 'KEY="x"', "KEY='x'", "KEY=${OTHER}", "KEY=changeme", "export KEY=x"],
)
def test_only_the_empty_value_is_a_placeholder_red(line):
    reds = judge_dotenv(".env", "# head\n" + line + "\n", {"KEY"})
    assert [(f.file, f.line, f.key) for f in reds] == [(".env", 2, "KEY")], reds


@pytest.mark.parametrize(
    "text, line",
    [
        ("\ufeffKEY=x\n", 1),
        ("A=1\n\ufeff KEY=x\n", 2),
        ("A=1\rKEY=x\r", 2),
        ("A=1\r\n\r\nKEY=x\r\n", 3),
    ],
    ids=["bom", "zero-width-space-mid-file", "cr-lines", "crlf-lines"],
)
def test_what_a_dotenv_loader_reads_as_space_or_a_line_break_hides_no_key(text, line):
    """U+FEFF is whitespace to the dotenv loaders, though not to str.strip,
    and a bare CR ends a line for them as LF does."""
    reds = judge_dotenv(".env", text, {"KEY"})
    assert [(f.line, f.key) for f in reds] == [(line, "KEY")], reds


def test_a_planted_json_value_under_a_secret_name_is_red_at_any_depth():
    planted = _planted()
    name = "KEY"
    doc = {"a": {"b": [{"keep": 1, name: planted}]}}
    text = json.dumps(doc, indent=2)
    reds = judge_json("config/x.json", text, {name}, set())
    assert [(f.file, f.key) for f in reds] == [("config/x.json", "a.b.0." + name)]
    lines = text.split("\n")
    assert reds[0].line == 1 + next(
        i for i, ln in enumerate(lines) if ln.lstrip().startswith('"%s"' % name)
    )
    assert planted not in "\n".join(format_finding(f) for f in reds)
    for empty in ("", None):
        doc["a"]["b"][0][name] = empty
        assert judge_json("config/x.json", json.dumps(doc), {name}, set()) == []
    for other in (0, False, {"inner": ""}, ["x"]):
        doc["a"]["b"][0][name] = other
        assert len(judge_json("config/x.json", json.dumps(doc), {name}, set())) == 1
    # The models.credential_env shape: a list holding the name is no value.
    listing = json.dumps({"credential_env": {"adapter": [name]}})
    assert judge_json("config/x.json", listing, {name}, set()) == []
    # A key written twice is judged twice; json.loads would keep only the last.
    twice = '{"%s": "%s", "%s": ""}' % (name, planted, name)
    assert len(judge_json("config/x.json", twice, {name}, set())) == 1
    # A secret row's path is judged in its own file.
    nested = json.dumps({"db": {"password": planted}})
    reds = judge_json("config/project.json", nested, set(), {("db", "password")})
    assert [f.key for f in reds] == ["db.password"], reds
    broken = judge_json("config/x.json", '{"a": ', {name}, set())
    assert [f.key for f in broken] == ["(the file)"], broken


# --- the candidate set, in a repository and outside one ----------------------


def _git(repo, *argv):
    subprocess.run(
        ["git", *argv],
        cwd=str(repo),
        env=hermetic_git.git_env(repo.parent / "gitwork"),
        check=True,
        capture_output=True,
    )


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A committed repository holding keel's config/project.json and
    .env.example and an ignore rule for local env files; the hermetic git
    environment is exported, because git_tree takes its environment from
    child_env, which copies GIT_CONFIG_* from here."""
    work = tmp_path / "gitwork"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    proj = tmp_path / "proj"
    (proj / "config").mkdir(parents=True)
    shutil.copy(str(_ROOT / "config" / "project.json"), str(proj / "config"))
    shutil.copy(str(_ROOT / ".env.example"), str(proj))
    (proj / ".gitignore").write_text(".env\n.env.local\n", encoding="utf-8")
    _git(proj, "init", "-q")
    _git(proj, "add", "-A")
    _git(proj, "commit", "-q", "-m", "init")
    return proj


def _keys_of(found):
    return [(f.file, f.line, f.key.split(".")[-1]) for f in found]


# Two secret variable names from the KEYS rows the gate reads, never typed
# here, so renaming a credential's variable changes the test with it.
_SECRET_NAMES = sorted(secret_names(config_loader.KEYS)[0])
_ONE, _OTHER = _SECRET_NAMES[0], _SECRET_NAMES[-1]


def test_a_planted_dotenv_value_is_red_naming_file_and_key_never_the_value(project):
    assert findings(project) == []
    planted = _planted(11)
    (project / ".env.production").write_text(
        "%s=%s\n" % (_ONE, planted), encoding="utf-8"
    )
    _git(project, "add", "-f", ".env.production")
    found = findings(project)
    assert _keys_of(found) == [(".env.production", 1, _ONE)], found
    text = "\n".join(format_finding(f) for f in found)
    assert planted not in text and ".env.production:1: %s" % _ONE in text


def test_a_server_secret_needs_no_keys_row_to_be_judged(project):
    path = project / "config" / "project.json"
    manifest = json.loads(path.read_text("utf-8"))
    server = {"env": {}, "secret_env": ["API_TOKEN"]}
    manifest["e2e"] = {"server": server}
    path.write_text(json.dumps(manifest), "utf-8")
    assert findings(project) == []
    server["env"]["API_TOKEN"] = _planted(37)
    path.write_text(json.dumps(manifest), "utf-8")
    assert [f.key for f in findings(project)] == ["e2e.server.env.API_TOKEN"]
    server["env"].clear()
    path.write_text(json.dumps(manifest), "utf-8")
    with open(str(project / ".env.example"), "a", encoding="utf-8") as fh:
        fh.write("API_TOKEN=%s\n" % _planted(31))
    assert [(f.file, f.key) for f in findings(project)] == [
        (".env.example", "API_TOKEN")
    ]
    rules = dict(policy(project), allowlist=["API_TOKEN"])
    reds = rule_findings(rules, config_loader.KEYS)
    assert "child_env.names API_TOKEN" in [f.key for f in reds]


def test_an_ignored_file_is_not_judged_and_a_force_added_one_is(project):
    planted = _planted(13)
    (project / ".env").write_text("%s=%s\n" % (_OTHER, planted), encoding="utf-8")
    assert findings(project) == []
    _git(project, "add", "-f", ".env")
    assert _keys_of(findings(project)) == [(".env", 1, _OTHER)]
    (project / ".env.prod").write_text("%s=%s\n" % (_ONE, planted), encoding="utf-8")
    assert (".env.prod", 1, _ONE) in _keys_of(findings(project))


def test_the_index_copy_is_judged_when_the_work_tree_is_blanked(project):
    """A value staged, or committed, and then blanked on disk is still what
    the next commit, or HEAD, carries."""
    planted = _planted(17)
    env_file = project / ".env.production"
    env_file.write_text("%s=%s\n" % (_ONE, planted), encoding="utf-8")
    _git(project, "add", "-f", ".env.production")
    env_file.write_text("%s=\n" % _ONE, encoding="utf-8")
    assert _keys_of(findings(project)) == [(".env.production", 1, _ONE)]
    env_file.unlink()
    assert _keys_of(findings(project)) == [(".env.production", 1, _ONE)]
    _git(project, "rm", "-q", "--cached", ".env.production")
    assert findings(project) == []


def test_a_byte_order_mark_hides_no_value_on_disk_or_in_the_index(project):
    """Windows editors start a file with U+FEFF, which dotenv loaders skip as
    whitespace; the first key after it is still that key, and a JSON file
    that starts with one is judged, not merely refused."""
    planted = _planted(23)
    env_file = project / ".env.production"
    env_file.write_bytes(
        b"\xef\xbb\xbf" + ("%s=%s\n" % (_ONE, planted)).encode("utf-8")
    )
    _git(project, "add", "-f", ".env.production")
    assert _keys_of(findings(project)) == [(".env.production", 1, _ONE)]
    env_file.unlink()
    assert _keys_of(findings(project)) == [(".env.production", 1, _ONE)]
    _git(project, "rm", "-q", "--cached", ".env.production")
    (project / "local.json").write_bytes(
        b"\xef\xbb\xbf" + json.dumps({_ONE: planted}).encode("utf-8")
    )
    assert _keys_of(findings(project)) == [("local.json", 1, _ONE)]


def test_a_committed_symlink_is_judged_through_its_target_only(project):
    """git stores a symlink as its target's path, which is no file's text: the
    link is not judged, and the file it names is, under its own path."""
    os.symlink(os.path.join("config", "project.json"), str(project / "alias.json"))
    os.symlink(".env.example", str(project / ".env.alias"))
    _git(project, "add", "-A")
    _git(project, "commit", "-q", "-m", "links")
    assert findings(project) == []
    judged = judge(project)[1]
    assert "alias.json" in judged["json"] and "config/project.json" in judged["json"]
    # The target still carries its own value, under its own path.
    planted = _planted(29)
    with open(str(project / ".env.example"), "a", encoding="utf-8") as fh:
        fh.write("%s=%s\n" % (_ONE, planted))
    assert [f.file for f in findings(project)] == [".env.example"]


def test_judging_nothing_is_a_failure(project):
    no_secret = [k._replace(secret=False) for k in config_loader.KEYS]
    with pytest.raises(SecretGateError, match="zero secret names"):
        judge(project, no_secret)
    for rel in (".env.example", "config/project.json"):
        _git(project, "rm", "-q", "--cached", rel)
    (project / ".gitignore").write_text(".env.example\nconfig/\n", encoding="utf-8")
    with pytest.raises(SecretGateError, match="zero files judged"):
        judge(project)


def test_outside_a_repository_the_walk_is_judged(project, tmp_path):
    lone = tmp_path / "lone"
    lone.mkdir()
    shutil.copytree(str(project / "config"), str(lone / "config"))
    planted = _planted(19)
    (lone / ".gitignore").write_text(".env.local\n", encoding="utf-8")
    (lone / ".env.local").write_text("%s=%s\n" % (_ONE, planted), encoding="utf-8")
    with pytest.raises(git_tree.NoGitError):
        git_tree.candidate_files(str(lone))
    assert _keys_of(findings(lone)) == [(".env.local", 1, _ONE)]
    # A repository git cannot read is unknown, never "no repository".
    (project / ".git" / "HEAD").write_text("garbage\n", encoding="utf-8")
    with pytest.raises(git_tree.GitFailedError):
        findings(project)


def test_a_policy_with_no_pattern_is_refused(project):
    manifest = json.loads((project / "config" / "project.json").read_text("utf-8"))
    broken = copy.deepcopy(manifest)
    broken["secrets"]["dotenv_files"] = []
    (project / "config" / "project.json").write_text(json.dumps(broken), "utf-8")
    with pytest.raises(SecretGateError, match="secrets.dotenv_files"):
        judge(project)


@pytest.mark.parametrize(
    "field, value", [("names", None), ("names", []), ("credential_env", None)]
)
def test_missing_or_empty_secret_policy_inputs_are_refused(tmp_path, field, value):
    manifest = config_loader.read(str(_ROOT))
    parent = manifest["child_env" if field == "names" else "models"]
    if value is None:
        parent.pop(field)
    else:
        parent[field] = value
    (tmp_path / "config").mkdir()
    (tmp_path / config_loader.CONFIG_FILE).write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    with pytest.raises(SecretGateError, match=field):
        policy(tmp_path)
