#!/usr/bin/env python3
"""
title: Refresh — rebuild every derived file whose source changed
kind: script
layer: n/a
summary: Rebuilds a derived file when its source changed, so nobody runs a build command by hand. A gate's make target runs it first, and so does the commit hook. It names each committed file it rebuilt, and stops where a rebuild would drop text a person wrote.
effect: writes
rerun: fixed-point
rerun_proof: template-test:tests/integration/test_refresh.py

`_built_in` and config/project.json `derived_files` list the files. One git ignores is
rebuilt when it exists. A committed one is rebuilt when its `check` exits 1, and never
while a `make_targets.unattended_vars` variable (CI, RALPH) is set: nobody is there to
commit it. The decision is docs/adr/keel/K-0035-a-changed-source-rebuilds-its-derived-files.md.
"""

import argparse
import json
import os
import subprocess
import sys
import sysconfig
from concurrent.futures import ThreadPoolExecutor

import atomic_write
import check_python_version
import config_loader
import git_tree
import run_date
from child_env import build_child_env
from child_env_entry import child_env_errors
from exit_codes import ExitCode, finish, report

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_KEYS = (
    ("derived_files",),
    ("make_targets", "unattended_vars"),
    ("reference_fragments",),
    ("changelog_fragments", "folder"),
    ("changelog", "path"),
    ("doc_drift", "limits_guide"),
    ("packaged_child_env", "path"),
    ("agent_surface", "schema"),
)
# One rebuild can make another file stale (a new table, then its guide's `updated:`),
# and the last round only confirms. More rounds mean two builders undo each other.
_ROUNDS = 4
# Where git may hold a line, the other side of a merge or a rebase included.
_COMMITS = ("HEAD", "MERGE_HEAD", "REBASE_HEAD", "CHERRY_PICK_HEAD")
_STDOUT = ["*"]  # the builder prints each path it wrote
_FAULTS = (config_loader.ConfigError, OSError, run_date.RunDateError)
_FAULTS += (git_tree.GitFailedError, git_tree.NoGitError)


def _built_in(fragments, folder, changelog, guide, copy, schema):
    """keel's derived files, {name: entry}, without those this project lacks."""
    api, jobs, table = (
        "api/rest_fastapi/",
        "scripts/jobs/",
        "scripts/exit_code_table.py",
    )
    assembled = [s["output"] for s in fragments["sets"]] + [changelog] * bool(folder)
    aad = "scripts/agent_surface/generate_aad_schema.py"
    rows = (
        ("fragments", ["scripts/assemble_fragments.py"], assembled),
        ("exit-code table", [table], [guide]),
        ("shell exit codes", [table, "--shell"], ["scripts/exit_codes.sh"]),
        ("packaged helper", ["scripts/child_env_copy.py"], [copy]),
        ("agent schema", [aad], [schema]),
        ("openapi", [api + "export_openapi.py"], [api + "openapi.json"]),
        ("document dates", [jobs + "restamp_docs.py"], _STDOUT),
        ("corpus", [jobs + "build_corpus.py", "--refresh"], ["wiki/corpus.json"]),
        ("llms.txt", [jobs + "build_llms_txt.py"], ["wiki/llms.txt"]),
    )
    found = {}
    for name, build, outputs in rows:
        if any(outputs) and os.path.exists(os.path.join(ROOT, build[0])):
            found[name] = {"build": build, "outputs": outputs}
            if not outputs[0].startswith("wiki/"):
                found[name]["check"] = [*build, "--check"]
    return found


def _run(argv):
    """(status, stdout, stderr) of a build or check command run in the project."""
    argv = ([sys.executable] if argv[0].endswith(".py") else []) + argv
    done = subprocess.run(argv, cwd=ROOT, env=build_child_env(), capture_output=True)
    return done.returncode, os.fsdecode(done.stdout), os.fsdecode(done.stderr)


def _texts(entry):
    """{path: text} of an entry's outputs, a directory standing for its files."""
    found = {}
    for full in [os.path.join(ROOT, rel) for rel in entry["outputs"]]:
        under = [os.path.join(d, n) for d, _dirs, names in os.walk(full) for n in names]
        for path in filter(os.path.isfile, [full, *under]):
            with open(path, "rb") as fh:
                found[os.path.relpath(path, ROOT)] = os.fsdecode(fh.read())
    return found


def _lost(path, before, after, built):
    """The lines a rebuild dropped that no commit and no earlier build holds: text a
    person wrote into the generated file."""
    known = set((after + "\n" + built.get(path, "")).split("\n"))
    lost = [line for line in before.split("\n") if line.strip() and line not in known]
    for commit in _COMMITS if lost else ():
        try:
            held = git_tree.read_only_git(ROOT, "show", "%s:./%s" % (commit, path))
        except git_tree.GitFailedError:  # noqa: DROP001 -- no such commit, or no such file in it, holds no line
            continue
        lost = [line for line in lost if line not in set(held.split("\n"))]
    return lost


def _build(entry, built):
    """Run one builder: ([path it rewrote], why it is still stale or "")."""
    before = _texts(entry)
    status, out, err = _run(entry["build"])
    if entry["outputs"] == _STDOUT:
        return out.split("\n")[:-1], err if status else ""
    after = _texts(entry)
    changed = [path for path in after if after[path] != before.get(path)]
    for path in changed if "check" in entry else ():
        lost = _lost(path, before.get(path, ""), after[path], built)
        if lost:
            whole = os.fsencode(before[path])
            atomic_write.write_atomic(os.path.join(ROOT, path), whole)
            return [], (
                "a rebuild of %s would drop %d line(s) a person wrote, the first `%s`; "
                "move them to its source or delete them" % (path, len(lost), lost[0])
            )
    return changed, err if status else ""


