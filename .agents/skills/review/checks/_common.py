"""What every review check shares: the input contract, the node's two output files, the verdict file and the exit
table. Standard library only; runs on python 3.6 and later. A check reads only the files named on its command line and
calls no git. The review checks need no project setting, so the settings file is accepted (the launcher passes the
same arguments to every playbook's checks) and not read."""
import argparse
import json
import os
import sys
import traceback

PASS, FINDINGS, USAGE, CONFIG, INPUT, EMPTY, BUG = range(7)
NAMES = ["PASS", "FINDINGS", "USAGE", "CONFIG", "INPUT", "EMPTY", "BUG"]
SCHEMA = "playbook-check/1"
HERE = os.path.dirname(os.path.abspath(__file__))
FINDINGS_FILE, READS_FILE = "findings.json", "reads.json"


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
        raise Refusal(INPUT, "%s %s cannot be read as JSON (%s). Pass the file the launcher wrote, or the review "
                             "node's own output." % (what, path, e))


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


def node_output(args, name):
    """The review node's own file `name` (findings.json or reads.json) in the HEAD export: a JSON object."""
    data = read_json(os.path.join(args.head, name), "the review's %s" % name)
    if not isinstance(data, dict):
        raise Refusal(INPUT, "%s in %s is not a JSON object. Write it as the review playbook's kernel/INDEX.md shows."
                      % (name, args.head))
    return data


def finding_list(data):
    """The `findings` list of findings.json, every entry an object; anything else is INPUT, never a pass."""
    items = data.get("findings")
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise Refusal(INPUT, "findings.json has no `findings` list of objects. Write an empty list for a review "
                             "that found nothing; a missing key is not the same as none.")
    return items


def text(value):
    """A cell's text, stripped; anything that is not a string reads as empty (unknown is not a value)."""
    return value.strip() if isinstance(value, str) else ""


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
