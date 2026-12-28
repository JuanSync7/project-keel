#!/usr/bin/env python3
"""
title: Generic-solution advisor
kind: script
layer: n/a
summary: Read-only advisory for distinctive test expectations hardcoded in src/ logic, including golden tables and parametrized expectations.

It reports how many files it parsed and skipped. Findings never fail it; an empty
test or logic scan exits NOTHING_JUDGED and an unusable config exits CONFIG.
Stdlib only; runs on Python 3.10+.
"""

import argparse
import ast
import io
import json
import os
import re
import sys
import tokenize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import changed_cache  # noqa: E402
import config_loader  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402

# Directories we never descend into.
IGNORE_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "__pycache__",
    "dist",
    "build",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
}

# Trivial strings are never "answer keys" - too common to be a memorized result.
# Compared case-insensitively against value.strip().
_TRIVIAL_STR = {
    "",
    "true",
    "false",
    "null",
    "none",
    "id",
    "name",
    "path",
    "kind",
    "type",
    "title",
    "summary",
    "owner",
    "status",
    "error",
    "ok",
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "head",
    "options",
    "application/json",
    "text/plain",
    "utf-8",
    "localhost",
    "__main__",
    "__name__",
    "/",
    ".",
    "-",
    "_",
}
# Numeric goldens (counts, limits, HTTP codes) are excluded by default; numbers
# are only considered under --strict, and then only when they have >= 4 digits -
# so no explicit small-int allowlist is needed.

_ALLCAPS_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_PRAGMA_RE = re.compile(r"^#\s*generic-ok\b\s*:?\s*(.*)$")
_SPECIAL = set("-_./:")  # a str is already an iterable of its chars
_ASSERT_EQ_FUNCS = {
    "assertEqual",
    "assertEquals",
    "assertDictEqual",
    "assertListEqual",
}
_MOCK_ASSERT_FUNCS = {"assert_called_with", "assert_called_once_with"}

_STR_THRESHOLD = 12
_STR_THRESHOLD_STRICT = 8


def _literal(node):
    """str/int/float value of a literal node, else None."""
    if isinstance(node, ast.Constant):
        v = node.value
        if isinstance(v, bool):  # bools are not answer keys
            return None
        return v if isinstance(v, (str, int, float)) else None
    return None


