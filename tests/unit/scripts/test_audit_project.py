"""
title: Unit — audit_project (another project judged by this template's gates)
kind: tests
layer: n/a
summary: scripts/audit_project.py pinned against a small fake template (a git history of a base and a newer commit, or uncommitted edits) and a keel-shaped DEST in a scratch directory. It refuses, exit 2 and naming each missing item, whatever is not a keel project; with a base it judges the tree a real `copier update` leaves on a scratch copy of DEST: an error the update brings a fix for is resolved, an error the update leaves is owed even in a file the project never edited, a key the update brings is judged with the file that uses it, and a file copier would conflict on is reported in the conflict group and its findings not judged, while the rest of the tree is judged with every independent combination of hunk choices, including mixed choices within and across files, never beside DEST's pre-update bytes: a cross-file finding every combination has is owed, one only some have is not judged and carries present/absent hunk-choice examples (`resolve_conflict` keeps one side of each hunk, the diff3 base dropped, and refuses markers copier does not write); an update copier would refuse (DEST outside git, or uncommitted changes, each named) is an `update-refused` config warning with no exit change; `classify` names what the update did to each config key (arrives, updates, merges, removed-upstream; a list is one value; inputs never mutated); without a base nothing is predicted and DEST is judged as it stands; a failed prediction emits an explicitly partial report of earlier evidence with the failed step, no owed or resolved verdict, exit 2 and the scratch path masked, unless it is an `after` migration refusing over files the update itself leaves conflicted, which the real update will do too: that is named under not checked with its rerun, the tree copier leaves is judged, and when the refused migration is the restamp or one before it the freshness and restamp groups name `make restamp-docs` instead of claiming the update rewrites the stamps, while a refusal naming a file the update did not conflict is still exit 2; an edited file the update carries to a new name is an `info`, its conflict one in the conflict group; a symlink leaving DEST is never written through; the scratch tree is removed on every path. The update's base config is rendered in memory from the template's twin with DEST's answers and copier.yml's derived defaults; findings are grouped A..Z then conflict, config, freshness, restamp, retired and drift, sorted, and the --json output is canonical and byte-identical across runs; an unreadable file has unknown origin, and malformed or wrongly typed answers are a refusal, not a traceback; a not-checked section is always present; and DEST's code, Makefile, git hooks and the commands its git config names (fsmonitor, a clean filter) are never run and its files never written. Excluded from generated projects with the doer.
"""

import copy
import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import audit_project as ap  # noqa: E402

import hermetic_git  # noqa: E402
import optional_deps  # noqa: E402
import script_copy  # noqa: E402

# The audit predicts the update by running copier itself (`python -m copier` in
# this interpreter), and `_generated` renders a DEST with it: without copier every
# prediction test fails for a reason that is not the audit's. Routed through
# optional_deps so CI, which declares the template surface, fails on a missing
# copier instead of skipping (test_copier_generator_contract.py pins this).
copier = optional_deps.importorskip("copier", extra="template")

pytestmark = pytest.mark.unit


def _judged(afters, choices=None, stderr=""):
    judged = ap._Judged(stderr)
    for index, found in enumerate(afters):
        judged.add(found, choices[index] if choices else {})
    return judged


@pytest.mark.parametrize(
    "before,after",
    [
        (
            "docs/plan.md:12: CMP-1.S1 is also declared at line 8",
            "docs/plan.md:14: CMP-1.S1 is also declared at line 10",
        ),
        (
            "docs/plan.md:12: the heading at line 8 scoping this Slice table names 2 campaigns",
            "docs/plan.md:14: the heading at line 10 scoping this Slice table names 2 campaigns",
        ),
        (
            "a.md:2: CMP-1.S1 sits under CMP-2 (line 1)",
            "a.md:4: CMP-1.S1 sits under CMP-2 (line 3)",
        ),
        (
            "Makefile:2: two recipes (first at Makefile:1)",
            "Makefile:4: two recipes (first at Makefile:3)",
        ),
        (
            "a.md:2: CMP-1 is also declared at docs/other.md:8; once only",
            "a.md:4: CMP-1 is also declared at docs/other.md:10; once only",
        ),
        ("line 2: invalid declaration", "line 4: invalid declaration"),
        (
            "a.py:2: SyntaxError at line 3: invalid syntax",
            "a.py:4: SyntaxError at line 5: invalid syntax",
        ),
        (
            "target: [read] at Makefile:2 and [tree] at rules/build.mk:3 -- once only",
            "target: [read] at Makefile:4 and [tree] at rules/build.mk:5 -- once only",
        ),
        ("a.py:2: see scripts/check.py:3", "a.py:4: see scripts/check.py:5"),
    ],
)
def test_finding_key_discounts_only_locations(before: str, after: str) -> None:
    assert ap._finding_key(("Z", "error", before)) == ap._finding_key(
        ("Z", "error", after)
    )


@pytest.mark.parametrize(
    "before,after",
    [
        (
            "holds 2 merge-conflict marker line(s)",
            "holds 3 merge-conflict marker line(s)",
        ),
        (
            "the heading at line 8 names 2 campaigns",
            "the heading at line 10 names 3 campaigns",
        ),
        ("limit 16", "limit 32"),
        ("version 3.11", "version 3.14"),
        ("version:3", "version:4"),
        ("section 8", "section 10"),
        ("CMP-1.S1 is also declared at line 8", "CMP-1.S2 is also declared at line 10"),
        ("K-0011", "K-0012"),
        ("a.md:8", "b.md:10"),
        ("at line 3.11", "at line 3.14"),
        ("at line 8th", "at line 10th"),
        ("deadline 8", "deadline 10"),
    ],
)
def test_finding_key_preserves_nonlocation_numbers(before: str, after: str) -> None:
    assert ap._finding_key(
        ("Z", "error", "docs/plan.md:12: " + before)
    ) != ap._finding_key(("Z", "error", "docs/plan.md:14: " + after))


@pytest.mark.parametrize("status", [0, 7])
def test_child_output_replaces_invalid_utf8(tmp_path: Path, status: int) -> None:
    argv = [
        sys.executable,
        "-c",
        "import os; os.write(1, b'out\\xff'); os.write(2, b'err\\xff'); raise SystemExit("
        + str(status)
        + ")",
    ]
    proc = ap._run_child(argv, str(tmp_path), {})
    assert (proc.returncode, proc.stdout, proc.stderr) == (
        status,
        "out\ufffd",
        "err\ufffd",
    )
    if status:
        with pytest.raises(ap.AuditError, match="exit 7.*err\ufffd"):
            ap._child(argv, str(tmp_path), {}, str(tmp_path), "child")
    else:
        assert ap._child(argv, str(tmp_path), {}, str(tmp_path), "child") == "out\ufffd"


@pytest.mark.parametrize(
    "binary,nul_paths", [(False, False), (False, True), (True, False), (True, True)]
)
def test_git_output_replaces_invalid_utf8(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, binary: bool, nul_paths: bool
) -> None:
    monkeypatch.setattr(
        ap.review_docs,
        "git_argv",
        lambda *args: [
            sys.executable,
            "-c",
            "import os; os.write(1, b'out\\xff'); os.write(2, b'err\\xff')",
        ],
    )
    status, out, err = ap._git(
        str(tmp_path), *(["-z"] if nul_paths else []), binary=binary
    )
    expected = (
        b"out\xff" if binary else os.fsdecode(b"out\xff") if nul_paths else "out\ufffd"
    )
    assert (status, out, err) == (0, expected, "err\ufffd")


@pytest.mark.parametrize("reader_kind", ["worktree", "git"])
@pytest.mark.parametrize(
    "rel", ["copier.yml", "config/project.json.jinja", "config/project.json"]
)
def test_reader_utf8_refusal_names_file_and_repair(template, reader_kind, rel):
    (template / rel).write_bytes(b"private-input@invalid\xff")
    if rel == "config/project.json":
        (template / "config/project.json.jinja").unlink()
    if reader_kind == "git":
        _commit_dest(template)
        reader = ap.git_reader("HEAD")
    else:
        reader = ap.worktree_reader(str(template))
    with pytest.raises(ap.AuditError) as caught:
        ap.render_configs(reader, {})
    message = str(caught.value)
    assert rel in message
    assert "UTF-8" in message and "repair" in message
    assert "private-input" not in message
    assert "\\xff" not in message


@pytest.mark.parametrize(
    "files,named",
    [
        ({"copier.yml": "x: " + "[" * 2000 + "0" + "]" * 2000}, "copier.yml"),
        (
            {
                "copier.yml": "{}",
                "config/project.json": "[" * (ap.config_loader.JSON_MAX_DEPTH + 1)
                + "0"
                + "]" * (ap.config_loader.JSON_MAX_DEPTH + 1),
            },
            "config/project.json",
        ),
        (
            {
                "copier.yml": "x:\n  type: yaml\n  default: '"
                + "[" * 2000
                + "0"
                + "]" * 2000
                + "'"
            },
            "copier.yml",
        ),
        ({"copier.yml": "x:\n  type: int\n  default: secret@invalid"}, "copier.yml"),
    ],
)
def test_render_decode_refusal_names_file_and_repair(files, named):
    with pytest.raises(ap.AuditError) as caught:
        ap.render_configs(files.get, {})
    message = str(caught.value)
    assert named in message
    assert "repair" in message
    assert "secret@invalid" not in message


@pytest.mark.parametrize("rel", [ap.ANSWERS, ap.MANIFEST])
def test_dest_decode_refusal_names_file_and_repair(tmp_path, rel):
    import yaml

    (tmp_path / "config").mkdir()
    (tmp_path / ap.ANSWERS).write_text(
        "_src_path: template\n_commit: sha\n", encoding="utf-8"
    )
    (tmp_path / ap.MANIFEST).write_text("{}", encoding="utf-8")
    depth = ap.config_loader.JSON_MAX_DEPTH + 1 if rel == ap.MANIFEST else 2000
    (tmp_path / rel).write_text("[" * depth + "0" + "]" * depth, encoding="utf-8")
    with pytest.raises(ap._Refusal) as caught:
        ap._load_dest(str(tmp_path), yaml)
    assert rel in str(caught.value)
    assert "repair" in str(caught.value)


def test_migration_decode_refusal_names_file_and_repair(tmp_path):
    import yaml

    (tmp_path / "copier.yml").write_text(
        "[" * 2000 + "0" + "]" * 2000, encoding="utf-8"
    )
    with pytest.raises(ap.AuditError, match=r"copier.yml.*repair"):
        ap.migration_jobs(str(tmp_path), yaml)


def test_config_decode_refusal_names_file_and_repair(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / ap.MANIFEST).write_text(
        "[" * (ap.config_loader.JSON_MAX_DEPTH + 1)
        + "0"
        + "]" * (ap.config_loader.JSON_MAX_DEPTH + 1),
        encoding="utf-8",
    )
    with pytest.raises(ap.AuditError, match=r"config/project.json.*repair"):
        ap._read_dest_json(str(tmp_path), ap.MANIFEST)


@pytest.mark.parametrize("text", ["[", "[1]", "[" * 2000 + "0" + "]" * 2000])
def test_copied_answers_decode_refusal_names_file_and_repair(
    tmp_path, monkeypatch, text
):
    import datetime

    import yaml

    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / ap.ANSWERS).write_text(text, encoding="utf-8")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(ap, "_dest_paths", lambda root: [ap.ANSWERS])
    monkeypatch.setattr(
        ap.template_snapshot,
        "snapshot_working_tree",
        lambda *args, **kwargs: (str(tmp_path), []),
    )
    with pytest.raises(ap.AuditError, match=r"copier-answers.yml.*repair"):
        ap.predict(str(dest), yaml, str(scratch), datetime.date(2026, 11, 8), [])


TODAY = "2026-09-02"
# Every check letter, read from check_structure.py's own definitions rather than
# from the audit's LETTERS, so a letter the audit forgot to run shows as a
# difference instead of agreeing with itself; and rather than a hand-kept range,
# which went stale with each new letter.
_CHECK_LETTERS = sorted(
    re.findall(
        r"^def check_([A-Z])\b",
        (_ROOT / "scripts" / "check_structure.py").read_text(encoding="utf-8"),
        re.MULTILINE,
    )
)
_FM = (
    "---\nschema: keel-doc/1\ntitle: %s\nkind: %s\nlayer: n/a\nstatus: stable\nsummary: s\nid: %s\n"
    "created: 2026-01-01\nupdated: 2026-01-01\nvisibility: internal\n"
    "canonical: true\nowner: me\n---\n\n# t\n"
)
_POLICY = {
    "unattended_vars": ["CI", "RALPH"],
    "gate_runner_var": "RALPH",
    "gate_effects": ["local", "read"],
    "write_shapes": [],
    "area_dir": None,
    "effect_proof_skip": {},
    "effect_proof_kept_dirs": {"XDG_CONFIG_HOME": ".config"},
    "write_shape_exempt": {},
    "empty_test_selections": {},
    "gate_vars": ["PY"],
}
_GUARD = (
    "override WRITE_GUARD = $(if $(findstring i,$(firstword -$(MAKEFLAGS))),"
    "$(error refusing $@: make ignores recipe errors))"
    '@if [ -n "$(CI)$(RALPH)" ]; then echo "refusing $@" >&2; '
    "exit 1; fi\n"
)
_COPIER_YML = """\
_exclude:
  - "copier.yml"
  - ".git"
project_name:
  type: str
  default: "my_project"
project_slug:
  type: str
  when: false
  default: "{{ project_name | lower | replace(' ', '_') }}"
profiles:
  type: str
  multiselect: true
  choices: [ai]
  default: []
"""
_TWIN_FORMAT = """\
{
  "name": "{{ project_slug }}",
  "structure": {"extra_toplevel": []},
  "make_targets": %s,
  "practices": {"profiles": {"ai": {{ "true" if "ai" in profiles else "false" }}}}
}
"""


def _twin(**policy):
    """The fake manifest twin, `make_targets` being _POLICY updated by *policy*
    and rendered on one line, so a template edit to it is a one-line edit."""
    return _TWIN_FORMAT % json.dumps(dict(_POLICY, **policy))


_TWIN = _twin()
_MAKEFILE = _GUARD + "a: ## [local] A\n\t@true\n"


def _git(cwd, *argv):
    proc = subprocess.run(
        ["git"] + list(argv),
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        env=dict(
            os.environ,
            GIT_AUTHOR_DATE="2026-01-01T12:00:00+0000",
            GIT_COMMITTER_DATE="2026-01-01T12:00:00+0000",
        ),
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def _label(root: Path, name: str) -> None:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    slug = name.replace("/", "-")
    kind = "doc\nform: index" if name == "docs" else "readme"
    (d / "README.md").write_text(_FM % (name, kind, slug + "-readme"))
    (d / "AGENTS.md").write_text(_FM % (name, "rules", slug + "-rules"))
    (d / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")


@pytest.fixture(autouse=True)
def _hermetic(tmp_path, monkeypatch):
    """A hermetic git for the doer's own calls, today pinned, and the
    check_structure module state restored after each in-process audit."""
    work = tmp_path / "gitwork"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    cs = ap.check_structure
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))
    # The audit's scratch tree lives under tempfile's directory: one per test,
    # so a test can prove it is empty afterwards.
    systmp = tmp_path / "systmp"
    systmp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(systmp))


@pytest.fixture()
def template(tmp_path, monkeypatch):
    """An unborn template repository: copier.yml and one config twin. The doer's
    checks stay this checkout's; only where the update's config comes from moves."""
    root = tmp_path / "template"
    (root / "config").mkdir(parents=True)
    (root / "copier.yml").write_text(_COPIER_YML, encoding="utf-8")
    (root / "config" / "project.json.jinja").write_text(_TWIN, encoding="utf-8")
    (root / "config" / "project.json").write_text("{}", encoding="utf-8")
    _git(root, "init", "-q")
    monkeypatch.setattr(ap, "TEMPLATE", str(root))
    return root


