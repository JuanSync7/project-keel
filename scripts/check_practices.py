#!/usr/bin/env python3
"""
title: Coding-practices advisor
kind: script
layer: n/a
summary: Part of `make advise`: points out code that may ignore a practice, such as a backend built inline, a long isinstance chain or a file opened outside `with`. It is advice, can be wrong, and never fails the build.

A config file it cannot use exits CONFIG rather than reporting no smells over an
empty registry; `make advise` ignores that status. 3.6-safe.

It reports how much it covered. With no detector active it exits 0 and says so; with
one active and no file parsed it exits NOTHING_JUDGED. An advisory practice status
that is not on or deferred is CONFIG too.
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
import check_structure  # noqa: E402
import config_loader  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402

# The doer/domain code an advisory should look at. Transport adapters (api/, mcp/)
# and tests/ are intentionally excluded - speaking a framework's dialect there is
# correct, and test code is not a boundary.
SCAN_ROOTS = ["src", "agents"]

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

_PRAGMA_RE = re.compile(r"^#\s*practice-ok\b\s*:?\s*(.*)$")
_HOTPATH_MARKER = "hot-path"
# Standard-library adapters whose contract is to close the object handed to them.
_CLOSING_ADAPTERS = ("closing", "aclosing")
_TIERS = ("gate", "advisory", "doc")
_THIS_SCRIPT = "script:scripts/check_practices.py"
# The practices this script has a detector for.
_DETECTORS = (
    "dependency-injection",
    "singledispatch-over-isinstance",
    "slots-hot-path",
    "resource-context-manager",
)


# --- io helpers (stdlib, 3.6-safe) --------------------------------------------


def read_text(path):
    try:
        with io.open(path, encoding="utf-8-sig") as fh:  # strips a BOM if present
            return fh.read()
    except (OSError, UnicodeDecodeError):  # noqa: DROP001 -- a file it cannot read is skipped; check_structure and ruff report it
        return None


def parse(text):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError):  # noqa: DROP001 -- a file that does not parse is ruff's finding; this check judges what parses
        return None


def rel_path(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def py_files(base, root):
    out = []
    # The trees the checkout declares left out (changed_cache.left_out_trees),
    # asked once per walk, as check_structure's walk leaves them out.
    left_out = changed_cache.left_out_trees(root).dirs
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


def _comment_lines(text, needle):
    """Line numbers of `# ...<needle>...` comments (tokenize, so a `#` inside a
    string is never mistaken for a comment)."""
    out = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT and needle in tok.string:
                out.add(tok.start[0])
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):  # noqa: DROP001 -- every caller passes text ast.parse accepted, and such text tokenizes
        pass
    return out


def pragma_lines(text, pragma):
    """line number -> reason for every `# <name>-ok[: reason]` comment *pragma*
    matches (tokenize, as in _comment_lines)."""
    out = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                m = pragma.fullmatch(tok.string.strip())
                if m:
                    out[tok.start[0]] = m.group(1).strip()
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):  # noqa: DROP001 -- every caller passes text ast.parse accepted, and such text tokenizes
        pass
    return out


def _suppressed(line, pragma):
    return line in pragma


# --- config -------------------------------------------------------------------


def load_registry():
    """The vendor-neutral practices registry (config/practices.json), read
    through scripts/config_loader.py; raises its ConfigError when the file is
    absent or cannot be used, so no registry is never read as an empty one."""
    return config_loader.read(ROOT, config_loader.PRACTICES_FILE)


def profiles_on():
    """Set of domain profiles config/project.json `practices.profiles` enables,
    resolved through scripts/config_loader.py: an absent key is its declared
    default, no profile, and a value of the wrong type raises ConfigError."""
    path = ("practices", "profiles")
    prof = config_loader.resolve(
        config_loader.read(ROOT), config_loader.rows(path), config_loader.CONFIG_FILE
    )[path]
    return {k for k, v in prof.items() if v is True and not k.startswith("_")}


# --- smell detectors (pure: take an AST, return findings) ---------------------


def _callee_name(func):
    """The last segment of the called name, whatever it is called on."""
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _dotted_name(func):
    """The full written name, or None when the chain starts at a non-name."""
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        parent = _dotted_name(func.value)
        return parent + "." + func.attr if parent else None
    return None


def _imported_names(tree):
    """{local name: dotted names} for what the file's absolute imports bind to
    another name than their own, in any scope."""
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    names.setdefault(alias.asname, set()).add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                local = alias.asname or alias.name
                names.setdefault(local, set()).add(node.module + "." + alias.name)
    return names


def _is_true(node):
    if isinstance(node, ast.Constant):  # 3.8+
        return node.value is True
    return (
        node.__class__.__name__ == "NameConstant"
        and getattr(node, "value", None) is True
    )


def find_di_inline(tree, provider_names):
    """A registered provider constructor called anywhere (not passed in)."""
    prov = set(provider_names or [])
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _callee_name(node.func)
            if name and name in prov:
                out.append(
                    {
                        "kind": "dependency-injection",
                        "line": getattr(node, "lineno", 0),
                        "message": "provider '%s' constructed inline; "
                        "inject it via a parameter instead" % name,
                    }
                )
    return out


def _isinstance_subject(test):
    """The dumped first-arg of an ``isinstance(x, ...)`` test, else None."""
    if (
        isinstance(test, ast.Call)
        and _callee_name(test.func) == "isinstance"
        and test.args
    ):
        return ast.dump(test.args[0])
    return None


def find_isinstance_chains(tree, min_branches=3):
    """An if/elif chain with >= min_branches isinstance tests on ONE subject."""
    out = []
    consumed = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or id(node) in consumed:
            continue
        subj = _isinstance_subject(node.test)
        if subj is None:
            continue
        count, cur = 1, node
        while (
            len(cur.orelse) == 1
            and isinstance(cur.orelse[0], ast.If)
            and _isinstance_subject(cur.orelse[0].test) == subj
        ):
            cur = cur.orelse[0]
            consumed.add(id(cur))
            count += 1
        if count >= min_branches:
            out.append(
                {
                    "kind": "singledispatch-over-isinstance",
                    "line": getattr(node, "lineno", 0),
                    "message": "%d isinstance branches on one value; "
                    "consider functools.singledispatch" % count,
                }
            )
    return out


def _has_slots(cls):
    for stmt in cls.body:
        if isinstance(stmt, ast.Assign):
            targets = stmt.targets
        elif isinstance(stmt, ast.AnnAssign):
            targets = [stmt.target]
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == "__slots__" for t in targets):
            return True
    return False


def _spellings(func, imported):
    """A called name as written, as the file's imports spell it out, and its
    last segment."""
    full = _dotted_name(func) or ""
    first, dot, rest = full.partition(".")
    origins = [o + dot + rest for o in sorted(imported.get(first, ()))]
    return [full, *origins, _callee_name(func)]


def _aliases(tree):
    """{local: original} for each name a module-level `from` import binds and
    nothing else in the file binds; none beside a star import, which may."""
    top = {
        a.asname or a.name
        for stmt in tree.body
        if isinstance(stmt, ast.ImportFrom)
        for a in stmt.names
    }
    once = check_structure._binding_map(tree)
    return {} if "*" in top else {n: once[n][1] for n in top if n in once}


def _names_one_of(func, aliases, names):
    """True when *func* is called one of *names*, or is an alias of one."""
    alias = aliases.get(func.id) if isinstance(func, ast.Name) else None
    return _callee_name(func) in names or alias in names


def _dataclass_slots(cls, aliases):
    for dec in cls.decorator_list:
        if isinstance(dec, ast.Call) and _names_one_of(
            dec.func, aliases, ("dataclass",)
        ):
            for kw in dec.keywords:
                if kw.arg == "slots" and _is_true(kw.value):
                    return True
    return False


def find_hotpath_no_slots(tree, marker_lines):
    """A class tagged `# hot-path` that declares neither __slots__ nor
    dataclass(slots=True)."""
    out = []
    aliases = _aliases(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        start = getattr(node, "lineno", 0)
        dec_lines = [getattr(d, "lineno", start) for d in node.decorator_list]
        top = min([start] + dec_lines)
        marked = any(top - 2 <= ln <= start for ln in marker_lines)
        if not marked or _has_slots(node) or _dataclass_slots(node, aliases):
            continue
        out.append(
            {
                "kind": "slots-hot-path",
                "line": start,
                "message": "class '%s' is marked hot-path but has no "
                "__slots__ / dataclass(slots=True)" % node.name,
            }
        )
    return out


def _managed_ids(tree, aliases):
    """Node ids of what a `with` closes: each context expression, and the
    argument of a closing adapter used as one."""
    ids = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.With, ast.AsyncWith)):
            continue
        for item in node.items:
            expr = item.context_expr
            ids.add(id(expr))
            while (
                isinstance(expr, ast.Call)
                and _names_one_of(expr.func, aliases, _CLOSING_ADAPTERS)
                and expr.args
            ):
                expr = expr.args[0]
                ids.add(id(expr))
    return ids


def find_acquire_no_cm(tree, acquire_names):
    """Registered resource calls a `with` does not close. A bare token matches
    the last segment of a call, a dotted token the full dotted name, as written
    or as the file's imports spell it out."""
    acq = set(acquire_names or [])
    imported = _imported_names(tree)
    managed = _managed_ids(tree, _aliases(tree))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and id(node) not in managed:
            name = next((n for n in _spellings(node.func, imported) if n in acq), None)
            if name:
                out.append(
                    {
                        "kind": "resource-context-manager",
                        "line": getattr(node, "lineno", 0),
                        "message": "'%s' acquired outside a `with`; "
                        "use a context manager" % name,
                    }
                )
    return out


