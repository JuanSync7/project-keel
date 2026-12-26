#!/usr/bin/env python3
"""
title: audit_project — another keel project judged by this template's current gates
kind: script
layer: n/a
summary: The `drift` group reports DEST's recorded template commit, its commits behind this checkout (unknown when unresolved), and settings absent from DEST in configured pyproject.toml tables compared with the current template render. Missing settings warn because this pre-update comparison cannot establish work owed after update; present values remain project choices. Answers "what would this template's current gates say about DEST once `copier update` has landed?" by judging one consistent tree, the one the update leaves, never a mix of merged and unmerged files. It builds that tree in a scratch directory (`tempfile.TemporaryDirectory`, prefix `keel-audit-`, removed on every exit path): a clone of this checkout with its uncommitted edits committed on top (a snapshot, scripts/template_snapshot.py `snapshot_working_tree`, so the template's own index is never refreshed), a copy of DEST's files (the ones git does not ignore; a symlink leaving DEST is copied as its target's bytes, so nothing is written through it), and a real `copier update --trust --conflict inline` of the copy against the snapshot, run as a child process with an allowlisted environment and a hermetic git config. check_structure's letters (A..Z) run in-process on the copy before and after the update: a letter finding after the update is owed; one present only before is resolved by the update; a path copier leaves conflicted is reported in the `conflict` group, and the tree after the update is checked for every combination of independent per-hunk project/template choices (`resolve_conflict`, read from copier's own markers), so no check parses a marker and no conflicted file is put back to DEST's bytes beside the update's other files: a finding every combination has is owed, one only some have depends on how the hunks are resolved and is not judged, with present/absent hunk-choice examples, and a finding in a conflicted file is not judged. The `retired` group names each DEST file the update deletes that the project edited (an error, owed: the same `is_edited` rule scripts/jobs/keep_edited_retired.py applies; the prediction runs that guard migration as the real update does, so a file still deleted after it is one a later `rm` migration removes or one copier deleted without running migrations) and, as an `info`, each edited file the update carries to a new name (that job's `carried_files`), whose conflict hunk is a conflict like any other. The config group warns (`update-refused`) when the real update would refuse DEST: outside git, or with uncommitted changes, which it names. The config group names what the update did to each key of each JSON config (`classify`: arrives, updates, merges, removed-upstream) from the template's render at DEST's `_commit`, DEST's file and the predicted file. Every finding carries an origin evidence kind (template-unedited, template-edited, template-rendered, template-new, project, unknown) read from git at `_commit`; the base's `_exclude` matcher is built once from the validated answers and matches each destination path independently before consulting blobs or twins, and `keep_edited_retired.is_edited` discounts only a governed frontmatter `updated:` value when judging edits; a file that cannot be read is `unknown`. When `_commit` does not resolve here nothing is predicted: DEST is judged as it stands and the not-checked section says so. It adds the freshness judge (scripts/jobs/review_docs.py) and the restamp writer's `pending` list (scripts/jobs/restamp_docs.py) on DEST; only documents the writer accepts are promised a restamp, and refused documents name its repair. A git command that fails in the template checkout or where DEST is in a repository (a corrupt index, a directory git refuses as unsafe, a config git cannot read, an object store it cannot read, a bare repository with no work tree) is a refusal, exit 2, that names the directory and the repair; the "not checked" section holds only what is legitimately absent, git not installed or DEST in no repository, never a failure. A "not checked" section names every proof it does not run, including that the update's tasks run the project's merged restamp step inside the scratch copy. DEST and this checkout are never written: DEST is read with open() and ast and its git with name-level commands built by `review_docs.git_argv` that write nothing and switch off fsmonitor, signature verification and every filter driver its git config names; no make target, hook or module of DEST runs in this process, its own structure checks (`structure.project_checks`) included. Exit 0 when no letter or `retired` error is owed, 1 when one is, 13 when no file was seen or conflict-resolution trees exceed `audit.max_judged_trees` (NOTHING_JUDGED), 2 on a usage error, a refusal (DEST is not a keel project, or its answers are malformed), a template render error (including answers of the wrong type), a failed copier update (except an `after` migration the real update stops at too -- one refusing, through scripts/jobs/conflict_guard.py, over files the update itself leaves conflicted, or one copier names as the failed task (its argv carries `--finish-with`, which no `_tasks` entry passes) whose output holds verbatim the message of a letter error the audit judges owed (`owed_refusal`) -- which is named under not checked with its rerun, the tree copier leaves is judged, and when the restamp is among the migrations never reached the freshness and restamp groups name `make restamp-docs`) or a missing extra; 14 when audit configuration is refused. Keel-only: excluded from generated projects; a generated project's `make audit-project` stub points back at the template checkout.
A prediction failure emits a partial report with the failed step and earlier evidence, including known conflicts and unjudged pre-update findings; it exits 2, makes no post-update verdict, and is never an accepted report. Independent per-hunk combinations are deduplicated and bounded by config/project.json audit.max_judged_trees (default 16, positive integer); above the cap no post-update tree is judged and the partial report exits 13, naming the hunks, cap, key and manual-resolution remedy. Judging retains only a running intersection and report evidence.
The not-checked section names ignored inputs as top-most git directory or file entries, excluding the directory names the structural walk already prunes, capped at 50 rows plus an overflow count. It also names .jinja sources. These rows change no checks or exit codes.
Copied destinations and conflict rewrites are confined to the copy root before writes. Checks judge paths at call time; a link swapped before the write is not caught.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_copier_audit.py
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import itertools
import json
import os
import re
import shlex
import shutil
import stat
import sys
import tempfile
from collections import Counter, namedtuple
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import product
from types import ModuleType
from typing import Any

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
for _dir in (_SCRIPTS, os.path.join(_SCRIPTS, "jobs")):
    if _dir not in sys.path:
        sys.path.insert(0, _dir)

import check_structure  # noqa: E402
import child_env  # noqa: E402
import config_loader  # noqa: E402
import conflict_guard  # noqa: E402
import exit_codes  # noqa: E402 -- The module, not its names: `report` here is the audit's own result.
import git_tree  # noqa: E402
import keep_edited_retired  # noqa: E402
import restamp_docs  # noqa: E402
import review_docs  # noqa: E402
import template_snapshot  # noqa: E402
from child_env_entry import child_env_errors  # noqa: E402
from git_tree import PathEscape, confined_entry  # noqa: E402

# The template checkout whose gates judge DEST: the one this file ships in.
TEMPLATE = os.path.dirname(_SCRIPTS)
ANSWERS = ".copier-answers.yml"
MANIFEST = "config/project.json"
LETTERS = tuple(letter for letter, _fn in check_structure.CHECKS)
GROUPS = LETTERS + ("conflict", "config", "freshness", "restamp", "retired", "drift")
TIERS = ("error", "warning", "info")
FRESHNESS_RESOLVED_BY = "copier update (_migrations: restamp_docs)"
# The restamp migration's job name, as conflict_guard's refusal line names it:
# the script's own stem, read from the module, not retyped.
RESTAMP_JOB = os.path.splitext(os.path.basename(restamp_docs.__file__))[0]
# What scripts/jobs/restamp_docs.py tells its owner to run when it refuses;
# tests/unit/scripts/test_audit_project.py reads it back from that refusal.
RESTAMP_RERUN = "make restamp-docs"
# The finish command a migration names under an update carries copier's own
# interpreter, which in a prediction is this audit's, not the operator's: it is
# reported with the interpreter word an operator types in the project instead.
FINISH_RERUN = "python " + conflict_guard.FINISH_SCRIPT
# A letter finding in the tree before the update that the tree the update
# leaves does not have: the update itself resolves it.
UPDATE_RESOLVES = "copier update (absent from the tree the update leaves)"
UNJUDGED_CONFLICT = "conflict"
EXTRA_HINT = "needs the 'template' extra (pip install -e \".[template]\")"
SCRATCH_PREFIX = "keel-audit-"
# The scratch tree's own name in a message, in place of its real path: the
# path differs every run, and the report must not.
SCRATCH_MASK = "<scratch>"
IGNORED_INPUT_REASON = "git ignores this input: not copied; not judged"
IGNORED_OVERFLOW_REASON = "git ignores additional inputs: not copied; not judged"
# Rows of ignored inputs a report names before it counts the rest: a project can
# ignore thousands, and the other not-checked rows must stay readable.
IGNORED_ROWS_CAP = 50

# What the audit does not prove, always printed: a cap or a skip that is not
# named here is a silent one. (item, reason).
NOT_CHECKED = (
    (
        "project checks (structure.project_checks)",
        "they are DEST's own code, which this audit never runs; run `make check` "
        "in the project to run them",
    ),
    (
        "make-target effect sweep",
        "a runtime proof: it runs each [local] target in a scratch copy, which "
        "runs project code; after the update run `make verify` in the project",
    ),
    (
        "the project's test suite, lint and typecheck",
        "runtime proofs that run project code; after the update run `make verify` "
        "in the project",
    ),
    (
        "check-corpus, check-openapi, check-aad, check-cdmon",
        "the rest of `make check-all` builds or imports project artefacts; run "
        "`make check-all` in the project after the update",
    ),
    (
        "shell-script spawns",
        "check_X reads Python with ast; a child process started from a shell "
        "script or a Makefile recipe is not seen",
    ),
    (
        "nested makefiles outside the include walk",
        "check_W reads the Makefile and what it includes; a makefile reached only "
        "through `make -C` is not read",
    ),
    (
        "check_N's 5-line cap",
        "check_N prints at most 5 differing lines per twin; inert in a generated "
        "project, which declares no twins",
    ),
    (
        "files DEST's git ignores",
        "not copied into the scratch copy the update runs on, so no audit run "
        "judges them (a DEST outside git is copied as check_structure walks it)",
    ),
    (
        "code the update runs",
        "the predicted tree is a real `copier update` of a scratch copy, so the "
        "template's `_tasks` and `_migrations` run there: keel's run "
        "scripts/jobs/restamp_docs.py as the update merges it with the project's "
        "edits, which imports the copy's scripts/ modules. It runs with an "
        "allowlisted environment, a hermetic git config with no hooks, and no "
        "DEST .git, inside a scratch directory removed on exit; the project runs "
        "the same step on its own update",
    ),
)


class AuditError(Exception):
    """A template input the audit cannot use (copier.yml, a twin, an answer it
    needs), or a failed prediction. Exit 2, or 13 for a tree-cap refusal:
    a completed verdict built on a
    guessed config or a half-made tree would mislead. A prediction's failure
    carries its last step and established pre-update findings as evidence."""

    def __init__(
        self,
        message: str,
        *,
        step: str | None = None,
        before: Sequence[tuple[str, str, str]] = (),
        conflicts: Sequence[str] = (),
        code: exit_codes.ExitCode = exit_codes.ExitCode.USAGE,
    ) -> None:
        super().__init__(message)
        self.step = step
        self.before = before
        self.conflicts = conflicts
        self.code = code


# What rendering or casting DEST's answers raises when an answer has a type
# the template does not expect; each becomes an AuditError (exit 2).
_DATA_ERRORS = (TypeError, ValueError, AttributeError, KeyError, IndexError)


# --- git, read-only ---------------------------------------------------------


def _git(cwd, *args, binary=False):
    """(returncode, stdout, stderr) of a read-only git call at *cwd*; returncode
    None when git is absent. The judge's argv on every call: no index
    write-back, and no command the repository's own config names (fsmonitor,
    filter drivers, the signature verifier). When git will not list the
    filter drivers the call is not made: returncode 128, git's own refusal."""
    if shutil.which("git") is None:
        return None, b"" if binary else "", "git is not installed"
    try:
        argv = review_docs.git_argv(cwd, *args)
    except review_docs.GitConfigError as exc:
        return 128, b"" if binary else "", "cannot list filter drivers: %s" % exc
    # A NUL-separated listing carries file names, which must round-trip to the
    # file system: replacing an undecodable byte would name another file.
    paths = "-z" in args and not binary
    text = not (binary or paths)
    proc = _supervised(argv, cwd, None, " ".join(("git",) + args[:1]))
    err = _as_text(proc.stderr)
    if binary:
        out = _raw(proc.stdout)
    elif text:
        out = _as_text(proc.stdout)
    else:
        out = os.fsdecode(_raw(proc.stdout))
    return proc.returncode, out, err