def _dest(
    tmp_path: Path,
    template: Path,
    manifest: dict[str, Any] | None = None,
    commit: str = "0000000",
    name: str = "dest",
) -> Path:
    """A keel-shaped DEST: answers naming the fake template, a labelled tree and
    its own config/project.json (default: the name only)."""
    dest = tmp_path / name
    for name in ("src", "tests", "docs", "config"):
        _label(dest, name)
    (dest / ".copier-answers.yml").write_text(
        "_commit: '%s'\n_src_path: %s\nprofiles: []\nproject_name: Demo\n"
        % (commit, template),
        encoding="utf-8",
    )
    (dest / "config" / "project.json").write_text(
        json.dumps({"name": "demo"} if manifest is None else manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    return dest


def _plant_b_and_w(dest):
    (dest / "zzz").mkdir()
    (dest / "zzz" / "data.txt").write_text("x\n")
    (dest / "Makefile").write_text(_GUARD + "planted: ## Does a thing\n\t@true\n")


def _commit_dest(dest):
    _git(dest, "init", "-q")
    _git(dest, "add", "-A")
    _git(dest, "commit", "-q", "-m", "generated")


def _template_commits(template, base_files, theirs_files, *, commit_theirs=True):
    """The fake template's history: *base_files* written and committed (the
    commit a project is generated from), then *theirs_files* written over it,
    as a second commit or, with *commit_theirs* False, left as uncommitted
    edits -- the two states of a checkout the audit snapshots. Returns the base
    sha."""
    for rel, text in base_files.items():
        path = template / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _commit_dest(template)
    sha = _git(template, "rev-parse", "HEAD").strip()
    for rel, text in theirs_files.items():
        path = template / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if theirs_files and commit_theirs:
        _git(template, "add", "-A")
        _git(template, "commit", "-q", "-m", "theirs")
    return sha


def _generated(tmp_path, template, sha, name="dest"):
    """A DEST as copier generates it from the fake template at *sha*: the
    labelled tree and answers of `_dest`, with every template file rendered
    over it by copier itself, so its bytes are what the update's base renders."""
    dest = _dest(tmp_path, template, commit=sha, name=name)
    proc = subprocess.run(
        [sys.executable, "-m", "copier", "copy", "--quiet", "--defaults"]
        + ["--overwrite", "--vcs-ref", sha, "--data", "project_name=Demo"]
        + [str(template), str(dest)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        env=dict(os.environ),
    )
    assert proc.returncode == 0, proc.stderr
    return dest


def _errors(report, group):
    return [f for f in report["groups"][group] if f["tier"] == "error"]


@pytest.mark.parametrize("behind", [0, 1, 3])
def test_drift_records_commit_and_counts_template_history(tmp_path, template, behind):
    import datetime

    sha = _template_commits(template, {}, {})
    for n in range(behind):
        (template / "history.txt").write_text(str(n), encoding="utf-8")
        _commit_dest(template)
    dest = _dest(tmp_path, template, commit=sha)
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    revision = next(f for f in report["groups"]["drift"] if f["kind"] == "revision")
    assert revision["commit"] == sha
    assert revision["behind"] == behind
    assert "drift" in ap.render_text(report)


def test_drift_unknown_commit_is_unknown_not_zero(tmp_path, template):
    import datetime

    dest = _dest(tmp_path, template, commit="unresolvable")
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    revision = next(f for f in report["groups"]["drift"] if f["kind"] == "revision")
    assert revision["commit"] == "unresolvable"
    assert revision["behind"] is None
    assert "unknown" in revision["message"]


@pytest.mark.parametrize("present", [False, True])
def test_drift_compares_rendered_settings_and_only_reports_absent_keys(
    tmp_path, template, present
):
    import datetime

    (template / "pyproject.toml.jinja").write_text(
        "[tool.pytest.ini_options]\n"
        'tmp_path_retention_policy = "failed"\n'
        "tmp_path_retention_count = 3\n"
        '{% if project_name == "Demo" %}future_setting = true\n{% endif %}'
        "[tool.other]\nignored = true\n",
        encoding="utf-8",
    )
    dest = _dest(tmp_path, template)
    (dest / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\ntmp_path_retention_count = 9\n"
        + ('tmp_path_retention_policy = "all"\n' if present else ""),
        encoding="utf-8",
    )
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    missing = [f for f in report["groups"]["drift"] if f["kind"] == "missing-setting"]
    assert [f["key"] for f in missing] == [
        "tool.pytest.ini_options.future_setting",
    ] + ([] if present else ["tool.pytest.ini_options.tmp_path_retention_policy"])
    assert all(
        f["tier"] == "warning" and f["file"] == "pyproject.toml" for f in missing
    )
    assert report["exit"] == 0
    assert ap.render_json(report) == ap.render_json(
        ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    )


def test_drift_tables_are_configurable_and_missing_file_lists_all_settings(
    tmp_path, template
):
    import datetime

    (template / "config" / "project.json").write_text(
        json.dumps({"audit_project": {"settings_tables": ["tool.build"]}}),
        encoding="utf-8",
    )
    (template / "pyproject.toml").write_text(
        "[tool.build]\nz = 1\na = 2\n[tool.pytest.ini_options]\nignored = 3\n",
        encoding="utf-8",
    )
    dest = _dest(tmp_path, template)
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    missing = [f for f in report["groups"]["drift"] if f["kind"] == "missing-setting"]
    assert [f["key"] for f in missing] == ["tool.build.a", "tool.build.z"]


@pytest.mark.parametrize(
    "tables", [[], [""], ["tool..build"], "tool.pytest.ini_options"]
)
def test_drift_zero_or_invalid_tables_fail_loudly(tmp_path, template, tables, capsys):
    (template / "config" / "project.json").write_text(
        json.dumps({"audit_project": {"settings_tables": tables}}), encoding="utf-8"
    )
    dest = _dest(tmp_path, template)
    code, _out, err = _run([str(dest), "--today", TODAY], capsys)
    assert code == ap.exit_codes.ExitCode.CONFIG
    assert "audit_project.settings_tables" in err


def test_drift_preserves_quoted_key_components(tmp_path, template):
    (template / "config" / "project.json").write_text(
        json.dumps({"audit_project": {"settings_tables": ['tool."build.options"']}}),
        encoding="utf-8",
    )
    (template / "pyproject.toml").write_text(
        '[tool."build.options"]\n"a.b" = 1\na.b = 2\n'
        "[tool.build.options]\nignored = 3\n",
        encoding="utf-8",
    )
    dest = _dest(tmp_path, template)
    (dest / "pyproject.toml").write_text(
        '[tool."build.options"]\n"a.b" = 9\n', encoding="utf-8"
    )
    missing = [
        f
        for f in ap._drift(str(dest), {"_commit": "unknown"}, None)
        if f["kind"] == "missing-setting"
    ]
    assert [f["key"] for f in missing] == ['tool."build.options".a.b']


def _scratch_left(tmp_path: Path) -> list[str]:
    """What the audit left under tempfile's directory (the `_hermetic` one)."""
    return sorted(os.listdir(str(tmp_path / "systmp")))


def _snapshot(root):
    """Every path under *root* with its bytes (or link target), mode and, for a
    regular file, mtime."""
    state = {}
    for dirpath, dirnames, filenames in os.walk(str(root)):
        dirnames.sort()
        for name in sorted(dirnames + filenames):
            full = os.path.join(dirpath, name)
            st = os.lstat(full)
            if os.path.islink(full):
                body = ("link", os.readlink(full))
            elif os.path.isfile(full):
                with open(full, "rb") as fh:
                    body = ("file", fh.read())
            else:
                body = ("dir", None)
            # A directory's mtime is not compared: on a scratch root over NFS
            # it moved between two snapshots with no write by the audit (a
            # measured flake); the sorted listing already shows an entry added
            # or removed, and a file's mtime still shows a rewrite.
            mtime = st.st_mtime_ns if body[0] == "file" else None
            state[os.path.relpath(full, str(root))] = (body, st.st_mode, mtime)
    return state


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[Any, str, str]:
    code = ap.main(argv)
    out = capsys.readouterr()
    return code, out.out, out.err


# --- CLI ------------------------------------------------------------------------


def test_help_exits_zero_and_names_dest(capsys):
    with pytest.raises(SystemExit) as exc:
        ap.main(["--help"])
    assert exc.value.code == 0
    text = capsys.readouterr().out
    assert "DEST" in text and "--json" in text
    assert "DEST is never written" in text and "scratch copy" in text


# --- refusal: what is not a keel project ----------------------------------------


def _missing(dest):
    return dest / "absent"


def _a_file(dest):
    path = dest / "a_file"
    path.write_text("x\n")
    return path


def _no_answers(dest):
    (dest / ".copier-answers.yml").unlink()
    return dest


def _answers(text):
    def setup(dest):
        (dest / ".copier-answers.yml").write_text(text, encoding="utf-8")
        return dest

    return setup


def _manifest(text):
    def setup(dest):
        path = dest / "config" / "project.json"
        if text is None:
            path.unlink()
        else:
            path.write_text(text, encoding="utf-8")
        return dest

    return setup


@pytest.mark.parametrize(
    "setup, named",
    [
        (_missing, "not a directory"),
        (_a_file, "not a directory"),
        ("template", "is the template"),
        (_no_answers, ".copier-answers.yml"),
        (_answers("_commit: abc\nproject_name: x\n"), "_src_path"),
        (_answers("_commit: ''\n_src_path: /somewhere\n"), "_commit"),
        (_answers("- a list\n"), ".copier-answers.yml"),
        (_manifest(None), "config/project.json"),
        (_manifest("{not json"), "config/project.json"),
        (_manifest("[1, 2]"), "config/project.json"),
        (_answers("_commit: abc\n_src_path: /x\nproject_name: x\n1: y\n"), "key 1"),
        (
            _answers("_commit: abc\n_src_path: /x\nproject_name: x\nprofiles: null\n"),
            "cannot render",
        ),
    ],
    ids=[
        "missing",
        "a-file",
        "the-template",
        "no-answers",
        "no-src-path",
        "empty-commit",
        "answers-not-a-mapping",
        "no-manifest",
        "manifest-invalid",
        "manifest-a-list",
        "answer-key-not-a-string",
        "answer-of-the-wrong-type",
    ],
)
def test_refuses_what_is_not_a_keel_project(tmp_path, template, capsys, setup, named):
    dest = _dest(tmp_path, template)
    target = template if setup == "template" else setup(dest)
    before = _snapshot(tmp_path / "dest")
    code, out, err = _run([str(target)], capsys)
    assert code == 2
    assert named in err, err
    assert out == ""
    assert _snapshot(tmp_path / "dest") == before


def test_a_refusal_names_every_missing_item_at_once(tmp_path, template, capsys):
    dest = _dest(tmp_path, template)
    (dest / ".copier-answers.yml").write_text("project_name: x\n", encoding="utf-8")
    (dest / "config" / "project.json").unlink()
    code, _out, err = _run([str(dest)], capsys)
    assert code == 2
    for item in ("_src_path", "_commit", "config/project.json"):
        assert item in err, err


# --- the update's config: a key-level 3-way merge --------------------------------


def _kinds(changes):
    return {c["key"]: c["kind"] for c in changes}


@pytest.mark.parametrize("before,after", [(False, 0), (1, 1.0)])
@pytest.mark.parametrize("wrap", [lambda x: x, lambda x: [x], lambda x: [{"x": x}]])
def test_classify_preserves_json_value_types(before, after, wrap):
    ours, predicted = {"value": wrap(before)}, {"value": wrap(after)}
    changes = ap.classify(ours, ours, predicted)
    assert _kinds(changes) == {"value": "updates"}
    assert _kinds(ap.classify(predicted, ours, predicted)) == {"value": "updates"}
    assert _kinds(ap.classify({"value": "other"}, ours, predicted)) == {
        "value": "merges"
    }
    assert _kinds(ap.classify(ours, predicted, {"value": "other"})) == {
        "value": "merges"
    }
    assert _kinds(ap.classify(ours, {"value": "other"}, predicted)) == {
        "value": "merges"
    }


@pytest.mark.parametrize("plain", [b'{"project": true}', b'{"template": true}'])
def test_retired_prefers_rendered_twin_over_plain_file(tmp_path, monkeypatch, plain):
    monkeypatch.setattr(ap, "_dest_paths", lambda root: ["config/project.json"])
    monkeypatch.setattr(ap, "_dest_bytes", lambda *args: b'{"project": true}')
    monkeypatch.setattr(ap, "_blob", lambda *args: plain)
    tree = {"config/project.json": "blob", "config/project.json.jinja": "blob"}
    findings = ap._retired(str(tmp_path), "base", tree, str(tmp_path))
    assert len(findings) == 1
    assert findings[0]["tier"] == "warning"
    assert "template renders" in findings[0]["message"]


@pytest.mark.parametrize("base", [{}, None])
@pytest.mark.parametrize("nested", [False, True])
def test_config_without_a_base_value_is_an_update(base, nested):
    ours, predicted = {"k": 1}, {"k": 2}
    if nested:
        ours, predicted = {"object": ours}, {"object": predicted}
    changes = ap._config_changes("config.json", base, ours, predicted)
    assert len(changes) == 1
    assert changes[0]["kind"] == "updates"
    assert "will change" in changes[0]["message"]


@pytest.mark.parametrize("base", [None, {}])
def test_prediction_reads_a_file_absent_at_a_known_base_as_empty(
    tmp_path, monkeypatch, base
):
    monkeypatch.setattr(ap, "git_reader", lambda sha: None)
    monkeypatch.setattr(ap, "render_configs", lambda *a: ({"config.json": base}, []))
    monkeypatch.setattr(ap, "update_refusal", lambda dest: None)
    monkeypatch.setattr(ap, "_read_dest_json", lambda *a: {"k": 1, "own": True})
    monkeypatch.setattr(
        ap.tempfile, "TemporaryDirectory", lambda **kw: nullcontext(str(tmp_path))
    )
    uncopied = frozenset(["left-out"])
    monkeypatch.setattr(
        ap,
        "predict",
        lambda *a: ap.Prediction(
            str(tmp_path),
            [],
            _judged([[]]),
            [],
            {"config.json": {"k": 2}},
            None,
            uncopied=uncopied,
        ),
    )
    not_checked = []

    def retired(*args):
        assert args[6] is not_checked
        assert args[7] is uncopied
        return []

    monkeypatch.setattr(ap, "_retired", retired)
    groups = {name: [] for name in ap.GROUPS}
    assert (
        ap._judged_after_update(
            str(tmp_path),
            None,
            {},
            "base",
            {},
            {},
            datetime.date.fromisoformat(TODAY),
            groups,
            not_checked,
        )
        == []
    )
    assert {row["key"]: row["kind"] for row in groups["config"]} == {
        "k": "updates",
        "own": "removed-upstream",
    }


def test_no_base_reports_no_removal(tmp_path, monkeypatch):
    monkeypatch.setattr(ap.check_structure, "run_checks", lambda *a, **kw: [])
    monkeypatch.setattr(ap, "_read_dest_json", lambda *a: {"k": 1, "own": True})
    groups = {name: [] for name in ap.GROUPS}
    ap._judged_as_it_stands(
        str(tmp_path), {}, {"config.json": {"k": 2}}, "0000000", groups, []
    )
    assert {row["key"]: row["kind"] for row in groups["config"]} == {"k": "updates"}


def test_retired_unreadable_input_is_not_judged(tmp_path, monkeypatch):
    monkeypatch.setattr(ap, "_dest_paths", lambda dest: ["unreadable.md"])

    def unreadable(dest, rel):
        raise PermissionError("invented read failure")

    monkeypatch.setattr(ap, "_dest_bytes", unreadable)
    assert (
        ap._retired(str(tmp_path), "base", {"unreadable.md": "blob"}, str(tmp_path))
        == []
    )
    not_checked = []
    assert (
        ap._retired(
            str(tmp_path),
            "base",
            {"unreadable.md": "blob"},
            str(tmp_path),
            not_checked=not_checked,
        )
        == []
    )
    assert not_checked[0]["item"] == "unreadable.md"
    assert "unreadable" in not_checked[0]["reason"]


def test_retired_skips_inputs_the_copy_did_not_judge(tmp_path, monkeypatch):
    monkeypatch.setattr(ap, "_dest_paths", lambda dest: ["skipped.md"])
    (tmp_path / "skipped.md").write_text("edited", encoding="utf-8")
    monkeypatch.setattr(ap, "_blob", lambda *args: b"base")
    assert (
        ap._retired(
            str(tmp_path),
            "base",
            {"skipped.md": "blob"},
            str(tmp_path / "after"),
            uncopied=frozenset(["skipped.md"]),
        )
        == []
    )


def test_retired_judges_a_copied_file_that_has_a_not_checked_row(tmp_path, monkeypatch):
    dest, copy, after = tmp_path / "dest", tmp_path / "copy", tmp_path / "after"
    for folder in (dest, copy, after):
        folder.mkdir()
    (tmp_path / "outside").write_text("edited", encoding="utf-8")
    (dest / "old.py").symlink_to(tmp_path / "outside")
    monkeypatch.setattr(ap, "_dest_paths", lambda root: ["old.py"])
    monkeypatch.setattr(ap, "_blob", lambda *args: b"base")
    not_checked = []
    ap._copy_entry(str(dest), "old.py", str(copy), not_checked)
    assert [row["item"] for row in not_checked] == ["old.py"]
    found = ap._retired(
        str(dest), "base", {"old.py": "blob"}, str(after), not_checked=not_checked
    )
    assert [(f["tier"], f["path"]) for f in found] == [("error", "old.py")]


def test_classify_names_what_the_update_did_to_each_key():
    """The audit merges nothing: copier's own update produced *predicted*, and
    classify reads each key's story from base (the template at `_commit`),
    ours (DEST) and predicted. Objects recurse with dotted keys; a list is one
    value; `_` keys are commentary and never reported."""
    base = {
        "same": 1,
        "tmpl_moved": "old",
        "ours_moved": "old",
        "both_moved": "old",
        "gone_upstream": 1,
        "listy": ["a", "b"],
        "names": ["GIT_DIR", "HOME"],
        "nest": {"inner": 1, "keep": True},
        "_comment": "base",
    }
    ours = {
        "same": 1,
        "tmpl_moved": "old",
        "ours_moved": "mine",
        "both_moved": "mine",
        "gone_upstream": 1,
        "listy": ["a", "b"],
        "names": ["GIT_DIR", "HOME", "MY_TOOL_HOME"],
        "nest": {"inner": 1, "keep": True},
        "_comment": "ours",
    }
    predicted = {
        "same": 1,
        "tmpl_moved": "new",
        "ours_moved": "mine",
        "both_moved": "merged",
        "listy": ["a", "c"],
        "names": ["HOME", "MY_TOOL_HOME"],
        "nest": {"inner": 2, "keep": True, "fresh": [1]},
        "arrived": {"a": 1},
        "_comment": "theirs",
    }
    inputs = copy.deepcopy((base, ours, predicted))

    changes = ap.classify(base, ours, predicted)

    assert (base, ours, predicted) == inputs
    assert _kinds(changes) == {
        "tmpl_moved": "updates",
        "both_moved": "merges",
        "gone_upstream": "removed-upstream",
        "listy": "updates",
        "names": "merges",
        "nest.inner": "updates",
        "nest.fresh": "arrives",
        "arrived": "arrives",
    }
    assert [c["key"] for c in changes] == sorted(c["key"] for c in changes)
    arrived = [c for c in changes if c["key"] == "arrived"][0]
    assert arrived["predicted"] == {"a": 1}
    names = [c for c in changes if c["key"] == "names"][0]
    msg = ap._config_message("config/project.json", names)
    assert "MY_TOOL_HOME" in msg and "GIT_DIR" in msg, msg
    # The predicted value is what copier wrote, whatever it is: an edited key
    # the update left as the project had it is not reported at all.
    assert ap.classify({"k": 1}, {"k": 2}, {"k": 2}) == []
    # No base: nothing is known about the project's edits, so a key the
    # template lacks is not "removed", and only arrivals and updates remain.
    assert _kinds(ap.classify(None, {"a": 1, "own": 1}, {"a": 2, "b": 3})) == {
        "a": "updates",
        "b": "arrives",
    }


def test_origin_names_what_git_at_the_base_says_about_the_path(tmp_path, monkeypatch):
    """A file copier renders from a `.jinja` twin is template-rendered even when
    the template also carries the plain file (copier never copies a plain twin);
    a verbatim file is unedited or edited by its bytes against the base; a path
    the base lacks is the project's; no base, or no path token, is unknown."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}\n")
    (tmp_path / "Makefile").write_text("same\n")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "s.py").write_text("edited\n")
    (tmp_path / "zzz").mkdir()
    tree = {
        "config/project.json": "blob",
        "config/project.json.jinja": "blob",
        "Makefile": "blob",
        "scripts": "tree",
        "scripts/s.py": "blob",
    }
    monkeypatch.setattr(
        ap, "_blob", lambda sha, path: b"same\n" if path == "Makefile" else b"x\n"
    )
    dest, sha = str(tmp_path), "f" * 40
    assert ap.origin_of(dest, "config/project.json: k", sha, tree) == (
        "template-rendered"
    )
    assert ap.origin_of(dest, "Makefile: target t", sha, tree) == "template-unedited"
    assert ap.origin_of(dest, "scripts/s.py:3: spawn", sha, tree) == "template-edited"
    assert ap.origin_of(dest, "zzz/ is not a taxonomy row", sha, tree) == "project"
    assert ap.origin_of(dest, "Makefile: target t", None, tree) == "unknown"
    assert ap.origin_of(dest, "", sha, tree) == "unknown"
    # A path neither DEST nor the base has, which the predicted tree has: the
    # update brings it.
    predicted = tmp_path.parent / "predicted"
    (predicted / "mk").mkdir(parents=True)
    (predicted / "mk" / "new.mk").write_text("x\n")
    assert ap.origin_of(dest, "mk/new.mk: t", sha, tree, str(predicted)) == (
        "template-new"
    )
    assert ap.origin_of(dest, "mk/new.mk: t", sha, tree) == "unknown"


@pytest.mark.parametrize("edited", [False, True])
def test_origin_discounts_only_the_frontmatter_updated_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, edited: bool
) -> None:
    base = (_FM % ("doc", "doc", "origin-doc")).encode("utf-8")
    ours = base.replace(b"updated: 2026-01-01", b"updated: 2026-02-02")
    if edited:
        ours += b"\nProject content.\n"
    (tmp_path / "note.md").write_bytes(ours)
    monkeypatch.setattr(ap, "_blob", lambda sha, rel: base)
    assert ap.origin_of(
        str(tmp_path), "note.md: stale", "base", {"note.md": "blob"}
    ) == ("template-edited" if edited else "template-unedited")


@pytest.mark.parametrize(
    "pattern,rel,kind,expected",
    [
        ("note.md", "note.md", "blob", "project"),
        ("docs/*", "docs/note.md", "blob", "project"),
        ("docs/\n!docs/note.md", "docs/note.md", "blob", "template-unedited"),
        ("docs/*\n!docs/sub/x.md", "docs/sub/x.md", "blob", "template-unedited"),
        ("docs/*\n!docs/note.md", "docs/note.md", "blob", "template-unedited"),
        ("note.md\n!note.md", "note.md", "blob", "template-unedited"),
        ("docs/", "docs", "tree", "unknown"),
        ("note.md", "note.md.jinja", "blob", "project"),
        ("{% if profiles == [] %}note.md{% endif %}", "note.md", "blob", "project"),
        ("{{ project_slug }}.md", "my_project.md", "blob", "project"),
        ("other.md", "note.md", "blob", "template-unedited"),
    ],
)
def test_origin_respects_base_exclusions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pattern: str,
    rel: str,
    kind: str,
    expected: str,
) -> None:
    token = rel.removesuffix(".jinja")
    full = tmp_path / token
    full.parent.mkdir(parents=True, exist_ok=True)
    if kind == "tree":
        full.mkdir()
    else:
        full.write_bytes(b"same\n")
    spec = (
        "_exclude: "
        + json.dumps([pattern])
        + "\nproject_name:"
        + _COPIER_YML.split("project_name:", 1)[1]
    )
    blobs = {"copier.yml": spec.encode("utf-8"), rel: b"same\n"}
    monkeypatch.setattr(ap, "_blob", lambda sha, path: blobs[path])
    source = tmp_path / "source"
    source.mkdir()
    (source / "copier.yml").write_text(spec, encoding="utf-8")
    worker = copier.run_copy(
        str(source), tmp_path / "rendered", defaults=True, pretend=True, quiet=True
    )
    # Worker._render_template passes dst_relpath, a Path without an added slash.
    assert worker.match_exclude(Path(token)) == (expected == "project")
    tree = {"copier.yml": "blob", rel: kind}
    excluded = ap._origin_exclusions("base", tree, {})
    assert (
        ap.origin_of(
            str(tmp_path),
            token + ": finding",
            "base",
            tree,
            excluded=excluded,
        )
        == expected
    )


@pytest.mark.parametrize(
    "patterns,expected",
    [
        (["docs/"], "unknown"),
        (["docs", "!docs/keep.md"], "unknown"),
        (["docs", "!docs/sub/keep.md"], "unknown"),
        (["docs"], "project"),
    ],
)
def test_directory_origin_agrees_with_copier_render(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    patterns: list[str],
    expected: str,
) -> None:
    source = tmp_path / "source"
    (source / "docs/sub").mkdir(parents=True)
    blobs = {
        "copier.yml": ("_exclude: " + json.dumps(patterns)).encode("utf-8"),
        "docs/keep.md": b"kept\n",
        "docs/sub/keep.md": b"also kept\n",
    }
    for rel, data in blobs.items():
        (source / rel).write_bytes(data)
    rendered = tmp_path / "rendered"
    copier.run_copy(str(source), rendered, defaults=True, quiet=True)
    assert (rendered / "docs").is_dir() == (expected == "unknown")
    if expected == "project":
        (rendered / "docs").mkdir()
    tree = dict.fromkeys(blobs, "blob")
    tree.update({"docs": "tree", "docs/sub": "tree"})
    monkeypatch.setattr(ap, "_blob", lambda sha, rel: blobs[rel])
    excluded = ap._origin_exclusions("base", tree, {})
    assert (
        ap.origin_of(str(rendered), "docs: finding", "base", tree, excluded=excluded)
        == expected
    )


def test_origin_exclusions_use_saved_answers_and_only_the_base_spec(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ap.ANSWERS).write_text("project_name: Chosen\nprofiles: [ai]\n")
    (tmp_path / "chosen.md").write_bytes(b"project\n")
    spec = _COPIER_YML.replace('"copier.yml"', '"{{ project_slug }}.md"')
    calls: list[tuple[str, str]] = []

    def blob(sha: str, path: str) -> bytes:
        calls.append((sha, path))
        assert path == "copier.yml", "an excluded path's blob must not decide origin"
        return spec.encode("utf-8")

    monkeypatch.setattr(ap, "_blob", blob)
    tree = {"copier.yml": "blob", "chosen.md": "blob"}
    excluded = ap._origin_exclusions(
        "base", tree, {"project_name": "Chosen", "profiles": ["ai"]}
    )
    assert (
        ap.origin_of(
            str(tmp_path),
            "chosen.md: finding",
            "base",
            tree,
            excluded=excluded,
        )
        == "project"
    )
    assert calls == [("base", "copier.yml")]


@pytest.mark.parametrize("patterns", [None, "note.md", [1]])
def test_origin_refuses_malformed_base_exclusions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, patterns: object
) -> None:
    spec = "_exclude: " + json.dumps(patterns)
    monkeypatch.setattr(ap, "_blob", lambda sha, path: spec.encode("utf-8"))
    with pytest.raises(ap.AuditError, match=r"copier.yml.*_exclude.*repair"):
        ap._origin_exclusions("base", {"copier.yml": "blob"}, {})


@pytest.mark.parametrize("replace_answers", [False, True])
def test_audit_builds_origin_matcher_once_from_validated_answers(
    tmp_path: Path,
    template: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    replace_answers: bool,
) -> None:
    import datetime

    dest = _dest(tmp_path, template)
    (dest / "demo.md").write_text("project\n", encoding="utf-8")
    _commit_dest(dest)
    spec = _COPIER_YML.replace('"copier.yml"', '"{{ project_slug }}.md"')
    load_dest = ap._load_dest

    def load(root: str, yaml: Any) -> Any:
        validated = load_dest(root, yaml)
        if replace_answers:
            (dest / ap.ANSWERS).write_text(
                "[invalid after validation", encoding="utf-8"
            )
        return validated

    renders: list[str] = []
    render_inputs = ap._render_inputs

    def inputs(reader: Any, answers: dict[str, Any]) -> Any:
        spec, context, render, notes = render_inputs(reader, answers)

        def tracked(text: str, context: dict[str, Any], what: str) -> Any:
            if what == "copier.yml _exclude":
                renders.append(text)
            return render(text, context, what)

        return spec, context, tracked, notes

    monkeypatch.setattr(ap, "_load_dest", load)
    monkeypatch.setattr(ap, "_render_inputs", inputs)
    monkeypatch.setattr(ap, "resolve_commit", lambda commit: "base")
    monkeypatch.setattr(ap, "_drift", lambda *args: [])
    monkeypatch.setattr(ap, "template_revision", lambda: "revision")
    monkeypatch.setattr(
        ap, "_tree_at", lambda sha: {"copier.yml": "blob", "demo.md": "blob"}
    )
    monkeypatch.setattr(ap, "_blob", lambda sha, rel: spec.encode("utf-8"))
    monkeypatch.setattr(ap, "update_refusal", lambda root: None)
    monkeypatch.setattr(ap, "_git_refusal", lambda root: None)
    monkeypatch.setattr(ap, "_retired", lambda *args: [])
    monkeypatch.setattr(
        ap,
        "predict",
        lambda *args: ap.Prediction(
            str(dest),
            [],
            _judged(
                [[("B", "error", "demo.md: first"), ("B", "error", "demo.md: second")]]
            ),
            [],
            {},
            None,
        ),
    )
    monkeypatch.setattr(ap.review_docs, "collect", lambda root: [])
    monkeypatch.setattr(
        ap.review_docs,
        "stale_findings",
        lambda *args: [
            {
                "path": "demo.md",
                "reason": "stale",
                "expected": TODAY,
                "updated": "2026-01-01",
            }
        ],
    )
    monkeypatch.setattr(ap.restamp_docs, "pending", lambda *args: [])
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    assert [f["origin"] for f in report["groups"]["B"]] == ["project", "project"]
    assert [f["origin"] for f in report["groups"]["freshness"]] == ["project"]
    assert renders == ["{{ project_slug }}.md", ".git"]


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads a 000 file"
)
def test_an_unreadable_file_has_unknown_origin_not_a_crash(tmp_path, monkeypatch):
    """check_structure reports an unreadable file itself; its origin is evidence
    the audit cannot read, so it is `unknown`, never a traceback whose exit 1
    would read as "errors found"."""
    (tmp_path / "scripts").mkdir()
    locked = tmp_path / "scripts" / "locked.py"
    locked.write_text("x\n")
    locked.chmod(0)
    monkeypatch.setattr(ap, "_blob", lambda sha, path: b"x\n")
    try:
        origin = ap.origin_of(
            str(tmp_path),
            "scripts/locked.py: unreadable",
            "f" * 40,
            {"scripts": "tree", "scripts/locked.py": "blob"},
        )
    finally:
        locked.chmod(0o644)
    assert origin == "unknown"


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads mode-000 files"
)
def test_an_unreadable_doc_is_reported_not_a_traceback(tmp_path, template, capsys):
    """Every reader the audit drives (the letters, the freshness judge, the
    restamp list, origin) meets the same unreadable doc; the audit completes and
    names it under restamp instead of dying with a traceback whose exit 1 would
    read as "errors found"."""
    dest = _dest(tmp_path, template)
    _commit_dest(dest)
    locked = dest / "docs" / "README.md"
    locked.chmod(0)
    try:
        code, out, _err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    finally:
        locked.chmod(0o644)
    report = json.loads(out)
    named = [f for f in report["groups"]["restamp"] if f["path"] == "docs/README.md"]
    assert [f["tier"] for f in named] == ["warning"], report["groups"]["restamp"]
    assert "cannot read" in named[0]["message"]
    assert code == report["exit"]


def test_theirs_is_rendered_from_the_twin_with_dest_answers_and_derived_defaults():
    """Against this checkout's real twin: `project_slug` is derived from
    copier.yml's default, never re-typed, and keel's `template` block stays out."""
    answers = {
        "project_name": "Demo Proj",
        "frontend_stack": "none",
        "transports": [],
        "profiles": ["ai"],
        "backend_python": ">=3.10",
        "a_dropped_question": 1,
        "_commit": "ignored",
    }
    configs, notes = ap.render_configs(ap.worktree_reader(ap.TEMPLATE), answers)
    project = configs["config/project.json"]
    assert project["name"] == "demo_proj"
    assert project["practices"]["profiles"]["ai"] is True
    assert "template" not in project
    assert "frontend" not in project["layers"]
    assert configs["config/practices.json"] == json.loads(
        (_ROOT / "config" / "practices.json").read_text(encoding="utf-8")
    )
    assert any(
        n.startswith("new question showcase (template default: true)") for n in notes
    ), notes
    assert any("a_dropped_question" in n for n in notes), notes
    assert not any("project_slug" in n or "_commit" in n for n in notes), notes


@pytest.mark.parametrize(
    ("block", "key"),
    [
        ("child_env", "_comment"),
        ("tests", "_comment"),
        ("audit_project", "settings_tables"),
    ],
)
def test_generated_manifest_carries_shared_policy(block, key):
    """Rendered policy and its explanation must agree with the template's own."""
    configs, _ = ap.render_configs(ap.worktree_reader(ap.TEMPLATE), {})
    plain = json.loads((_ROOT / "config/project.json").read_text(encoding="utf-8"))
    assert configs["config/project.json"][block][key] == plain[block][key]


def test_an_undefined_template_variable_is_a_named_error(tmp_path, template):
    (template / "config" / "project.json.jinja").write_text(
        '{"x": "{{ nowhere_defined }}"}\n', encoding="utf-8"
    )
    with pytest.raises(ap.AuditError) as exc:
        ap.render_configs(ap.worktree_reader(str(template)), {"project_name": "d"})
    assert "nowhere_defined" in str(exc.value)


# --- the report -------------------------------------------------------------------


def test_findings_are_grouped_sorted_and_json_is_byte_identical(
    tmp_path, template, capsys
):
    sha = _template_commits(
        template,
        {"config/project.json.jinja": _TWIN},
        {"config/project.json.jinja": _twin(gate_effects=["local", "read", "cost"])},
    )
    dest = _generated(tmp_path, template, sha)
    _plant_b_and_w(dest)
    argv = [str(dest), "--today", TODAY]

    code, text, err = _run(argv, capsys)
    assert code == 1, err
    headers = re.findall(r"^\[([A-Za-z]+)\]", text, re.MULTILINE)
    assert _CHECK_LETTERS and headers == _CHECK_LETTERS + [
        "conflict",
        "config",
        "freshness",
        "restamp",
        "retired",
        "drift",
    ]
    b_block = text.split("[B]", 1)[1].split("[C]", 1)[0]
    w_block = text.split("[W]", 1)[1].split("[X]", 1)[0]
    assert "zzz" in b_block and "planted" in w_block
    config_block = text.split("[config]", 1)[1].split("[freshness]", 1)[0]
    lines = [ln for ln in config_block.splitlines()[1:] if ln.strip()]
    # Errors, then warnings (here: the update copier refuses on a DEST outside
    # git), then info, each sorted by message.
    by_tier = sorted(lines, key=lambda ln: (ap.TIERS.index(ln.split()[0].lower()), ln))
    assert lines == by_tier and any("make_targets" in ln for ln in lines)
    assert lines[0].split()[0] == "WARNING", lines
    assert "0 conflicted file(s) not judged" in text, text

    _c1, first, _e1 = _run(argv + ["--json"], capsys)
    _c2, second, _e2 = _run(argv + ["--json"], capsys)
    assert first == second
    report = json.loads(first)
    assert report["base"]["resolved"] == sha
    assert (
        json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False) + "\n" == first
    )
    assert report["summary"]["checks_run"] == _CHECK_LETTERS
    assert report["summary"]["conflicts"] == 0
    assert sorted(report["groups"]) == sorted(ap.GROUPS)  # JSON sorts keys
    assert ap.GROUPS[-6:] == (
        "conflict",
        "config",
        "freshness",
        "restamp",
        "retired",
        "drift",
    )
    assert report["summary"]["files_seen"] > 0
    assert [f["tier"] for f in report["groups"]["B"]] == ["error"]
    assert [f["tier"] for f in report["groups"]["W"]] == ["error"]
    for output in (text, first):
        rest = output.replace(os.path.realpath(str(dest)), "DEST")
        assert str(tmp_path) not in rest and os.path.realpath(str(tmp_path)) not in rest
    assert _scratch_left(tmp_path) == []


def test_each_group_is_sorted_by_tier_then_message(
    tmp_path, template, capsys, monkeypatch
):
    """Whatever order the checks emit in, a group reads errors, then warnings,
    then info, each sorted by message: two audits of one tree diff cleanly."""
    dest = _dest(tmp_path, template)
    emitted = [
        ("B", "warning", "m-warn"),
        ("B", "error", "z-err"),
        ("B", "warning", "a-warn"),
        ("B", "error", "a-err"),
    ]
    monkeypatch.setattr(
        ap.check_structure, "run_checks", lambda root, **_kw: list(emitted)
    )
    _code, out, _err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    b = [(f["tier"], f["message"]) for f in json.loads(out)["groups"]["B"]]
    assert b == [
        ("error", "a-err"),
        ("error", "z-err"),
        ("warning", "a-warn"),
        ("warning", "m-warn"),
    ]


@pytest.mark.parametrize("has_errors", [False, True])
@pytest.mark.parametrize("json_output", [False, True])
def test_a_pass_over_zero_files_fails(
    tmp_path: Path,
    template: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    *,
    has_errors: bool,
    json_output: bool,
) -> None:
    """An empty walk has its own status and remedy, even if a check emits errors."""
    dest = _dest(tmp_path, template)
    monkeypatch.setattr(ap.check_structure, "walk", lambda root: iter(()))
    monkeypatch.setattr(
        ap.check_structure,
        "run_checks",
        lambda *args, **kwargs: [("B", "error", "src: missing")] if has_errors else [],
    )
    argv = [str(dest), "--today", TODAY] + (["--json"] if json_output else [])
    code, out, err = _run(argv, capsys)
    assert code == ap.exit_codes.ExitCode.NOTHING_JUDGED
    if json_output:
        report = json.loads(out)
        assert report["summary"]["files_seen"] == 0
        assert report["summary"]["errors"] == int(has_errors)
        assert report["exit"] == ap.exit_codes.ExitCode.NOTHING_JUDGED
    else:
        assert "exit: 13" in out
    assert "no files were judged" in err
    assert "owes work" not in err


@pytest.mark.parametrize(
    "before,afters,expected",
    [
        (
            [
                "a.md:12: CMP-1.S1 is also declared at line 8",
                "a.md:3: CMP-1.S1 is also declared at line 1",
            ],
            [["a.md:3: CMP-1.S1 is also declared at line 1"]],
            [
                ("a.md:3: CMP-1.S1 is also declared at line 1", False, False),
                ("a.md:12: CMP-1.S1 is also declared at line 8", False, True),
            ],
        ),
        (
            ["a.md:12: CMP-1.S1 is also declared at line 8"] * 2,
            [
                ["a.md:14: CMP-1.S1 is also declared at line 10"],
                ["a.md:16: CMP-1.S1 is also declared at line 12"],
            ],
            [
                ("a.md:14: CMP-1.S1 is also declared at line 10", False, False),
                ("a.md:12: CMP-1.S1 is also declared at line 8", False, True),
            ],
        ),
        (
            ["a.md:12: heading at line 8 names 2 campaigns"],
            [["a.md:14: heading at line 10 names 3 campaigns"]],
            [
                ("a.md:12: heading at line 8 names 2 campaigns", False, True),
                ("a.md:14: heading at line 10 names 3 campaigns", False, False),
            ],
        ),
        (
            ["a.py:3: same", "a.py:12: same"],
            [["a.py:3: same"]],
            [("a.py:3: same", False, False), ("a.py:12: same", False, True)],
        ),
        (
            ["a.py:3: same", "a.py:12: same"],
            [["a.py:5: same"], ["a.py:8: same"]],
            [("a.py:5: same", False, False), ("a.py:3: same", False, True)],
        ),
        (["a.py:3: same"], [["a.py:5: same"]], [("a.py:5: same", False, False)]),
        (
            ["a.py:3: same", "a.py:4: same"],
            [["a.py:5: same", "a.py:6: same"]],
            [("a.py:5: same", False, False), ("a.py:6: same", False, False)],
        ),
        (
            ["a.py:3: same", "a.py:3: same"],
            [[]],
            [("a.py:3: same", False, True), ("a.py:3: same", False, True)],
        ),
        (
            ["a.py:3: same", "a.py:3: same"],
            [["a.py:5: same"]],
            [("a.py:3: same", False, True), ("a.py:5: same", False, False)],
        ),
        (
            [],
            [["a.py:5: same"], ["a.py:7: same"]],
            [("a.py:5: same", False, False)],
        ),
        (
            ["a.py:3: same", "a.py:4: same"],
            [["a.py:5: same", "a.py:6: same"], ["a.py:8: same"]],
            [("a.py:5: same", False, False), ("a.py:6: same", True, False)],
        ),
        (
            ["a.py:3: same", "a.py:3: same"],
            [["a.py:5: same"], ["a.py:8: same", "a.py:8: same"]],
            [("a.py:5: same", False, False), ("a.py:8: same", True, False)],
        ),
        (
            ["a.py:3: value:3 changed"],
            [["b.py:5: value:3 changed", "a.py:5: value:5 changed"]],
            [
                ("a.py:3: value:3 changed", False, True),
                ("a.py:5: value:5 changed", False, False),
                ("b.py:5: value:3 changed", False, False),
            ],
        ),
    ],
)
def test_shifted_findings_keep_their_counts_and_printed_lines(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    before: list[str],
    afters: list[list[str]],
    expected: list[tuple[str, bool, bool]],
) -> None:
    """Location changes preserve identity; resolution and duplication preserve counts."""
    prediction = ap.Prediction(
        str(tmp_path),
        [("B", "error", message) for message in before],
        _judged([[("B", "error", message) for message in found] for found in afters]),
        [],
        {},
        None,
    )
    monkeypatch.setattr(ap, "render_configs", lambda *args: ({}, []))
    monkeypatch.setattr(ap, "git_reader", lambda sha: {}.get)
    monkeypatch.setattr(ap, "update_refusal", lambda dest: None)
    monkeypatch.setattr(ap, "predict", lambda *args: prediction)
    monkeypatch.setattr(ap, "_retired", lambda *args: [])
    groups: dict[str, list[dict[str, Any]]] = {g: [] for g in ap.GROUPS}
    ap._judged_after_update(str(tmp_path), None, {}, "base", {}, {}, None, groups, [])
    assert sorted(
        (f["message"], "unjudged" in f, "resolved_by" in f) for f in groups["B"]
    ) == sorted(expected)


def test_a_commit_that_reads_as_an_option_never_reaches_git(monkeypatch):
    calls = []
    monkeypatch.setattr(ap, "_git", lambda *a, **k: calls.append(a) or (0, "x", ""))
    for commit in ("--all", "-h", "", None):
        assert ap.resolve_commit(commit) is None
    assert calls == []
    assert ap.resolve_commit("abc123") == "x"
    assert len(calls) == 1


@pytest.mark.parametrize(
    "result",
    [
        (128, "", "bad config"),
        (None, "", "git is not installed"),
        (1, "unexpected output", ""),
        (1, "", "unexpected diagnostic"),
        (0, "", ""),
    ],
)
def test_resolve_commit_refuses_every_failure_without_proof_of_absence(
    template, monkeypatch, result
):
    monkeypatch.setattr(ap, "_git", lambda *a, **k: result)
    with pytest.raises(ap.AuditError, match="git failed") as caught:
        ap.resolve_commit("missing")
    assert str(template) in str(caught.value)


def test_resolve_commit_accepts_only_a_silent_exit_one_as_absent(monkeypatch):
    monkeypatch.setattr(ap, "_git", lambda *a, **k: (1, "", ""))
    assert ap.resolve_commit("missing") is None


def test_template_git_config_failure_is_a_refusal(
    tmp_path, template, monkeypatch, capsys
):
    dest = _dest(tmp_path, template)
    original = ap.review_docs.git_argv

    def git_argv(root, *args):
        if root == str(template):
            raise ap.review_docs.GitConfigError(128, "bad config")
        return original(root, *args)

    monkeypatch.setattr(ap.review_docs, "git_argv", git_argv)
    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    assert code == 2, (out, err)
    assert out == ""
    assert str(template) in err and "git failed" in err and "repair" in err


@pytest.mark.parametrize("result", [(128, "", "bad objects"), (1, "", ""), (0, "", "")])
def test_drift_refuses_a_commit_count_git_did_not_supply(template, monkeypatch, result):
    monkeypatch.setattr(ap, "_git", lambda *a, **k: result)
    with pytest.raises(ap.AuditError, match="git failed") as caught:
        ap._drift(str(template), {"_commit": "base"}, "base")
    assert str(template) in str(caught.value)


@pytest.mark.parametrize("operation", ["describe", "modified-paths"])
def test_template_revision_refuses_git_failure(template, monkeypatch, operation):
    def failed(*args):
        raise ap.git_tree.GitFailedError(128, "bad config")

    result = (128, "", "bad config") if operation == "describe" else (0, "abc\n", "")
    monkeypatch.setattr(ap, "_git", lambda *a, **k: result)
    monkeypatch.setattr(ap.git_tree, "head_commit", lambda root: "abc")
    monkeypatch.setattr(ap.review_docs, "modified_paths", failed)
    with pytest.raises(ap.AuditError, match="git failed") as caught:
        ap.template_revision()
    assert str(template) in str(caught.value)


@pytest.mark.parametrize(
    "rel",
    ["scripts/README.md", "scripts/README.md.jinja", "docs/internals/CHANGELOG.md"],
)
def test_head_commit_documentation_names_every_none_case(rel):
    text = (_ROOT / rel).read_text(encoding="utf-8")
    statement = re.search(r"`(?:git_tree\.)?head_commit`[^;]*", text)
    assert statement is not None
    assert all(
        case in statement.group()
        for case in ("unborn", "git is not installed", "no repository")
    ), statement.group()


@pytest.mark.parametrize(
    "stamp", ["updated: soon", "updated: 2026-01-01\n'updated': x"]
)
def test_a_stamp_the_restamp_refuses_is_not_promised_to_the_update(
    tmp_path, template, capsys, stamp
):
    dest = _dest(tmp_path, template)
    readme = dest / "docs" / "README.md"
    lines = readme.read_text().split("\n")
    at = next(n for n, line in enumerate(lines) if line.startswith("updated:"))
    lines[at] = stamp
    readme.write_text("\n".join(lines))
    _commit_dest(dest)
    _code, out, _err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    fresh = json.loads(out)["groups"]["freshness"]
    assert [f["path"] for f in fresh] == ["docs/README.md"]
    assert "resolved_by" not in fresh[0], fresh


@pytest.mark.parametrize("restamp_refused", [False, True])
@pytest.mark.parametrize(
    "path,fields,repair",
    [
        (
            "docs/own.md",
            "owner: Alice\nowner: Bob\n",
            "duplicate top-level 'owner' key; keep one",
        ),
        (
            "docs/own.md",
            "'owner''s:team': ops\n",
            "quoted top-level key 'owner''s:team'; write it bare",
        ),
        ("docs/own.md", "owner: Alice\n", ""),
        ("wiki/own.md", "owner: Alice\nowner: Bob\n", ""),
    ],
)
def test_freshness_follows_the_writers_frontmatter_verdict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    fields: str,
    repair: str,
    *,
    restamp_refused: bool,
) -> None:
    doc = tmp_path / path
    doc.parent.mkdir()
    doc.write_text("---\nupdated: 2026-01-01\n" + fields + "---\n", encoding="utf-8")
    records = [(path, "2026-01-01", None, True)]
    monkeypatch.setattr(ap.review_docs, "collect", lambda root: records)
    monkeypatch.setattr(ap.restamp_docs, "_inside_work_tree", lambda root: False)
    monkeypatch.setattr(ap, "origin_of", lambda *a, **k: {"kind": "project"})
    groups: dict[str, list[dict[str, Any]]] = {name: [] for name in ap.GROUPS}
    not_checked: list[dict[str, str]] = []

    ap._freshness(
        str(tmp_path),
        datetime.date.fromisoformat(TODAY),
        None,
        {},
        groups,
        not_checked,
        restamp_refused,
    )

    fresh = groups["freshness"]
    assert len(fresh) == 1 and fresh[0]["path"] == path
    if repair:
        assert "resolved_by" not in fresh[0], fresh
        assert repair in fresh[0]["message"], fresh
        assert repair in groups["restamp"][0]["message"]
    elif restamp_refused:
        assert ap.RESTAMP_RERUN in fresh[0]["resolved_by"], fresh
    else:
        assert fresh[0]["resolved_by"] == ap.FRESHNESS_RESOLVED_BY, fresh
    assert not_checked == []


def test_exit_code_follows_letter_errors_only(tmp_path, template, capsys):
    dest = _dest(tmp_path, template)
    _commit_dest(dest)
    # A body edit to a committed governed doc: a freshness finding, which the
    # update's own restamp migration clears, so it does not fail the audit.
    readme = dest / "docs" / "README.md"
    readme.write_text(readme.read_text() + "\nedited\n")
    code, out, _err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    report = json.loads(out)
    assert code == 0, report
    assert [f["path"] for f in report["groups"]["freshness"]] == ["docs/README.md"]
    assert report["groups"]["freshness"][0]["resolved_by"].startswith("copier update")
    assert "make restamp-docs" in report["groups"]["freshness"][0]["message"]
    assert [f["path"] for f in report["groups"]["restamp"]] == ["docs/README.md"]
    assert [c["key"] for c in report["groups"]["config"] if c["kind"] == "arrives"]
    assert report["exit"] == 0

    (dest / "zzz").mkdir()
    assert ap.main([str(dest), "--today", TODAY]) == 1
    capsys.readouterr()
    assert ap.main([str(dest / "nope"), "--today", TODAY]) == 2


# --- the predicted tree: what `copier update` leaves ------------------------------

_PLANTED = "planted: ## Does a thing\n\t@true\n"
_LABELLED = "planted: ## [local] Does a thing\n\t@true\n"
# Lines after the target, so an edit at the end of the file is not adjacent
# to an edit of the target's line (git's merge conflicts on touching hunks).
_TAIL = "\nother: ## [local] Other\n\t@true\n\nlast: ## [local] Last\n\t@true\n"


def test_a_key_the_update_brings_is_judged_with_the_file_that_uses_it(
    tmp_path, template, capsys
):
    """The 7f0a68b class: the update adds a target to the Makefile and names it
    in the manifest's effect_proof_skip. Judged as one tree, the entry and its
    target arrive together; a view that merged only the manifest would call the
    entry stale against the old Makefile and owe a W error."""
    sha = _template_commits(
        template,
        {"config/project.json.jinja": _TWIN, "Makefile": _MAKEFILE},
        {
            "config/project.json.jinja": _twin(effect_proof_skip={"x": "reason"}),
            "Makefile": _MAKEFILE + "x: ## [local] X\n\t@true\n",
        },
    )
    dest = _generated(tmp_path, template, sha)

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    report = json.loads(out)
    assert _errors(report, "W") == [], report["groups"]["W"]
    assert report["summary"]["errors"] == 0, report["summary"]
    assert (code, report["exit"]) == (0, 0), err
    kinds = {(c["key"], c["kind"]) for c in report["groups"]["config"]}
    assert ("make_targets.effect_proof_skip.x", "arrives") in kinds, kinds
    assert _scratch_left(tmp_path) == []


@pytest.mark.parametrize("commit_theirs", [True, False], ids=["committed", "dirty"])
def test_an_error_the_update_does_not_fix_is_owed_even_in_an_unedited_file(
    tmp_path, template, capsys, commit_theirs
):
    """A file the project never edited is replaced by the template's, which may
    carry the same defect: the error is owed. Holds whether the template's newer
    state is a commit or uncommitted edits in the checkout."""
    sha = _template_commits(
        template,
        {"config/project.json.jinja": _TWIN, "Makefile": _GUARD + _PLANTED},
        {"Makefile": _GUARD + _PLANTED + _TAIL},
        commit_theirs=commit_theirs,
    )
    dest = _generated(tmp_path, template, sha)

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    report = json.loads(out)
    w = report["groups"]["W"]
    assert [(f["tier"], f["origin"]) for f in w] == [("error", "template-unedited")]
    assert "resolved_by" not in w[0], w
    assert report["summary"]["errors"] == 1, report["summary"]
    assert report["summary"]["resolved_by_update"] == 0, report["summary"]
    assert (code, report["exit"]) == (1, 1), err
    # The snapshot never wrote the template checkout (its uncommitted edits
    # included).
    assert (template / "Makefile").read_text() == _GUARD + _PLANTED + _TAIL


@pytest.mark.parametrize("commit_theirs", [True, False], ids=["committed", "dirty"])
def test_an_error_the_update_fixes_is_resolved_and_an_edited_copy_is_judged_merged(
    tmp_path, template, capsys, commit_theirs
):
    """The template labels the target. The project that never touched its
    Makefile and the project that appended a line both receive the label
    through copier's merge, so in both the W error is resolved by the update:
    the per-file "unedited" proxy owed the edited one."""
    sha = _template_commits(
        template,
        {"config/project.json.jinja": _TWIN, "Makefile": _GUARD + _PLANTED + _TAIL},
        {"Makefile": _GUARD + _LABELLED + _TAIL},
        commit_theirs=commit_theirs,
    )
    for name, edit in (("unedited", ""), ("edited", "# edited\n")):
        dest = _generated(tmp_path, template, sha, name=name)
        makefile = dest / "Makefile"
        makefile.write_text(makefile.read_text() + edit, encoding="utf-8")

        code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
        report = json.loads(out)
        w = report["groups"]["W"]
        assert [f["tier"] for f in w] == ["error"], (name, w)
        assert w[0]["resolved_by"].startswith("copier update"), (name, w)
        origin = "template-edited" if edit else "template-unedited"
        assert w[0]["origin"] == origin, (name, w)
        assert report["summary"]["errors"] == 0, (name, report["summary"])
        assert report["summary"]["resolved_by_update"] == 1, (name, report["summary"])
        assert report["summary"]["counts"]["W"]["resolved_by_update"] == 1
        assert report["summary"]["conflicts"] == 0, (name, report["groups"])
        assert (code, report["exit"]) == (0, 0), (name, err)
        _c, text, _e = _run([str(dest), "--today", TODAY], capsys)
        assert "[W] 1 error(s) (1 resolved by the update)" in text, text
        assert "0 error(s) owed, 1 resolved by the update" in text, text
    assert _scratch_left(tmp_path) == []


def test_a_file_copier_would_conflict_on_is_reported_not_judged(
    tmp_path, template, capsys
):
    """The project and the template changed the same line: copier leaves
    conflict markers, which no check may parse. The file is reported in the
    conflict group, judged as DEST holds it, and its findings are not counted."""
    sha = _template_commits(
        template,
        {"config/project.json.jinja": _TWIN, "Makefile": _GUARD + _LABELLED + _TAIL},
        {"Makefile": _GUARD + "planted: ## [local] Does it better\n\t@true\n" + _TAIL},
    )
    dest = _generated(tmp_path, template, sha)
    (dest / "Makefile").write_text(_GUARD + _PLANTED + _TAIL, encoding="utf-8")

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    report = json.loads(out)
    conflict = report["groups"]["conflict"]
    assert [(f["tier"], f["path"]) for f in conflict] == [("warning", "Makefile")]
    assert conflict[0]["message"].startswith(
        "Makefile: copier update leaves a conflict"
    )
    assert report["summary"]["conflicts"] == 1
    w = report["groups"]["W"]
    assert [(f["tier"], f.get("unjudged")) for f in w] == [("error", "conflict")], w
    assert report["summary"]["errors"] == 0, report["summary"]
    assert (code, report["exit"]) == (0, 0), err
    for g in ap.LETTERS:
        for f in report["groups"][g]:
            assert "<<<<<<<" not in f["message"], f
    _c, text, _e = _run([str(dest), "--today", TODAY], capsys)
    assert "1 conflicted file(s) not judged" in text, text


_BETTER = "planted: ## [local] Does it better\n\t@true\n"
_X = "x: ## [local] X\n\t@true\n"


@pytest.mark.parametrize(
    "x_lands, owed_x",
    [
        # The update's target lands in lines copier merges cleanly: it is in
        # the tree however the conflict is resolved, so its manifest entry is
        # not stale.
        ("clean", False),
        # The update's target lands inside the conflict hunk: kept the
        # project's way it is gone and its entry is stale, kept the template's
        # way it is there. The finding depends on the resolution: not judged.
        ("in-conflict", None),
    ],
)
def test_a_finding_beside_a_conflict_is_judged_on_both_resolutions(
    tmp_path, template, capsys, x_lands, owed_x
):
    """A conflict in the Makefile must not put the pre-update Makefile next to
    the post-update manifest: check_W reads the Makefile but reports the
    manifest's stale `effect_proof_skip` entry against config/project.json, a
    file copier merged cleanly. The tree is judged with every conflict hunk the
    project's way and again the template's way: a finding in both is owed (the
    entry `y`, whose target no side defines), one in only one depends on how
    the conflict is resolved and is not judged, one in neither is absent."""
    if x_lands == "clean":
        theirs_makefile = _GUARD + _BETTER + _TAIL + "\n" + _X
    else:
        theirs_makefile = _GUARD + _BETTER + _X + _TAIL
    sha = _template_commits(
        template,
        {"config/project.json.jinja": _TWIN, "Makefile": _GUARD + _PLANTED + _TAIL},
        {
            "config/project.json.jinja": _twin(
                effect_proof_skip={"x": "reason", "y": "reason"}
            ),
            "Makefile": theirs_makefile,
        },
    )
    dest = _generated(tmp_path, template, sha)
    (dest / "Makefile").write_text(_GUARD + _LABELLED + _TAIL, encoding="utf-8")

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    report = json.loads(out)
    assert [f["path"] for f in report["groups"]["conflict"]] == ["Makefile"]
    w = {
        re.search(r"`(\w+)`", f["message"]).group(1): f
        for f in _errors(report, "W")
        if f["message"].startswith("config/project.json:")
    }
    assert sorted(w) == (["y"] if owed_x is False else ["x", "y"]), w
    assert "unjudged" not in w["y"] and "resolved_by" not in w["y"], w
    if owed_x is None:
        assert w["x"]["unjudged"] == "conflict", w
    assert report["summary"]["errors"] == 1, report["summary"]
    assert (code, report["exit"]) == (1, 1), err
    for g in ap.LETTERS:
        for f in report["groups"][g]:
            assert "<<<<<<<" not in f["message"], f
    assert _scratch_left(tmp_path) == []


_CONFLICTED = (
    b"keep 1\n"
    b"<<<<<<< before updating\n"
    b"project 1\n"
    b"=======\n"
    b"template 1\n"
    b">>>>>>> after updating\n"
    b"keep 2\n"
    b"<<<<<<< before updating\n"
    b"project 2\n"
    b"||||||| last update\n"
    b"base 2\n"
    b"=======\n"
    b">>>>>>> after updating\n"
)


@pytest.mark.parametrize(
    "side, want",
    [
        ("project", b"keep 1\nproject 1\nkeep 2\nproject 2\n"),
        ("template", b"keep 1\ntemplate 1\nkeep 2\n"),
    ],
)
def test_resolve_conflict_keeps_one_side_of_every_hunk(side, want):
    """Each hunk copier writes (the diff3 base section too) resolves to one
    side; what copier merged cleanly outside the hunks stays either way."""
    assert ap.resolve_conflict(_CONFLICTED, side) == want


@pytest.mark.parametrize(
    "data",
    [
        b"<<<<<<< before updating\nx\n=======\ny\n",
        b"x\n>>>>>>> after updating\n",
        b"<<<<<<< before updating\n<<<<<<< before updating\n",
    ],
    ids=["unclosed", "stray-close", "nested"],
)
def test_resolve_conflict_refuses_markers_copier_does_not_write(data):
    """A guess at a malformed hunk would judge a tree no resolution makes."""
    with pytest.raises(ValueError):
        ap.resolve_conflict(data, "project")


@pytest.mark.parametrize("separate_files", [False, True, "two-plus-one"])
def test_independent_hunks_find_mixed_resolution_debts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, separate_files: bool | str
) -> None:
    """Uniform choices cannot establish what every possible resolution owes."""
    hunks = [
        b"<<<<<<< before updating\na\n=======\nb\n>>>>>>> after updating\n",
        b"<<<<<<< before updating\nb\n||||||| last update\nc\n=======\na\n>>>>>>> after updating\n",
    ]
    paths = ["one.txt", "two.txt"] if separate_files else ["one.txt"]
    bodies = hunks if separate_files else [b"".join(hunks)]
    if separate_files == "two-plus-one":
        bodies = [b"".join(hunks), hunks[0]]
    for path, body in zip(paths, bodies, strict=True):
        (tmp_path / path).write_bytes(body)

    def judge(root: str, **kwargs: Any) -> list[tuple[str, str, str]]:
        text = b"".join((Path(root) / path).read_bytes() for path in paths)
        assert b"<<<<<<<" not in text and b"|||||||" not in text
        return (
            [("B", "error", "other.txt: duplicate")]
            if (text[:4] in (b"a\na\n", b"b\nb\n"))
            else []
        )

    monkeypatch.setattr(ap.check_structure, "run_checks", judge)
    judged = ap._judge_resolutions(str(tmp_path), paths)
    assert judged.runs == (8 if separate_files == "two-plus-one" else 4)
    assert not judged.common
    assert len(judged.findings) == 1
    assert judged.findings[0].absent is not None