def is_distinctive(value, strict):
    """True when a value is specific enough to be a plausible memorized answer key."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        if not strict or isinstance(value, float):
            return False
        return len(str(abs(int(value)))) >= 4
    if not isinstance(value, str):
        return False
    s = value.strip()
    if s.lower() in _TRIVIAL_STR:
        return False
    threshold = _STR_THRESHOLD_STRICT if strict else _STR_THRESHOLD
    if len(s) < threshold:
        return False
    # Looks like an identifier / path / sentence, not a plain word.
    if any(ch.isdigit() for ch in s):
        return True
    if any(ch in _SPECIAL for ch in s):
        return True
    return " " in s


def _read(path):
    try:
        # utf-8-sig strips a leading BOM, so BOM-saved files still parse.
        with io.open(path, encoding="utf-8-sig") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):  # noqa: DROP001 -- a file it cannot read is skipped; check_structure and ruff report it
        return None


def _parse(text):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError):  # noqa: DROP001 -- a file that does not parse is ruff's finding; this check judges what parses
        return None


def _rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def _py_files(base):
    out = []
    # The trees the checkout declares left out (changed_cache.left_out_trees),
    # asked once per walk, as check_structure's walk leaves them out.
    left_out = changed_cache.left_out_trees(ROOT).dirs
    if os.path.realpath(base) in left_out:
        return out
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in IGNORE_DIRS
            and not d.startswith(".")
            and os.path.realpath(os.path.join(dirpath, d)) not in left_out
        ]
        # Stays INSIDE the walk loop: hoisting it out would drop the prune above.
        out.extend(os.path.join(dirpath, fn) for fn in filenames if fn.endswith(".py"))
    return out


def _is_data_module(path):
    """A declared data/registry/value-object module - literals there are data, not logic."""
    base = os.path.basename(path)
    if base.endswith(("_data.py", "_models.py")):
        return True
    if base in ("data.py", "conftest.py", "registry.py"):
        return True
    if base == "fixtures.py" or base.endswith("_fixtures.py"):
        return True
    parts = os.path.relpath(path, ROOT).replace(os.sep, "/").split("/")
    return "data" in parts or "fixtures" in parts


def _pragma_lines(text):
    """Map line number -> suppression reason for every `# generic-ok[: reason]` comment.

    Uses tokenize, so a `#` inside a string literal is part of a STRING token,
    never a COMMENT, and so cannot be mistaken for a pragma."""
    out = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                m = _PRAGMA_RE.fullmatch(tok.string.strip())
                if m:
                    out[tok.start[0]] = m.group(1).strip()
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):  # noqa: DROP001 -- every caller passes text ast.parse accepted, and such text tokenizes
        pass
    return out


def _suppressed(node, value, pragma):
    """True if a `# generic-ok` pragma sits anywhere on the literal's line span.

    A multiline string's AST lineno differs by interpreter (3.6 reports the
    closing line, 3.8+ the opening line), and the trailing pragma can only live
    on the closing line — so match the whole span, not a single line."""
    if not pragma:
        return False
    line = getattr(node, "lineno", 0)
    end = getattr(node, "end_lineno", None)
    if end is not None:  # 3.8+: real end line
        lo, hi = line, end
    elif isinstance(value, str):  # 3.6: lineno is the closing line
        lo, hi = line - value.count("\n"), line
    else:
        lo, hi = line, line
    return any(ln in pragma for ln in range(lo, hi + 1))


def _docstring_ids(tree):
    """Node ids of module/class/function docstrings (a leading bare-string Expr)."""
    ids = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not body:
            continue
        if not isinstance(
            node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ):
            continue
        first = body[0]
        if isinstance(first, ast.Expr) and isinstance(_literal(first.value), str):
            ids.add(id(first.value))
    return ids


def _allcaps_value_ids(tree):
    """Node ids of a named scalar literal. A table built under a constant's name,
    by a display or a call, can still be an answer key."""
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        if not any(
            isinstance(t, ast.Name) and _ALLCAPS_RE.fullmatch(t.id) for t in targets
        ):
            continue
        val = getattr(node, "value", None)
        if val is None:
            continue
        # A signed number is a UnaryOp over its literal.
        ids.add(id(getattr(val, "operand", val)))
    return ids


def _add_expected(node, bucket, rel, bindings, seen=frozenset()):
    """Record nested literal leaves, resolving acyclic module-level bindings."""
    v = _literal(node)
    if v is not None:
        bucket.setdefault(v, set()).add("%s:%d" % (rel, getattr(node, "lineno", 0)))
        return
    if isinstance(node, ast.Name):
        if node.id in bindings and node.id not in seen:
            _add_expected(bindings[node.id], bucket, rel, bindings, seen | {node.id})
        return
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        elts = node.elts
    elif isinstance(node, ast.Dict):
        elts = node.values
    else:
        return
    for e in elts:
        _add_expected(e, bucket, rel, bindings, seen)


def _module_bindings(tree):
    """Simple module-level assignments available to expectation expressions."""
    bindings = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                bindings[target.id] = node.value
    return bindings


def _stated_operands(node):
    """The expressions `node` states as expected values: the operands of an
    asserted equality, of assertEqual, or of a mock's called-with check."""
    if isinstance(node, ast.Assert):
        for cmp in ast.walk(node.test):
            if (
                isinstance(cmp, ast.Compare)
                and cmp.ops
                and all(isinstance(op, ast.Eq) for op in cmp.ops)
            ):
                yield cmp.left
                yield from cmp.comparators
    elif isinstance(node, ast.Call):
        attr = getattr(node.func, "attr", None)
        # assertEqual-family signature is (first, second, msg=None): the message
        # is not an expected value.
        if attr in _ASSERT_EQ_FUNCS:
            yield from node.args[:2]
        elif attr in _MOCK_ASSERT_FUNCS:
            yield from node.args
            yield from (kw.value for kw in node.keywords)


def _root_names(node):
    """Names an operand reads its value from. A call's arguments are its inputs,
    so a call contributes none."""
    if isinstance(node, ast.Name):
        yield node.id
        return
    if isinstance(node, (ast.Attribute, ast.Subscript, ast.Starred)):
        children = [node.value]
    elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        children = node.elts
    elif isinstance(node, ast.Dict):
        children = node.values
    else:
        return
    for child in children:
        yield from _root_names(child)


