#!/usr/bin/env python3
"""RV-03 reads: a review that read nothing approves nothing. reads.json lists what the reviewer read; `items_read` must
equal the length of `items`, and every item names a `ref`. Zero items read is EMPTY (exit 5), never a pass: a clean
review is a review that read the change and found nothing, not one that looked at nothing.

Reads the review node's reads.json in --head. Needs no setting.
Usage: rv03_reads.py --head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR
"""
import sys

import _common as C

CHECK = "RV-03"


def judge(args):
    data = C.node_output(args, C.READS_FILE)
    items = data.get("items")
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise C.Refusal(C.INPUT, "reads.json has no `items` list of objects. Write an empty list for a review that "
                                 "read nothing; the check will then report it as EMPTY.")
    found = []
    claimed = data.get("items_read")
    if isinstance(claimed, bool) or not isinstance(claimed, int) or claimed != len(items):
        found.append({"id": "RV03-COUNT", "message": "items_read is %r but reads.json lists %d item(s); the count is "
                      "an integer and equals the list" % (claimed, len(items))})
    for n, item in enumerate(items):
        if not C.text(item.get("ref")):
            found.append({"id": "RV03-REF", "message": "read item #%d names no ref; give the file, test id or "
                          "command output that was read" % (n + 1)})
    return len(items), found


if __name__ == "__main__":
    sys.exit(C.run(CHECK, judge, sys.argv[1:]))