@pytest.mark.parametrize(
    "cap, expected_runs", [(4, 4), (3, 0), (8, 8), (7, 0), (None, 16)]
)
def test_resolution_tree_cap_precedes_any_judging(
    tmp_path, template, monkeypatch, cap, expected_runs
):
    if cap is not None:
        (template / ap.MANIFEST).write_text(
            json.dumps({"audit": {"max_judged_trees": cap}})
        )
    paths = ["one.txt"]
    (tmp_path / "one.txt").write_bytes(_CONFLICTED * (2 if cap is None else 1))
    if cap in (7, 8):
        paths.append("two.txt")
        (tmp_path / "two.txt").write_bytes(
            b"<<<<<<< before updating\na\n=======\nb\n>>>>>>> after updating\n"
        )
    runs = []
    monkeypatch.setattr(
        ap.check_structure, "run_checks", lambda *a, **k: runs.append(True) or []
    )
    if expected_runs:
        ap._judge_resolutions(str(tmp_path), paths)
    else:
        with pytest.raises(ap.AuditError) as caught:
            ap._judge_resolutions(str(tmp_path), paths)
        message = str(caught.value)
        assert ("3 hunks" if cap == 7 else "2 hunks") in message
        assert "cap %d" % cap in message
        assert "audit.max_judged_trees" in message
        assert "resolve the conflicts by hand" in message
        assert "run the real copier update in DEST first" in message
        assert message.index("update in DEST first") < message.index(
            "resolve the conflicts"
        )
        assert "then check the resolved project" in message
        assert "python scripts/check_structure.py --root DEST" in message
    assert len(runs) == expected_runs