def _committed(entries, state, key, judge_only, stuck):
    """Rebuild the stale committed files, a round at a time until one finds nothing."""
    rebuilt = set()
    for _ in range(_ROUNDS):
        now, wrote = key(), []
        names = [name for name in entries if name not in stuck]
        with ThreadPoolExecutor() as pool:
            checks = pool.map(lambda name: _run(entries[name]["check"]), names)
        for name, (status, _out, err) in zip(names, checks, strict=True):
            if status == ExitCode.FAILED and not judge_only:
                paths, why = _build(entries[name], state["built"])
                wrote += paths
                status, err = bool(why or not paths), why or err
            if status:
                stuck[name] = err
            else:
                state["built"].update(_texts(entries[name]))
        rebuilt.update(wrote)
        if not wrote:
            state["committed"] = "" if stuck else now
            break
    return sorted(rebuilt)


def _refresh(before):
    """Rebuild what is stale: ([committed file], [ignored entry], {name: why not})."""
    manifest = config_loader.read(ROOT)
    rows = config_loader.rows(*_KEYS)
    found = config_loader.resolve(manifest, rows, config_loader.CONFIG_FILE)
    own, names, *paths = [found[key] for key in _KEYS]
    entries = {**_built_in(*paths), **own}
    committed = {n: e for n, e in entries.items() if "check" in e}
    ignored = {n: e for n, e in entries.items() if "check" not in e and _texts(e)}
    unattended = any(config_loader.env(name, root=ROOT) for name in names)
    # A build also reads the installed packages and the date.
    today = run_date.today(policy=run_date.policy(manifest), root=ROOT)
    packages = os.stat(sysconfig.get_path("purelib")).st_mtime_ns

    def key():
        tree = git_tree.snapshot_digest(git_tree.tree_snapshot(ROOT))
        return "%s %s %s" % (tree, packages, today)

    def views():
        found = [
            os.stat(os.path.join(ROOT, p)) for e in ignored.values() for p in _texts(e)
        ]
        return [key(), [[one.st_size, one.st_mtime_ns] for one in found]]

    path = git_tree.read_only_git(ROOT, "rev-parse", "--git-path", "keel-refresh.json")
    path = os.path.join(ROOT, path.strip())
    rebuilt, quiet, stuck = [], [], {}
    # One run at a time: a second waits, then finds nothing left to do.
    folder = os.open(os.path.dirname(path), os.O_RDONLY)
    try:
        atomic_write.lock_folder(folder, wait=True)
        try:
            with open(path, encoding="utf-8") as fh:
                state = json.load(fh)
        except (OSError, ValueError):  # noqa: DROP001 -- with no usable state every file is judged again
            state = {"built": {}}
        if before == "commit" or (not unattended and state.get("committed") != key()):
            rebuilt = _committed(committed, state, key, unattended, stuck)
        if before != "commit" and state.get("ignored") != views():
            for name, entry in ignored.items():
                wrote, why = _build(entry, {})
                quiet += [name] if wrote else []
                stuck.update({name: why} if why else {})
            state["ignored"] = None if stuck else views()
        atomic_write.write_if_changed(path, json.dumps(state, sort_keys=True))
    finally:
        os.close(folder)
    return rebuilt, quiet, stuck


@child_env_errors
def main(argv=None):
    """Rebuild each derived file whose source changed, and name it."""
    ap = argparse.ArgumentParser(description=main.__doc__)
    told = "gate: exit 0, since the gate judges next; commit: exit 1 on any rebuild"
    ap.add_argument("--before", choices=("gate", "commit"), help=told)
    before = ap.parse_args(argv).before
    if before == "gate" and check_python_version.fault(ROOT):
        return ExitCode.OK  # the gate's own floor check says it
    try:
        rebuilt, quiet, stuck = _refresh(before)
    except _FAULTS as exc:
        if before == "gate":
            print("refresh: rebuilt nothing (%s)" % exc)
            return ExitCode.OK
        what, then = "refresh: cannot tell what is stale", "correct it, then run again"
        config = isinstance(exc, config_loader.ConfigError)
        return report(
            ExitCode.CONFIG
            if config and not config_loader.is_conflict(exc)
            else ExitCode.USAGE,
            what,
            str(exc),
            then,
        )
    for path in rebuilt:
        print("refresh: rebuilt %s; it goes in your commit" % path)
    if quiet:
        print("refresh: rebuilt %s (ignored by git)" % " and ".join(quiet))
    for name in sorted(stuck):
        sys.stderr.write("refresh: %s: %s\n" % (name, stuck[name].strip()))
    if before == "gate" or not (stuck or (rebuilt and before)):
        return ExitCode.OK
    what, then = "refresh: a derived file is stale", "do what its line above says"
    if not stuck:
        what = "refresh: the commit stopped once, so you see what it rebuilt"
        then = "`git add` them and commit again"
    return report(ExitCode.FAILED, what, ", ".join(sorted(stuck) or rebuilt), then)


if __name__ == "__main__":
    finish(main())
