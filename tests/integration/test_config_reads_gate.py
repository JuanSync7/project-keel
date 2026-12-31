"""
title: Integration — a configured value is read only through the config loader
kind: tests
layer: n/a
summary: Fails code that reads a config file or a declared environment variable directly instead of through scripts/config_loader.py. It walks the configured code roots, the shell scripts there and the direct test helpers.

`config_reads.allowed` excuses a file with a reason. `config_reads.generic` excuses an
exact number of environment reads whose name the gate cannot tell. Both lists have a
ceiling, and a stale entry fails.

Only a few forms of environment access with a literal name are understood. Every other
use of `os.environ`, a handoff to a function included, is a finding, because the gate
cannot tell what it reads.

It cannot see a file path built at run time, a file opened by another module's function,
or a read through a subprocess or importlib. In a generated project the findings go
through the expiring tier; in the template every one is red.

test_config_reads_gate_proof.py plants each fault and stays in the template.
"""

import io
import os
import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import child_env_copy  # noqa: E402
import config_loader  # noqa: E402
import expiring_tier  # noqa: E402
import shell_gate  # noqa: E402

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration

_BLOCK = "config_reads"
_POLICY_ROWS = (
    (_BLOCK, "allowed"),
    (_BLOCK, "generic"),
    (_BLOCK, "roots"),
    (_BLOCK, "test_helpers_root"),
)
# The loader is the one module allowed to open a config file and read a
# declared variable, so the walk leaves it out.
_LOADER = "scripts/config_loader.py"
# keel's count of config_reads.allowed entries: a migrated module leaves the
# map and this number falls with it, so the map cannot grow back unnoticed.
# A generated project renders out the entries for files it does not ship, so
# its count is lower; tests/integration/test_copier_generation.py, which
# copier prunes, holds keel's count equal to this number.
_CEILING = 5
# Separate file and site bounds keep a reviewed exception from silently
# admitting another reference in the same file. Generated projects ship fewer.
_GENERIC_CEILING = 6
_GENERIC_SITE_CEILING = 23
# The finding tests' check ids in scripts/expiring_tier_data.py CHECKS: the
# tier judges what each one sees (red in the template, warn-then-fail in a
# generated project).
_FILE_CHECK = "config-reads-file"
_ENV_CHECK = "config-reads-variable"
# Its own id, because the tier judges a check's baseline entries against the
# findings one test hands it, and scripts/record_gate_baseline.py runs one test
# per id.
_SHELL_CHECK = "config-reads-shell"
_ALLOW = "or allowlist it in config/project.json config_reads.allowed with a reason"
_FILE_FIX = "read it through scripts/config_loader.py read and resolve, " + _ALLOW
_ENV_FIX = "read it through scripts/config_loader.py env, " + _ALLOW
_GENERIC_ALLOW = "or excuse the sites in config/project.json config_reads.generic with reason and sites"
_UNJUDGED_FIX = (
    "read the variable through scripts/config_loader.py env, naming it, "
    + _GENERIC_ALLOW
)
# A finding's rule, which says which map excuses it: allowed for a read of a
# declared file or variable, generic for a use of the environment no name can
# be read from.
_UNJUDGED_RULE = ": reads the environment unjudged"
_SHELL_FIX = "print the value with scripts/config_get.py KEY, " + _ALLOW
_SHELL_RULE = " in shell code"
# A `#` that opens a word starts a shell comment, and a word opens after a
# blank, an operator character or a backquote. One inside quotes is read as a
# comment too, which can hide a read but never invents one.
_SHELL_COMMENT = re.compile(r"(?:^|[\s;&|()<>`])#.*")


def reads_policy(manifest, where=config_loader.CONFIG_FILE):
    """{roots, test_helpers_root, allowed, generic} of a parsed config/project.json, resolved through the
    loader's rows. Raises SourceTreeError naming what is missing or malformed,
    because a gate that cannot read its policy must not pass."""
    try:
        got = config_loader.resolve(
            manifest, config_loader.rows(*_POLICY_ROWS), where, environ={}
        )
    except config_loader.ConfigError as exc:
        raise st.SourceTreeError("; ".join(exc.lines)) from exc
    roots = got[(_BLOCK, "roots")]
    test_helpers_root = got[(_BLOCK, "test_helpers_root")]
    allowed = got[(_BLOCK, "allowed")]
    generic = got[(_BLOCK, "generic")]
    if not roots:
        raise st.SourceTreeError(
            "%s: %s.roots names no code root -- zero items" % (where, _BLOCK)
        )
    bad = [r for r in roots if not r or r.startswith("/") or r.endswith("/")]
    if bad:
        raise st.SourceTreeError(
            "%s: %s.roots holds %r; each root is a repo-relative directory with no "
            "trailing slash" % (where, _BLOCK, bad[0])
        )
    if test_helpers_root.endswith("/"):
        raise st.SourceTreeError(
            "%s: %s.test_helpers_root must have no trailing slash" % (where, _BLOCK)
        )
    if not all(isinstance(v, str) for v in allowed.values()):
        raise st.SourceTreeError(
            "%s: %s.allowed maps each file to a reason string" % (where, _BLOCK)
        )
    return {
        "roots": list(roots),
        "test_helpers_root": test_helpers_root,
        "allowed": dict(allowed),
        "generic": dict(generic),
    }