def test_identical_resolution_trees_are_judged_once(tmp_path, template, monkeypatch):
    (template / ap.MANIFEST).write_text(json.dumps({"audit": {"max_judged_trees": 1}}))
    hunk = b"<<<<<<< before updating\nsame\n=======\nsame\n>>>>>>> after updating\n"
    (tmp_path / "one.txt").write_bytes(hunk * 8)
    (tmp_path / "two.txt").write_bytes(hunk)
    runs = []
    monkeypatch.setattr(
        ap.check_structure, "run_checks", lambda *a, **k: runs.append(True) or []
    )
    ap._judge_resolutions(str(tmp_path), ["one.txt", "two.txt"])
    assert len(runs) == 1


@pytest.mark.parametrize("value", [0, -1, True, 1.5, "4", None])
def test_resolution_tree_cap_requires_a_positive_integer(
    tmp_path, template, monkeypatch, value
):
    (template / ap.MANIFEST).write_text(
        json.dumps({"audit": {"max_judged_trees": value}})
    )
    runs = []
    monkeypatch.setattr(
        ap.check_structure, "run_checks", lambda *a, **k: runs.append(True) or []
    )
    with pytest.raises(ap.config_loader.ConfigError, match="audit.max_judged_trees"):
        ap._judge_resolutions(str(tmp_path), [])
    assert runs == []