# --- scan ---------------------------------------------------------------------


def _registry_fault(practices):
    """What makes the registry's practice list unusable, or None. A practice
    that cannot be read must not pass for one the project deferred."""
    if not isinstance(practices, list):
        return "practices must be a list"
    for place, p in enumerate(practices):
        if not isinstance(p, dict) or not isinstance(p.get("id"), str):
            return "practices[%d] must be an object with a string id" % place
        if p.get("tier") not in _TIERS:
            return "practice %r: tier must be one of %s" % (p["id"], ", ".join(_TIERS))
        enforcers = p.get("enforced_by", [])
        if not isinstance(enforcers, list):
            return "practice %r: enforced_by must be a list" % p["id"]
        if _THIS_SCRIPT in enforcers and p["id"] not in _DETECTORS:
            return "practice %r names %s, which has no detector of that id" % (
                p["id"],
                _THIS_SCRIPT,
            )
    return None


def _enabled(registry):
    """{practice_id: status_string} for the advisory practices in the registry."""
    practices = registry.get("practices")
    fault = _registry_fault(practices)
    if fault:
        raise config_loader.WrongValue(
            config_loader.PRACTICES_FILE, ["config/practices.json: " + fault]
        )
    status = {}
    for p in practices:
        # A docs-subject practice is prose, not an AST smell: review_docs reads it.
        if p["tier"] == "advisory" and p.get("subject", "code") == "code":
            value = p.get("status")
            if value not in ("on", "deferred"):
                raise config_loader.WrongValue(
                    config_loader.PRACTICES_FILE,
                    [
                        "config/practices.json: advisory practice status must be on or deferred"
                    ],
                )
            status[p["id"]] = value
    return status