def _supervised(argv, cwd, extra, what):
    """template_snapshot.run_child for the audit: a child past a limit is an
    AuditError. Both streams keep every byte (surrogateescape)."""
    try:
        return template_snapshot.run_child(argv, cwd, extra, what, "surrogateescape")
    except template_snapshot.SnapshotError as exc:
        raise AuditError(str(exc)) from exc


def _raw(stream):
    return stream.encode("utf-8", "surrogateescape")


def _as_text(stream):
    """*stream* as text: a byte that is not UTF-8 replaced, newlines universal."""
    text = _raw(stream).decode("utf-8", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def resolve_commit(commit):
    """The full sha *commit* names in TEMPLATE, or None when it names nothing
    there (a WIP commit, a shallow clone, another fork). A name that starts with
    `-` is not looked up: it would reach git as an option. Only a silent exit 1
    proves absence; every other failed lookup raises AuditError."""
    if not commit or commit.startswith("-"):
        return None
    code, out, err = _git(TEMPLATE, "rev-parse", "--verify", "-q", commit + "^{commit}")
    if code == 0 and out.strip():
        return out.strip()
    if code == 1 and not out and not err:
        return None
    raise _git_failed(
        TEMPLATE, "resolving the template revision", git_tree.GitFailedError(code, err)
    )


def _tree_at(sha):
    """{path: "blob" | "tree"} of every path in TEMPLATE at *sha*."""
    code, out, err = _git(TEMPLATE, "ls-tree", "-r", "-t", "-z", sha)
    if code != 0:
        raise AuditError("cannot list the template at %s: %s" % (sha, err.strip()))
    tree = {}
    for entry in out.split("\0"):
        if not entry:
            continue
        meta, _tab, path = entry.partition("\t")
        tree[path] = meta.split()[1]
    return tree


def _blob(sha, path):
    """The bytes of *path* in TEMPLATE at *sha*."""
    code, out, err = _git(
        TEMPLATE, "cat-file", "blob", "%s:%s" % (sha, path), binary=True
    )
    if code != 0:
        raise AuditError("cannot read %s at %s: %s" % (path, sha, err.strip()))
    return out


def template_revision():
    """`git describe --always` of TEMPLATE plus `-dirty` when its tracked files
    differ from HEAD, or "unknown" when HEAD is absent. Git failures raise
    AuditError. `describe --dirty` itself rewrites
    .git/index (measured, git 2.43.5), so dirtiness is the judge's read-only
    `modified_paths`."""
    try:
        if git_tree.head_commit(TEMPLATE) is None:
            return "unknown"
        code, out, err = _git(TEMPLATE, "describe", "--always")
        if code != 0 or not out.strip():
            raise _git_failed(
                TEMPLATE,
                "describing the template checkout",
                git_tree.GitFailedError(code, err),
            )
        dirty = review_docs.modified_paths(TEMPLATE)
    except git_tree.GitFailedError as exc:
        raise _git_failed(TEMPLATE, "reading the template revision", exc) from exc
    return out.strip() + ("-dirty" if dirty else "")


# --- readers ----------------------------------------------------------------


def worktree_reader(root):
    """A reader over the files under *root*: relpath -> text, or None when the
    path is not a file there."""

    def read(relpath):
        full = os.path.join(root, relpath)
        if not os.path.isfile(full):
            return None
        try:
            with open(full, encoding="utf-8") as fh:
                return fh.read()
        except ValueError as exc:
            raise AuditError(
                "%s is not UTF-8; repair its text encoding" % relpath
            ) from exc

    return read


def git_reader(sha):
    """A reader over TEMPLATE at *sha*: relpath -> text, or None when the path
    is not a file there."""
    tree = _tree_at(sha)

    def read(relpath):
        if tree.get(relpath) != "blob":
            return None
        try:
            return _blob(sha, relpath).decode("utf-8")
        except ValueError as exc:
            raise AuditError(
                "%s is not UTF-8; repair its text encoding" % relpath
            ) from exc

    return read


# --- rendering the template's configs in memory -----------------------------


def _extras() -> tuple[ModuleType, ModuleType]:
    """(yaml, jinja2), imported only when needed: the template extra, which
    also provides the copier the prediction runs as a child (checked here, so
    a missing one is exit 2 naming the extra, not a failed update)."""
    import jinja2
    import yaml

    if importlib.util.find_spec("copier") is None:
        raise ImportError("No module named 'copier'")
    return yaml, jinja2


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _cast(yaml, value, qtype):
    """A rendered default cast to its question's type, as copier casts it."""
    if not isinstance(value, str):
        return value
    if qtype == "bool":
        parsed = yaml.safe_load(value) if value.strip() else False
        return bool(parsed)
    if qtype == "int":
        return int(value)
    if qtype == "float":
        return float(value)
    if qtype in ("yaml", "json"):
        return yaml.safe_load(value)
    return value


def _render_inputs(
    reader: Callable[[str], str | None], answers: dict[str, Any]
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    Callable[[str, dict[str, Any], str], str],
    list[str],
]:
    """The base spec, answer context, renderer and notes for in-memory renders.

    Every copier.yml question absent from the answers gets its default, rendered in
    copier.yml order, so a derived (`when: false`) value such as project_slug
    is computed, never re-typed. *notes* names each question the answers lack
    (copier update would ask it) and each answer the template no longer asks."""
    yaml, jinja2 = _extras()
    spec_text = reader("copier.yml")
    if spec_text is None:
        spec_text = reader("copier.yaml")
    if spec_text is None:
        raise AuditError("the template has no copier.yml")
    try:
        spec = yaml.safe_load(spec_text)
    except (ValueError, RecursionError, OverflowError, yaml.YAMLError) as exc:
        raise AuditError(
            "copier.yml cannot be decoded; repair its YAML and nesting"
        ) from exc
    if not isinstance(spec, dict):
        raise AuditError("copier.yml is not a mapping")
    env = jinja2.Environment(
        keep_trailing_newline=True, undefined=jinja2.StrictUndefined
    )

    def render(text, context, what):
        try:
            return env.from_string(text).render(**context)
        except jinja2.UndefinedError as exc:
            raise AuditError("%s: %s" % (what, exc)) from exc
        except jinja2.TemplateError as exc:
            raise AuditError("%s: cannot render (%s)" % (what, exc)) from exc
        # An answer of a type the template does not expect (`profiles: null`):
        # the data is DEST's, so its failure is a named refusal, never a crash.
        except _DATA_ERRORS as exc:
            raise AuditError(
                "%s: cannot render with DEST's answers (%s: %s)"
                % (what, type(exc).__name__, exc)
            ) from exc

    def cast(value, qtype, what):
        try:
            return _cast(yaml, value, qtype)
        except _DATA_ERRORS + (RecursionError, OverflowError, yaml.YAMLError) as exc:
            raise AuditError(
                "%s: cannot cast the default; repair the question's type, value or nesting"
                % what
            ) from exc

    questions = [
        (name, q if isinstance(q, dict) else {"default": q})
        for name, q in spec.items()
        if not name.startswith("_")
    ]
    context = {
        k: v
        for k, v in answers.items()
        if not k.startswith("_") and k in dict(questions)
    }
    notes = []
    for name, q in questions:
        if name in context:
            continue
        default = q.get("default")
        if isinstance(default, str):
            default = render(default, context, "copier.yml `%s` default" % name)
        value = cast(default, q.get("type", "str"), "copier.yml `%s` default" % name)
        context[name] = value
        when = q.get("when", True)
        if isinstance(when, str):
            what = "copier.yml `%s` when" % name
            when = cast(render(when, context, what), "bool", what)
        if when:
            notes.append(
                "new question %s (template default: %s)" % (name, _canonical(value))
            )
    notes.extend(
        "answer %s is no longer a template question; ignored" % name
        for name in sorted(answers)
        if not name.startswith("_") and name not in context
    )
    return spec, context, render, sorted(notes)


def render_configs(reader, answers, *, paths=None):
    """({config relpath: parsed data or None}, notes) for every path in
    check_structure.JSON_CONFIGS (or explicit *paths*), rendered in memory
    from the template *reader* reads, with *answers* (DEST's) as the context.
    A `<path><suffix>` twin uses StrictUndefined; a plain file is copied
    verbatim. TOML paths yield component-tuple assignments; JSON paths yield data.
    """
    spec, context, render, notes = _render_inputs(reader, answers)
    suffix = spec.get("_templates_suffix", ".jinja")

    configs = {}
    for relpath in check_structure.JSON_CONFIGS if paths is None else paths:
        rel = relpath.replace(os.sep, "/")
        twin = reader(rel + suffix) if suffix else None
        if twin is not None:
            text = render(twin, context, rel + suffix)
        else:
            text = reader(rel)
            if text is not None and not suffix:
                text = render(text, context, rel)
        if text is None:
            configs[rel] = None
            continue
        if rel.endswith(".toml"):
            configs[rel] = check_structure._toml_targets(text)
            continue
        try:
            configs[rel] = json.loads(text)
            config_loader.check_json_depth(configs[rel])
        except (ValueError, RecursionError) as exc:
            raise AuditError(
                "%s renders to invalid JSON; repair its template and nesting" % rel
            ) from exc
    return configs, sorted(notes)


# --- what the update did to each config key --------------------------------

_ABSENT = object()


def _change(key, kind, base, ours, predicted):
    change = {"key": key, "kind": kind}
    for name, value in (("base", base), ("ours", ours), ("predicted", predicted)):
        if value is not _ABSENT:
            change[name] = copy.deepcopy(value)
    return change


def classify(base, ours, predicted, _prefix=""):
    """[change], sorted by key: what the update did to each key of one JSON
    object, read from the template's render at the project's `_commit`
    (*base*), DEST's file (*ours*) and the file the update leaves
    (*predicted*). Pure; inputs are not mutated. The audit merges nothing:
    copier did, and this names the outcome.

    Objects recurse with dotted keys; a list and every scalar is one value;
    `_`-prefixed keys (commentary) are not reported, nor is a key the update
    leaves as the project has it. Kinds: `arrives` (absent from ours, present
    after the update), `removed-upstream` (present in ours, gone after it),
    `updates` (the project left it as rendered and the update changes it),
    `merges` (the project edited it and the update leaves a value that is
    neither the project's nor the base's: both edits are in it). A value the
    update returns to the base over the project's edit is reported as an
    update, never dropped. With *base* None (the project's `_commit` is
    unknown) nothing is known about edits: a key the template lacks may be the
    project's own, so only arrivals and updates are reported."""
    changes = []
    for k in sorted(set(ours) | set(predicted)):
        if k.startswith("_"):
            continue
        key = _prefix + k
        o = ours.get(k, _ABSENT)
        p = predicted.get(k, _ABSENT)
        b = base.get(k, _ABSENT) if isinstance(base, dict) else _ABSENT
        if o is _ABSENT:
            changes.append(_change(key, "arrives", b, o, p))
            continue
        if p is _ABSENT:
            if base is not None:
                changes.append(_change(key, "removed-upstream", b, o, p))
            continue
        if isinstance(o, dict) and isinstance(p, dict):
            # No base: nothing known. A base without this object: it is new.
            sub = None if base is None else (b if isinstance(b, dict) else {})
            changes.extend(classify(sub, o, p, key + "."))
            continue
        # Python equates bools with ints and ints with floats, including inside
        # lists. JSON spelling preserves those distinctions at every depth.
        ours_json = json.dumps(o, sort_keys=True)
        predicted_json = json.dumps(p, sort_keys=True)
        base_json = json.dumps(b, sort_keys=True) if b is not _ABSENT else _ABSENT
        if predicted_json == ours_json:
            continue
        if b is not _ABSENT and ours_json != base_json and predicted_json != base_json:
            changes.append(_change(key, "merges", b, o, p))
        else:
            changes.append(_change(key, "updates", b, o, p))
    return sorted(changes, key=lambda c: c["key"])


def _shown(value):
    """A value as the report shows it: canonical JSON, commentary keys dropped."""

    def strip(v):
        if isinstance(v, dict):
            return {k: strip(x) for k, x in v.items() if not k.startswith("_")}
        if isinstance(v, list):
            return [strip(x) for x in v]
        return v

    return _canonical(strip(value))


def _config_message(rel, change):
    key, kind = change["key"], change["kind"]
    if kind == "arrives":
        return "%s: `%s` will arrive with the update (template default: %s)" % (
            rel,
            key,
            _shown(change["predicted"]),
        )
    if kind == "updates":
        return "%s: `%s` will change with the update (template value: %s)" % (
            rel,
            key,
            _shown(change["predicted"]),
        )
    if kind == "merges":
        return (
            "%s: `%s` was edited by you and by the template; copier's merge keeps "
            "both edits (rendered at your base: %s; yours: %s; after the update: %s)"
            % (
                rel,
                key,
                _shown(change["base"]),
                _shown(change["ours"]),
                _shown(change["predicted"]),
            )
        )
    return "%s: `%s` is no longer in the template; the update removes it" % (
        rel,
        key,
    )


# --- refusal ----------------------------------------------------------------


def _load_dest(dest, yaml):
    """(answers, manifest) of a keel project at *dest*, or raise _Refusal naming
    every item that makes it not one."""
    problems = []
    answers = None
    path = os.path.join(dest, ANSWERS)
    if not os.path.isfile(path):
        problems.append("%s: missing" % ANSWERS)
    else:
        try:
            with open(path, encoding="utf-8") as fh:
                answers = yaml.safe_load(fh)
        except (OSError, ValueError, RecursionError, OverflowError, yaml.YAMLError):
            problems.append("%s: unreadable; repair its YAML and nesting" % ANSWERS)
        else:
            if not isinstance(answers, dict):
                problems.append("%s: not a mapping" % ANSWERS)
                answers = None
            else:
                # Copier writes every answer under a string key; `1: x` is not one.
                problems.extend(
                    "%s: key %r is not a string" % (ANSWERS, key)
                    for key in sorted(answers, key=repr)
                    if not isinstance(key, str)
                )
    for key in ("_src_path", "_commit"):
        value = (answers or {}).get(key)
        if value is not None and not isinstance(value, str):
            # `_commit: 0000000` unquoted is the int 0: copier writes a string.
            problems.append("%s: `%s` is not a string (%r)" % (ANSWERS, key, value))
        elif not value or not value.strip():
            problems.append("%s: `%s` missing or empty" % (ANSWERS, key))
    manifest = None
    path = os.path.join(dest, MANIFEST)
    try:
        with open(path, encoding="utf-8") as fh:
            manifest = json.load(fh)
            config_loader.check_json_depth(manifest)
    except FileNotFoundError:
        problems.append("%s: missing" % MANIFEST)
    except (OSError, ValueError, RecursionError):
        problems.append("%s: unreadable; repair its JSON and nesting" % MANIFEST)
    else:
        if not isinstance(manifest, dict):
            problems.append("%s: not a JSON object" % MANIFEST)
    if problems:
        raise _Refusal(problems)
    return answers, manifest


class _Refusal(Exception):
    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = problems


# --- origin -----------------------------------------------------------------


def _origin_exclusions(
    base_sha: str, tree: dict[str, str], answers: dict[str, Any]
) -> Callable[[str], bool]:
    """Build the base's exclusion matcher once from DEST's validated answers."""
    if not any(tree.get(rel) == "blob" for rel in ("copier.yml", "copier.yaml")):
        return lambda path: False
    import unicodedata

    import pathspec

    def reader(rel: str) -> str | None:
        if tree.get(rel) != "blob":
            return None
        try:
            data: bytes = _blob(base_sha, rel)
            return data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AuditError("%s is not UTF-8; repair its text encoding" % rel) from exc

    spec, context, render, _notes = _render_inputs(reader, answers)
    patterns = spec.get("_exclude", [])
    if not isinstance(patterns, list) or not all(isinstance(p, str) for p in patterns):
        raise AuditError("copier.yml: _exclude must be a list of strings; repair it")
    # Copier renders each exclusion and splits multiline results before applying
    # its gitignore matcher; fnmatch would lose negation and directory semantics.
    lines = [
        unicodedata.normalize("NFD", line)
        for pattern in patterns
        for line in re.split(
            r"\r\n|\r|\n", render(pattern, context, "copier.yml _exclude")
        )
    ]
    dialect = (
        "gitignore" if int(pathspec.__version__.split(".")[0]) >= 1 else "gitwildmatch"
    )
    # Copier recurses through excluded directories and matches each destination
    # path on its own, so a later negation can still ship an included child.
    return pathspec.PathSpec.from_lines(dialect, lines).match_file


def _token(message):
    """The leading path-like token of a check message, trailing `/` dropped."""
    head = message.split(None, 1)[0] if message.strip() else ""
    head = head.split(":", 1)[0]
    return head.rstrip("/")


def origin_of(dest, message, base_sha, tree, predicted=None, *, excluded=None):
    """The evidence kind for a finding: what git at `_commit` says about the
    path the message names, and, for a path neither DEST nor the base has,
    whether the tree the update leaves under *predicted* has it
    (`template-new`). `unknown` without a base or a path, or when the path's
    bytes cannot be read. The base's rendered `_exclude` takes precedence over
    its blobs. A frontmatter-only `updated:` difference is not a project edit."""
    if base_sha is None:
        return "unknown"
    token = _token(message)
    if not token or token.startswith(("/", "..")):
        return "unknown"
    full = os.path.join(dest, token)
    is_excluded = excluded(token) if excluded is not None else False
    # Copier matches directory paths without a trailing slash and creates
    # excluded parents when an included descendant needs them.
    if (
        is_excluded
        and tree.get(token) == "tree"
        and any(
            path.startswith(token + "/") and not excluded(path.removesuffix(".jinja"))
            for path in tree
        )
    ):
        return "unknown"
    # copier renders a `.jinja` twin and never copies its plain sibling, so the
    # twin decides even when the template carries both (config/project.json).
    if not is_excluded and tree.get(token + ".jinja") == "blob":
        return "template-rendered"
    kind = None if is_excluded else tree.get(token)
    if kind == "blob":
        if not os.path.isfile(full) or os.path.islink(full):
            return "template-edited"
        try:
            with open(full, "rb") as fh:
                ours = fh.read()
        except OSError:  # noqa: DROP001 -- the evidence kind is unknown when the bytes are; check_structure reported the file
            # check_structure has already reported the file as unreadable; with
            # its bytes unknown, so is whether the project edited it.
            return "unknown"
        edited = keep_edited_retired.is_edited(ours, _blob(base_sha, token))
        return "template-edited" if edited else "template-unedited"
    if kind is not None:
        return "unknown"  # a directory the template ships: no single owner
    if os.path.lexists(full):
        return "project"
    if predicted is not None and os.path.lexists(os.path.join(predicted, token)):
        return "template-new"
    return "unknown"


def _git_failed(dest, what, cause):
    """The refusal for a git that failed where DEST is in a repository: unknown,
    never "not checked"."""
    return AuditError(
        "git failed %s in %s: %s; repair the repository (or mark the directory "
        "safe) and audit again" % (what, dest, cause)
    )


def _git_refusal(dest):
    """None when DEST is in a git work tree git will read, else the reason it is
    legitimately absent (git not installed, DEST in no repository). Raises
    AuditError when DEST is in a repository and git did not answer, or it is a
    bare repository: a failure is not an absence."""
    code, out, err = _git(dest, "rev-parse", "--is-inside-work-tree")
    if code is None:
        return "no git: git is not installed"
    if code == 0 and out.strip() == "true":
        return None
    try:
        kind = git_tree.repository_kind(dest)
    except git_tree.GitFailedError as exc:
        raise _git_failed(dest, "reading DEST's repository", exc) from exc
    if kind == git_tree.NO_REPOSITORY:
        return "no git work tree at DEST"
    if kind == git_tree.BARE:
        raise AuditError(
            "%s is a bare repository, which has no work tree to audit; name a "
            "checkout of the project and audit again" % dest
        )
    first = (err.strip().splitlines() or ["answered %r" % out.strip()])[0]
    raise _git_failed(dest, "asking whether DEST is a work tree", first)


def update_refusal(dest):
    """None when a real `copier update` of DEST would start, else
    (message, paths). copier updates only a project in git with nothing
    uncommitted, tracked or not (its own `git status --porcelain`), while the
    scratch copy is committed whatever DEST's state: a prediction that does not
    say so previews an update the project cannot yet run."""
    refusal = _git_refusal(dest)
    if refusal is not None:
        return (
            "DEST is not a git work tree (%s): `copier update` updates only a "
            "git-tracked project; the prediction judges a committed copy" % refusal,
            [],
        )
    try:
        modified = review_docs.modified_paths(dest)
    except git_tree.GitFailedError as exc:
        raise _git_failed(dest, "listing DEST's uncommitted changes", exc) from exc
    code, out, err = _git(dest, "ls-files", "--others", "--exclude-standard", "-z")
    if modified is None or code != 0:
        raise AuditError("git refused to list DEST's uncommitted changes: %s" % err)
    paths = sorted(modified | {p for p in out.split("\0") if p})
    if not paths:
        return None
    return (
        "DEST is dirty (%d uncommitted path(s)): `copier update` refuses to run "
        "until they are committed or stashed; the prediction judges them as if "
        "committed" % len(paths),
        paths,
    )


# --- the predicted tree: a real update of a scratch copy ---------------------

# The scratch root is valid only during the prediction's lifetime. Judgement
# retains the intersection and report examples, never every run's findings.
Prediction = namedtuple(
    "Prediction",
    "root before judged conflicts configs refused carried uncopied",
    defaults=((), frozenset()),
)


@dataclass
class _ResolutionFinding:
    """One reported occurrence and the choices proving its conditionality."""

    item: tuple[str, str, str]
    present: dict[str, tuple[str, ...]]
    absent: dict[str, tuple[str, ...]] | None = None


class _Judged:
    """A running intersection, union occurrences and migration evidence."""

    def __init__(self, stderr=""):
        self.common: Counter[tuple[str, str, str]] = Counter()
        self.union: Counter[tuple[str, str, str]] = Counter()
        self.findings: list[_ResolutionFinding] = []
        self.first: dict[str, tuple[str, ...]] = {}
        self.runs = 0
        self.stderr = stderr
        self.matched_errors: set[tuple[tuple[str, str, str], str]] = set()

    def add(self, found, choices):
        """Keep union occurrences, their witnesses and the running intersection."""
        counts = Counter(_finding_key(item) for item in found)
        occurrences: Counter[tuple[str, str, str]] = Counter()
        for record in self.findings:
            key = _finding_key(record.item)
            occurrences[key] += 1
            if occurrences[key] > counts[key] and record.absent is None:
                record.absent = choices
        occurrences.clear()
        for item in found:
            key = _finding_key(item)
            occurrences[key] += 1
            if item[1] == "error" and item[2] in self.stderr:
                self.matched_errors.add((key, item[2]))
            if occurrences[key] > self.union[key]:
                # A new union occurrence was absent from every earlier run.
                self.findings.append(
                    _ResolutionFinding(item, choices, self.first if self.runs else None)
                )
        if self.runs:
            self.common &= counts
        else:
            self.common = counts.copy()
            self.first = choices
        self.union |= counts
        self.runs += 1


# copier's own conflict markers: `git merge-file -L "before updating" -L "last
# update" -L "after updating"` in copier's update (copier/_main.py), the lines
# copier itself reads to call a file conflicted. The base section appears only
# under a diff3 conflict style.
_MARK_PROJECT = b"<<<<<<< before updating"
_MARK_BASE = b"||||||| last update"
_MARK_SPLIT = b"======="
_MARK_TEMPLATE = b">>>>>>> after updating"
# The sides available to each hunk; choices are independent across the tree.
RESOLUTIONS = ("project", "template")


def _mask(text: str, scratch: str) -> str:
    return text.replace(scratch, SCRATCH_MASK)


def _failure(what, proc, scratch):
    """The AuditError for a child *proc* that failed: *what*, its exit code and
    the tail of its output, the scratch path masked."""
    lines = [ln for ln in (proc.stderr or proc.stdout).splitlines() if ln.strip()]
    return AuditError(
        _mask(
            "%s failed (exit %d): %s"
            % (what, proc.returncode, " | ".join(lines[-8:]) or "no output"),
            scratch,
        )
    )


def _run_child(argv, cwd, extra):
    # A NUL-separated listing carries file names, kept byte for byte as in _git.
    paths = "-z" in argv
    proc = _supervised(argv, cwd, extra, os.path.basename(argv[0]))
    proc.stdout = os.fsdecode(_raw(proc.stdout)) if paths else _as_text(proc.stdout)
    proc.stderr = _as_text(proc.stderr)
    return proc


def _child(argv, cwd, extra, scratch, what):
    """stdout of *argv* run in the scratch tree, or AuditError naming *what*
    with the tail of its output, the scratch path masked."""
    proc = _run_child(argv, cwd, extra)
    if proc.returncode != 0:
        raise _failure(what, proc, scratch)
    return proc.stdout


def _operator_rerun(rerun):
    """*rerun* as the operator runs it: a finish command (an interpreter, then
    conflict_guard.FINISH_SCRIPT) becomes FINISH_RERUN; any other is as named."""
    try:
        words = shlex.split(rerun)
    except ValueError:
        return rerun
    return FINISH_RERUN if words[1:] == [conflict_guard.FINISH_SCRIPT] else rerun


def migration_refusal(stderr, conflicts):
    """{"job", "files", "rerun"} when *stderr* holds exactly one
    conflict_guard refusal and every file it names is in *conflicts* (the
    paths the update left unmerged): the real update of DEST will stop at that
    migration the same way. None otherwise -- a refusal over a file the update
    did not conflict is DEST's own broken state, which the prediction cannot
    stand in for."""
    found = conflict_guard.read_refusals(stderr)
    if len(found) != 1:
        return None
    job, items, rerun = found[0]
    files = sorted({path for path, _line in items})
    if not set(files) <= set(conflicts):
        return None
    return {"job": job, "files": files, "rerun": rerun}


# copier's report of a failed `_tasks` or `_migrations` command, measured on
# copier 9.17: `Task [<argv as a Python list>] returned non-zero exit status N.`
_TASK_OPEN = "Task ["
_TASK_CLOSE = "] returned non-zero exit status"


def failed_migration(stderr, jobs):
    """The one job of *jobs* (migration_jobs) whose script a failed Task in
    *stderr* runs with conflict_guard.FINISH_FLAG, else None. Only a
    migration passes that flag; a `_tasks` entry running the same script
    (the restamp is both) does not, so it never names a migration."""
    named = set()
    for line in stderr.splitlines():
        start = line.find(_TASK_OPEN)
        end = line.find(_TASK_CLOSE, start)
        if start < 0 or end < 0:
            continue
        argv = line[start:end]
        if repr(conflict_guard.FINISH_FLAG) not in argv:
            continue
        named.update(
            job for job in jobs or () if job and "scripts/jobs/%s.py" % job in argv
        )
    return named.pop() if len(named) == 1 else None


def owed_refusal(stderr, judged, jobs):
    """{"job", "owed", "rerun"} when copier names one migration as the failed
    task (failed_migration) and *stderr* holds verbatim the message of an
    error in the running intersection *judged* holds: an `after` migration that runs the
    project's own code stopped on a fault the audit reports as owed, and the
    real update of DEST will stop there too. "owed" is each such (letter,
    message), sorted. None otherwise: the failure is not predicted."""
    job = failed_migration(stderr, jobs)
    if job is None:
        return None
    owed = sorted(
        (key[0], message)
        for key, message in judged.matched_errors
        if judged.common[key]
    )
    if not owed:
        return None
    return {"job": job, "owed": owed, "rerun": FINISH_RERUN}


def _migration_commands(snap, yaml):
    """The words of each `_migrations` command of the template at *snap*, in
    copier's order, unrendered. None when copier.yml cannot be read as a list
    of migrations."""
    try:
        with open(os.path.join(snap, "copier.yml"), encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except (RecursionError, OverflowError) as exc:
        raise AuditError("copier.yml is nested too deeply; repair its YAML") from exc
    except (OSError, ValueError, yaml.YAMLError):  # noqa: DROP001 -- None when copier.yml cannot be read, as documented; the refusal then names no job
        return None
    entries = data.get("_migrations") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return None
    commands = []
    for entry in entries:
        command = entry.get("command") if isinstance(entry, dict) else None
        if isinstance(command, str):
            commands.append(shlex.split(command))
        elif isinstance(command, list):
            commands.append([str(word) for word in command])
        else:
            return None
    return commands


def migration_jobs(snap, yaml):
    """The job each `_migrations` entry of the template at *snap* runs, in
    copier's order: the stem of the script a command hands its interpreter
    (`[python, scripts/jobs/x.py, ...]` -> "x"), None for a command that runs
    no script (an `rm`). None when copier.yml cannot be read as a list of
    migrations."""
    commands = _migration_commands(snap, yaml)
    if commands is None:
        return None
    jobs = []
    for words in commands:
        script = words[1] if len(words) > 1 else ""
        jobs.append(
            os.path.splitext(os.path.basename(script))[0]
            if script.endswith(".py")
            else None
        )
    return jobs


def carry_pairs(snap, yaml):
    """{old name: new name} of every `--carry OLD:NEW` the template's migrations
    pass, the files an update moves rather than deletes; {} when there is none
    or copier.yml cannot be read as a list of migrations."""
    found = {}
    for words in _migration_commands(snap, yaml) or ():
        for flag, value in itertools.pairwise(words):
            if flag == "--carry" and ":" in value:
                old, new = value.split(":", 1)
                found[old] = new
    return found


def _carried(root, snap, base, yaml):
    """keep_edited_retired.carried_files of the updated copy at *root*: what the
    guard migration carried, by its own rule."""
    pairs = carry_pairs(snap, yaml)
    if not pairs:
        return []
    try:
        return keep_edited_retired.carried_files(root, snap, base, pairs, ANSWERS)
    except (keep_edited_retired.GuardError, git_tree.PathEscape) as exc:
        raise AuditError("reading what the update carried: %s" % exc) from exc


def jobs_not_run(jobs, refused_job):
    """The jobs copier never reached once *refused_job* failed (it stops at the
    first failed migration), the refused one first; None when *jobs* is None
    or does not hold it, so a caller assumes nothing ran. A None job is never
    held: None in *jobs* is an `rm`, not a named job."""
    if jobs is None or refused_job is None or refused_job not in jobs:
        return None
    return [job for job in jobs[jobs.index(refused_job) :] if job is not None]


def _dest_paths(dest):
    """DEST's relpaths the copy takes: what git lists (tracked and untracked,
    ignored files left out) in a work tree, else what check_structure walks;
    the answers file always."""
    if _git_refusal(dest) is None:
        code, out, err = _git(dest, "ls-files", "-c", "-o", "--exclude-standard", "-z")
        if code != 0:
            raise AuditError("git refused to list DEST's files: %s" % err.strip())
        rels = {p for p in out.split("\0") if p}
    else:
        rels = set()
        for dirpath, dirnames, filenames in check_structure.walk(dest):
            links = [d for d in dirnames if os.path.islink(os.path.join(dirpath, d))]
            for name in filenames + links:
                rels.add(os.path.relpath(os.path.join(dirpath, name), dest))
    if os.path.lexists(os.path.join(dest, ANSWERS)):
        rels.add(ANSWERS)
    return sorted(rels)


def _copy_path(root, rel):
    """Return a confined copy destination, or raise AuditError. The last
    component is kept as spelled, so a removal or a write acts on the entry the
    copy holds and not on what a link there reaches."""
    try:
        return confined_entry(root, rel)
    except PathEscape as exc:
        raise AuditError(str(exc)) from exc


def _unjudged_paths(dest: str, not_checked: list[dict[str, str]]) -> None:
    """Append ignored input and template source names without changing a verdict."""
    ignored = []
    if _git_refusal(dest) is None:
        code, out, err = _git(
            dest,
            "ls-files",
            "--others",
            "--ignored",
            "--exclude-standard",
            "--directory",
            "-z",
            binary=True,
        )
        if code != 0:
            raise _git_failed(dest, "listing ignored DEST inputs", err.strip())
        ignored = sorted(
            os.fsdecode(path)
            for path in out.split(b"\0")
            if path
            and not any(
                part in check_structure.IGNORE_DIRS
                for part in os.fsdecode(path).split("/")[:-1]
            )
        )
        not_checked.extend(
            {
                "item": path.encode("utf-8", "backslashreplace").decode("utf-8"),
                "reason": IGNORED_INPUT_REASON,
            }
            for path in ignored[:IGNORED_ROWS_CAP]
        )
        if len(ignored) > IGNORED_ROWS_CAP:
            not_checked.append(
                {
                    "item": "and %d more" % (len(ignored) - IGNORED_ROWS_CAP),
                    "reason": IGNORED_OVERFLOW_REASON,
                }
            )
    _template_sources(dest, not_checked, ignored=frozenset(ignored))


def _template_sources(
    dest: str,
    not_checked: list[dict[str, str]],
    *,
    ignored: frozenset[str] = frozenset(),
) -> None:
    """Name template sources present before or after the predicted update."""
    for directory, dirs, files in os.walk(dest):
        dirs[:] = sorted(
            name
            for name in dirs
            if name not in check_structure.IGNORE_DIRS
            and not os.path.lexists(os.path.join(directory, name, ".git"))
            and os.path.relpath(os.path.join(directory, name), dest) + "/"
            not in ignored
        )
        for name in sorted(files):
            if name.endswith(".jinja"):
                path = os.path.relpath(os.path.join(directory, name), dest)
                if path in ignored:
                    continue
                row = {
                    "item": path.encode("utf-8", "backslashreplace").decode("utf-8"),
                    "reason": "template source (.jinja): not judged as a rendered file",
                }
                if row not in not_checked:
                    not_checked.append(row)


def _uncopied_unreadable(rel, exc):
    return {
        "item": rel,
        "reason": "unreadable (%s): not copied, so no audit run judges it"
        % exc.strerror,
    }


def _copy_entry(dest, rel, copy_root, not_checked):
    """Copy DEST's *rel* into *copy_root*, naming in *not_checked* what it
    leaves out. False when DEST holds *rel* and the copy does not.
    A symlink stays a link only when it resolves inside DEST (an absolute
    target made relative, so it points into the copy): copier writes through
    a link, so one leaving DEST is copied as its target's bytes, or not at all
    when it dangles or names a directory."""
    if rel.endswith("/"):
        not_checked.append(
            {"item": rel.rstrip("/"), "reason": "a nested git repository: not copied"}
        )
        return False
    src, dst = os.path.join(dest, rel), _copy_path(copy_root, rel)
    try:
        mode = os.lstat(src).st_mode
    except (FileNotFoundError, NotADirectoryError):  # noqa: DROP001 -- absent from DEST is the answer: a tracked file deleted in the working tree
        return True
    except OSError as exc:
        not_checked.append(_uncopied_unreadable(rel, exc))
        return False
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if stat.S_ISLNK(mode):
        target = os.readlink(src)
        resolved = os.path.realpath(src)
        if resolved == dest or resolved.startswith(dest + os.sep):
            if os.path.isabs(target):
                target = os.path.relpath(
                    os.path.relpath(resolved, dest), os.path.dirname(rel) or "."
                )
            os.symlink(target, dst)
            return True
        held = os.path.isfile(resolved)
        if held:
            shutil.copyfile(resolved, dst)
            reason = (
                "a symlink to a file outside DEST: the copy holds the target's "
                "bytes, so the update cannot write through it"
            )
        else:
            reason = (
                "a symlink outside DEST to a directory or to nothing: not copied, "
                "so no audit run judges it"
            )
        not_checked.append({"item": rel, "reason": reason})
        return held
    if stat.S_ISDIR(mode):
        not_checked.append(
            {
                "item": rel,
                "reason": "a submodule: not copied, so no audit run judges it",
            }
        )
        return False
    if not stat.S_ISREG(mode):
        not_checked.append(
            {
                "item": rel,
                "reason": "not a regular file (a pipe, socket or device): not "
                "copied, so no audit run judges it",
            }
        )
        return False
    try:
        shutil.copy2(src, dst)
    except OSError as exc:
        not_checked.append(_uncopied_unreadable(rel, exc))
        return False
    return True


def _leaks(found, scratch):
    for _letter, _tier, message in found:
        if scratch in message:
            raise AuditError(
                "a check message names the scratch tree, so the report would "
                "differ every run: %s" % _mask(message, scratch)
            )


def resolve_conflict(data, side):
    """*data*, the bytes of a file copier left conflicted, with every conflict
    hunk resolved by *side*: a string chooses every hunk, or a sequence chooses
    each hunk independently. "project" keeps lines before updating, "template"
    lines after updating; lines outside a hunk (copier's clean
    merge) are kept either way. Raises ValueError when the markers do not nest
    as copier writes them."""
    if isinstance(side, str) and side not in RESOLUTIONS:
        raise ValueError("unknown side %r" % side)
    choices = None if isinstance(side, str) else iter(side)
    chosen = side
    out = []
    section = None  # None outside a hunk, else "project", "base" or "template"
    for line in data.splitlines(keepends=True):
        mark = line.rstrip()
        if section is None:
            if mark == _MARK_PROJECT:
                section = "project"
                if choices is not None:
                    chosen = next(choices, None)
                    if chosen not in RESOLUTIONS:
                        raise ValueError("missing or unknown hunk side %r" % chosen)
            elif mark in (_MARK_BASE, _MARK_TEMPLATE):
                raise ValueError("%r outside a conflict hunk" % mark.decode())
            else:
                out.append(line)
            continue
        if mark == _MARK_BASE and section == "project":
            section = "base"
        elif mark == _MARK_SPLIT and section in ("project", "base"):
            section = "template"
        elif mark == _MARK_TEMPLATE and section == "template":
            section = None
        elif mark == _MARK_PROJECT:
            raise ValueError("a conflict hunk opens inside another")
        elif section == chosen:
            out.append(line)
    if section is not None:
        raise ValueError("a conflict hunk is never closed")
    if choices is not None and next(choices, None) is not None:
        raise ValueError("more sides than conflict hunks")
    return b"".join(out)


def _conflict_variants(data, hunks, cap):
    """Distinct file bodies and witness choices, stopping beyond *cap*."""
    variants = {resolve_conflict(data, "project"): ()}
    for number in range(hunks):
        expanded = {}
        for choices in variants.values():
            for side in RESOLUTIONS:
                prefix = choices + (side,)
                body = resolve_conflict(
                    data, prefix + ("project",) * (hunks - number - 1)
                )
                expanded.setdefault(body, prefix)
                # Keeping the remaining hunks all-project injects these distinct
                # prefixes into the final set, so exceeding the cap is proven.
                if len(expanded) > cap:
                    return expanded
        variants = expanded
    return variants


def _judge_resolutions(root, conflicts, *, stderr="", scratch=None):
    """Judge each distinct per-hunk tree once, or refuse before any run.

    Only the running intersection and evidence needed by the report survive.
    A conflicted path the update removed stays absent in every combination.
    """
    key = ("audit", "max_judged_trees")
    cap = config_loader.resolve(
        config_loader.read(TEMPLATE), config_loader.rows(key), MANIFEST, environ={}
    )[key]
    paths = {rel: _copy_path(root, rel) for rel in sorted(conflicts)}
    held = {}
    for rel, path in paths.items():
        if os.path.isfile(path) and not os.path.islink(os.path.join(root, rel)):
            with open(path, "rb") as fh:
                held[rel] = fh.read()
    hunks = {
        rel: sum(line.rstrip() == _MARK_PROJECT for line in data.splitlines())
        for rel, data in held.items()
    }
    variants = {}
    trees = 1
    for rel, data in held.items():
        try:
            variants[rel] = _conflict_variants(data, hunks[rel], cap // trees)
        except ValueError as exc:
            raise AuditError(
                "%s: copier's conflict markers do not read as copier writes "
                "them: %s" % (rel, exc)
            ) from None
        trees *= len(variants[rel])
        if trees > cap:
            raise AuditError(
                "resolution trees for %d hunks exceed cap %d (%s); "
                "no resolution trees were judged; "
                "run the real copier update in DEST first, resolve the conflicts by hand, "
                "then check the resolved project "
                "(`python scripts/check_structure.py --root DEST`)"
                % (sum(hunks.values()), cap, ".".join(key)),
                code=exit_codes.ExitCode.NOTHING_JUDGED,
            )
    judged = _Judged(stderr)
    # Cross-file checks can depend on several hunks at once. Uniform sides,
    # or flipping only one hunk, cannot prove a finding holds in every tree.
    for bodies in product(*(variants[rel].items() for rel in held)):
        choices = {}
        for rel, (body, sides) in zip(held, bodies, strict=True):
            choices[rel] = sides
            with open(paths[rel], "wb") as fh:
                fh.write(body)
        found = check_structure.run_checks(root, project_checks=False)
        if scratch is not None:
            _leaks(found, scratch)
        judged.add(found, choices)
    return judged


def predict(dest, yaml, scratch, today, not_checked):
    """The Prediction for DEST, built under *scratch* (a realpath the caller
    owns and removes): the snapshot, the copy committed in its own repository,
    the checks before, `copier update` as a child, the checks after (once per
    distinct combination of hunk choices within audit.max_judged_trees). Appends
    what it could not copy to *not_checked*. Raises AuditError when a child fails."""
    before = []
    conflicts = []
    step = "building the scratch copy"
    try:
        root = _copy_path(scratch, "project")
        rels = _dest_paths(dest)
        for rel in rels:
            _copy_path(root, rel)
        try:
            extra = template_snapshot.scratch_env(scratch, today)
            snap, left_out = template_snapshot.snapshot_working_tree(
                TEMPLATE, scratch, extra, label="audit"
            )
        except template_snapshot.SnapshotError as exc:
            raise AuditError(_mask(str(exc), scratch)) from exc
        not_checked.extend(left_out)
        os.mkdir(root)
        uncopied = frozenset(
            rel for rel in rels if not _copy_entry(dest, rel, root, not_checked)
        )
        answers_path = _copy_path(root, ANSWERS)
        try:
            with open(answers_path, encoding="utf-8") as fh:
                answers = yaml.safe_load(fh)
        except (
            OSError,
            ValueError,
            RecursionError,
            OverflowError,
            yaml.YAMLError,
        ) as exc:
            raise AuditError(
                "%s cannot be decoded in the copy; repair its YAML and nesting"
                % ANSWERS
            ) from exc
        if not isinstance(answers, dict):
            raise AuditError(
                "%s is not a mapping in the copy; repair its YAML" % ANSWERS
            )
        answers["_src_path"] = snap
        os.remove(answers_path)
        with open(answers_path, "w", encoding="utf-8") as fh:
            yaml.safe_dump(answers, fh, sort_keys=True, default_flow_style=False)
        for argv in (
            ["git", "init", "-q"],
            ["git", "add", "-A"],
            ["git", "commit", "-q", "--allow-empty", "-m", "audit: DEST as it stands"],
        ):
            _child(argv, root, extra, scratch, "git %s in the copy" % argv[1])

        step = "judging the pre-update tree"
        before = check_structure.run_checks(root, project_checks=False)
        step = "copier update"
        update = _run_child(
            [sys.executable, "-m", "copier", "update", "--trust", "--defaults"]
            + [
                "--skip-answered",
                "--quiet",
                "--vcs-ref",
                "HEAD",
                "--conflict",
                "inline",
            ]
            + [root],
            scratch,
            extra,
        )
        # Read even after a failed update: an `after` migration that refused over
        # the conflicts the update left is the prediction, not a broken audit.
        step = "listing update conflicts"
        out = _child(
            ["git", "ls-files", "-u", "-z"], root, extra, scratch, "git ls-files -u"
        )
        conflicts = sorted(
            {entry.split("\t", 1)[1] for entry in out.split("\0") if "\t" in entry}
        )
        # A carry's conflict is in a file HEAD does not hold, so git lists no
        # unmerged stage for it; its hunk is a conflict like any other.
        step = "reading what the update carried"
        carried = _carried(root, snap, str(answers.get("_commit")), yaml)
        conflicts = sorted(
            {new for _old, new, held in carried if held} | set(conflicts)
        )
        failed = update.returncode != 0
        refused = migration_refusal(update.stderr, conflicts) if failed else None
        # Never a conflicted file put back to DEST's bytes beside the update's
        # other files: a check that reads it and reports against another file
        # (W reads the Makefile, reports the manifest) would judge a mix again.
        step = "judging the updated tree"
        _template_sources(root, not_checked)
        try:
            judged = _judge_resolutions(
                root, conflicts, stderr=update.stderr, scratch=scratch
            )
        except (AuditError, config_loader.ConfigError):
            # A refusal has its own verdict and remedy, even if copier failed.
            raise
        except Exception as exc:
            if failed and refused is None:
                # A half-written tree failing to judge is a symptom of the
                # failed update; report the step that caused it.
                step = "copier update"
                raise _failure("copier update of %s" % root, update, scratch) from exc
            raise AuditError(
                _mask("updated tree could not be judged: %s" % exc, scratch)
            ) from exc
        if failed:
            step = "copier update"
            jobs = migration_jobs(snap, yaml)
            if refused is not None:
                refused["rerun"] = _operator_rerun(_mask(refused["rerun"], scratch))
            else:
                refused = owed_refusal(update.stderr, judged, jobs)
            if refused is None:
                raise _failure("copier update of %s" % root, update, scratch)
            refused["not_run"] = jobs_not_run(jobs, refused["job"])
        _leaks(before, scratch)
        step = "reading updated configuration"
        configs = {
            rel.replace(os.sep, "/"): _read_dest_json(root, rel)
            for rel in check_structure.JSON_CONFIGS
        }
        return Prediction(
            root, before, judged, conflicts, configs, refused, carried, uncopied
        )

    except (AuditError, OSError) as exc:
        error = (
            exc if isinstance(exc, AuditError) else AuditError(_mask(str(exc), scratch))
        )
        error.step = step
        error.conflicts = conflicts
        error.before = [
            (letter, tier, _mask(message, scratch)) for letter, tier, message in before
        ]
        if error is exc:
            raise
        raise error from exc


# --- the audit --------------------------------------------------------------


def _config_changes(rel, base, ours, predicted):
    """The config-group entries for one JSON config: a whole-file arrival when
    DEST lacks it, else one entry per key `classify` reports."""
    if ours is None:
        return [
            {
                "tier": "info",
                "kind": "arrives",
                "key": "",
                "file": rel,
                "message": "%s: the whole file will arrive with the update" % rel,
            }
        ]
    return [
        {
            "tier": "info",
            "kind": change["kind"],
            "key": change["key"],
            "file": rel,
            "message": _config_message(rel, change),
        }
        for change in classify(base, ours, predicted)
    ]


def _judged_as_it_stands(dest, manifest, theirs, commit, groups, not_checked):
    """No base: copier cannot update a project whose `_commit` this checkout
    lacks, so nothing is predicted. DEST is judged as it stands (origins
    unknown) and the config group names only what the template would add or
    change, read from this checkout's render."""
    not_checked.append(
        {
            "item": "no base: the update cannot be predicted",
            "reason": "_commit %s does not resolve in the template checkout, so "
            "DEST is judged as it stands, every origin is unknown, and the config "
            "group compares DEST with this checkout's render (only arrivals and "
            "updates)" % commit,
        }
    )
    for letter, tier, message in check_structure.run_checks(dest, project_checks=False):
        groups[letter].append({"tier": tier, "message": message, "origin": "unknown"})
    for rel in sorted(theirs):
        t = theirs[rel]
        if not isinstance(t, dict):
            continue  # the template has no such file: DEST's stands as it is
        ours = manifest if rel == MANIFEST else _read_dest_json(dest, rel)
        if ours is _UNUSABLE:
            continue  # check_structure reports the unreadable file itself
        groups["config"].extend(_config_changes(rel, None, ours, t))


def _ends_in_words(text: str, words: str) -> bool:
    """Whether *text* ends in *words* standing alone, not as the end of a word."""
    if not text.endswith(words):
        return False
    before = text[: -len(words)]
    return not before or before[-1].isspace() or before[-1] == "("


def _location_number(message: str, start: int, end: int) -> bool:
    """Whether a digit run occupies a diagnostic source-location position."""
    if end < len(message):
        following = message[end]
        if not (following.isspace() or following in ":;,.)]}'\"`"):
            return False
        # A dotted version is one value, even beside location-like words.
        if following == "." and end + 1 < len(message) and message[end + 1].isalnum():
            return False
    prefix = message[:start]
    if prefix.endswith("(line ") or prefix == "line ":
        return True
    if _ends_in_words(prefix, "at line "):
        return True
    if not prefix.endswith(":"):
        return False
    path_end = len(prefix) - 1
    path_start = path_end
    while path_start and not (
        message[path_start - 1].isspace()
        or message[path_start - 1] in "()[]{}<>`'\",;:"
    ):
        path_start -= 1
    path = message[path_start:path_end]
    if not path:
        return False
    # Bare words such as value:3 are data; extensionless paths are locations
    # at the diagnostic's start or following the checker's explicit 'at'.
    return (
        (path_start == 0 and end < len(message) and message[end] == ":")
        or _ends_in_words(message[:path_start], "at ")
        or "/" in path
        or "." in path
    )


def _finding_key(item: tuple[str, str, str]) -> tuple[str, str, str]:
    """A finding's identity with source-location numbers discounted."""
    letter, tier, message = item
    parts = []
    copied = 0
    pos = 0
    while pos < len(message):
        if message[pos] not in "0123456789":
            pos += 1
            continue
        start = pos
        while pos < len(message) and message[pos] in "0123456789":
            pos += 1
        if _location_number(message, start, pos):
            parts.extend((message[copied:start], "<line>"))
            copied = pos
    parts.append(message[copied:])
    return letter, tier, "".join(parts)


def _report_conflicts(groups, conflicts, *, partial=False):
    """Retain git's established conflict evidence even without a verdict."""
    for rel in conflicts:
        message = "%s: copier update leaves a conflict here; " % rel
        message += (
            "partial evidence only; no post-update verdict"
            if partial
            else "resolve it after the update; each hunk is chosen independently "
            "across all combinations within audit.max_judged_trees; findings in "
            "this file, and any that depend on how it is resolved, are not judged"
        )
        groups["conflict"].append({"tier": "warning", "path": rel, "message": message})


def _judged_after_update(
    dest,
    yaml,
    manifest,
    base_sha,
    tree,
    answers,
    today,
    groups,
    not_checked,
    *,
    excluded=None,
):
    """The update predicted in a scratch copy: letter findings after it are
    owed, findings only before it are resolved by it, a conflicted path is
    reported and its findings are not judged, nor is a finding that only some
    combinations of hunk choices have; those carry present/absent examples.
    A migration that refused over those conflicts is named under not checked.
    Returns the jobs the update never
    reached ([] when it finished; None when unknown, so nothing is assumed
    to have run)."""
    bases, _notes = render_configs(git_reader(base_sha), answers)
    refused = update_refusal(dest)
    if refused is not None:
        groups["config"].append(
            {
                "tier": "warning",
                "kind": "update-refused",
                "key": "",
                "paths": refused[1],
                "message": refused[0],
            }
        )
    with tempfile.TemporaryDirectory(prefix=SCRATCH_PREFIX) as tmp:
        scratch = os.path.realpath(tmp)
        try:
            pred = predict(dest, yaml, scratch, today, not_checked)
        except AuditError as exc:
            _report_conflicts(groups, exc.conflicts, partial=True)
            for letter, tier, message in exc.before:
                groups[letter].append(
                    {
                        "tier": tier,
                        "message": message,
                        "origin": "unknown",
                        "unjudged": "partial",
                        "phase": "before update",
                    }
                )
            raise
        except OSError as exc:
            raise AuditError(
                _mask("building the scratch copy failed: %s" % exc, scratch)
            ) from None
        conflicts = set(pred.conflicts)

        def finding(tier, message):
            f = {
                "tier": tier,
                "message": message,
                "origin": origin_of(
                    dest, message, base_sha, tree, pred.root, excluded=excluded
                ),
            }
            if _token(message) in conflicts:
                f["unjudged"] = UNJUDGED_CONFLICT
            return f

        # Repeated diagnostics are separate debts even when their source
        # locations normalize to the same identity.
        exact_after: Counter[tuple[str, str, str]] = Counter()
        for record in pred.judged.findings:
            item = record.item
            exact_after[item] += 1
            letter, tier, message = item
            f = finding(tier, message)
            if record.absent is not None:
                f["unjudged"] = UNJUDGED_CONFLICT
                if record.present:
                    f["resolution_examples"] = {
                        "present": record.present,
                        "absent": record.absent,
                    }
            groups[letter].append(f)
        remaining = pred.judged.union.copy()
        moved = []
        for item in sorted(pred.before):
            key = _finding_key(item)
            # Keep surviving printed locations before spending the same count
            # on a moved occurrence that happens to sort before them.
            if exact_after[item]:
                exact_after[item] -= 1
                remaining[key] -= 1
            else:
                moved.append(item)
        for item in moved:
            key = _finding_key(item)
            if remaining[key]:
                remaining[key] -= 1
                continue
            letter, tier, message = item
            f = finding(tier, message)
            if "unjudged" not in f:
                f["resolved_by"] = UPDATE_RESOLVES
            groups[letter].append(f)

        _report_conflicts(groups, pred.conflicts)
        for rel in sorted(pred.configs):
            predicted = pred.configs[rel]
            ours = manifest if rel == MANIFEST else _read_dest_json(dest, rel)
            if ours is _UNUSABLE or not isinstance(predicted, dict):
                continue  # unreadable on a side: check_structure reports it
            if rel in conflicts:
                groups["config"].append(
                    {
                        "tier": "info",
                        "kind": "conflict",
                        "key": "",
                        "file": rel,
                        "message": "%s: copier update leaves a conflict here; its "
                        "keys are not classified" % rel,
                    }
                )
                continue
            groups["config"].extend(
                # {} is a file the base lacks; None is an unknown base.
                _config_changes(rel, bases.get(rel) or {}, ours, predicted)
            )
        groups["retired"].extend(
            _retired(
                dest,
                base_sha,
                tree,
                pred.root,
                pred.carried,
                answers,
                not_checked,
                pred.uncopied,
            )
        )
        if pred.refused is None:
            return []
        refused = pred.refused
        item = "migration %s and every migration after it" % refused["job"]
        if "owed" in refused:
            reason = (
                "it stopped over the owed %s error(s) this report lists, exactly "
                "as the real update will (copier stops at the first failed "
                "migration); fix them, then run `%s` to finish the update"
                % (
                    ", ".join(sorted({letter for letter, _m in refused["owed"]})),
                    refused["rerun"],
                )
            )
        else:
            reason = (
                "it refused over conflicted %s exactly as the real update will "
                "(copier stops at the first failed migration); resolve those "
                "files, then run `%s` to finish the update"
                % (", ".join(refused["files"]), refused["rerun"])
            )
        not_checked.append({"item": item, "reason": reason})
        return pred.refused["not_run"]


def _dest_bytes(dest, rel):
    """DEST's *rel* as git would store it: a symlink's target, a file's bytes,
    or None when it is neither."""
    full = os.path.join(dest, rel)
    if os.path.islink(full):
        return os.fsencode(os.readlink(full))
    if not os.path.isfile(full):
        return None
    with open(full, "rb") as fh:
        return fh.read()


def _twin_render(base_sha, rel, answers):
    """The bytes the template at *base_sha* rendered at *rel* from its twin, by
    the guard's own reading (scripts/jobs/keep_edited_retired.py), or None."""
    twin = _blob(base_sha, rel + check_structure._TWIN_SUFFIX)
    return keep_edited_retired.twin_render(TEMPLATE, base_sha, twin, answers)


def _retired(
    dest,
    base_sha,
    tree,
    after_root,
    moved=(),
    answers=None,
    not_checked=None,
    uncopied=frozenset(),
):
    """A finding per DEST file the predicted update takes away that the
    project edited: an `info` for one it carried to a new name (*moved*), and
    any other judged by the guard migration's own rule
    (keep_edited_retired.is_edited) against the template's blob at `_commit`,
    or its twin rendered with *answers*; one that will not render is a warning.
    The prediction runs the same update, guard included, so a file still
    deleted after it is one the real update deletes: a later `rm` migration
    removed it, or copier ran no migration.
    Entries in *uncopied*, which the prediction never held, are skipped; a
    failed DEST read appends an unknown-input row to *not_checked* instead of
    claiming a deletion."""
    found = [_carried_finding(*entry) for entry in moved]
    carried = {old for old, _new, _held in moved} | {ANSWERS}
    for rel in _dest_paths(dest):
        if (
            rel in carried
            or rel in uncopied
            or os.path.lexists(os.path.join(after_root, rel))
        ):
            continue
        twin = tree.get(rel + check_structure._TWIN_SUFFIX) == "blob"
        if not twin and tree.get(rel) != "blob":
            continue
        try:
            ours = _dest_bytes(dest, rel)
        except OSError:  # noqa: DROP001 -- unknown bytes cannot prove that the update deletes project edits; the report records the unreadable input
            if not_checked is not None:
                not_checked.append(
                    {
                        "item": rel,
                        "reason": "unreadable: retired-file edits were not judged",
                    }
                )
            continue
        if ours is None:
            continue
        base = _twin_render(base_sha, rel, answers) if twin else _blob(base_sha, rel)
        if twin and base is None:
            found.append(
                {
                    "tier": "warning",
                    "path": rel,
                    "message": "the update deletes %s, which the template renders "
                    "from %s%s, so whether the project edited it is not judged"
                    % (rel, rel, check_structure._TWIN_SUFFIX),
                }
            )
        elif base is not None and keep_edited_retired.is_edited(ours, base):
            found.append(
                {
                    "tier": "error",
                    "path": rel,
                    "message": "the update deletes %s, which the project edited" % rel,
                }
            )
    return found


def _carried_finding(old, new, held):
    """What the update does to *old*, an edited file it carries to *new*."""
    return {
        "tier": "info",
        "path": old,
        "message": "the update carries %s, which the project edited, to %s and "
        "merges the two%s" % (old, new, "; it leaves a conflict there" if held else ""),
    }


def _toml_setting(parts):
    """A dotted TOML path that preserves quoted components containing dots."""
    return ".".join(
        part if re.fullmatch(r"[A-Za-z0-9_-]+", part) else json.dumps(part)
        for part in parts
    )


def _drift(dest, answers, base_sha):
    """Recorded revision, commits behind HEAD, and absent rendered settings.

    Missing settings warn: this compares DEST before update, so absence does
    not establish an error still owed after update. Present values are project
    choices, not drift. Unknown history is None, never a guessed zero.
    """
    key = ("audit_project", "settings_tables")
    tables = config_loader.resolve(
        config_loader.read(TEMPLATE), config_loader.rows(key), MANIFEST, environ={}
    )[key]
    prefixes = [check_structure._canonical_key(table) for table in tables]
    if not all(prefixes):
        raise config_loader.WrongValue(
            MANIFEST, ["audit_project.settings_tables must contain TOML key paths"]
        )
    behind = None
    if base_sha is not None:
        code, out, err = _git(TEMPLATE, "rev-list", "--count", base_sha + "..HEAD")
        if code != 0 or not out.strip().isdigit():
            raise _git_failed(
                TEMPLATE,
                "counting the template's commits",
                git_tree.GitFailedError(code, err),
            )
        behind = int(out.strip())
    found = [
        {
            "tier": "info",
            "kind": "revision",
            "commit": answers["_commit"],
            "behind": behind,
            "message": "template commit %s; commits behind this checkout: %s"
            % (answers["_commit"], "unknown" if behind is None else behind),
        }
    ]
    rendered, _notes = render_configs(
        worktree_reader(TEMPLATE), answers, paths=("pyproject.toml",)
    )
    expected = rendered["pyproject.toml"] or {}
    text = worktree_reader(dest)("pyproject.toml")
    present = check_structure._toml_targets(text) if text is not None else {}
    found.extend(
        {
            "tier": "warning",
            "kind": "missing-setting",
            "file": "pyproject.toml",
            "key": _toml_setting(setting),
            "message": "pyproject.toml: missing template setting %s"
            % _toml_setting(setting),
        }
        for setting in sorted(expected)
        if setting not in present
        and any(
            len(setting) > len(prefix) and setting[: len(prefix)] == prefix
            for prefix in prefixes
        )
    )
    return found


def audit(dest, today):
    """The report for the keel project at *dest* (a realpath), as a dict.
    Raises _Refusal or AuditError."""
    yaml, _jinja2 = _extras()
    answers, manifest = _load_dest(dest, yaml)
    not_checked = [{"item": item, "reason": reason} for item, reason in NOT_CHECKED]
    _unjudged_paths(dest, not_checked)
    groups = {g: [] for g in GROUPS}

    src = answers["_src_path"]
    if os.path.realpath(os.path.expanduser(src)) != os.path.realpath(TEMPLATE):
        groups["config"].append(
            {
                "tier": "info",
                "kind": "src-path",
                "message": "DEST's _src_path is %s, not this checkout; judged by this "
                "checkout's gates" % src,
            }
        )

    theirs, notes = render_configs(worktree_reader(TEMPLATE), answers)
    for note in notes:
        kind = "new-question" if note.startswith("new question") else "dropped-answer"
        groups["config"].append({"tier": "info", "kind": kind, "message": note})

    commit = answers["_commit"]
    base_sha = resolve_commit(commit)
    groups["drift"].extend(_drift(dest, answers, base_sha))
    tree = {}
    excluded = None
    not_run = []
    failure = None
    if base_sha is None:
        _judged_as_it_stands(dest, manifest, theirs, commit, groups, not_checked)
    else:
        tree = _tree_at(base_sha)
        excluded = _origin_exclusions(base_sha, tree, answers)
        try:
            not_run = _judged_after_update(
                dest,
                yaml,
                manifest,
                base_sha,
                tree,
                answers,
                today,
                groups,
                not_checked,
                excluded=excluded,
            )
        except AuditError as exc:
            if exc.step is None:
                raise
            failure = {"step": exc.step, "message": str(exc)}
            failure_code = exc.code
            not_checked.append(
                {
                    "item": "post-update verdict, freshness and restamp",
                    "reason": "prediction failed; pre-update findings are evidence only, "
                    "with no owed or resolved verdict; fix the failed step and audit again",
                }
            )
    restamp_refused = not_run is None or RESTAMP_JOB in not_run

    refusal = _git_refusal(dest) if failure is None else None
    if refusal is not None:
        not_checked.extend(
            {"item": item, "reason": refusal} for item in ("freshness", "restamp")
        )
    elif failure is None:
        _freshness(
            dest,
            today,
            base_sha,
            tree,
            groups,
            not_checked,
            restamp_refused,
            excluded=excluded,
        )

    files_seen = sum(len(files) for _d, _s, files in check_structure.walk(dest))
    for g in GROUPS:
        groups[g].sort(key=lambda f: (TIERS.index(f["tier"]), f["message"]))
    counts = {}
    for g in GROUPS:
        counts[g] = {
            tier: sum(1 for f in groups[g] if f["tier"] == tier) for tier in TIERS
        }
        counts[g]["resolved_by_update"] = sum(
            1 for f in groups[g] if f["tier"] == "error" and "resolved_by" in f
        )
        counts[g]["unjudged"] = sum(1 for f in groups[g] if "unjudged" in f)
    # Owed: what the project must fix itself once the update has landed. An
    # error the update resolves, or one in a file the update leaves
    # conflicted, is reported, never counted toward the exit.
    resolved = sum(counts[g]["resolved_by_update"] for g in LETTERS)
    errors = sum(
        1
        for g in LETTERS
        for f in groups[g]
        if f["tier"] == "error" and "resolved_by" not in f and "unjudged" not in f
    ) + sum(1 for f in groups["retired"] if f["tier"] == "error")
    warnings = sum(
        1
        for g in GROUPS
        for f in groups[g]
        if f["tier"] == "warning"
        and not (g in LETTERS and ("resolved_by" in f or "unjudged" in f))
    )
    if failure is not None:
        code = failure_code
    elif files_seen == 0:
        code = exit_codes.ExitCode.NOTHING_JUDGED
    elif errors:
        code = exit_codes.ExitCode.FAILED
    else:
        code = exit_codes.ExitCode.OK
    return {
        "status": "partial" if failure is not None else "complete",
        "failure": failure,
        "dest": dest,
        "template": {"revision": template_revision()},
        "base": {"commit": commit, "resolved": base_sha},
        "today": today.isoformat(),
        "groups": groups,
        "not_checked": sorted(
            not_checked,
            key=lambda i: (
                i["reason"] == IGNORED_OVERFLOW_REASON,
                i["item"],
                i["reason"],
            ),
        ),
        "summary": {
            "checks_run": list(LETTERS) if failure is None else [],
            "files_seen": files_seen,
            "counts": counts,
            "errors": errors,
            "resolved_by_update": resolved,
            "warnings": warnings,
            "conflicts": len(groups["conflict"]),
        },
        "exit": code,
    }


_UNUSABLE = object()


def _read_dest_json(dest, rel):
    """DEST's parsed config at *rel*, None when absent, _UNUSABLE when it cannot
    be read or is not an object."""
    path = os.path.join(dest, rel)
    if not os.path.lexists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
            config_loader.check_json_depth(data)
    except RecursionError as exc:
        raise AuditError("%s is nested too deeply; repair its JSON" % rel) from exc
    except (OSError, ValueError):
        return _UNUSABLE
    return data if isinstance(data, dict) else _UNUSABLE


def _freshness(
    dest, today, base_sha, tree, groups, not_checked, restamp_refused, *, excluded=None
):
    """The freshness findings and the writer's pending list. Only a document
    the writer accepts is promised a restamp. With *restamp_refused*, the update
    stops before or at that migration, so accepted documents name
    `make restamp-docs` instead. Refused documents name the writer's repair."""
    if restamp_refused:
        resolved_by = (
            "`%s` once the conflicts the update leaves are resolved (copier "
            "stops before its restamp_docs migration rewrites the stamp)"
            % RESTAMP_RERUN
        )
        remedy = (
            "copier stops before its restamp_docs migration, so run `%s` once "
            "the conflicts the update leaves are resolved" % RESTAMP_RERUN
        )
    else:
        resolved_by = FRESHNESS_RESOLVED_BY
        remedy = "the update's last migration (restamp_docs) will rewrite this stamp"
    try:
        records = review_docs.collect(dest)
    except git_tree.GitFailedError as exc:
        raise _git_failed(dest, "listing DEST's documents", exc) from exc
    if records is None:
        not_checked.extend(
            {"item": item, "reason": "git refused to list DEST's documents"}
            for item in ("freshness", "restamp")
        )
        return
    for finding in review_docs.stale_findings(records, today.isoformat()):
        message = "%s: %s" % (finding["path"], finding["reason"])
        item = {
            "tier": "warning",
            "path": finding["path"],
            "message": message,
            "expected": finding["expected"],
            "updated": finding["updated"],
            "origin": origin_of(dest, message, base_sha, tree, excluded=excluded),
        }
        groups["freshness"].append(item)
    errs = []
    try:
        rows = restamp_docs.pending(dest, today, errs)
    except restamp_docs.GitUnreadable as exc:
        raise _git_failed(dest, "reading DEST for the restamp", exc) from exc
    except restamp_docs.RestampError as exc:
        not_checked.append(
            {
                "item": "restamp",
                "reason": "git gave a date restamp_docs refuses: %s" % exc,
            }
        )
        return
    freshness = {item["path"]: item for item in groups["freshness"]}
    for path, current, target in rows:
        # pending asks the writer to validate the whole document, so a valid
        # date alone cannot promise a restamp over refused frontmatter.
        if path in freshness:
            freshness[path]["resolved_by"] = resolved_by
        groups["restamp"].append(
            {
                "tier": "info",
                "path": path,
                "current": current,
                "target": target,
                "message": "%s: `updated: %s` -> `%s`; %s"
                % (path, current, target, remedy),
            }
        )
    for path, reason in errs:
        if path in freshness:
            freshness[path]["message"] += (
                "; restamp refused: %s; repair this before restamping" % reason
            )
        groups["restamp"].append(
            {
                "tier": "warning",
                "path": path,
                "message": "%s: %s" % (path, reason),
            }
        )


# --- output -----------------------------------------------------------------


def render_json(report):
    return json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def render_text(report):
    lines = [
        "audit-project: %s" % report["dest"],
        "template: %s" % report["template"]["revision"],
        "base: %s (%s)"
        % (
            report["base"]["commit"],
            report["base"]["resolved"] or "does not resolve here",
        ),
        "today: %s" % report["today"],
        "",
    ]
    partial = report.get("status") == "partial"
    if partial:
        lines[0] += " — PARTIAL: prediction failed; no post-update verdict"
        lines.extend(["failed step: %(step)s: %(message)s" % report["failure"], ""])
    counts = report["summary"]["counts"]
    for g in GROUPS:
        c = counts[g]
        resolved = (
            " (%d resolved by the update)" % c["resolved_by_update"]
            if c["resolved_by_update"]
            else ""
        )
        unjudged = (
            " (%d not judged: %s)"
            % (c["unjudged"], "partial" if partial else UNJUDGED_CONFLICT)
            if c["unjudged"]
            else ""
        )
        lines.append(
            "[%s] %d error(s)%s%s, %d warning(s), %d info"
            % (g, c["error"], resolved, unjudged, c["warning"], c["info"])
        )
        for f in report["groups"][g]:
            origin = "[%s] " % f["origin"] if "origin" in f else ""
            lines.append("  %-8s %s%s" % (f["tier"].upper(), origin, f["message"]))
            for outcome, choices in f.get("resolution_examples", {}).items():
                lines.append(
                    "    %s with %s"
                    % (
                        outcome,
                        "; ".join(
                            "%s hunk %d=%s" % (path, number, side)
                            for path, sides in sorted(choices.items())
                            for number, side in enumerate(sides, 1)
                        ),
                    )
                )
    lines.append("")
    lines.append("not checked:")
    lines.extend("  - %s: %s" % (i["item"], i["reason"]) for i in report["not_checked"])
    s = report["summary"]
    lines.append("")
    if partial:
        lines.append(
            "audit-project: PARTIAL evidence only; no owed or resolved verdict"
        )
    else:
        lines.append(
            "audit-project: %d error(s) owed, %d resolved by the update, %d warning(s), "
            "%d conflicted file(s) not judged, over %d file(s); checks %s..%s"
            % (
                s["errors"],
                s["resolved_by_update"],
                s["warnings"],
                s["conflicts"],
                s["files_seen"],
                LETTERS[0],
                LETTERS[-1],
            )
        )
    lines.append("exit: %d" % report["exit"])
    return "\n".join(lines) + "\n"


_HELP = """\
Report what DEST, another keel-generated project, would fail under this
template's CURRENT gates once `copier update` has landed.

The audit judges one tree, the one the update leaves. It runs a real
`copier update` on a scratch copy of DEST (a temporary directory removed on
exit) against a snapshot of this checkout, and runs check_structure A..Z on
the copy before and after. DEST is never written, nor DEST/.git, nor this
checkout; it runs none of DEST's code in this process.

An error after the update is owed. An error only before it is resolved by
the update. A file copier leaves conflicted is listed in the conflict group,
and its findings are not judged. Each hunk is chosen independently across
all combinations, including mixed sides in one file. A finding only some
combinations have is not judged; the report gives present/absent hunk choices.
Identical trees are judged once. config/project.json audit.max_judged_trees
(default 16, positive integer) caps distinct trees. Above the cap none are
judged: the partial report exits 13, names the hunk count, cap and key, and
says to run the real copier update in DEST first: the conflicts exist only
in the deleted scratch copy. Resolve the hunks in DEST, then run
`python scripts/check_structure.py --root DEST`. That command also runs DEST's
own project checks by default; the audit never runs them.
The config group names what the update
does to each key of DEST's JSON configs, and warns when the real update would
refuse DEST (outside git, or uncommitted changes). The doc-freshness judge and the restamp
writer's pending list are read from DEST. The drift group reports the recorded
template commit, commits behind this checkout (unknown if unresolved), and
missing settings in configured pyproject.toml tables against the current render.
Missing settings warn because this pre-update comparison cannot prove owed work.

The update's own tasks and migrations run in the scratch copy: keel's run the
project's restamp step there, as the project's own update would.

Without a base (DEST's _commit does not resolve here) nothing is predicted:
DEST is judged as it stands, and the not-checked section says so.

Ignored inputs are named in the not-checked section, as top-most directories
or files from git, excluding directory names the structural walk prunes.
At most 50 ignored inputs are named, followed by an overflow count.
Template sources (.jinja) are also named. These rows change no checks or exits.

An `after` migration that refuses over the conflicts the update leaves, or
stops over an error the audit reports as owed, is what the real update will
do too: it is named under not checked with the command to rerun, and the tree
copier leaves is judged. Update with
`--conflict inline`: under `--conflict rej` the update leaves no markers and
no unmerged files, so the migrations run and the conflicts hide in .rej files.

A prediction failure prints a PARTIAL report naming the failed step and
earlier evidence. Pre-update findings have no owed or resolved verdict.
Known conflicts are retained. Update failures and judge crashes exit 2;
exceeding the tree cap exits 13. Never accept a partial report as completed.

Exit: 0 no owed letter or `retired` error; 1 one is owed; 13 no files judged or resolution cap exceeded; 2 usage
error, DEST is not a keel project, a template render error, a failed copier
update other than a migration stopping over conflicts the update leaves or
an owed error, or a missing extra; 14 refused audit configuration.
"""


def _main(argv=None):
    ap = argparse.ArgumentParser(
        prog="audit_project.py",
        description=_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "dest",
        metavar="DEST",
        type=exit_codes.path_argument,
        help="the keel project to audit (read only)",
    )
    ap.add_argument(
        "--json", action="store_true", help="canonical JSON (sort_keys) on stdout"
    )
    ap.add_argument(
        "--today",
        metavar="YYYY-MM-DD",
        help="the date freshness calls today (default: SOURCE_DATE_EPOCH, else the "
        "gate run's date, else the clock)",
    )
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)

    try:
        _extras()
    except ImportError as exc:
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "audit_project: an optional dependency is missing",
            str(exc),
            EXTRA_HINT,
        )
    try:
        today = review_docs.resolve_today(args.today)
    except review_docs.DateSourceError as exc:
        refusal = config_loader.refusal_cause(exc)
        if refusal is not None and not isinstance(refusal, config_loader.ConfigAbsent):
            return exit_codes.report(
                exit_codes.ExitCode.USAGE
                if config_loader.is_conflict(refusal)
                else exit_codes.ExitCode.CONFIG,
                "audit_project: the manifest cannot be used",
                "; ".join(refusal.lines),
                "repair config/project.json, resolving any hunk, then rerun",
            )
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "audit_project: cannot tell what today is",
            str(exc),
            exc.remedy,
        )

    dest = os.path.realpath(args.dest)
    if not os.path.isdir(dest):
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "audit_project: DEST is not a directory",
            args.dest,
            "name the directory of a keel project",
        )
    if dest == os.path.realpath(TEMPLATE):
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "audit_project: DEST is the template itself",
            args.dest,
            "audit a project generated from it",
        )
    try:
        report = audit(dest, today)
    except _Refusal as exc:
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "audit_project: DEST is not a keel project",
            "%s (%s)" % (args.dest, "; ".join(exc.problems)),
            "name a project generated from this template",
        )
    except AuditError as exc:
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "audit_project: the audit could not be completed",
            str(exc),
            "fix what it names and run the audit again",
        )
    text = render_json(report) if args.json else render_text(report)
    # A file name byte that is not UTF-8 is a surrogate here; stdout takes its escape.
    sys.stdout.write(text.encode("utf-8", "backslashreplace").decode("utf-8"))
    if report.get("status") == "partial":
        return exit_codes.report(
            exit_codes.ExitCode.NOTHING_JUDGED
            if report["exit"] == exit_codes.ExitCode.NOTHING_JUDGED
            else exit_codes.ExitCode.USAGE,
            "audit_project: the audit could not be completed (partial report)",
            "%(step)s: %(message)s" % report["failure"],
            "fix what it names and run the audit again; do not accept this partial report",
        )
    summary = report["summary"]
    if not report["exit"]:
        return exit_codes.ExitCode.OK
    if report["exit"] == exit_codes.ExitCode.NOTHING_JUDGED:
        return exit_codes.report(
            exit_codes.ExitCode.NOTHING_JUDGED,
            "audit_project: no files were judged",
            args.dest,
            "check DEST's path and file visibility, then audit again",
        )
    return exit_codes.report(
        exit_codes.ExitCode.FAILED,
        "audit_project: the project owes work once the update has landed",
        "%s (%d owed error(s) over %d file(s) seen)"
        % (args.dest, summary["errors"], summary["files_seen"]),
        "fix each finding the report marks owed, then audit again",
    )


@child_env_errors
def main(argv=None):
    """Report a manifest refusal from any read made during this invocation."""
    try:
        return _main(argv)
    except (config_loader.ConfigError, child_env.ChildEnvError) as exc:
        refusal = config_loader.refusal_cause(exc)
        if refusal is None or isinstance(refusal, config_loader.ConfigAbsent):
            raise
        return exit_codes.report(
            exit_codes.ExitCode.USAGE
            if config_loader.is_conflict(refusal)
            else exit_codes.ExitCode.CONFIG,
            "audit_project: the manifest cannot be used",
            "; ".join(refusal.lines),
            "repair config/project.json, resolving any hunk, then rerun",
        )


if __name__ == "__main__":
    exit_codes.finish(main())