def test_distinct_hunk_choices_can_produce_the_same_file(
    tmp_path, template, monkeypatch
):
    (template / ap.MANIFEST).write_text(json.dumps({"audit": {"max_judged_trees": 3}}))
    hunk = b"<<<<<<< before updating\nx\n=======\n>>>>>>> after updating\n"
    (tmp_path / "one.txt").write_bytes(hunk * 2)
    runs = []
    monkeypatch.setattr(
        ap.check_structure,
        "run_checks",
        lambda *a, **k: runs.append((tmp_path / "one.txt").read_bytes()) or [],
    )
    judged = ap._judge_resolutions(str(tmp_path), ["one.txt"])
    assert judged.runs == 3
    assert set(runs) == {b"", b"x\n", b"x\nx\n"}


def test_hunk_choices_report_conditional_findings_without_false_debt(
    tmp_path: Path,
    template: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Both uniform trees can owe a finding which a mixed tree avoids."""
    dest = _dest(tmp_path, template)
    conflict = tmp_path / "conflicts"
    conflict.mkdir()
    (conflict / "one.txt").write_bytes(_CONFLICTED)

    def judge(root: str, **kwargs: Any) -> list[tuple[str, str, str]]:
        text = (Path(root) / "one.txt").read_bytes()
        mixed = (b"project 1" in text) != (b"project 2" in text)
        return [
            ("B", "error", "other.txt: invariant"),
            (
                "B",
                "error",
                "other.txt: mixed-only" if mixed else "other.txt: uniform-only",
            ),
        ]

    monkeypatch.setattr(ap.check_structure, "run_checks", judge)
    judged = ap._judge_resolutions(str(conflict), ["one.txt"])
    prediction = ap.Prediction(str(conflict), [], judged, ["one.txt"], {}, None)
    monkeypatch.setattr(ap, "predict", lambda *args: prediction)
    monkeypatch.setattr(ap, "resolve_commit", lambda commit: "base")
    monkeypatch.setattr(ap, "_tree_at", lambda sha: {})
    monkeypatch.setattr(ap, "_origin_exclusions", lambda *args: lambda path: False)
    monkeypatch.setattr(ap, "_drift", lambda *args: [])
    monkeypatch.setattr(ap, "git_reader", lambda sha: ap.worktree_reader(str(template)))
    monkeypatch.setattr(ap, "update_refusal", lambda dest: None)
    monkeypatch.setattr(ap, "_retired", lambda *args: [])
    monkeypatch.setattr(ap, "template_revision", lambda: "revision")
    argv = [str(dest), "--today", TODAY]
    code, out, err = _run(argv + ["--json"], capsys)
    assert code == 1, err
    report = json.loads(out)
    assert report["status"] == "complete" and report["summary"]["errors"] == 1
    findings = {f["message"]: f for f in report["groups"]["B"]}
    assert "unjudged" not in findings["other.txt: invariant"]
    for kind in ("mixed-only", "uniform-only"):
        finding = findings["other.txt: " + kind]
        assert finding["unjudged"] == "conflict"
        examples = finding["resolution_examples"]
        present = examples["present"]["one.txt"]
        absent = examples["absent"]["one.txt"]
        assert (present[0] != present[1]) == (kind == "mixed-only")
        assert (absent[0] != absent[1]) == (kind != "mixed-only")
    assert _run(argv + ["--json"], capsys)[1] == out
    text = _run(argv, capsys)[1]
    assert "one.txt hunk 1=project; one.txt hunk 2=template" in text


@pytest.mark.parametrize("json_output", [False, True])
@pytest.mark.parametrize(
    "failure_at",
    [
        "update",
        "launch",
        "list-conflicts",
        "judge",
        "judge-success",
        "cap",
        "cap-failed",
        "invalid-cap-failed",
        "markers-failed",
        "owed-failed",
    ],
)
def test_prediction_failure_keeps_partial_evidence(
    tmp_path: Path,
    template: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    json_output: bool,
    failure_at: str,
) -> None:
    """A failed prediction retains established evidence without an update verdict."""
    dest = _dest(tmp_path, template)
    cap = {"invalid-cap-failed": 0, "cap-failed": 16}.get(failure_at, 1)
    (template / ap.MANIFEST).write_text(
        json.dumps({"audit": {"max_judged_trees": cap}})
    )
    monkeypatch.setattr(ap, "resolve_commit", lambda commit: "base")
    monkeypatch.setattr(ap, "_tree_at", lambda sha: {})
    monkeypatch.setattr(ap, "_origin_exclusions", lambda *args: lambda path: False)
    monkeypatch.setattr(
        ap, "_drift", lambda *args: [{"tier": "info", "message": "recorded base"}]
    )
    monkeypatch.setattr(ap, "git_reader", lambda sha: ap.worktree_reader(str(template)))
    monkeypatch.setattr(ap, "update_refusal", lambda dest: None)
    monkeypatch.setattr(ap, "template_revision", lambda: "revision")
    monkeypatch.setattr(
        ap.template_snapshot,
        "snapshot_working_tree",
        lambda *args, **kwargs: (str(template), []),
    )
    calls = []
    stderr = _stopped_over(_OWED) if failure_at == "owed-failed" else "update stopped"
    if failure_at == "owed-failed":
        monkeypatch.setattr(ap, "migration_jobs", lambda *args: _JOBS)
        monkeypatch.setattr(ap, "_retired", lambda *args: [])

    def judge(*args: Any, **kwargs: Any) -> list[tuple[str, str, str]]:
        calls.append(True)
        if failure_at in ("judge", "judge-success") and len(calls) > 1:
            raise RuntimeError("unfinished tree")
        return (
            [("X", "error", _OWED)]
            if failure_at == "owed-failed"
            else [("B", "error", "src: established before update")]
        )

    def update(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if failure_at == "launch":
            raise OSError("cannot launch copier")
        root = Path(args[0][-1])
        body = _CONFLICTED if failure_at in ("cap", "cap-failed") else b"clean\n"
        if failure_at == "cap-failed":
            body = _CONFLICTED * 2 + _CONFLICTED.split(b"keep 2\n")[0]
        if failure_at == "markers-failed":
            body = b"<<<<<<< before updating\nunclosed\n"
        (root / "one.txt").write_bytes(body)
        return subprocess.CompletedProcess(
            [],
            0 if failure_at in ("judge-success", "cap") else 1,
            "",
            stderr,
        )

    def child(argv: list[str], *args: Any) -> str:
        if failure_at == "list-conflicts" and argv[1] == "ls-files":
            raise ap.AuditError("git ls-files -u failed")
        if argv[1] == "ls-files":
            return "100644 blob 2\tone.txt\0"
        return ""

    monkeypatch.setattr(ap.check_structure, "run_checks", judge)
    monkeypatch.setattr(ap, "_run_child", update)
    monkeypatch.setattr(ap, "_child", child)
    argv = [str(dest), "--today", TODAY] + (["--json"] if json_output else [])
    code, out, err = _run(argv, capsys)
    if failure_at == "invalid-cap-failed":
        assert code == 14 and "audit.max_judged_trees" in err
        assert "Task" not in err and not out
        assert len(calls) == 1
        return
    if failure_at == "owed-failed":
        assert code == 1, out + err
        assert len(calls) == 2
        if json_output:
            report = json.loads(out)
            assert report["status"] == "complete"
            assert report["summary"]["errors"] == 1
            assert any(
                "keep_edited_retired" in item["item"] for item in report["not_checked"]
            )
        else:
            assert "PARTIAL" not in out and "keep_edited_retired" in out
        return
    expected_code = 13 if failure_at in ("cap", "cap-failed") else 2
    assert code == expected_code and "could not be completed" in err
    if failure_at in ("cap", "cap-failed"):
        assert ("5 hunks" if failure_at == "cap-failed" else "2 hunks") in err
        assert "cap %d" % cap in err and "audit.max_judged_trees" in err
    if failure_at == "markers-failed":
        assert "conflict markers" in err and "never closed" in err
    assert len(calls) == (
        1
        if failure_at
        in ("launch", "list-conflicts", "cap", "cap-failed", "markers-failed")
        else 2
    )
    if json_output:
        report = json.loads(out)
        assert report["status"] == "partial" and report["exit"] == expected_code
        assert (
            report["failure"]["step"]
            == {
                "update": "copier update",
                "launch": "copier update",
                "list-conflicts": "listing update conflicts",
                "judge": "copier update",
                "judge-success": "judging the updated tree",
                "cap": "judging the updated tree",
                "cap-failed": "judging the updated tree",
                "markers-failed": "judging the updated tree",
            }[failure_at]
        )
        assert report["groups"]["drift"][0]["message"] == "recorded base"
        assert report["groups"]["B"], report["failure"]
        finding = report["groups"]["B"][0]
        assert finding["unjudged"] == "partial"
        assert "resolved_by" not in finding
        assert report["summary"]["errors"] == 0
        assert report["summary"]["checks_run"] == []
        assert [f["path"] for f in report["groups"]["conflict"]] == (
            [] if failure_at in ("launch", "list-conflicts") else ["one.txt"]
        )
    else:
        assert "PARTIAL" in out and "failed step:" in out
        assert "established before update" in out and "recorded base" in out
        assert "error(s) owed" not in out and "exit: %d" % expected_code in out
    assert _scratch_left(tmp_path) == []


@pytest.mark.parametrize(
    "state, refused",
    [
        ("committed", None),
        ("modified", "dirty"),
        ("untracked", "dirty"),
        ("no-git", "git"),
    ],
)
def test_an_update_copier_would_refuse_is_named(
    tmp_path, template, capsys, state, refused
):
    """The scratch copy is committed, so copier updates it whatever DEST's git
    state; the real update refuses a DEST with uncommitted changes and one
    outside git. The config group warns of that refusal, naming each
    uncommitted path, and the prediction still stands: no exit change."""
    sha = _template_commits(template, {"config/project.json.jinja": _TWIN}, {})
    dest = _generated(tmp_path, template, sha)
    if state != "no-git":
        _commit_dest(dest)
    if state == "modified":
        readme = dest / "docs" / "README.md"
        readme.write_text(readme.read_text() + "\nlocal\n")
    elif state == "untracked":
        (dest / "docs" / "notes.txt").write_text("x\n")

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    report = json.loads(out)
    refusals = [c for c in report["groups"]["config"] if c["kind"] == "update-refused"]
    if refused is None:
        assert refusals == [], refusals
    else:
        assert [c["tier"] for c in refusals] == ["warning"], refusals
        assert refused in refusals[0]["message"], refusals
        assert "copier update" in refusals[0]["message"], refusals
    if state == "modified":
        assert refusals[0]["paths"] == ["docs/README.md"], refusals
    if state == "untracked":
        assert refusals[0]["paths"] == ["docs/notes.txt"], refusals
    assert code == report["exit"], err
    _c, text, _e = _run([str(dest), "--today", TODAY], capsys)
    if refused is not None:
        assert refusals[0]["message"] in text, text


def test_without_a_base_the_project_is_judged_as_it_stands(tmp_path, template, capsys):
    """`_commit` resolves nowhere: copier cannot update either, so nothing is
    predicted and no scratch is made. DEST's own config names nothing stale, so
    a key only the template has must not reach the checks."""
    (template / "config" / "project.json.jinja").write_text(
        _twin(effect_proof_skip={"x": "reason"}), encoding="utf-8"
    )
    dest = _dest(tmp_path, template, manifest={"name": "demo", "make_targets": _POLICY})
    (dest / "Makefile").write_text(_MAKEFILE, encoding="utf-8")

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    report = json.loads(out)
    assert _errors(report, "W") == [], report["groups"]["W"]
    arrivals = [c["key"] for c in report["groups"]["config"] if c["kind"] == "arrives"]
    assert "make_targets.effect_proof_skip.x" in arrivals, report["groups"]["config"]
    assert {c["tier"] for c in report["groups"]["config"]} == {"info"}
    assert any(i["item"].startswith("no base") for i in report["not_checked"])
    assert report["base"]["resolved"] is None
    assert (code, report["exit"]) == (0, 0), err
    assert _scratch_left(tmp_path) == []


def test_a_failed_update_is_exit_2_and_leaves_no_scratch(tmp_path, template, capsys):
    """A copier update that fails (here: the template needs a copier that does
    not exist) leaves a partial report: exit 2 naming copier, the scratch path
    masked, earlier evidence on stdout and nothing left behind."""
    sha = _template_commits(template, {"config/project.json.jinja": _TWIN}, {})
    dest = _generated(tmp_path, template, sha)
    (template / "copier.yml").write_text(
        "_min_copier_version: '999'\n" + _COPIER_YML, encoding="utf-8"
    )
    _git(template, "commit", "-q", "-am", "needs a copier that does not exist")
    before = _snapshot(dest)

    code, out, err = _run([str(dest), "--today", TODAY], capsys)
    assert code == 2, out + err
    assert "PARTIAL" in out and "failed step: copier update" in out
    assert "copier" in err and "<scratch>" in err, err
    assert str(tmp_path / "systmp") not in err, err
    assert _scratch_left(tmp_path) == []
    assert _snapshot(dest) == before


# --- a migration that refuses over a conflicted import ----------------------------

# A fake `after` migration: the guard every keel job runs first, then the import
# it guards. *job* and *rerun* are what it names; *body* what it imports.
_JOB = """\
import os
import sys

_JOBS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_JOBS, os.path.dirname(_JOBS)]
import conflict_guard  # noqa: E402

