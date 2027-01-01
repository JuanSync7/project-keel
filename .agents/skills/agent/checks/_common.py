"""What the agent checks share: the input contract, the hand-over reader, the verdict file and the exit table.
Standard library only; runs on python 3.6 and later. A check reads only the files named on its command line and
calls no git. The agent checks need no project setting, so the settings file is accepted (the launcher passes the
same arguments to every playbook's checks) and not read."""
import argparse
import fnmatch
import json
import os
import posixpath
import sys
import traceback

PASS, FINDINGS, USAGE, CONFIG, INPUT, EMPTY, BUG = range(7)
NAMES = ["PASS", "FINDINGS", "USAGE", "CONFIG", "INPUT", "EMPTY", "BUG"]
SCHEMA = "playbook-check/1"
HERE = os.path.dirname(os.path.abspath(__file__))
STATUSES = ("A", "M", "D", "R", "C", "T")


class Refusal(Exception):
    """The check cannot judge: `code` is CONFIG or INPUT, the message says what, which input and what to do."""

    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code


def arguments(argv, prog):
    p = argparse.ArgumentParser(prog=prog)  # a missing or unknown option exits 2 (USAGE) from argparse itself
    for name in ("head", "base-tree", "diff", "commits", "refs", "settings", "out"):
        p.add_argument("--" + name, required=True)
    return p.parse_args(argv)


def read_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise Refusal(INPUT, "%s %s cannot be read as JSON (%s). Pass the file the launcher wrote, or the node's "
                             "own output." % (what, path, e))


def defaults():
    return read_json(os.path.join(HERE, "config.json"), "the checks' config")


def registry(config):
    """-> the `checks` map of config.json. A map that is absent or empty, or an entry with no script or no applies_when,
    is CONFIG before any check starts: a run over zero checks would pass having judged nothing."""
    checks = config.get("checks") if isinstance(config, dict) else None
    if not isinstance(checks, dict) or not checks:
        raise Refusal(CONFIG, "config.json has no checks to run; a pass over zero checks is a failure. Fix the file.")
    for cid in sorted(checks):
        entry = checks[cid]
        if not isinstance(entry, dict) or not isinstance(entry.get("script"), str) or not entry["script"] \
                or "applies_when" not in entry:
            raise Refusal(CONFIG, "config.json check %s has no `script` file name or no `applies_when`. Fix the file." % cid)
    return checks


def glob_lists(cfg, keys):
    """The config's glob lists `keys`, each checked before any entry is judged: a key that is missing, not a list,
    empty or holding a non-string is CONFIG, so a check never passes because its own config judged nothing."""
    for key in keys:
        value = cfg.get(key)
        if not isinstance(value, list) or not value or not all(isinstance(g, str) and g for g in value):
            raise Refusal(CONFIG, "the checks' config key %r must be a non-empty list of glob strings, and is %r. "
                                  "Restore it in checks/config.json." % (key, value))
    return [cfg[k] for k in keys]


def text(value):
    """A cell's text, stripped; anything that is not a string reads as empty (unknown is not a value)."""
    return value.strip() if isinstance(value, str) else ""


def json_object(path, what):
    data = read_json(path, what)
    if not isinstance(data, dict):
        raise Refusal(INPUT, "%s %s is not a JSON object. Write it as the agent playbook's kernel/INDEX.md shows."
                      % (what, path))
    return data


def node_path(args, rel, what):
    """The path of the node's own file `rel` in the HEAD export. `rel` stays inside the export: an absolute path, a
    `..` or any symlink component (the file's or one of its folders') is INPUT, so a hand-over cannot point a check
    at a file outside the tree it judges. A file that is simply absent is returned as a path for the caller."""
    parts = rel.replace("\\", "/").split("/") if isinstance(rel, str) else [""]
    if not rel or os.path.isabs(rel) or ".." in parts:
        raise Refusal(INPUT, "%s path %r is empty, absolute or leaves the export. Name a path inside the node's "
                             "folder, such as work/gate_run.json." % (what, rel))
    current = args.head
    for part in [p for p in parts if p not in ("", ".")]:
        current = os.path.join(current, part)
        if os.path.islink(current):
            raise Refusal(INPUT, "%s path %r goes through a symlink (%s). The export holds real files only; a link "
                                 "can point outside the tree under judgement." % (what, rel, part))
    real_root = os.path.realpath(args.head)
    if not (os.path.realpath(current) + os.sep).startswith(real_root + os.sep):
        raise Refusal(INPUT, "%s path %r resolves outside the export." % (what, rel))
    return current


def clean_path(path):
    """A diff path as the checks compare it: slashes forward, `./` and doubled slashes gone. One that is absolute or
    climbs out of the node folder is not a path in the node, and the caller refuses it."""
    norm = posixpath.normpath(path.replace("\\", "/"))
    if norm.startswith("/") or norm == ".." or norm.startswith("../"):
        return None
    return norm


def matches(path, globs):
    return any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch(os.path.basename(path), g) for g in globs)


def diff_entries(args):
    """-> [(status, path, old path or None)] from diff.json, paths cleaned. A renamed (R) or copied (C) entry must give `old_path`
    too, since a rename is a removal of the old path; a malformed entry is INPUT, never skipped."""
    files = json_object(args.diff, "the diff file").get("files")
    if not isinstance(files, list):
        raise Refusal(INPUT, "the diff file has no `files` list. Pass the diff.json the launcher wrote.")
    out = []
    for entry in files:
        entry = entry if isinstance(entry, dict) else {}
        status, path, old = entry.get("status", ""), entry.get("path", ""), entry.get("old_path")
        cleaned = clean_path(path) if isinstance(path, str) and path else None
        old_cleaned = clean_path(old) if isinstance(old, str) and old else None
        if status not in STATUSES or cleaned is None or (status in ("R", "C") and old_cleaned is None) or \
                (old is not None and old_cleaned is None):
            raise Refusal(INPUT, "diff entry %r has no valid status (A, M, D, R, C, T) and node-relative path, or a "
                                 "rename with no old_path." % (entry,))
        out.append((status, cleaned, old_cleaned))
    return out


def write_verdict(out, check, passed, items, findings):
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, check + ".json"), "w", encoding="utf-8") as f:
        json.dump({"schema": SCHEMA, "check": check, "passed": passed, "items": items, "findings": findings}, f,
                  indent=1, sort_keys=True)
        f.write("\n")


def run(check, judge, argv):
    """Run `judge(args) -> (items judged, findings)` and return the exit code. A failing verdict is written first
    (R-AGT-31), so a check that dies leaves no passing one behind."""
    args = arguments(argv, check)
    code, message = BUG, "the check stopped before it finished"
    try:
        write_verdict(args.out, check, False, 0, [{"id": "NOT-RUN", "message": message}])
        items, findings = judge(args)
        code = FINDINGS if findings else (EMPTY if items == 0 else PASS)
        if code == EMPTY:
            findings = [{"id": "EMPTY", "message": "the check applies and judged zero items"}]
        write_verdict(args.out, check, code == PASS, items, findings)
        message = "%d item(s), %d finding(s)" % (items, len(findings))
    except Refusal as e:
        code, message = e.code, str(e)
        write_verdict(args.out, check, False, 0, [{"id": NAMES[code], "message": message}])
    except Exception:
        traceback.print_exc()
        code, message = BUG, "unexpected error: this is a bug in the check; the traceback is above"
    sys.stderr.write("%s: exit %d %s: %s\n" % (check, code, NAMES[code], message))
    return code
