"""
title: Suite shards — run one share of keel's whole suite, then prove the shares were all of it
summary: `run 2/5 OUT` runs the second of five shares of the suite and records the cases that finished. `judge DIR` fails unless the records together hold every collected case exactly once. Keel's own CI uses both; a project runs `make test`.

A share is a list of units dealt out in turn. A unit is a whole test module, because its
cases share caches, except in config/project.json `tests.ship_set` and `_BY_CASE`, where
one case can take minutes: there it is the cases that share module fixtures, or one case
when more than _TOGETHER share them. pytest's arguments are fixed and PYTEST_ADDOPTS is held to the
full gate's list, so every share collects what `make test` collects.

The proof is a digest: each share hashes every id it collected before it dropped the
others' cases, and the judge hashes the ids that finished in all shares together. A
lost, repeated or crashed case, a missing share, or shares that disagree changes one.
"""

import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader
from exit_codes import ExitCode, finish, passthrough, report

import selection_guard

_USAGE = "suite_shards.py run SHARE/OF OUT.json | judge DIR"
_TOGETHER = 25
_SWEEP = "tests/integration/test_make_target_effects.py"
# Modules outside `tests.ship_set` that take a quarter of an hour or more and share no
# fixture, so dealing out their cases costs nothing.
_BY_CASE = (_SWEEP, "tests/integration/test_check_structure_manifest_refusal.py")
# The longest case in the suite: every unit test in one process. Started last, it
# alone would set a share's time.
_FIRST = _SWEEP + "::test_every_local_target_leaves_the_tree_as_it_found_it[unit]"
_seen: dict = {}
_done: list = []
_seconds: Counter = Counter()


def digest(nodeids):
    """One hash of a list of ids, whatever their order; a repeat changes it."""
    return hashlib.sha256("\n".join(sorted(nodeids)).encode("utf-8")).hexdigest()


def deal(cases, split, of):
    """The share, 1 to *of*, of each (module, fixtures) in *cases*, in order.
    *split* names the modules dealt out in parts."""
    sizes = Counter(cases)
    share, units = [], {}
    for index, (module, fixtures) in enumerate(cases):
        unit = (module, fixtures) if module in split else (module, None)
        if module in split and (not fixtures or sizes[unit] > _TOGETHER):
            unit = (module, index)
        share.append(units.setdefault(unit, len(units)) % of + 1)
    return share


def split_modules() -> set[str]:
    """The modules dealt out case by case: each has cases that take minutes."""
    key = ("tests", "ship_set")
    rows = config_loader.rows(key)
    read = config_loader.resolve(
        config_loader.read(str(_ROOT)), rows, config_loader.CONFIG_FILE
    )
    return {*_BY_CASE, *read[key]}


def _case(item, root):
    defs = item._fixtureinfo.name2fixturedefs
    wide = [name for name in defs if defs[name][-1].scope in ("class", "module")]
    return item.path.relative_to(root).as_posix(), tuple(sorted(wide))


def pytest_addoption(parser):
    parser.addoption("--suite-share", metavar="SHARE/OF", required=True)


def pytest_collection_modifyitems(config, items):
    """Hash the whole collection, then keep this process's share of it."""
    number, of = map(int, config.getoption("--suite-share").split("/"))
    _seen["whole"] = digest(item.nodeid for item in items)
    shares = deal([_case(i, config.rootpath) for i in items], split_modules(), of)
    kept = [item for item, share in zip(items, shares, strict=True) if share == number]
    kept.sort(key=lambda item: item.nodeid != _FIRST)
    items[:] = kept


def pytest_sessionfinish(session):
    if hasattr(session.config, "workerinput"):
        session.config.workeroutput["suite_whole"] = _seen.get("whole")


def pytest_testnodedown(node, error):
    # A worker that died hands nothing over, and None matches no digest.
    _seen["whole"] = getattr(node, "workeroutput", {}).get("suite_whole")


def pytest_runtest_logreport(report):
    _seconds[report.nodeid.split("::")[0]] += report.duration
    if report.when == "teardown":
        _done.append(report.nodeid)


def run(share, out):
    """Run one share as `make test` runs the suite, and record it in *out*."""
    addopts = os.environ.get("PYTEST_ADDOPTS", "")
    if selection_guard.check_full_gate([], addopts):
        advice = "do what the line above says"
        return report(ExitCode.USAGE, "a share runs unnarrowed", repr(addopts), advice)
    import pytest

    fixed = (
        "-p no:cacheprovider -n auto --dist worksteal --durations 25 -p suite_shards"
    )
    status = pytest.main([*fixed.split(), "--suite-share", share])
    # pytest imported this file again under its module name, and that copy ran.
    import suite_shards as ran

    record = {
        "share": share,
        "whole": ran._seen.get("whole"),
        "done": sorted(ran._done),
        "seconds": {name: round(s) for name, s in sorted(ran._seconds.items())},
    }
    Path(out).write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return passthrough(int(status))


def judge(records):
    """What stops *records* from being the whole suite, or None."""
    shares = sorted(r["share"] for r in records)
    of = len(shares)
    if not of or shares != sorted("%d/%d" % (n + 1, of) for n in range(of)):
        return "the records are of shares %s, not one of each" % shares
    if len({r["whole"] for r in records}) != 1 or not records[0]["whole"]:
        return "the shares did not collect the same suite"
    done = [nodeid for r in records for nodeid in r["done"]]
    if digest(done) != records[0]["whole"]:
        twice = [nodeid for nodeid, n in Counter(done).items() if n > 1]
        return "%d cases finished, %d of them twice, and that is not the suite" % (
            len(done),
            len(twice),
        )
    return None


def main(argv=None):
    """Run a share or judge the records of all of them; see the summary above."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 3 and args[0] == "run":
        return run(*args[1:])
    if len(args) != 2 or args[0] != "judge":
        return report(ExitCode.USAGE, "unknown arguments", " ".join(args), _USAGE)
    paths = sorted(Path(args[1]).glob("*.json"))
    records = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    for r in records:
        slow = sorted(r["seconds"].items(), key=lambda kv: -kv[1])[:8]
        busy = sum(r["seconds"].values())
        line = "share %s: %d cases, %d s of tests, most in %s\n"
        sys.stdout.write(line % (r["share"], len(r["done"]), busy, dict(slow)))
    fault = judge(records)
    if fault:
        return report(ExitCode.FAILED, fault, args[1], "read the logs of the shares")
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