def declared_variables(manifest, where=config_loader.CONFIG_FILE):
    """The variables *manifest* and the loader's rows declare as carrying a
    value, sorted."""
    names = set(config_loader.declared_variables(manifest, where))
    names.update(k.env for k in config_loader.KEYS if k.env is not None)
    return sorted(names)


def _under(relpath, roots):
    return any(relpath == r or relpath.startswith(r + "/") for r in roots)


def _test_helper(relpath, test_helpers_root):
    parent, _, name = relpath.rpartition("/")
    return (
        parent == test_helpers_root
        and name.endswith(".py")
        and name != "conftest.py"
        and not name.startswith("test_")
    )


def direct_reads(
    root, roots, paths, variables, search_roots, *, test_helpers_root=None, copies=None
):
    """{files, findings}: *files* the walked files, *findings* {file: [line]}
    for each direct read of a declared config file in *paths* or of a variable
    in *variables*, and each use of the environment no variable name can be read
    from (a key held in a name, a copy, a handoff), in line order; *search_roots* (config/project.json
    `import_layers.search_roots`) resolve the project modules whose string
    constants a path may name. Raises SourceTreeError for a walk over no root,
    no file, no declared file or no declared variable. Also judges the Python
    helpers directly under *test_helpers_root*, except conftest.py and test_*.py,
    whose config reads and writes build fixtures. A file *copies*
    (child_env_copy.current_sources) maps to the loader is the loader."""
    if not roots:
        raise st.SourceTreeError("%s: no code root to walk -- zero items" % root)
    if not paths:
        raise st.SourceTreeError("%s: no declared config file -- zero items" % root)
    if not variables:
        raise st.SourceTreeError("%s: no declared variable -- zero items" % root)
    copies = copies or {}
    files = [
        f
        for f in st.python_files(root)
        if (_under(f, roots) or _test_helper(f, test_helpers_root))
        and copies.get(f, f) != _LOADER
    ]
    if not files:
        raise st.SourceTreeError(
            "%s: no Python file under %s -- zero items" % (root, ", ".join(roots))
        )
    wanted = set(variables)
    findings = {}
    modules = {}
    for relpath in files:
        tree = st.parse(root, relpath)
        imported = st.imported_paths(root, tree, search_roots, modules)
        found = [
            (line, "opens %s directly" % path, _FILE_FIX)
            for line, path in st.config_path_reads(tree, paths, imported)
        ]
        reads, unjudged = st.env_scan(tree)
        found += [
            (line, "reads the declared variable %s directly" % name, _ENV_FIX)
            for line, name in reads
            if name in wanted
        ]
        found += [
            (line, "reads the environment unjudged (%s)" % kind, _UNJUDGED_FIX)
            for line, kind in unjudged
        ]
        if found:
            findings[relpath] = [
                "%s:%d: %s — %s" % (relpath, line, rule, fix)
                for line, rule, fix in sorted(found)
            ]
    shell = shell_scripts(root, roots)
    for relpath in shell:
        named = shell_reads(root, relpath, paths)
        if named:
            findings[relpath] = [
                "%s:%d: names %s%s — %s"
                % (relpath, line, path, _SHELL_RULE, _SHELL_FIX)
                for line, path in named
            ]
    return {"files": files, "shell": shell, "findings": findings}