conflict_guard.exit_if_conflicted(
    __file__, os.getcwd(), %r, %r, search_path=[_JOBS, os.path.dirname(_JOBS)]
)
%s
"""


# A fake `after` migration that reads the manifest, as every keel job that
# starts git does: it declares the read, and under an update (`--finish-with`)
# names the finish command, exactly as the real jobs build it.
_READING_JOB = """\
import os
import sys

_JOBS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_JOBS, os.path.dirname(_JOBS)]
import conflict_guard  # noqa: E402

PROJECT_READS = ("config/project.json",)

conflict_guard.exit_if_conflicted(
    __file__,
    os.getcwd(),
    %r,
    conflict_guard.job_rerun(
        __file__,
        os.getcwd(),
        sys.argv[1:],
        conflict_guard.finish_with_arg(sys.argv[1:]),
    ),
    search_path=[_JOBS, os.path.dirname(_JOBS)],
)
"""


def _migrating_template(template, jobs, theirs, readers=()):
    """The fake template with one `after` migration per (stem, rerun, imports
    dep) in *jobs*, in order, the real conflict_guard and what it imports
    beside them, and scripts/dep.py; the base tagged v0.1.0 and *theirs*
    committed over it as v0.2.0 (copier runs migrations only between two
    versions). A stem in *readers* is a `_READING_JOB` run with `--finish-with`, as copier.yml runs
    keel's own jobs. Returns the base's tag, which a generated DEST records as
    its `_commit`."""
    migrations = "".join(
        '  - command: ["{{ _copier_python }}", "scripts/jobs/%s.py"%s]\n'
        "    when: \"{{ _stage == 'after' }}\"\n"
        % (
            stem,
            ', "--finish-with", "{{ _copier_python }}"' if stem in readers else "",
        )
        for stem, _rerun, _dep in jobs
    )
    base = {
        "copier.yml": _COPIER_YML + "_migrations:\n" + migrations,
        "config/project.json.jinja": _TWIN,
        "scripts/dep.py": "VALUE = 1\n",
    }
    for rel in script_copy.imports_closure(_ROOT, ["scripts/jobs/conflict_guard.py"]):
        base[rel] = (_ROOT / rel).read_text(encoding="utf-8")
    for stem, rerun, dep in jobs:
        if stem in readers:
            base["scripts/jobs/%s.py" % stem] = _READING_JOB % stem
            continue
        base["scripts/jobs/%s.py" % stem] = _JOB % (
            stem,
            rerun,
            "import dep  # noqa: E402,F401" if dep else "",
        )
    sha = _template_commits(template, base, {})
    _git(template, "tag", "v0.1.0", sha)
    for rel, text in theirs.items():
        (template / rel).write_text(text, encoding="utf-8")
    _git(template, "add", "-A")
    _git(template, "commit", "-q", "-m", "theirs")
    _git(template, "tag", "v0.2.0")
    return "v0.1.0"


def _refused(report):
    return [i for i in report["not_checked"] if i["item"].startswith("migration ")]


def test_a_migration_refusing_over_a_conflict_the_update_leaves_is_not_checked(
    tmp_path, template, capsys
):
    """copier stops at the first `after` migration that refuses, and the real
    update of this project will refuse the same way: the audit reports the tree
    copier leaves, names the job and its rerun under not checked, and exits on
    the findings, never 2 (bedrock-platform's restamp over its edited
    check_structure.py)."""
    tag = _migrating_template(
        template, [("job", "make job", True)], {"scripts/dep.py": "VALUE = 2\n"}
    )
    dest = _generated(tmp_path, template, tag)
    (dest / "scripts" / "dep.py").write_text("VALUE = 3\n", encoding="utf-8")

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    assert code in (0, 1), err
    report = json.loads(out)
    assert code == report["exit"]
    assert [f["path"] for f in report["groups"]["conflict"]] == ["scripts/dep.py"]
    assert _refused(report) == [
        {
            "item": "migration job and every migration after it",
            "reason": "it refused over conflicted scripts/dep.py exactly as the real "
            "update will (copier stops at the first failed migration); resolve "
            "those files, then run `make job` to finish the update",
        }
    ], report["not_checked"]
    _c, text, _e = _run([str(dest), "--today", TODAY], capsys)
    assert "  - migration job and every migration after it: it refused" in text
    assert _scratch_left(tmp_path) == []


def test_the_audit_predicts_a_data_file_refusal_and_names_the_finish(
    tmp_path, template, capsys
):
    """A migration that reads config/project.json refuses over the conflict the
    update leaves there, as the real update of this project will (a downstream
    project's update died on that manifest with a JSON error instead): the
    audit names the manifest, the jobs never reached, and the command that
    finishes the update, with no scratch path in it."""
    tag = _migrating_template(
        template,
        [("reader", None, False), ("later", "make later", False)],
        {"config/project.json.jinja": _twin(gate_effects=["local", "read", "cost"])},
        readers=("reader",),
    )
    dest = _generated(tmp_path, template, tag)
    manifest = dest / "config" / "project.json"
    text = manifest.read_text(encoding="utf-8")
    ours = json.dumps(dict(_POLICY, gate_effects=["local", "tree"]))
    assert json.dumps(_POLICY) in text
    manifest.write_text(text.replace(json.dumps(_POLICY), ours), encoding="utf-8")
    _commit_dest(dest)

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    assert code in (0, 1), err
    report = json.loads(out)
    assert [f["path"] for f in report["groups"]["conflict"]] == ["config/project.json"]
    (refused,) = _refused(report)
    assert refused["item"] == "migration reader and every migration after it"
    reason = refused["reason"]
    assert "it refused over conflicted config/project.json exactly as" in reason
    assert reason.endswith(
        "then run `python scripts/jobs/finish_update.py` to finish the update"
    ), reason
    assert "keel-audit-" not in out and ap.SCRATCH_MASK not in reason
    assert ap.jobs_not_run(["reader", None, "later"], "reader") == ["reader", "later"]
    assert _scratch_left(tmp_path) == []


def test_a_refusal_naming_a_file_the_update_did_not_conflict_is_exit_2(
    tmp_path, template, capsys
):
    """The project committed markers of its own: the update leaves no conflict
    there, so the refusal is not the update's prediction but a broken project.
    The audit cannot tell what the update would leave: exit 2, as any failed
    update."""
    tag = _migrating_template(
        template, [("job", "make job", True)], {"scripts/other.py": "X = 1\n"}
    )
    dest = _generated(tmp_path, template, tag)
    (dest / "scripts" / "dep.py").write_text(
        "%s mine\nVALUE = 3\n%s\nVALUE = 1\n%s theirs\n" % ("<" * 7, "=" * 7, ">" * 7),
        encoding="utf-8",
    )

    code, out, err = _run([str(dest), "--today", TODAY], capsys)
    assert code == 2, out + err
    assert "PARTIAL" in out and "failed step: copier update" in out
    assert "copier update of <scratch>" in err and "failed" in err, err
    assert "scripts/dep.py (line 1)" in err, err
    assert _scratch_left(tmp_path) == []


_OWED = (
    'config/project.json: child_env.names lists "GIT_DIR", '
    "which child_env.repo_context_names marks as bound"
)


def test_owed_fixture_matches_the_real_refusal(tmp_path):
    import child_env
    import config_loader

    manifest = config_loader.read(str(_ROOT))
    manifest["child_env"]["names"].append("GIT_DIR")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    with pytest.raises(child_env.ChildEnvError) as caught:
        child_env.build_child_env(root=str(tmp_path))
    assert _OWED in str(caught.value)


def _task(stem, *, finish=True):
    """copier's line for a failed Task running scripts/jobs/<stem>.py; a
    migration passes `--finish-with`, a `_tasks` entry does not."""
    tail = ", '--finish-with', 'python'" if finish else ""
    return (
        "Task ['python', 'scripts/jobs/%s.py', '--quiet'%s] returned non-zero "
        "exit status 2." % (stem, tail)
    )


def _stopped_over(message, task=None):
    """The stderr copier writes when keep_edited_retired stops over *message*
    as a migration: its next step names the finish command under the same
    interpreter `_task` passes."""
    import conflict_guard

    return (
        "keep_edited_retired: cannot judge the files the update deleted: git "
        "diff-index: %s; fix what it names, then run `%s` | %s\n"
        % (
            message,
            conflict_guard.finish_rerun("python"),
            task or _task("keep_edited_retired"),
        )
    )


_JOBS = ["keep_edited_retired", None, "restamp_docs"]


def test_a_migration_stopping_over_an_owed_error_is_the_prediction():
    """An `after` migration that runs the project's own code stops on a fault
    the tree copier leaves holds, and the audit reports that fault as owed:
    the real update stops there too, so the refusal is what the audit
    predicts, named with its job and the finish command, not a broken audit."""
    afters = [[("X", "error", _OWED), ("A", "warning", "docs/x.md: stale")]]
    assert ap.owed_refusal(
        _stopped_over(_OWED), _judged(afters, stderr=_stopped_over(_OWED)), _JOBS
    ) == {
        "job": "keep_edited_retired",
        "owed": [("X", _OWED)],
        "rerun": ap.FINISH_RERUN,
    }


def test_owed_migration_error_survives_line_shifts_between_resolutions() -> None:
    message = "a.py:3: missing environment"
    afters = [
        [("X", "error", message)],
        [("X", "error", "a.py:5: missing environment")],
    ]
    assert ap.owed_refusal(
        _stopped_over(message), _judged(afters, stderr=_stopped_over(message)), _JOBS
    ) == {
        "job": "keep_edited_retired",
        "owed": [("X", message)],
        "rerun": ap.FINISH_RERUN,
    }


@pytest.mark.parametrize(
    "afters, jobs, stderr",
    [
        # Only one resolution has the error: it is not owed.
        ([[("X", "error", _OWED)], []], _JOBS, _stopped_over(_OWED)),
        # A warning is never owed.
        ([[("X", "warning", _OWED)]], _JOBS, _stopped_over(_OWED)),
        # The migration stopped over something the audit does not report.
        (
            [[("X", "error", _OWED)]],
            _JOBS,
            _stopped_over("git: fatal: not a git repository"),
        ),
        # copier.yml cannot be read: no migration can be named.
        ([[("X", "error", _OWED)]], None, _stopped_over(_OWED)),
        # The failed script is no migration of the template.
        ([[("X", "error", _OWED)]], ["restamp_docs"], _stopped_over(_OWED)),
        # A `_tasks` entry, not a migration, failed: restamp_docs is both, and
        # only a migration passes `--finish-with`.
        (
            [[("X", "error", _OWED)]],
            _JOBS,
            _stopped_over(_OWED, _task("restamp_docs", finish=False)),
        ),
        # Two migrations are named: which one stopped is not known.
        (
            [[("X", "error", _OWED)]],
            _JOBS,
            _stopped_over(_OWED) + _task("restamp_docs") + "\n",
        ),
    ],
    ids=[
        "one-resolution",
        "warning",
        "unreported-fault",
        "unreadable-migrations",
        "job-not-listed",
        "a-task-failed",
        "two-jobs-named",
    ],
)
def test_a_migration_stopping_over_anything_else_is_not_predicted(afters, jobs, stderr):
    """None unless copier names exactly one migration as the failed task and
    what it printed is, verbatim, an error every resolution of the tree has:
    anything else is a failed update the audit cannot stand in for (exit 2)."""
    assert ap.owed_refusal(stderr, _judged(afters, stderr=stderr), jobs) is None


def test_no_job_named_means_no_migration_is_assumed_to_have_run():
    """An `rm` migration is None in migration_jobs, so a None job must not
    match it: the caller then assumes nothing ran."""
    assert ap.jobs_not_run(_JOBS, None) is None


def test_a_tree_a_failed_update_leaves_unjudgeable_is_the_update_failure(
    tmp_path, template, capsys, monkeypatch
):
    """The update failed with no refusal the audit predicts, and judging the
    tree it left crashes: the copier failure is the cause and exit 2, never an
    escaped traceback, whose exit 1 would read as an owed error."""
    tag = _migrating_template(
        template, [("job", "make job", True)], {"scripts/other.py": "X = 1\n"}
    )
    dest = _generated(tmp_path, template, tag)
    (dest / "scripts" / "dep.py").write_text(
        "%s mine\nVALUE = 3\n%s\nVALUE = 1\n%s theirs\n" % ("<" * 7, "=" * 7, ">" * 7),
        encoding="utf-8",
    )
    calls = []
    real = ap.check_structure.run_checks

    def crash_after_the_update(root, *, project_checks=True):
        calls.append(root)
        if len(calls) > 1:
            raise RuntimeError("planted: the tree cannot be judged")
        return real(root, project_checks=project_checks)

    monkeypatch.setattr(ap.check_structure, "run_checks", crash_after_the_update)
    code, out, err = _run([str(dest), "--today", TODAY], capsys)
    assert len(calls) == 2, calls  # not vacuous: the crash was reached
    assert code == 2, out + err
    assert "copier update of <scratch>" in err and "failed" in err, err
    assert _scratch_left(tmp_path) == []


@pytest.mark.parametrize(
    "jobs, restamped",
    [
        # The restamp itself refuses: no stamp is rewritten.
        ([("restamp_docs", "make restamp-docs", True)], False),
        # A job before it refuses: copier never reaches the restamp.
        (
            [("job", "make job", True), ("restamp_docs", "make restamp-docs", False)],
            False,
        ),
        # The restamp ran before the job that refused: the stamps are rewritten.
        (
            [("restamp_docs", "make restamp-docs", False), ("job", "make job", True)],
            True,
        ),
    ],
    ids=["restamp-refuses", "earlier-job-refuses", "restamp-ran-first"],
)
def test_a_refused_restamp_does_not_claim_the_update_rewrites_stamps(
    tmp_path, template, capsys, jobs, restamped
):
    tag = _migrating_template(template, jobs, {"scripts/dep.py": "VALUE = 2\n"})
    dest = _generated(tmp_path, template, tag)
    (dest / "scripts" / "dep.py").write_text("VALUE = 3\n", encoding="utf-8")
    _commit_dest(dest)
    readme = dest / "docs" / "README.md"
    readme.write_text(readme.read_text() + "\nedited\n")

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    assert code in (0, 1), err
    report = json.loads(out)
    fresh = report["groups"]["freshness"]
    stamps = report["groups"]["restamp"]
    assert [f["path"] for f in fresh] == ["docs/README.md"], fresh
    assert [f["path"] for f in stamps] == ["docs/README.md"], stamps
    if restamped:
        assert fresh[0]["resolved_by"] == ap.FRESHNESS_RESOLVED_BY
        assert "will rewrite this stamp" in stamps[0]["message"]
    else:
        assert fresh[0]["resolved_by"] != ap.FRESHNESS_RESOLVED_BY
        assert "`%s`" % ap.RESTAMP_RERUN in fresh[0]["resolved_by"], fresh
        assert "will rewrite" not in stamps[0]["message"], stamps
        assert "`%s`" % ap.RESTAMP_RERUN in stamps[0]["message"], stamps
    # Warning-tier: what names the remedy changes, not what is counted.
    assert report["summary"]["counts"]["freshness"]["resolved_by_update"] == 0


@pytest.mark.parametrize(
    "conflicted", ["scripts/jobs/review_docs.py", "config/project.json"]
)
def test_the_restamp_rerun_the_audit_names_is_the_one_the_restamp_prints(
    tmp_path, conflicted
):
    """RESTAMP_RERUN is not a second copy of a fact: it is read back from what
    scripts/jobs/restamp_docs.py prints when it refuses, over a module it
    imports or over the manifest it reads, outside an update (no
    `--finish-with`, as copier's `_tasks` runs it)."""
    proj = tmp_path / "proj"
    shutil.copytree(
        str(_ROOT / "scripts"),
        str(proj / "scripts"),
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (proj / "config").mkdir()
    shutil.copy(str(_ROOT / "config" / "project.json"), str(proj / "config"))
    target = proj / conflicted
    target.write_text(
        target.read_text(encoding="utf-8")
        + "%s a\nx\n%s\ny\n%s b\n" % ("<" * 7, "=" * 7, ">" * 7),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, "scripts/jobs/restamp_docs.py", "--quiet"],
        cwd=str(proj),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    assert proc.returncode == 2, proc.stderr
    (refusal,) = ap.conflict_guard.read_refusals(proc.stderr)
    assert (refusal[0], refusal[2]) == (ap.RESTAMP_JOB, ap.RESTAMP_RERUN)
    assert [path for path, _line in refusal[1]] == [conflicted]


def test_a_symlink_leaving_dest_is_never_written_through(tmp_path, template, capsys):
    """Copier writes through a symlink, so a link out of DEST copied as a link
    would let the update write outside the scratch tree. The copy holds the
    target's bytes instead, and the report says so."""
    sha = _template_commits(
        template,
        {"config/project.json.jinja": _TWIN, "Makefile": _MAKEFILE},
        {"Makefile": _MAKEFILE + _TAIL},
    )
    dest = _generated(tmp_path, template, sha)
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "Makefile"
    target.write_text(_MAKEFILE, encoding="utf-8")
    (dest / "Makefile").unlink()
    os.symlink(str(target), str(dest / "Makefile"))
    before = (target.read_bytes(), target.stat().st_mtime_ns)
    link_before = _snapshot(dest)

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    assert code in (0, 1), err
    assert (target.read_bytes(), target.stat().st_mtime_ns) == before
    assert _snapshot(dest) == link_before
    named = [i for i in json.loads(out)["not_checked"] if i["item"] == "Makefile"]
    assert named and "outside DEST" in named[0]["reason"], json.loads(out)[
        "not_checked"
    ]
    assert _scratch_left(tmp_path) == []


def _git_fault_dest(tmp_path, template, fault):
    """A committed DEST whose git is then broken by *fault* (a function of the
    DEST directory); the fault is built in the test's own tmp tree."""
    dest = _dest(tmp_path, template)
    _commit_dest(dest)
    fault(dest)
    return dest


def _corrupt_index(dest):
    (dest / ".git" / "index").write_bytes(b"not an index\n")


def _malformed_config(dest):
    with open(str(dest / ".git" / "config"), "a", encoding="utf-8") as fh:
        fh.write("[broken\n")


def _forget_head_commit(repo):
    """Move the loose object HEAD's commit lives in: the ref stays and its
    commit is unreadable, the state in which `rev-parse --verify -q` exits 1,
    silently, as it does for no commit at all. Built in the test's own tmp tree."""
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    (repo / ".git" / "objects" / sha[:2] / sha[2:]).rename(
        repo.parent / "missing-commit"
    )


def _objects_gone(dest):
    _forget_head_commit(dest)


def _bare(dest):
    # The bare layout by hand: DEST's own `config/` directory is where a bare
    # repository keeps its `config` file, so `git init --bare` cannot run here.
    (dest / ".git").rename(dest.parent / "saved-git")
    (dest / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (dest / "objects").mkdir()
    (dest / "refs").mkdir()


@pytest.mark.parametrize(
    "fault",
    [_corrupt_index, _malformed_config, _objects_gone, _bare],
    ids=["corrupt-index", "malformed-config", "unreadable-objects", "bare-repository"],
)
@pytest.mark.parametrize("with_base", [False, True], ids=["no-base", "base"])
def test_a_git_that_failed_in_a_repository_is_a_refusal_never_not_checked(
    tmp_path, template, capsys, fault, with_base
):
    """A git failure where DEST is in a repository is exit 2 naming DEST, never
    a zero exit with freshness listed as not checked; that list is for what is
    legitimately absent (no git, no repository)."""
    if with_base:
        sha = _template_commits(template, {"a.txt": "a\n"}, {"a.txt": "b\n"})
        dest = _dest(tmp_path, template, commit=sha)
        _commit_dest(dest)
        fault(dest)
    else:
        dest = _git_fault_dest(tmp_path, template, fault)
    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    assert code == 2, (out, err)
    assert out == ""
    assert dest.name in err and "git" in err, err


def test_not_checked_section_is_always_present(tmp_path, template, capsys):
    dest = _dest(tmp_path, template)
    _code, text, _err = _run([str(dest), "--today", TODAY], capsys)
    _code, out, _err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    items = json.loads(out)["not_checked"]
    joined = "\n".join("%s: %s" % (i["item"], i["reason"]) for i in items)
    for needle in ("effect sweep", "test suite", "shell", "5-line cap"):
        assert needle in joined, joined
        assert needle in text
    no_git = [i for i in items if i["reason"].startswith("no git")]
    assert sorted(i["item"] for i in no_git) == ["freshness", "restamp"]
    # _commit 0000000 resolves nowhere: nothing is predicted.
    assert any(i["item"].startswith("no base") for i in items), joined
    assert "no base" in text


def test_dest_code_is_never_imported_or_run(tmp_path, template, capsys):
    """With a base that resolves, so the prediction runs: neither the audit nor
    the copy's git or copier child runs DEST's code, make targets, git hooks
    (`.git/hooks`, a `core.hooksPath`) or the commands its git config names."""
    sha = _template_commits(template, {"config/project.json.jinja": _TWIN}, {})
    dest = _generated(tmp_path, template, sha)
    witness = tmp_path / "sentinel"
    (dest / "scripts").mkdir()
    for name in ("check_structure.py", "child_env.py", "review_docs.py"):
        (dest / "scripts" / name).write_text(
            "raise SystemExit('DEST code was imported')\n"
        )
    (dest / "Makefile").write_text(
        _GUARD + "x: ## [local] X\n\ttouch %s.make\n" % witness
    )
    _commit_dest(dest)
    hook = tmp_path / "fsmonitor.sh"
    hook.write_text("#!/bin/sh\ntouch %s.fsmonitor\nexit 1\n" % witness)
    hook.chmod(0o755)
    _git(dest, "config", "core.fsmonitor", str(hook))
    # A clean filter DEST's config names, selected by its own attributes: git
    # status re-hashes a stat-dirty file through it unless the audit stops it.
    clean = tmp_path / "clean.sh"
    clean.write_text("#!/bin/sh\ntouch %s.filter\ncat\n" % witness)
    clean.chmod(0o755)
    _git(dest, "config", "filter.probe.clean", str(clean))
    (dest / ".git" / "info").mkdir(exist_ok=True)
    (dest / ".git" / "info" / "attributes").write_text("*.md filter=probe\n")
    # Every hook a commit runs, in DEST's own hooks directory and in one its
    # config names: the copy is committed, and copier commits in it too.
    for hooks in (dest / ".git" / "hooks", tmp_path / "hooks"):
        hooks.mkdir(exist_ok=True)
        for name in ("pre-commit", "post-commit", "post-checkout"):
            path = hooks / name
            path.write_text("#!/bin/sh\ntouch %s.hook\n" % witness)
            path.chmod(0o755)
    _git(dest, "config", "core.hooksPath", str(tmp_path / "hooks"))
    readme = dest / "docs" / "README.md"
    os.utime(str(readme), (readme.stat().st_atime, readme.stat().st_mtime + 7))
    assert not list(tmp_path.glob("sentinel*"))

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)

    assert code in (0, 1), err
    assert "conflicts" in json.loads(out)["summary"]
    assert not list(tmp_path.glob("sentinel*"))
    roots = [os.path.realpath(str(p)) for p in (dest, tmp_path / "systmp")]
    for module in list(sys.modules.values()):
        path = os.path.realpath(getattr(module, "__file__", None) or "")
        for root in roots:
            assert not path.startswith(root + os.sep), path
    assert _scratch_left(tmp_path) == []


@pytest.mark.parametrize("with_base", [False, True], ids=["as-it-stands", "predicted"])
def test_audit_never_runs_dest_project_checks(tmp_path, template, capsys, with_base):
    """DEST's `structure.project_checks` modules are DEST code: the audit runs
    the template's lettered checks only, on DEST as it stands and on the copy
    an update leaves, and names what it did not run."""
    manifest = {
        "name": "demo",
        "structure": {"extra_toplevel": ["checks"], "project_checks": "checks"},
    }
    if with_base:
        sha = _template_commits(template, {"config/project.json.jinja": _TWIN}, {})
        dest = _generated(tmp_path, template, sha)
        (dest / "config" / "project.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
    else:
        dest = _dest(tmp_path, template, manifest=manifest)
    _label(dest, "checks")
    witness = tmp_path / "sentinel"
    (dest / "checks" / "x.py").write_text(
        "open(%r, 'w').close()\n\ndef check(root):\n    return [('error', 'x')]\n"
        % str(witness),
        encoding="utf-8",
    )
    _commit_dest(dest)

    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)

    assert code in (0, 1), err
    report = json.loads(out)
    assert not witness.exists()
    assert not [g for g in report["groups"] if g.startswith("project:")]
    items = [i["item"] for i in report["not_checked"]]
    assert any("structure.project_checks" in item for item in items), items


def test_dest_config_is_never_written(tmp_path, template, capsys):
    dest = _dest(tmp_path, template)
    _commit_dest(dest)
    watched = [dest / "config" / "project.json", dest / ".copier-answers.yml"]
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in watched]
    whole = _snapshot(dest)
    _code, out, _err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    assert any(c["kind"] == "arrives" for c in json.loads(out)["groups"]["config"])
    assert [(p.read_bytes(), p.stat().st_mtime_ns) for p in watched] == before
    assert _snapshot(dest) == whole


# --- the retired group: a file the update deletes ---------------------------------


@pytest.mark.parametrize("kind", ["file", "outside-link", "dangling"])
def test_retired_group_flags_only_an_edited_copy_the_update_deletes(
    tmp_path, template, capsys, monkeypatch, kind
):
    """copier's update deletes every file the template retired, edited or not.
    The guard migration puts an edited one back; this fake template has no
    migrations at all, so nothing does, as when a later `rm` migration deletes
    a named path. The audit names the edited copy the update would delete,
    with the same rule as the guard (keep_edited_retired.is_edited): a copy
    that differs only in its `updated:` stamp is not an edit."""
    old = _FM % ("old", "doc", "docs-old")
    sha = _template_commits(
        template,
        {
            "config/project.json.jinja": _TWIN,
            "docs/edited.md": old,
            "docs/stamped.md": old.replace("docs-old", "docs-stamped"),
            "docs/plain.md": old.replace("docs-old", "docs-plain"),
        },
        {},
    )
    _git(template, "rm", "-q", "docs/edited.md", "docs/stamped.md", "docs/plain.md")
    _git(template, "commit", "-q", "-m", "retire three docs")
    dest = _generated(tmp_path, template, sha)
    edited = dest / "docs" / "edited.md"
    text = edited.read_text().replace("owner: me", "owner: us")
    edited.write_text(text)
    if kind != "file":
        edited.unlink()
        edited.symlink_to(tmp_path / "outside.md")
        if kind == "outside-link":
            (tmp_path / "outside.md").write_text(text)
    stamped = dest / "docs" / "stamped.md"
    stamped.write_text(
        stamped.read_text().replace("updated: 2026-01-01", "updated: 2026-02-02")
    )

    predict, predicted = ap.predict, []

    def spy(*args):
        predicted.append(predict(*args))
        return predicted[-1]

    monkeypatch.setattr(ap, "predict", spy)
    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    report = json.loads(out)
    retired = report["groups"]["retired"]
    assert predicted[0].uncopied == (
        {"docs/edited.md"} if kind == "dangling" else set()
    )
    if kind == "dangling":
        # Not copied, so nothing says what the update does to it.
        assert retired == [], err
        assert "docs/edited.md" in [r["item"] for r in report["not_checked"]]
        return
    assert [(f["tier"], f["path"]) for f in retired] == [("error", "docs/edited.md")]
    assert retired[0]["message"] == (
        "the update deletes docs/edited.md, which the project edited"
    ), retired
    assert report["summary"]["counts"]["retired"]["error"] == 1, report["summary"]
    assert report["summary"]["errors"] == 1, report["summary"]
    assert (code, report["exit"]) == (1, 1), err
    _c, text, _e = _run([str(dest), "--today", TODAY], capsys)
    assert "the update deletes docs/edited.md, which the project edited" in text


@pytest.mark.parametrize("edited", [False, True], ids=["as-rendered", "edited"])
def test_a_deleted_twin_is_judged_by_its_render_with_the_computed_answers(
    tmp_path, monkeypatch, edited
):
    """copier records no `when: false` answer, so the twin renders only once
    `project_title` is computed from the answers that are recorded."""
    blobs = {
        "copier.yml": b"project_title:\n  when: false\n"
        b"  default: '{{ project_name | title }}'\n",
        "LOG.md.jinja": b"# {{ project_title }}\n",
    }
    monkeypatch.setattr(ap, "TEMPLATE", str(tmp_path / "template"))
    template = tmp_path / "template"
    template.mkdir()
    for name, data in blobs.items():
        (template / name).write_bytes(data)
    _git(template, "init", "-q")
    _git(template, "add", "-A")
    _git(template, "commit", "-q", "-m", "base")
    sha = _git(template, "rev-parse", "HEAD").strip()
    dest, after = tmp_path / "dest", tmp_path / "after"
    dest.mkdir()
    after.mkdir()
    (dest / "LOG.md").write_text("# Acme\n" + ("Ours.\n" if edited else ""))
    monkeypatch.setattr(ap, "_dest_paths", lambda root: ["LOG.md"])
    tree = {"LOG.md.jinja": "blob", "copier.yml": "blob"}
    found = ap._retired(
        str(dest), sha, tree, str(after), answers={"project_name": "acme"}
    )
    assert [(f["tier"], f["path"]) for f in found] == (
        [("error", "LOG.md")] if edited else []
    )


def _retired_group(dest, capsys):
    code, out, err = _run([str(dest), "--today", TODAY, "--json"], capsys)
    report = json.loads(out)
    found = [(f["tier"], f["path"], f["message"]) for f in report["groups"]["retired"]]
    return code, found, report, err


@pytest.mark.parametrize("clash", [False, True], ids=["merged", "conflict"])
def test_an_edited_file_the_update_carries_is_never_called_deleted(
    tmp_path, template, capsys, clash
):
    """AGENT.md became AGENTS.md: the update merges the project's edit into the
    new file, so the audit says that, and reports a conflict there as one."""
    base_text = "# Rules\n\nold name\n\nshort\n"
    argv = ["{{ _copier_python }}"]
    argv += [str(_ROOT / "scripts" / "jobs" / "keep_edited_retired.py")]
    argv += ["--template", "{{ _copier_conf.src_path }}"]
    argv += ["--from", "{{ _version_from }}", "--answers", ".copier-answers.yml"]
    argv += ["--carry", "AGENT.md:AGENTS.md"]
    migration = "_migrations:\n  - command: %s\n    when: %s\n" % (
        json.dumps(argv),
        json.dumps("{{ _stage == 'after' }}"),
    )
    sha = _template_commits(
        template,
        {
            "copier.yml": _COPIER_YML + migration,
            "config/project.json.jinja": _TWIN,
            "docs/team/AGENT.md": base_text,
        },
        {},
    )
    _git(template, "tag", "v0.1.0", sha)
    _git(template, "mv", "docs/team/AGENT.md", "docs/team/AGENTS.md")
    (template / "docs" / "team" / "AGENTS.md").write_text(
        base_text.replace("old", "new")
    )
    _git(template, "commit", "-qam", "rename the rules file")
    _git(template, "tag", "v0.2.0")
    dest = _generated(tmp_path, template, "v0.1.0")
    ours = base_text.replace("old name", "ours") if clash else base_text + "ours\n"
    (dest / "docs" / "team" / "AGENT.md").write_text(ours)

    _code, found, report, err = _retired_group(dest, capsys)

    said = (
        "the update carries docs/team/AGENT.md, which the project edited, to "
        "docs/team/AGENTS.md and merges the two"
    )
    if clash:
        said += "; it leaves a conflict there"
    assert found == [("info", "docs/team/AGENT.md", said)], err
    assert [f["path"] for f in report["groups"]["conflict"]] == (
        ["docs/team/AGENTS.md"] if clash else []
    )
    assert report["summary"]["counts"]["retired"]["error"] == 0
    assert (dest / "docs" / "team" / "AGENT.md").read_text() == ours


@pytest.mark.parametrize("operation", ["copy", "resolve"])
def test_external_output_preserved(tmp_path, monkeypatch, operation):
    root = tmp_path / "copy"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    witness = outside / "a.txt"
    witness.write_bytes(
        b"<<<<<<< before updating\nours\n=======\ntheirs\n>>>>>>> after updating\n"
    )
    before = witness.read_bytes()
    (root / "link").symlink_to(outside, target_is_directory=True)
    src = tmp_path / "source"
    (src / "link").mkdir(parents=True)
    (src / "link/a.txt").write_bytes(b"replacement")
    monkeypatch.setattr(ap.check_structure, "run_checks", lambda *args, **kwargs: [])
    caught = None
    try:
        if operation == "copy":
            ap._copy_entry(str(src), "link/a.txt", str(root), [])
        else:
            ap._judge_resolutions(str(root), ["link/a.txt"])
    except ap.AuditError as exc:
        caught = exc
    assert witness.read_bytes() == before
    assert caught is not None


@pytest.mark.parametrize("linked", [False, True])
def test_internal_parent_link_and_missing_target(tmp_path, linked):
    src = tmp_path / "source"
    (src / "docs").mkdir(parents=True)
    (src / "docs/new.txt").write_bytes(b"copied")
    root = tmp_path / "copy"
    root.mkdir()
    if linked:
        (root / "actual").mkdir()
        (root / "docs").symlink_to("actual", target_is_directory=True)
    ap._copy_entry(str(src), "docs/new.txt", str(root), [])
    assert (root / "docs/new.txt").read_bytes() == b"copied"


def test_a_copy_destination_that_is_a_link_names_the_link_not_its_target(tmp_path):
    root = tmp_path / "copy"
    root.mkdir()
    (root / "other.yml").write_text("other\n", encoding="utf-8")
    (root / ap.ANSWERS).symlink_to("other.yml")
    assert ap._copy_path(str(root), ap.ANSWERS) == str(root / ap.ANSWERS)


@pytest.mark.parametrize("reader", ["render", "dest", "json"])
@pytest.mark.parametrize("extra", [0, 1])
def test_audit_json_nesting_boundary(tmp_path, reader, extra):
    import yaml

    depth = ap.config_loader.JSON_MAX_DEPTH + extra - 1
    body = '{"nested":' + "[" * depth + "0" + "]" * depth + "}"
    (tmp_path / "config").mkdir()
    (tmp_path / ap.MANIFEST).write_text(body, encoding="utf-8")
    (tmp_path / ap.ANSWERS).write_text(
        "_src_path: template\n_commit: sha\n", encoding="utf-8"
    )

    def read():
        if reader == "render":
            return ap.render_configs({"copier.yml": "{}", ap.MANIFEST: body}.get, {})[
                0
            ][ap.MANIFEST]
        if reader == "dest":
            return ap._load_dest(str(tmp_path), yaml)[1]
        return ap._read_dest_json(str(tmp_path), ap.MANIFEST)

    if extra:
        error = ap._Refusal if reader == "dest" else ap.AuditError
        with pytest.raises(error, match="config/project.json.*repair"):
            read()
    else:
        assert read() == json.loads(body)


def test_child_nul_listing_keeps_path_bytes(tmp_path: Path) -> None:
    raw = b"100644 0 1\tdocs/a\xff\rb.md\0"
    argv = [sys.executable, "-c", "import os; os.write(1, %r)" % raw, "-z"]
    out = ap._child(argv, str(tmp_path), {}, str(tmp_path), "child")
    assert os.fsencode(out) == raw


@pytest.mark.parametrize(
    "word", ["format port", "compat port", "that port", "(concat port"]
)
def test_finding_key_needs_the_whole_word_at(word: str) -> None:
    keys = {
        ap._finding_key(("Z", "error", "%s:%s is taken" % (word, number)))
        for number in (8080, 9090)
    }
    assert len(keys) == 2


@pytest.mark.parametrize("message", ["at port:%d", "seen at port:%d", "(at port:%d)"])
def test_finding_key_discounts_a_path_after_the_word_at(message: str) -> None:
    assert ap._finding_key(("Z", "error", message % 3)) == ap._finding_key(
        ("Z", "error", message % 4)
    )


@pytest.mark.parametrize("flags", [[], ["--json"]])
def test_a_path_that_is_not_utf8_is_printed_as_an_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys, flags: list[str]
) -> None:
    # os.fsdecode holds an undecodable byte as a surrogate, which stdout refuses.
    name = "docs/a%s.md" % chr(0xDCFF)
    monkeypatch.setattr(ap, "audit", lambda dest, today: {"exit": 0, "summary": {}})
    monkeypatch.setattr(ap, "render_text", lambda report: name)
    monkeypatch.setattr(
        ap, "render_json", lambda report: json.dumps(name, ensure_ascii=False)
    )
    code, out, _err = _run([str(tmp_path), "--today", TODAY, *flags], capsys)
    assert code == 0 and "docs/a" + chr(92) + "udcff.md" in out


@pytest.mark.parametrize(
    "kind", ["file", "directory", "dangling", "internal", "loop", "submodule"]
)
def test_copy_keeps_heads_link_and_submodule_handling(tmp_path, kind):
    dest = tmp_path / "dest"
    dest.mkdir()
    copy_root = tmp_path / "copy"
    copy_root.mkdir()
    target = tmp_path / "target"
    if kind in ("directory", "submodule"):
        target.mkdir()
    elif kind != "dangling":
        target = dest / "target" if kind == "internal" else target
        target.write_text("target bytes", encoding="utf-8")
    if kind == "submodule":
        (dest / "link").mkdir()
    else:
        (dest / "link").symlink_to("link" if kind == "loop" else target)
    not_checked = []
    held = ap._copy_entry(str(dest), "link", str(copy_root), not_checked)
    assert held is (kind in ("file", "internal", "loop"))
    if kind in ("internal", "loop"):
        assert (copy_root / "link").is_symlink()
        assert not_checked == []
    elif kind == "file":
        assert (copy_root / "link").read_text() == "target bytes"
        assert "target's bytes" in not_checked[0]["reason"]
    else:
        assert not (copy_root / "link").exists()
        assert [row["item"] for row in not_checked] == ["link"]


@pytest.mark.parametrize("kind", ["nested", "pipe", "copy-error"])
def test_an_entry_the_copy_lacks_is_never_reported_as_held(tmp_path, monkeypatch, kind):
    """A True here would let the audit call the missing copy a deletion."""
    dest, copy_root = tmp_path / "dest", tmp_path / "copy"
    dest.mkdir()
    copy_root.mkdir()
    rel = "entry/" if kind == "nested" else "entry"
    if kind == "nested":
        (dest / "entry/.git").mkdir(parents=True)
    elif kind == "pipe":
        os.mkfifo(dest / "entry")
    else:
        (dest / "entry").write_text("bytes", encoding="utf-8")

        def refuse(*_args):
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(ap.shutil, "copy2", refuse)
    not_checked = []
    assert ap._copy_entry(str(dest), rel, str(copy_root), not_checked) is False
    assert not (copy_root / "entry").exists()
    if kind != "pipe":
        assert [row["item"] for row in not_checked] == ["entry"]


def test_ignored_inventory_names_topmost_inputs_and_prunes_known_dirs(
    tmp_path, template
):
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / ".gitignore").write_text(
        "ignored.py\ncache/\n__pycache__/\n", encoding="utf-8"
    )
    (dest / "ignored.py").write_text("pass\n", encoding="utf-8")
    (dest / "cache").mkdir()
    (dest / "cache/a").write_text("ignored", encoding="utf-8")
    (dest / "__pycache__").mkdir()
    (dest / "__pycache__/a").write_text("ignored", encoding="utf-8")
    _commit_dest(dest)
    not_checked = []
    ap._unjudged_paths(str(dest), not_checked)
    named = {row["item"]: row["reason"] for row in not_checked}
    assert list(named) == ["cache/", "ignored.py"]
    assert "git ignores" in named["ignored.py"]
    assert all("repair" not in reason for reason in named.values())