def _resolve(node, bindings):
    """Follow a chain of module-level names to the expression it is bound to."""
    seen = set()
    while isinstance(node, ast.Name) and node.id in bindings and node.id not in seen:
        seen.add(node.id)
        node = bindings[node.id]
    return node


def _elements(node, bindings):
    return getattr(_resolve(node, bindings), "elts", [])


def _read_fields(node):
    """(name, key) for each name an operand reads: the literal subscript taken
    straight from the name, or None when the whole value may be read."""
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
        yield node.value.id, getattr(node.slice, "value", None)
    elif isinstance(node, (ast.Attribute, ast.Subscript, ast.Starred)):
        yield from _read_fields(node.value)
    else:
        for name in _root_names(node):
            yield name, None


def _picked(cell, keys, bindings):
    """The parts of a case *cell* under *keys*, or all of it when one key cannot
    be found in it."""
    node = _resolve(cell, bindings)
    # Beside unpacking or a computed key, what a key or position holds is unknown.
    if isinstance(node, ast.Dict):
        hidden = not all(isinstance(k, ast.Constant) for k in node.keys)
        table = {
            getattr(k, "value", None): node.values[i] for i, k in enumerate(node.keys)
        }
    else:
        elts = getattr(node, "elts", [])
        hidden = any(isinstance(e, ast.Starred) for e in elts)
        table = dict(enumerate(elts))
    if hidden or None in keys or not keys <= set(table):
        return [cell]
    return [value for key, value in table.items() if key in keys]


def _expected_cells(definition, bindings):
    """The parametrize case values bound to a parameter that `definition` (a test
    function or class) compares as an expected value; the rest are inputs."""
    used = {}
    for node in ast.walk(definition):
        for operand in _stated_operands(node):
            for name, key in _read_fields(operand):
                used.setdefault(name, set()).add(key)
    for dec in definition.decorator_list:
        if not isinstance(dec, ast.Call):
            continue
        if getattr(dec.func, "attr", None) != "parametrize":
            continue
        args = {kw.arg: kw.value for kw in dec.keywords}
        if dec.args:
            args["argnames"] = dec.args[0]
        if len(dec.args) > 1:
            args["argvalues"] = dec.args[1]
        argnames = _resolve(args.get("argnames"), bindings)
        text = _literal(argnames)
        if isinstance(text, str):
            names = [n.strip() for n in text.split(",") if n.strip()]
            packed = len(names) > 1
        else:
            names = [_literal(e) for e in getattr(argnames, "elts", [])]
            packed = True
        for case in _elements(args.get("argvalues"), bindings):
            case = _resolve(case, bindings)
            if (
                isinstance(case, ast.Call)
                and getattr(case.func, "attr", None) == "param"
            ):
                cells = case.args
            else:
                cells = _elements(case, bindings) if packed else [case]
            for index, name in enumerate(names[: len(cells)]):
                if name in used:
                    yield from _picked(cells[index], used[name], bindings)


def _parsed_files(base, counts):
    """Yield readable parsed files and count every unusable candidate."""
    counts.update(parsed=0, skipped=0)
    for path in _py_files(base):
        text = _read(path)
        tree = _parse(text) if text is not None else None
        if tree is None:
            counts["skipped"] += 1
            continue
        counts["parsed"] += 1
        yield path, text, tree


def collect_expected(base, *, counts=None):
    """value -> {"testfile:line"} for literals a test asserts as the EXPECTED value.

    Read equality operands, mock call expectations and the parametrized values
    of compared parameters. Membership and identity comparisons do not supply
    expected literals."""
    expected = {}
    for path, _text, tree in _parsed_files(base, {} if counts is None else counts):
        rel = _rel(path)
        bindings = _module_bindings(tree)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                operands = _expected_cells(node, bindings)
            else:
                operands = _stated_operands(node)
            for operand in operands:
                _add_expected(operand, expected, rel, bindings)
    return expected