def shell_scripts(root, roots):
    """The shell scripts under *roots* of *root*, sorted, by
    scripts/shell_gate.py `kind` and `shell.excluded_paths` (the loader's
    defaults when *root* has no config/project.json), the generated
    exit-code helper aside, as shell_gate itself sets it aside."""
    try:
        manifest = config_loader.read(str(root))
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- a tree with no config is judged with the gate's defaults
        manifest = {}
    cfg = shell_gate.settings(str(root), loaded=manifest, stream=io.StringIO())
    excluded = sorted(cfg["excluded_paths"])
    found = []
    for croot in roots:
        base = os.path.join(str(root), croot)
        if not os.path.isdir(base):
            continue
        for dirpath, _dirnames, filenames in cs.walk(base):
            for name in filenames:
                full = os.path.join(dirpath, name)
                relpath = os.path.relpath(full, str(root)).replace(os.sep, "/")
                if (
                    relpath == shell_gate.HELPER_SH
                    or os.path.islink(full)
                    or not os.path.isfile(full)
                    or shell_gate.excluded_by(relpath, excluded) is not None
                ):
                    continue
                if shell_gate.kind(relpath, full, cfg) == shell_gate.SCRIPT:
                    found.append(relpath)
    return sorted(found)


def shell_reads(root, relpath, paths):
    """[(line, path)] for each line of the shell script *relpath* whose code,
    its comment cut, names a declared config file in *paths*: a shell script
    that names one parses it itself, since config_get.py is how it reads a
    value without naming it."""
    text = (Path(root) / relpath).read_text(encoding="utf-8")
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        code = _SHELL_COMMENT.sub("", line)
        found.extend((number, path) for path in paths if path in code)
    return found


def allowlist_findings(
    root, roots, allowed, findings, *, test_helpers_root=None, key="allowed"
):
    """One line per `config_reads.<key>` entry that is not a live exception:
    a blank reason, a file that is absent or outside *roots*, a file with no
    finding of its kind, or a generic count that differs from its sites. *key* is `allowed` for a direct read of a
    declared file or variable and `generic` for a use of the environment no
    name can be read from; each map excuses only its own kind."""
    generic = key == "generic"
    live = {
        relpath
        for relpath, lines in findings.items()
        if any((_UNJUDGED_RULE in line) is generic for line in lines)
    }
    out = []
    for relpath in sorted(allowed):
        where = "config/project.json config_reads.%s %s" % (key, relpath)
        entry = allowed[relpath]
        reason = entry["reason"] if generic else entry
        if st.blank(reason):
            out.append("%s: gives no reason; say why it still reads that way" % where)
        if not (Path(root) / relpath).is_file():
            out.append("%s: no such file; delete the entry" % where)
        elif not (_under(relpath, roots) or _test_helper(relpath, test_helpers_root)):
            out.append(
                "%s: is outside config_reads.roots and the direct helpers in "
                "config_reads.test_helpers_root, so the gate never walks it; "
                "delete the entry" % where
            )
        elif relpath not in live:
            ceiling = "_GENERIC_CEILING" if generic else "_CEILING"
            out.append(
                "%s: makes no %s any more; delete the entry and lower %s in "
                "tests/integration/test_config_reads_gate.py"
                % (
                    where,
                    "unjudged use of the environment" if generic else "direct read",
                    ceiling,
                )
            )
        elif generic:
            sites = sum(_UNJUDGED_RULE in line for line in findings[relpath])
            if sites != entry["sites"]:
                out.append(
                    "%s: has %d unjudged sites, expected %d; review every site and update sites"
                    % (where, sites, entry["sites"])
                )
    return out


# --- the tree itself -------------------------------------------------------------

_RESULT = {}


def _tree():
    if not _RESULT:
        manifest = config_loader.read(str(_ROOT))
        policy = reads_policy(manifest)
        copies = child_env_copy.current_sources(str(_ROOT), manifest)
        result = direct_reads(
            _ROOT,
            policy["roots"],
            config_loader.PROJECT_READS,
            declared_variables(manifest),
            st.import_layers(_ROOT)["search_roots"],
            test_helpers_root=policy["test_helpers_root"],
            copies=copies,
        )
        _RESULT.update(policy=policy, copies=copies, **result)
    return _RESULT


def _excused(policy, copies, relpath, line, lines):
    """Whether an entry excuses *line*, one of *lines*, found in *relpath*: the
    file's own, or the entry of the script it is a current copy of."""
    source = copies.get(relpath, relpath)
    if _UNJUDGED_RULE in line:
        generic = policy["generic"]
        entry = generic.get(relpath, generic.get(source))
        sites = sum(_UNJUDGED_RULE in item for item in lines)
        return entry is not None and sites == entry["sites"]
    return relpath in policy["allowed"] or source in policy["allowed"]