@pytest.mark.parametrize("rel", [ap.ANSWERS, ap.MANIFEST])
def test_linked_audit_prerequisite_is_read_as_at_head(tmp_path, template, rel):
    import yaml

    dest = _dest(tmp_path, template)
    target = tmp_path / "outside"
    (dest / rel).rename(target)
    (dest / rel).symlink_to(target)
    answers, manifest = ap._load_dest(str(dest), yaml)
    assert answers["_commit"] == "0000000"
    assert manifest == {"name": "demo"}


def test_reader_follows_linked_parent_as_at_head(tmp_path):
    dest = tmp_path / "dest"
    outside = tmp_path / "outside"
    dest.mkdir()
    outside.mkdir()
    (outside / "data.json").write_text("{}", encoding="utf-8")
    (dest / "config").symlink_to(outside, target_is_directory=True)
    assert ap.worktree_reader(str(dest))("config/data.json") == "{}"
    assert ap._read_dest_json(str(dest), "config/data.json") == {}


@pytest.mark.parametrize("with_git", [False, True])
def test_audit_reports_template_sources_by_path(tmp_path, template, with_git):
    dest = _dest(tmp_path, template)
    (dest / "extra.py.jinja").write_text("{{ content }}\n", encoding="utf-8")
    if with_git:
        _commit_dest(dest)
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    assert any(row["item"] == "extra.py.jinja" for row in report["not_checked"])


