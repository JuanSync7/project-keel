#!/usr/bin/env python3
"""RV-04 family: the reviewer is never the author's model family (the owner's rule: Codex reviews Claude's work and
Claude reviews Codex's; R-AGT-26 asks for an independent judge). findings.json states `author_family` and
`reviewer_family`; each must be a known family from config (an unknown name is not "different"), compared lower case,
and the two must differ. The check judges what the review states: it cannot see which model ran, so the two fields are the reviewer's own statement until the launcher fills them from the ledger's run records (`family.py`, planned: `kernel/INDEX.md`). A pass here says the labels differ, not that the models did.

Reads the review node's findings.json in --head. Needs no setting.
Usage: rv04_family.py --head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR
"""
import sys

import _common as C

CHECK = "RV-04"


def judge(args):
    cfg = C.defaults()
    data = C.node_output(args, C.FINDINGS_FILE)
    found, seen = [], []
    for key in ("author_family", "reviewer_family"):
        value = C.text(data.get(key)).lower()
        if not value:
            found.append({"id": "RV04-FAMILY-MISSING", "message": "%s is absent or empty; state it" % key})
        elif value not in cfg["model_families"]:
            found.append({"id": "RV04-FAMILY-UNKNOWN", "message": "%s is %r, not one of %s; an unknown family is not "
                          "a different one" % (key, data.get(key), ", ".join(cfg["model_families"]))})
        else:
            seen.append(value)
    if len(seen) == 2 and seen[0] == seen[1]:
        found.append({"id": "RV04-SAME-FAMILY", "message": "author and reviewer are both %s; hand the review to "
                      "the other family" % seen[0]})
    return 1, found


if __name__ == "__main__":
    sys.exit(C.run(CHECK, judge, sys.argv[1:]))
