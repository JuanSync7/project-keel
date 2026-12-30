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
commit it. The proposed decision is docs/adr/keel/K-0035-a-changed-source-rebuilds-its-derived-files.md.
"""

import argparse
import hashlib
import io
import json
import os
import sys
import sysconfig
from concurrent.futures import ThreadPoolExecutor

import atomic_write
import check_python_version
import config_loader
import git_tree
import run_date
from child_env_entry import child_env_errors
from exit_codes import ExitCode, finish, report

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(ROOT)
from scripts import resource_limits  # noqa: E402

_KEYS = (
    ("derived_files",),
    ("make_targets", "refresh_timeout_seconds"),
    ("make_targets", "unattended_vars"),
    ("reference_fragments",),
    ("changelog_fragments", "folder"),
    ("changelog", "path"),
    ("doc_drift", "limits_guide"),
    ("packaged_child_env", "path"),
    ("agent_surface", "schema"),
)
# Where git may hold a line, the other side of a merge or a rebase included. `:1` is the
# text both sides of a conflict started from, which diff3 markers show.
_COMMITS = ("HEAD", "MERGE_HEAD", "REBASE_HEAD", "CHERRY_PICK_HEAD")
_COMMITS += ("REVERT_HEAD^", ":1")
# How many lines of earlier builds each file keeps. One API path is about 30 lines of
# openapi.json, so a stash may hold some 30 of them. Past it a rebuild stops and asks. More
# would be worse: a kept line that a person types again is dropped without a word.
_EARLIER = 1000
_NAMED = 20  # lines a person can delete in one edit
_SHOWN = 200  # characters: enough to find the line by
_STDOUT = ["*"]  # the builder prints each path it wrote
_FAULTS = (config_loader.ConfigError, OSError, run_date.RunDateError)
_FAULTS += (git_tree.GitFailedError, git_tree.NoGitError)


def _shown(line):
    """*line* cut to _SHOWN, a control character in it written out: a terminal obeys one."""
    safe = (c if c.isprintable() else repr(c)[1:-1] for c in line[:_SHOWN])
    return "".join(safe) + "..." * (len(line) > _SHOWN)


def _built_in(fragments, folder, changelog, guide, copy, schema):
    """keel's derived files, {name: entry}, without those this project lacks."""
    api, jobs = "api/rest_fastapi/", "scripts/jobs/"
    table = "scripts/exit_code_table.py"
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


def _run(argv, limit, lock=()):
    """(status, stdout, stderr) of a build or check command run in the project; status -1
    and the reason for one that cannot start, or that is ended at *limit* seconds."""
    argv = ([sys.executable] if argv[0].endswith(".py") else []) + argv
    source = "config/project.json make_targets.refresh_timeout_seconds"
    try:
        done = resource_limits.run_bounded(
            argv, limit, sys.maxsize, ROOT, timeout_source=source, pass_fds=lock
        )
    except (OSError, RuntimeError) as exc:  # noqa: DROP001 -- returned as the reason main prints
        return -1, "", str(exc)
    return done.returncode, done.stdout, done.stderr


def _paths(outputs):
    """The paths of an entry's outputs, with all that a directory among them holds."""
    walked = [part for rel in outputs for part in os.walk(os.path.join(ROOT, rel))]
    under = [os.path.join(d, n) for d, dirs, names in walked for n in dirs + names]
    return [*outputs, *[os.path.relpath(path, ROOT) for path in under]]


def _texts(outputs):
    """{path: text} of the files among an entry's `_paths`."""
    found = {}
    for path in _paths(outputs):
        if os.path.isfile(os.path.join(ROOT, path)):
            with open(os.path.join(ROOT, path), "rb") as fh:
                found[os.path.normpath(path)] = os.fsdecode(fh.read())
    return found


def _digest(text):
    return hashlib.sha256(os.fsencode(text)).hexdigest()[:12]


def _changed(before, after):
    """The paths whose text differs between two of `_texts`' answers, sorted."""
    paths = sorted({**before, **after})
    return [path for path in paths if before.get(path) != after.get(path)]


def _unmarked(path, text):
    """The lines of *text* without the conflict markers git wrote: only in a file git
    lists as unmerged, and only whole sets in order, so a stray one is a person's."""
    lines, whole, found = text.split("\n"), set(), []
    listed = ("--literal-pathspecs", "ls-files", "-u", "--", path)
    if "<<<<<<< " not in text or not git_tree.read_only_git(ROOT, *listed):
        return lines
    asked = ("config", "--default", "merge", "--get", "merge.conflictStyle")
    base = ["||||||| "] * ("diff3" in git_tree.read_only_git(ROOT, *asked))
    order = ["<<<<<<< ", *base, "=======", ">>>>>>> "]
    for number, line in enumerate(lines):
        if line[:8] == order[0]:
            found = [number]
        elif found and line[:8] == order[len(found)]:
            found.append(number)
            if len(found) == len(order):
                whole.update(found)
                found = []
    return [line for number, line in enumerate(lines) if number not in whole]