@pytest.mark.parametrize("ignored", [False, True])
def test_ignored_or_untracked_input_keeps_freshness_and_restamp(
    tmp_path, template, ignored
):
    dest = _dest(tmp_path, template)
    (dest / ".gitignore").write_text(".env\n" if ignored else "", encoding="utf-8")
    _commit_dest(dest)
    readme = dest / "docs/README.md"
    readme.write_text(readme.read_text() + "\nedited\n", encoding="utf-8")
    before = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    (dest / ".env").write_text("local input\n", encoding="utf-8")
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    assert report["exit"] == before["exit"] == 0
    assert report["groups"] == before["groups"]
    assert len(report["groups"]["freshness"]) == len(report["groups"]["restamp"]) == 1


def test_ignored_inventory_caps_rows(tmp_path):
    (tmp_path / ".gitignore").write_text("ignored-*\n", encoding="utf-8")
    _commit_dest(tmp_path)
    for number in range(55):
        (tmp_path / ("ignored-%02d" % number)).write_text("input", encoding="utf-8")
    rows = []
    ap._unjudged_paths(str(tmp_path), rows)
    assert [row["item"] for row in rows] == ["ignored-%02d" % n for n in range(50)] + [
        "and 5 more"
    ]


def test_ignored_listing_failure_uses_git_refusal(tmp_path, template, monkeypatch):
    dest = _dest(tmp_path, template)
    _commit_dest(dest)
    git = ap._git

    def failed(cwd, *args, **kwargs):
        if "ls-files" in args and ("--ignored" in args or "-i" in args):
            return 128, b"" if kwargs.get("binary") else "", "listing failed"
        return git(cwd, *args, **kwargs)

    monkeypatch.setattr(ap, "_git", failed)
    with pytest.raises(ap.AuditError) as caught:
        ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    assert str(dest) in str(caught.value)
    assert "repair the repository" in str(caught.value)


def test_ignored_listing_accepts_non_utf8_names(tmp_path, template):
    dest = _dest(tmp_path, template)
    (dest / ".gitignore").write_text("ignored-*\n", encoding="utf-8")
    _commit_dest(dest)
    name = os.fsdecode(b"ignored-\xff")
    (dest / name).write_bytes(b"input")
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    assert report["exit"] == 0
    assert any(row["item"] == "ignored-\\udcff" for row in report["not_checked"])
    ap.render_text(report).encode("utf-8")
    json.loads(ap.render_json(report).encode("utf-8"))


def test_ignored_new_template_file_keeps_heads_verdict(tmp_path, template):
    sha = _template_commits(
        template, {"config/project.json.jinja": _TWIN}, {"new.txt": "new input\n"}
    )
    dest = _generated(tmp_path, template, sha)
    (dest / ".gitignore").write_text("new.txt\n", encoding="utf-8")
    (dest / "new.txt").write_text("ignored input\n", encoding="utf-8")
    _commit_dest(dest)
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    assert report["exit"] == 0
    assert report["status"] == "complete"
    assert report["summary"]["errors"] == 0


def test_ignored_inputs_never_disable_letter_checks(tmp_path, template):
    dest = _dest(tmp_path, template)
    (dest / ".gitignore").write_text("unlabelled/\n", encoding="utf-8")
    (dest / "unlabelled").mkdir()
    (dest / "unlabelled/input").write_text("input", encoding="utf-8")
    _commit_dest(dest)
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    assert report["exit"] == 1
    assert any("unlabelled" in row["message"] for row in report["groups"]["B"])


def test_ignored_rows_in_text_and_json_end_with_overflow(tmp_path, template):
    dest = _dest(tmp_path, template)
    (dest / ".gitignore").write_text("ignored-*\n", encoding="utf-8")
    _commit_dest(dest)
    for number in range(55):
        (dest / ("ignored-%02d" % number)).write_text("input", encoding="utf-8")
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    rows = json.loads(ap.render_json(report))["not_checked"]
    ignored = [row for row in rows if row["reason"].startswith("git ignores")]
    assert [row["item"] for row in ignored] == [
        "ignored-%02d" % n for n in range(50)
    ] + ["and 5 more"]
    assert rows[-1] == ignored[-1]
    text = ap.render_text(report)
    for row in ignored:
        assert "  - %s: %s\n" % (row["item"], row["reason"]) in text
        assert "repair" not in row["reason"]
    assert report["exit"] == 0


@pytest.mark.parametrize("tracked", [False, True])
def test_existing_git_listings_accept_non_utf8_names(
    tmp_path, template, monkeypatch, tracked
):
    dest = _dest(tmp_path, template)
    _commit_dest(dest)
    name = os.fsdecode(b"input-\xff")
    (dest / name).write_bytes(b"input")
    if tracked:
        _commit_dest(dest)
        with monkeypatch.context() as patch:
            patch.setattr(ap, "TEMPLATE", str(dest))
            assert name in ap._tree_at("HEAD")
    assert name in ap._dest_paths(str(dest))
    refusal = ap.update_refusal(str(dest))
    if tracked:
        assert refusal is None
    else:
        assert refusal is not None and name in refusal[1]


def test_ignored_file_named_like_a_pruned_directory_is_reported(tmp_path):
    (tmp_path / ".gitignore").write_text("build\n", encoding="utf-8")
    (tmp_path / "build").write_bytes(b"input")
    _commit_dest(tmp_path)
    rows = []
    ap._unjudged_paths(str(tmp_path), rows)
    assert [row["item"] for row in rows] == ["build"]


def test_ignored_template_source_is_named_only_once(tmp_path):
    (tmp_path / ".gitignore").write_text("ignored.jinja\n", encoding="utf-8")
    (tmp_path / "ignored.jinja").write_bytes(b"input")
    _commit_dest(tmp_path)
    rows = []
    ap._unjudged_paths(str(tmp_path), rows)
    assert [row["item"] for row in rows] == ["ignored.jinja"]


def test_source_added_by_update_is_named_without_changing_verdict(tmp_path, template):
    sha = _template_commits(
        template,
        {"config/project.json.jinja": _TWIN},
        {"extra.py.jinja.jinja": "unrendered source\n"},
    )
    dest = _generated(tmp_path, template, sha)
    _commit_dest(dest)
    report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    assert report["exit"] == 1
    assert report["status"] == "complete"
    assert report["summary"]["errors"] == 1
    assert "undeclared template twin" in report["groups"]["N"][0]["message"]
    assert [
        row["item"] for row in report["not_checked"] if row["item"] == "extra.py.jinja"
    ] == ["extra.py.jinja"]


# --- every child is bounded -----------------------------------------------------


@pytest.mark.parametrize("call", ["git", "child"])
@pytest.mark.parametrize(
    "limits,code,refusal",
    [
        ((1, 1000), "import time; time.sleep(5)", "did not finish within 1 seconds"),
        ((30, 100), "print('x' * 1000)", "wrote more than 100 bytes"),
    ],
    ids=["time", "output"],
)
def test_a_child_past_a_limit_is_a_typed_error(
    tmp_path, monkeypatch, call, limits, code, refusal
):
    argv = [sys.executable, "-c", code]
    monkeypatch.setattr(ap.template_snapshot, "_limits", lambda: limits, raising=False)
    with pytest.raises(ap.AuditError, match=refusal) as caught:
        if call == "git":
            monkeypatch.setattr(ap.review_docs, "git_argv", lambda *args: argv)
            ap._git(str(tmp_path), "status", "--porcelain")
        else:
            ap._run_child(argv, str(tmp_path), {})
    said = str(caught.value)
    assert ("git status" if call == "git" else "python") in said
    assert "run it by hand" in said


def test_child_output_keeps_its_bytes_and_its_newlines(tmp_path, monkeypatch):
    code = "import os; os.write(1, b'a\\r\\nb\\xff\\x00')"
    argv = [sys.executable, "-c", code]
    monkeypatch.setattr(ap.review_docs, "git_argv", lambda *args: argv)
    data = b"a\r\nb\xff\x00"
    assert ap._git(str(tmp_path), "show", binary=True)[1] == data
    assert ap._git(str(tmp_path), "ls-files", "-z")[1] == os.fsdecode(data)
    text = ap._git(str(tmp_path), "status")[1]
    assert text == "a" + chr(10) + "b" + chr(0xFFFD) + chr(0)


# --- an entry that is not copied is named ---------------------------------------


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root searches any folder"
)
@pytest.mark.parametrize("mode", [0o000, 0o600])
@pytest.mark.parametrize("rel", ["locked/f.txt", "locked/deeper/f.txt"])
def test_a_file_under_an_unsearchable_folder_is_not_checked_not_deleted(
    tmp_path, mode, rel
):
    dest, copy = tmp_path / "d", tmp_path / "c"
    (dest / rel).parent.mkdir(parents=True)
    (dest / rel).write_text("x\n", encoding="utf-8")
    copy.mkdir()
    not_checked: list[dict[str, str]] = []
    (dest / "locked").chmod(mode)
    try:
        copied = ap._copy_entry(str(dest), rel, str(copy), not_checked)
    finally:
        (dest / "locked").chmod(0o755)
    assert copied is False
    assert [entry["item"] for entry in not_checked] == [rel]
    assert "unreadable" in not_checked[0]["reason"]


@pytest.mark.parametrize("kind", ["pipe", "socket"])
def test_a_pipe_or_socket_is_not_checked(tmp_path, monkeypatch, kind):
    dest, copy = tmp_path / "d", tmp_path / "c"
    dest.mkdir()
    copy.mkdir()
    monkeypatch.chdir(dest)
    if kind == "pipe":
        os.mkfifo("odd")
    else:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.bind("odd")
    not_checked: list[dict[str, str]] = []
    assert ap._copy_entry(str(dest), "odd", str(copy), not_checked) is False
    assert [entry["item"] for entry in not_checked] == ["odd"]
    assert "not a regular file" in not_checked[0]["reason"]
    assert not os.path.lexists(str(copy / "odd"))


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root searches any folder"
)
def test_an_audit_of_an_unsearchable_folder_lists_it_as_not_checked(tmp_path, template):
    sha = _template_commits(template, {}, {})
    dest = _dest(tmp_path, template, commit=sha)
    (dest / "locked").mkdir()
    (dest / "locked" / "f.txt").write_text("x\n", encoding="utf-8")
    _commit_dest(dest)
    (dest / "locked").chmod(0o600)
    try:
        report = ap.audit(str(dest), datetime.date.fromisoformat(TODAY))
    finally:
        (dest / "locked").chmod(0o755)
    named = [e for e in report["not_checked"] if e["item"] == "locked/f.txt"]
    assert len(named) == 1 and "unreadable" in named[0]["reason"], report["not_checked"]
