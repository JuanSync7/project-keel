#!/usr/bin/env python3
"""CK-01 tests-pass: a hand-over that says the gate is green is backed by the gate's own run record (R-AGT-30,
R-CODE-38, R-CODE-59). The result is read from the record the harness wrote (`gate-run/1`: the command, its real exit
code, how many tests it collected, the tree it ran in), never from the hand-over's own words.

The hand-over (work/handover.json in --head) claims it with `gate: {"claim": "green", "record": "<path>"}`. Only a
hand-over whose status claims the work is finished (config done_statuses) is judged; a BLOCKED or NEEDS_CONTEXT one
has nothing to prove, and the check is EMPTY. The record names the tree it ran in (`tree`); --refs gives the tree under
test as `head_tree`, and a record of another tree says nothing about this one.

Findings:
  CK01-NO-GATE     the status says finished and the hand-over makes no gate claim
  CK01-NO-RECORD   a claim whose record is not named or is not in the export
  CK01-EXIT        the record's exit code is not 0
  CK01-ZERO-TESTS  the run collected no test: a pass over nothing
  CK01-ZERO-PASSED the run collected tests and none passed (all skipped): at least one must have run and passed
  CK01-WRONG-TREE  the record ran in another tree than the one under test
  CK01-RECORD-IN-DIFF the record's own path (cleaned) is the `path` or `old_path` of any diff entry, with any status: a
                   record the node's change touched is the node's words, not the harness's. Exact path match only (a
                   folder that is renamed or added around it is not looked for). The hand-over is the node's by design
                   and is not checked. The real fix is a record the harness writes outside the export; until then this
                   closes the cheap forgery of committing a record
Needs no setting. Usage: ck01_tests_pass.py --head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR
"""
import os
import sys

import _common as C

CHECK = "CK-01"


def integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def judge(args):
    cfg = C.defaults()
    handover = C.json_object(C.node_path(args, cfg["handover_file"], "the hand-over file"), "the hand-over file")
    if handover.get("status") not in cfg["done_statuses"]:
        return 0, []
    gate = handover.get("gate")
    if not isinstance(gate, dict) or "claim" not in gate:
        return 1, [{"id": "CK01-NO-GATE", "message": "status %s says the work is finished and the hand-over has no "
                    "gate claim; run the repo's gate and name its record" % handover["status"]}]
    if gate["claim"] not in cfg["gate_claims"]:
        raise C.Refusal(C.INPUT, "gate.claim %r is not one of %s. Write the claim the way the hand-over template "
                        "shows." % (gate["claim"], ", ".join(cfg["gate_claims"])))
    rel = gate.get("record")
    if not C.text(rel):
        return 1, [{"id": "CK01-NO-RECORD", "message": "the gate claim names no record. Name the run record the "
                    "harness wrote, not a description of it"}]
    path = C.node_path(args, rel, "the gate run record")
    if not os.path.isfile(path):
        return 1, [{"id": "CK01-NO-RECORD", "message": "the record %s is not in the export" % rel}]
    record = C.json_object(path, "the gate run record")
    if record.get("schema") != cfg["record_schema"]:
        raise C.Refusal(C.INPUT, "the record's schema is %r, not %s." % (record.get("schema"), cfg["record_schema"]))
    for key in ["exit_code"] + cfg["record_counts"]:
        if not integer(record.get(key)):
            raise C.Refusal(C.INPUT, "the record's %s is %r, not an integer. A missing number is not zero."
                            % (key, record.get(key)))
    if not 0 <= record["passed"] <= record["collected"]:
        raise C.Refusal(C.INPUT, "the record's passed (%d) is not between 0 and collected (%d)."
                        % (record["passed"], record["collected"]))
    for key in ("command", "tree"):
        if not C.text(record.get(key)):
            raise C.Refusal(C.INPUT, "the record's %s is absent or empty." % key)
    under_test = C.text(C.json_object(args.refs, "the refs file").get("head_tree"))
    if not under_test:
        raise C.Refusal(C.INPUT, "the refs file has no head_tree, so the record cannot be tied to the tree under test.")
    touched = {p for _, path, old in C.diff_entries(args) for p in (path, old) if p}
    found = []
    if C.clean_path(rel) in touched:
        found.append({"id": "CK01-RECORD-IN-DIFF", "message": "the record %s is part of the node's own change, so the "
                      "node could have written it; the gate record must come from the harness, not the diff" % rel})
    if record["exit_code"] != 0:
        found.append({"id": "CK01-EXIT", "message": "the gate command %r exited %d, not 0" %
                      (record["command"], record["exit_code"])})
    if record["collected"] < 1:
        found.append({"id": "CK01-ZERO-TESTS", "message": "the gate collected %d test(s); a pass over nothing is a "
                      "failure" % record["collected"]})
    elif record["passed"] < 1:
        found.append({"id": "CK01-ZERO-PASSED", "message": "the gate collected %d test(s) and none passed (skipped "
                      "tests prove nothing); at least one must run and pass" % record["collected"]})
    if record["tree"] != under_test:
        found.append({"id": "CK01-WRONG-TREE", "message": "the record ran in tree %s, the tree under test is %s"
                      % (record["tree"], under_test)})
    return 1, found


if __name__ == "__main__":
    sys.exit(C.run(CHECK, judge, sys.argv[1:]))