def _lost(path, before, *held):
    """The lines of *before* that every commit and the texts in *held* lack: text a
    person wrote into the generated file."""
    known = set("\n".join(held).split("\n"))
    lines = _unmarked(path, before)
    lost = [line for line in lines if line.strip() and line not in known]
    for commit in _COMMITS if lost else ():
        try:
            held = git_tree.read_only_git(ROOT, "show", "%s:./%s" % (commit, path))
        except git_tree.GitFailedError:  # noqa: DROP001 -- no such commit, or no such file in it, holds no line
            continue
        lost = [line for line in lost if line not in set(held.split("\n"))]
    return lost


def _load(path, key):
    """The JSON object at *path* whose *key* maps names to text, else {}."""
    try:
        with open(path, encoding="utf-8") as fh:
            found = json.load(fh)
        "".join(found[key].values())
    except (OSError, ValueError, LookupError, TypeError, AttributeError):  # noqa: DROP001 -- {} says it: nothing usable
        return {}
    return found


class _Run:
    """What one run knows and did. `saved` is the file that holds an entry's outputs from
    before its builder starts until the result is accepted or undone."""

    def __init__(self):
        self.rebuilt, self.quiet, self.stuck, self.own = set(), [], {}, {}
        self.held = self.stopped = False

    def stop(self, _signum):
        self.stopped = True
        if not self.held:  # an undo or an acceptance under way ends first
            raise KeyboardInterrupt

    def keep(self):
        try:
            text = json.dumps(self.state, sort_keys=True)
            atomic_write.write_atomic(self.path, text, mode=0o600)
        except OSError as exc:  # noqa: DROP001 -- said here; the next run judges every file again
            sys.stderr.write("refresh: cannot record what is current: %s\n" % exc)

    def aside(self, path, text, held=""):
        """Keep *text*, once in *path*, if a line of it is not in *held* or a commit."""
        if _lost(path, text, held):
            kept = os.path.join(self.found, _digest(text))
            atomic_write.write_atomic(kept, os.fsencode(text), mode=0o600)
            told = "refresh: %s may have lost text you wrote, and a gate may still "
            print((told + "pass; copy it back from %s") % (path, kept))

    def recover(self):
        """Forget a killed run's build. The tree may have moved on since, so nothing is
        written there: of each file that differs from the save, both texts are kept."""
        saved = _load(self.saved, "texts")
        if not saved and os.path.lexists(self.saved):
            raise OSError("%s cannot be read; move it away" % self.saved)
        self.cut = saved.get("outputs", [])
        now = _texts(self.cut)
        for path in _changed(saved.get("texts", {}), now):
            self.aside(path, saved["texts"].get(path, ""))
            self.aside(path, now.get(path, ""))
            self.state["built"][path] = now.get(path, "")  # kept, so it may be dropped
        if saved:
            self.keep()
            os.unlink(self.saved)

    def undo(self, before, modes, outputs, wrote):
        """Put *before* back and return the paths that changed. Only *wrote* is surely
        the builder's own text, so any other is kept aside."""
        now = _texts(outputs)
        undone = _changed(before, now)
        for path in undone:
            full, old = os.path.join(ROOT, path), before.get(path)
            if now.get(path) != wrote.get(path):
                self.aside(path, now.get(path, ""), old or "")
            if old is None:
                os.unlink(full)
            else:
                atomic_write.write_atomic(full, os.fsencode(old), mode=modes[path])
        os.unlink(self.saved)
        return undone

    def build(self, name, entry, stamped):
        """Run one builder and return the paths it changed: all it wrote is accepted, or
        every output is put back and `stuck` says why. The documents in *stamped*, which
        a `_STDOUT` entry's check named, only lose a date, so they are never put back."""
        alone = entry["outputs"] == _STDOUT
        outputs = stamped if alone else entry["outputs"]
        judged, built = "check" in entry and not alone, self.state["built"]
        earlier = self.state["earlier"]
        try:
            before = _texts(outputs)
            for link in git_tree.through_symlink(ROOT, _paths(outputs)):
                raise OSError("%s is a link or under one; name the real file" % link)
            modes = {p: os.stat(os.path.join(ROOT, p)).st_mode & 0o7777 for p in before}
            saved = json.dumps({"outputs": outputs, "texts": before})
            if not alone:
                atomic_write.write_atomic(self.saved, saved, mode=0o600)
        except OSError as exc:  # noqa: DROP001 -- kept in `stuck` as the reason main prints
            self.stuck[name] = "not rebuilt, its files cannot be saved first: %s" % exc
            return []
        faults, wrote = ["the run was stopped"], {}
        try:
            # The builder holds the lock too, so the next run waits for a killed one's.
            status, _out, err = _run(entry["build"], self.limit, [self.lock])
            found = [err.strip() or "its builder exited %d" % status] if status else []
            after = _texts(outputs)
            for path, text in before.items() if judged else ():
                known = [texts.get(path, "") for texts in (after, built, earlier)]
                lost = _lost(path, text, *known)
                if lost:
                    named = "".join(
                        "\n    `%s`" % _shown(line) for line in lost[:_NAMED]
                    )
                    if len(lost) > _NAMED:
                        named += "\n    and %d more" % (len(lost) - _NAMED)
                    told = "a rebuild of %s would drop %d line(s) that no commit or earlier build holds:"
                    told += "%s\n  move them to its source, or delete them from the "
                    told += "file and `git add` it"
                    found.append(told % (path, len(lost), named))
            if judged and not status:
                # Only a passing check proves that nobody else wrote there meanwhile.
                failed = _run(entry["check"], self.limit)[0]
                wrote = {} if failed else after
                found += ["its check still fails after its builder ran"] * bool(failed)
            self.held, faults = True, found
        finally:
            self.held = True
            try:
                if faults:
                    self.stuck[name] = "; ".join(faults)
                    undone = [] if alone else self.undo(before, modes, outputs, wrote)
                    self.stuck[name] += "; put back " * bool(undone) + ", ".join(undone)
            finally:
                changed = _changed(before, _texts(outputs))
                self.rebuilt.update(changed if "check" in entry else ())
        if not (faults or alone):
            # With no check, only the last build's own bytes are surely no person's.
            for path, text in before.items() if not judged else ():
                if built.get(path) not in (text, _digest(text)):
                    self.aside(path, text, after.get(path, ""))
            # Only a line this build brought is surely a builder's: a check passes over
            # the ones a builder keeps, and a killed run's text may hold a person's.
            for path, text in wrote.items():
                old = set(before.get(path, "").split("\n"))
                new = [line for line in text.split("\n") if line not in old]
                held = dict.fromkeys(new + earlier.get(path, "").split("\n"))
                earlier[path] = "\n".join([*held][:_EARLIER])
            built.update(wrote if judged else {p: _digest(after[p]) for p in after})
            self.keep()
            os.unlink(self.saved)
        self.held = False
        if self.stopped:
            raise KeyboardInterrupt
        return changed

    def committed(self, entries, key, judge_only, pool):
        """Rebuild the stale committed files, a round at a time until one finds nothing.
        One rebuild can make another file stale (a new table, then its guide's
        `updated:`), once per entry at most: past that, builders undo each other."""
        turns = []
        for _ in range(len(entries) + 1):
            now, names = key(), [name for name in entries if name not in self.stuck]
            texts = [_texts(entries[name]["outputs"]) for name in names]
            ran = pool.map(lambda name: _run(entries[name]["check"], self.limit), names)
            done = len(turns)
            for name, text, (status, out, err) in zip(names, texts, ran, strict=True):
                why = err.strip() or "its check exited %d" % status
                if status == ExitCode.FAILED and not judge_only:
                    if self.build(name, entries[name], out.splitlines()):
                        turns.append(name)
                    else:
                        self.stuck.setdefault(name, why)
                elif status:
                    self.stuck[name] = why
                elif name not in self.own:
                    # Keel's checks judge every line its builders do not keep, so a file
                    # built by hand is a build. A project's check may judge a part.
                    self.state["built"].update(text)
            if len(turns) == done:
                return "" if self.stuck else now
        for name in {name for name in turns if turns.count(name) > 1}:
            self.stuck[name] = "stale after every round: builders undo each other"
        return ""

    def ignored(self, entries, now):
        """Rebuild the git-ignored files that exist, if anything changed since then."""
        here = [*filter(_texts, [e["outputs"] for e in entries.values()]), self.cut]
        entries = {n: e for n, e in entries.items() if e["outputs"] in here}

        def stats():
            paths = [p for e in entries.values() for p in _texts(e["outputs"])]
            found = map(os.stat, [os.path.join(ROOT, path) for path in paths])
            return [now, [[one.st_size, one.st_mtime_ns] for one in found]]

        if self.state.get("ignored") == stats():
            return
        for name, entry in entries.items():
            for path in git_tree.tracked_at_or_under(ROOT, entry["outputs"]):
                self.stuck[name] = "git tracks %s: it needs a `check`" % path
            if name not in self.stuck and self.build(name, entry, ()):
                self.quiet.append(name)
        self.state["ignored"] = None if self.stuck else stats()


