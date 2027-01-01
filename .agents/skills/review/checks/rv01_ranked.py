#!/usr/bin/env python3
"""RV-01 ranked: every finding carries a rank from STOP, NEXT, NOTE and a severity H, M or L, finding ids are unique,
and the verdict follows the ranks: any STOP makes it FIX, none makes it LAND (R-AGT-46: only STOP fails a review).

Reads the review node's findings.json in --head. The verdict counts as one item, so a review that found nothing is
still judged. Needs no setting.
Usage: rv01_ranked.py --head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR
"""
import sys

import _common as C

CHECK = "RV-01"


def judge(args):
    cfg = C.defaults()
    data = C.node_output(args, C.FINDINGS_FILE)
    entries = C.finding_list(data)
    found = []

    def flag(fid, which, why):
        found.append({"id": fid, "finding": which, "message": why})

    seen, stops = set(), 0
    for n, entry in enumerate(entries):
        which = C.text(entry.get("id")) or "#%d" % (n + 1)
        rank = entry.get("rank")
        if rank is None or C.text(rank) == "":
            flag("RV01-RANK-MISSING", which, "finding %s has no rank; give STOP, NEXT or NOTE" % which)
        elif rank not in cfg["ranks"]:
            flag("RV01-RANK-UNKNOWN", which, "finding %s has rank %r; the ranks are %s, spelled exactly (a severity "
                 "word is not a rank)" % (which, rank, ", ".join(cfg["ranks"])))
        else:
            stops += rank == "STOP"
        if entry.get("severity") not in cfg["severities"]:
            flag("RV01-SEVERITY", which, "finding %s has severity %r; give one of %s (it never decides the rank)"
                 % (which, entry.get("severity"), ", ".join(cfg["severities"])))
        if which in seen:
            flag("RV01-DUP-ID", which, "finding id %s is used twice; ids name one finding each" % which)
        seen.add(which)
    verdict = data.get("verdict")
    if verdict not in cfg["verdicts"]:
        flag("RV01-VERDICT", "verdict", "the verdict is %r; give one of %s" % (verdict, ", ".join(cfg["verdicts"])))
    elif (verdict == "FIX") != (stops > 0):
        flag("RV01-VERDICT-MISMATCH", "verdict", "the verdict is %s with %d STOP finding(s); any STOP makes it FIX and "
             "none makes it LAND" % (verdict, stops))
    return len(entries) + 1, found


if __name__ == "__main__":
    sys.exit(C.run(CHECK, judge, sys.argv[1:]))