def _token_lists(registry, *names):
    """The list under `tokens.<name>` for each of *names*, [] when absent.
    Raises config_loader.WrongValue for `tokens` that is not an object or a
    name that is not a list of strings."""
    tokens = registry.get("tokens", {})
    where = "config/practices.json: tokens"
    if not isinstance(tokens, dict):
        raise config_loader.WrongValue(
            config_loader.PRACTICES_FILE,
            [where + " is not an object; correct it to an object"],
        )
    check, accepted = config_loader.TYPES["list_of_str"]
    for name in names:
        if name in tokens and not check(tokens[name]):
            raise config_loader.WrongValue(
                config_loader.PRACTICES_FILE,
                ["%s.%s is not %s; correct it" % (where, name, accepted)],
            )
    return [tokens.get(name, []) for name in names]


def scan(registry, on_profiles, *, counts=None):
    """Walk SCAN_ROOTS and return (findings, empty_pragmas).

    A practice runs only when its registry status is 'on'; a domain
    practice additionally requires its profile to be enabled."""
    providers, acquire = _token_lists(registry, "provider_constructors", "acquire_apis")
    status = _enabled(registry)

    def on(pid):
        return status.get(pid) == "on"

    cm = next(
        (
            p
            for p in registry.get("practices") or []
            if isinstance(p, dict) and p.get("id") == "resource-context-manager"
        ),
        {},
    )
    cm_active = on("resource-context-manager") and cm.get("profile") in on_profiles
    counts = {} if counts is None else counts
    counts.update(
        parsed=0,
        skipped=0,
        practices=sum(
            on(pid)
            for pid in (
                "dependency-injection",
                "singledispatch-over-isinstance",
                "slots-hot-path",
            )
        )
        + int(cm_active),
    )

    findings, empty_pragmas = [], []
    for base_name in SCAN_ROOTS:
        base = os.path.join(ROOT, base_name)
        if not os.path.isdir(base):
            continue
        for path in py_files(base, ROOT):
            text = read_text(path)
            if text is None:
                counts["skipped"] += 1
                continue
            tree = parse(text)
            if tree is None:
                counts["skipped"] += 1
                continue
            counts["parsed"] += 1
            rel, pragma = rel_path(path, ROOT), pragma_lines(text, _PRAGMA_RE)
            for ln, reason in pragma.items():
                if reason == "":
                    empty_pragmas.append("%s:%d" % (rel, ln))
            raw = []
            if on("dependency-injection"):
                raw += find_di_inline(tree, providers)
            if on("singledispatch-over-isinstance"):
                raw += find_isinstance_chains(tree)
            if on("slots-hot-path"):
                raw += find_hotpath_no_slots(
                    tree, _comment_lines(text, _HOTPATH_MARKER)
                )
            if cm_active:
                raw += find_acquire_no_cm(tree, acquire)
            for f in raw:
                # PERF401 suppressed: an extend+genexp of a 4-key dict literal
                # built from `f` reads worse, and this list is single-digit.
                # The suppression rides the CALL, not the dict literal: ruff reports
                # PERF401 at the append, and `ruff format` exploding the argument
                # onto its own line silently carried the pragma off that line.
                findings.append(  # noqa: PERF401
                    {
                        "kind": f["kind"],
                        "loc": "%s:%d" % (rel, f["line"]),
                        "message": f["message"],
                        "suppressed": _suppressed(f["line"], pragma),
                    }
                )
    return findings, empty_pragmas


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Advisory: flag coding-practice smells (DI-inline, isinstance "
        "chains, hot-path without __slots__, ...). Findings never fail it."
    )
    ap.add_argument("--json", action="store_true", help="emit active findings as JSON")
    args = ap.parse_args(argv)
    counts = {}
    try:
        registry, profiles = load_registry(), profiles_on()
        findings, empty_pragmas = scan(registry, profiles, counts=counts)
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "coding-practices: refused before any file was scanned",
            str(exc),
            "correct the config file it names, then run `make advise` again",
        )
    active = [f for f in findings if not f["suppressed"]]
    if not counts["practices"]:
        # Deferring every practice is the project's own choice, not a failed run.
        if args.json:
            print("[]")
        print(
            "coding-practices: no advisory detector is active, so nothing was judged",
            file=sys.stderr if args.json else sys.stdout,
        )
        return ExitCode.OK
    coverage = "%d parsed, %d skipped; %d practices" % (
        counts["parsed"],
        counts["skipped"],
        counts["practices"],
    )
    if not counts["parsed"]:
        return report(
            ExitCode.NOTHING_JUDGED,
            "coding-practices: nothing judged; " + coverage,
            ROOT,
            "provide readable Python files under src/ or agents/, then rerun",
        )
    print("coding-practices: " + coverage, file=sys.stderr if args.json else sys.stdout)

    if args.json:
        json.dump(active, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return ExitCode.OK

    for loc in empty_pragmas:
        print("coding-practices: suppression with no reason at %s" % loc)

    if not active:
        print("coding-practices: no smells found.  (advisory)")
        return ExitCode.OK

    print(
        "coding-practices: scanning for practice smells "
        "(advisory; findings never fail it)"
    )
    for f in sorted(active, key=lambda x: (x["kind"], x["loc"])):
        print("  [%s] %s" % (f["kind"], f["loc"]))
        print("      %s" % f["message"])
        print("      fix: apply the practice, or add `# practice-ok: <reason>`")
    print(
        "coding-practices: %d smell(s); %d suppressed.  "
        "(advisory - review, don't obey)" % (len(active), len(findings) - len(active))
    )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