def _refresh(before, run):
    """Rebuild what is stale and record it in *run*."""
    manifest = config_loader.read(ROOT)
    rows = config_loader.rows(*_KEYS)
    found = config_loader.resolve(manifest, rows, config_loader.CONFIG_FILE)
    run.own, run.limit, names, *paths = [found[key] for key in _KEYS]
    entries = {**_built_in(*paths), **run.own}
    committed = {n: e for n, e in entries.items() if "check" in e}
    ignored = {n: e for n, e in entries.items() if n not in committed}
    unattended = any(config_loader.env(name, root=ROOT) for name in names)
    # A build also reads the installed packages and the date.
    today = run_date.today(policy=run_date.policy(manifest), root=ROOT)
    packages = os.stat(sysconfig.get_path("purelib")).st_mtime_ns

    def key():
        tree = git_tree.snapshot_digest(git_tree.tree_snapshot(ROOT))
        return "%s %s %s" % (tree, packages, today)

    path = git_tree.read_only_git(ROOT, "rev-parse", "--git-path", "keel-refresh.json")
    run.path = os.path.join(ROOT, path.strip())
    run.saved = run.path[:-5] + "-saved.json"
    shared = git_tree.read_only_git(ROOT, "rev-parse", "--git-common-dir").strip()
    run.found = os.path.join(ROOT, shared, "keel-refresh-found")  # outlives a worktree
    # One run at a time: a second waits, then finds nothing left to do.
    run.lock = os.open(os.path.dirname(run.path), os.O_RDONLY)
    try:
        try:
            unlocked = atomic_write.lock_folder(run.lock, wait=False)
        except BlockingIOError:
            sys.stderr.write("refresh: waiting for another run to end\n")
            unlocked = atomic_write.lock_folder(run.lock, wait=True)
        sys.stderr.write("refresh: %s\n" % unlocked if unlocked else "")
        run.state = _load(run.path, "built") or {"built": {}}
        run.state["earlier"] = _load(run.path, "earlier").get("earlier", {})
        run.recover()
        owner = resource_limits.shutdown_owner("refresh", run.stop)
        with ThreadPoolExecutor(len(entries) + 1) as pool, owner:
            # A gate judges keel's own files next, and nothing else judges a project's.
            if unattended and before == "gate":
                mine = {n: e for n, e in committed.items() if n in run.own}
                run.committed(mine, key, unattended, pool)
            elif before == "commit" or run.state.get("committed") != key():
                run.state["committed"] = run.committed(committed, key, unattended, pool)
            if before != "commit":
                run.ignored(ignored, key())
        run.keep()
    finally:
        os.close(run.lock)


