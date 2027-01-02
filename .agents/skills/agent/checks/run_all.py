#!/usr/bin/env python3
"""Run every check in config.json with the same inputs. `--local` is your own loop, never the verdict: the ledger
runs the checks itself at the node's run. Exit 0 only when every check exits 0; otherwise the highest exit seen.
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
        checks = C.registry(C.defaults())
    except C.Refusal as e:
        sys.stderr.write("%s\n" % e)
        return e.code
    worst = C.PASS
    for cid in sorted(checks):
        script = os.path.join(C.HERE, checks[cid]["script"])
        code = subprocess.run([sys.executable, "-B", script] + rest).returncode
        sys.stderr.write("%s -> %d %s\n" % (cid, code, C.NAMES[code] if 0 <= code < len(C.NAMES) else "?"))
        if not 0 <= code < len(C.NAMES):  # killed by a signal (negative) or an exit outside the table: a failure
            code = C.BUG
        worst = max(worst, code)
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
