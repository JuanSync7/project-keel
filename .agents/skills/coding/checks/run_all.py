#!/usr/bin/env python3
"""Run every check in config.json with the same inputs. `--local` is your own loop, never the verdict: the ledger
runs the checks itself at the node's run. A check whose `applies_when` is false for the diff is NOT_APPLICABLE and is
skipped (an outcome, not an exit code). Exit 0 only when every check that applies exits 0; otherwise the highest exit.
When no check applies the runner judged nothing, and exits 5 (EMPTY).
Usage: run_all.py [--local] --head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR
"""
import os
import subprocess
import sys

import _common as C


def main(argv):
    rest = [a for a in argv if a != "--local"]
    if len(rest) == len(argv):
        sys.stderr.write("run_all: refusing without --local; the verdict is the ledger's run, not this one.\n")
        return C.USAGE
    try:
        cfg = C.defaults()
        args = C.arguments(rest, "run_all")
        files = C.diff_entries(args)
    except C.Refusal as e:
        sys.stderr.write("%s\n" % e)
        return e.code
    try:  # every rule is read before any check runs, so a bad config stops the loop before it has run anything
        applicable = {cid: C.applies(cfg["checks"][cid].get("applies_when"), files, cfg) for cid in cfg["checks"]}
    except C.Refusal as e:
        sys.stderr.write("%s\n" % e)
        return e.code
    worst, ran = C.PASS, 0
    for cid in sorted(cfg["checks"]):
        if not applicable[cid]:
            sys.stderr.write("%s -> NOT_APPLICABLE (applies_when: %s)\n" % (cid, cfg["checks"][cid]["applies_when"]))
            continue
        ran += 1
        code = subprocess.run([sys.executable, "-B", os.path.join(C.HERE, cfg["checks"][cid]["script"])] + rest).returncode
        sys.stderr.write("%s -> %d %s\n" % (cid, code, C.NAMES[code] if 0 <= code < len(C.NAMES) else "?"))
        if not 0 <= code < len(C.NAMES):  # killed by a signal (negative) or an exit outside the table: a failure
            code = C.BUG
        worst = max(worst, code)
    if not ran:
        sys.stderr.write("run_all: no check applies to this diff, so nothing was judged.\n")
        return C.EMPTY
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