@child_env_errors
def main(argv=None):
    """Rebuild each derived file whose source changed, and name it."""
    ap = argparse.ArgumentParser(description=main.__doc__)
    told = "gate: exit 0 on what the gate judges next; commit: exit 1 on any rebuild"
    ap.add_argument("--before", choices=("gate", "commit"), help=told)
    before = ap.parse_args(argv).before
    if before == "gate" and check_python_version.fault(ROOT):
        return ExitCode.OK  # the gate's own floor check says it
    run = _Run()
    if isinstance(sys.stdout, io.TextIOWrapper):  # a file name need not be UTF-8
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        _refresh(before, run)
    except KeyboardInterrupt:
        return report(ExitCode.INTERRUPTED, "refresh", "a signal", "run it again")
    except _FAULTS as exc:
        if before == "gate" and (not run.own or isinstance(exc, git_tree.NoGitError)):
            print("refresh: stopped (%s)" % exc)
            return ExitCode.OK
        what, then = "refresh: cannot tell what is stale", "correct it, then run again"
        config = isinstance(exc, config_loader.ConfigError)
        if config and not config_loader.is_conflict(exc):
            return report(ExitCode.CONFIG, what, str(exc), then)
        return report(ExitCode.USAGE, what, str(exc), then)
    finally:  # however it ended, what it changed and what is still stale
        for path in sorted(run.rebuilt):
            done = "rebuilt" if os.path.lexists(os.path.join(ROOT, path)) else "removed"
            print("refresh: %s %s; it goes in your commit" % (done, path))
        if run.quiet:
            print("refresh: rebuilt %s (ignored by git)" % " and ".join(run.quiet))
        for name in sorted(run.stuck):
            sys.stderr.write("refresh: %s: %s\n" % (name, run.stuck[name].strip()))
    stuck, rebuilt = sorted(run.stuck), sorted(run.rebuilt)
    if before == "gate":
        stuck, rebuilt = [name for name in stuck if name in run.own], []
    if not (stuck or (rebuilt and before)):
        return ExitCode.OK
    what, then = "refresh: a derived file is stale", "do what its line above says"
    if not stuck:
        what = "refresh: the commit stopped, so you see what it rebuilt"
        then = "`git add` them and commit again; a part-staged source may need it again"
    return report(ExitCode.FAILED, what, ", ".join(stuck or rebuilt), then)


if __name__ == "__main__":
    finish(main())
