#!/usr/bin/env python3
"""RV-02 stop-evidence: a finding without evidence is an opinion. Every STOP names which STOP test it meets
(broke-working: a check that passes before the change and fails after it; promise-false: the line of the promise that
is now untrue) and shows it in `evidence`; every other finding and the verdict cite evidence too (R-AGT-46, R-AGT-12).

Reads the review node's findings.json in --head. The verdict counts as one item, so a review that found nothing is
still judged. A rank this check does not know is RV-01's finding, so it is read as a non-STOP here. Needs no setting.
Usage: rv02_stop_evidence.py --head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR
"""
import sys

import _common as C

CHECK = "RV-02"


def judge(args):
    cfg = C.defaults()
    data = C.node_output(args, C.FINDINGS_FILE)
    entries = C.finding_list(data)
    found = []

    def flag(fid, which, why):
        found.append({"id": fid, "finding": which, "message": why})

    for n, entry in enumerate(entries):
        which = C.text(entry.get("id")) or "#%d" % (n + 1)
        stop = entry.get("rank") == "STOP"
        if stop and entry.get("stop_test") not in cfg["stop_tests"]:
            flag("RV02-STOP-TEST", which, "STOP finding %s names no STOP test (%r); give one of %s"
                 % (which, entry.get("stop_test"), ", ".join(cfg["stop_tests"])))
        if not C.text(entry.get("evidence")):
            if stop:
                flag("RV02-STOP-EVIDENCE", which, "STOP finding %s shows no evidence: quote the failing check or the "
                     "line of the promise that is now false" % which)
            else:
                flag("RV02-EVIDENCE", which, "finding %s cites no evidence (a file and line, a test id or a command "
                     "output)" % which)
    if not C.text(data.get("verdict_evidence")):
        flag("RV02-VERDICT-EVIDENCE", "verdict", "the verdict cites no evidence; say which STOP or which reads and "
             "check runs support it")
    return len(entries) + 1, found


if __name__ == "__main__":
    sys.exit(C.run(CHECK, judge, sys.argv[1:]))