def collect_src(base, *, counts=None):
    """value -> [(rel, line, suppressed)] for literals in non-data src/ logic, plus
    the locations of any reason-less `# generic-ok` pragmas (an accountability gap)."""
    occ = {}
    empty_pragmas = []
    counts = {} if counts is None else counts
    for path, text, tree in _parsed_files(base, counts):
        if _is_data_module(path):
            counts["parsed"] -= 1
            continue
        rel = _rel(path)
        pragma = _pragma_lines(text)
        for line, reason in pragma.items():
            if reason == "":
                empty_pragmas.append("%s:%d" % (rel, line))
        skip_ids = _docstring_ids(tree)
        skip_ids |= _allcaps_value_ids(tree)
        for node in ast.walk(tree):
            val = _literal(node)
            if val is None:
                continue
            if id(node) in skip_ids:
                continue
            line = getattr(node, "lineno", 0)
            occ.setdefault(val, []).append((rel, line, _suppressed(node, val, pragma)))
    return occ, empty_pragmas


def find(*, strict=False, counts=None):
    """Return (findings, suppressed_count, empty_pragmas).

    A finding is a distinctive value present both as a test's expected value and
    hardcoded (un-suppressed) in non-data src/ logic."""
    counts = {} if counts is None else counts
    counts.update(tests={}, src={})
    expected = collect_expected(os.path.join(ROOT, "tests"), counts=counts["tests"])
    occ, empty_pragmas = collect_src(os.path.join(ROOT, "src"), counts=counts["src"])
    counts["expected"] = len(expected)
    findings = []
    suppressed = 0
    for value in expected:
        if value not in occ or not is_distinctive(value, strict):
            continue
        active = [(r, ln) for (r, ln, supp) in occ[value] if not supp]
        if not active:
            suppressed += 1
            continue
        findings.append(
            {
                "value": value,
                "tests": sorted(expected[value]),
                "src": sorted("%s:%d" % (r, ln) for (r, ln) in active),
            }
        )
    findings.sort(key=lambda f: str(f["value"]))
    return findings, suppressed, empty_pragmas


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Advisory: flag answer-key literals (a value a test asserts as "
        "expected that is also hardcoded in src/ logic). Findings never fail it."
    )
    ap.add_argument("--json", action="store_true", help="emit findings as JSON")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="experimental: lower the string threshold and include 4+ digit "
        "numbers (noisier; not wired into any make target)",
    )
    args = ap.parse_args(argv)
    counts = {}
    try:
        findings, suppressed, empty_pragmas = find(strict=args.strict, counts=counts)
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "generic-solution: refused before any file was scanned",
            str(exc),
            "correct the config file it names, then run `make advise` again",
        )

    coverage = "; ".join(
        "%s: %d parsed, %d skipped"
        % (side, counts[side]["parsed"], counts[side]["skipped"])
        for side in ("src", "tests")
    )
    if any(counts[side]["parsed"] == 0 for side in ("src", "tests")):
        return report(
            ExitCode.NOTHING_JUDGED,
            "generic-solution: no comparison judged; " + coverage,
            ROOT,
            "provide readable Python tests and non-data src files, then rerun",
        )
    print(
        "generic-solution: " + coverage + "; 1 detector",
        file=sys.stderr if args.json else sys.stdout,
    )
    if not counts["expected"]:
        print(
            "generic-solution: the tests yield no expected values, so nothing was compared",
            file=sys.stderr if args.json else sys.stdout,
        )

    if args.json:
        json.dump(findings, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return ExitCode.OK

    for loc in empty_pragmas:
        print("generic-solution: suppression with no reason at %s" % loc)

    if not findings:
        if counts["expected"]:
            print("generic-solution: no hardcoded answer keys found.  (advisory)")
        return ExitCode.OK

    print(
        "generic-solution: scanning for hardcoded answer keys "
        "(advisory; findings never fail it)"
    )
    files = set()
    for f in findings:
        value = f["value"]
        disp = ('"%s"' % value[:60]) if isinstance(value, str) else str(value)
        print("  %s" % disp)
        print("      expected in  %s" % ", ".join(f["tests"]))
        print("      hardcoded in %s" % ", ".join(f["src"]))
        print(
            "      fix: compute it, move the literal to a *_data.py registry, "
            "or add `# generic-ok: <reason>`"
        )
        for s in f["src"]:
            files.add(s.rsplit(":", 1)[0])
    print(
        "generic-solution: %d possible answer-key(s) across %d src file(s); "
        "%d suppressed.  (advisory - a static check cannot prove code is generic; "
        "review, don't obey)" % (len(findings), len(files), suppressed)
    )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