def _unexcused(rules, check):
    """The red findings of *rules* (a rule, or a tuple of them) no allowlist
    entry excuses, judged by scripts/expiring_tier.py as *check*: all of them in
    the template, and in a generated project those its baseline does not hold
    within the grace. A use of the environment no name can be read from is
    excused by `generic` alone, every other finding by `allowed`."""
    tree = _tree()
    policy = tree["policy"]
    rules = (rules,) if isinstance(rules, str) else rules
    found = []
    for relpath, lines in sorted(tree["findings"].items()):
        for line in lines:
            if not any(rule in line for rule in rules):
                continue
            if not _excused(policy, tree["copies"], relpath, line, lines):
                found.append(line)
    return expiring_tier.apply(check, found, str(_ROOT))


def test_no_code_root_reads_a_config_file_outside_the_loader():
    unexcused = _unexcused(": opens ", _FILE_CHECK)
    assert not unexcused, "\n".join(unexcused)


def test_no_code_root_reads_a_declared_variable_outside_the_loader():
    unexcused = _unexcused(
        (": reads the declared variable ", _UNJUDGED_RULE), _ENV_CHECK
    )
    assert not unexcused, "\n".join(unexcused)


def test_no_shell_script_names_a_config_file_outside_the_loader(tmp_path):
    if not _tree()["shell"]:
        # A tree with no shell script would pass over zero files, and a skip
        # fails a generated project's gate, so the rule proves here instead
        # that it fails a read of each file this project declares.
        root = tmp_path / "planted"
        planted = "%s/run.sh" % _tree()["policy"]["roots"][0]
        (root / planted).parent.mkdir(parents=True)
        (root / planted).write_text(
            "".join("cat %s\n" % path for path in _PATHS), encoding="utf-8"
        )
        assert _PATHS, "config_loader.PROJECT_READS declares no file"
        assert shell_reads(root, planted, _PATHS) == [
            (number, path) for number, path in enumerate(_PATHS, 1)
        ]
    unexcused = _unexcused(_SHELL_RULE, _SHELL_CHECK)
    assert not unexcused, "\n".join(unexcused)


def test_every_allowlist_entry_is_a_live_exception_with_a_reason():
    tree = _tree()
    found = allowlist_findings(
        _ROOT,
        tree["policy"]["roots"],
        tree["policy"]["allowed"],
        tree["findings"],
        test_helpers_root=tree["policy"]["test_helpers_root"],
    )
    assert not found, "\n".join(found)


def test_every_generic_entry_is_a_live_exception_with_a_reason():
    tree = _tree()
    found = allowlist_findings(
        _ROOT,
        tree["policy"]["roots"],
        tree["policy"]["generic"],
        tree["findings"],
        test_helpers_root=tree["policy"]["test_helpers_root"],
        key="generic",
    )
    assert not found, "\n".join(found)


def test_the_generic_list_stays_within_its_ceiling():
    generic = _tree()["policy"]["generic"]
    assert len(generic) <= _GENERIC_CEILING, (
        "config/project.json config_reads.generic holds %d entries, more than "
        "the %d tests/integration/test_config_reads_gate.py _GENERIC_CEILING "
        "allows; read the variable through scripts/config_loader.py env, naming it, "
        "instead" % (len(generic), _GENERIC_CEILING)
    )


def test_the_generic_site_count_stays_within_its_ceiling():
    generic = _tree()["policy"]["generic"]
    sites = sum(entry["sites"] for entry in generic.values())
    assert 0 < sites <= _GENERIC_SITE_CEILING, (sites, _GENERIC_SITE_CEILING)


def test_the_allowlist_only_shrinks():
    allowed = _tree()["policy"]["allowed"]
    assert len(allowed) <= _CEILING, (
        "config/project.json config_reads.allowed holds %d entries, more than "
        "the %d tests/integration/test_config_reads_gate.py _CEILING allows; read "
        "the new one through scripts/config_loader.py instead"
        % (len(allowed), _CEILING)
    )


_PATHS = config_loader.PROJECT_READS


def _run_date_variable():
    """The variable keel's config/project.json `evidence.run_date.env` names."""
    manifest = config_loader.read(str(_ROOT))
    return manifest["evidence"]["run_date"]["env"]


def test_the_live_walk_covers_files_and_declared_variables():
    """The live gate judged something: files under its roots and a declared
    variable set that holds the run-date variable."""
    tree = _tree()
    assert tree["files"], "no file walked -- zero items"
    manifest = config_loader.read(str(_ROOT))
    assert _run_date_variable() in declared_variables(manifest)
