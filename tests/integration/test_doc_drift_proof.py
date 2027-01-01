"""
title: Integration — the shipped-document gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate on shipped documents catches each planted fault, such as a banned phrase, a work id, an undeclared port, a citation of something that does not exist or a wrong exit code, and accepts correct text.

The gate itself, test_doc_drift.py, ships to projects; its proof stays in the template
(ADR K-0033).

It also holds what only the template can judge: the manifest twins, the upgrade guide's
rows, and two rules on what a project receives.

The excluded-path rule is stricter: it reads every shipped text source, with no
exemption for history, tables or fences. It judges only unconditional exclusions under
docs/. Conditional exclusions, Copier's defaults, generated views and template-only
tools are outside it. A test module that skips without copier.yml is exempt, by its
module-level marker and reason.

A twin of a history file becomes the project's own history, so it must carry none of
keel's entries.
"""

import ast
import json
import os
import posixpath
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import exit_code_table  # noqa: E402
import review_docs  # noqa: E402
import test_doc_drift as gate  # noqa: E402
from child_env import build_child_env  # noqa: E402
from test_doc_drift import (  # noqa: E402
    _BLOCK,
    _CHECK_NAME_GUIDE,
    _HISTORY_KEY,
    _LOOPBACK_PORT,
    _TWIN_SUFFIX,
    DocDriftConfigError,
    _assert_check_name_sentence,
    _backticked,
    _blank_code_spans,
    _code_cell_findings,
    _paragraphs,
    _unconditional_exclusions,
    _untwinned,
    audience_findings,
    check_citation_findings,
    copier_inventory,
    derived_waivers,
    drift_policy,
    entry_policy,
    exit_code_findings,
    exit_codes,
    gate_scripts,
    layout_findings,
    load_manifest,
    moment_and_host_findings,
    one_hop_findings,
    python_names,
    shipped_docs,
    shipped_sources,
    shipping_toplevel_dirs,
    taxonomy_findings,
    waiver_findings,
    work_mention,
)

from bounded_cache import bounded  # noqa: E402

pytestmark = pytest.mark.integration

docs = gate.docs
entry = gate.entry
manifest = gate.manifest
markdown = gate.markdown
policy = gate.policy
_TEMPLATE_ONLY = "not a copier template — this is a generated project"
_CHECKLIST_TABLE = ("Step", "Exit", "Recovery")
_EXCLUSION_TABLE = ("Path", "Arrives")
# A checklist Step cell opening with this is a `_tasks` entry; any other row is
# a `_migrations` entry.
_TASK_MARK = "task:"


def leaked_history_findings(root, history_paths):
    """(findings, pairs judged) for every `.md.jinja` twin under a history
    prefix whose untwinned file exists: each `- ` entry line of the twin that
    is also a line of the untwinned file is a finding, because the twin
    renders as the generated project's own history and keel's entries are not
    that history."""
    findings, pairs = [], 0
    for dirpath, _dirs, files in cs.walk(str(root)):
        for name in files:
            if not name.endswith(".md" + _TWIN_SUFFIX):
                continue
            twin = os.path.join(dirpath, name)
            relpath = os.path.relpath(twin, str(root)).replace(os.sep, "/")
            source = os.path.join(str(root), _untwinned(relpath))
            if not _untwinned(relpath).startswith(history_paths):
                continue
            if not os.path.isfile(source):
                continue
            pairs += 1
            with open(source, encoding="utf-8") as fh:
                own = set(fh.read().splitlines())
            with open(twin, encoding="utf-8") as fh:
                for i, line in enumerate(fh.read().splitlines(), 1):
                    if line.startswith("- ") and line in own:
                        findings.append(
                            "%s:%d: carries the template's own history entry %r; "
                            "the generated project starts its history empty"
                            % (relpath, i, line)
                        )
    return findings, pairs


def never_shipped_docs(root):
    """Unconditional exclusions under docs/ only; None outside the template.

    Copier defaults, generated views, template-only tools and conditional
    exclusions are outside the citation gate; unreadable docs/ globs fail. A
    directory may end in `/**`, and a `!` line names what of it does ship.
    """

    def path_of(entry):
        return entry.strip().lstrip("!").strip("/").removesuffix("/**")

    entries = _unconditional_exclusions(root)
    if entries is None:
        return None
    excluded = [e for e in entries if path_of(e).startswith("docs/")]
    if not excluded:
        raise DocDriftConfigError("copier.yml: zero unconditional docs/ exclusions")
    for entry in excluded:
        path = path_of(entry)
        if any(c in path for c in "*?[]\\") or ".." in Path(path).parts:
            raise DocDriftConfigError(
                "copier.yml: docs/ exclusion is not a readable path: %r" % entry
            )
    if not any((Path(root) / path_of(e)).is_dir() for e in excluded):
        raise DocDriftConfigError("copier.yml: zero directory exclusions under docs/")
    return excluded


def _template_only_module(relpath, text):
    """Whether a test module has the copier-absent module skip marker."""
    if (
        not relpath.startswith("tests/")
        or not Path(relpath).name.startswith("test_")
        or not relpath.endswith(".py")
    ):
        return False
    tree = ast.parse(text, filename=relpath)
    bindings = {
        node.targets[0].id: node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
    }
    marker = bindings.get("pytestmark")
    markers = marker.elts if isinstance(marker, (ast.List, ast.Tuple)) else [marker]
    for mark in markers:
        if not isinstance(mark, ast.Call) or not mark.args:
            continue
        if ast.unparse(mark.func) != "pytest.mark.skipif":
            continue
        if ast.unparse(mark.args[0]) != "not (_ROOT / 'copier.yml').is_file()":
            continue
        reason = next((k.value for k in mark.keywords if k.arg == "reason"), None)
        if isinstance(reason, ast.Name) and reason.id == "_TEMPLATE_ONLY":
            reason = bindings.get(reason.id)
        if isinstance(reason, ast.Constant) and reason.value == _TEMPLATE_ONLY:
            return True
    return False


def _is_word(char):
    return char.isalnum() or char == "_"


def _source_paths(line):
    """Each run of *line* spelled like a path: segments joined by one `/`, with an
    optional `/` at either end. A run never starts just after a word, `.`, `/` or `-`.
    The line is raw source, so comments, tables and fences are read too."""

    def segment(at):
        while at < len(line) and (_is_word(line[at]) or line[at] in ".~*?[]+-"):
            at += 1
        return at

    found, start = [], 0
    while start < len(line):
        before = line[start - 1] if start else " "
        body = start + (line[start] == "/")
        end = segment(body)
        if end == body or _is_word(before) or before in "./-":
            start += 1
            continue
        while line[end : end + 1] == "/" and segment(end + 1) > end + 1:
            end = segment(end + 1)
        end += line[end : end + 1] == "/"
        found.append(line[start:end])
        start = end
    return found


def _states_version(text, version):
    """Whether *text* names *version* itself, not as part of a longer number."""
    at = text.find(version)
    while at >= 0:
        ends = text[max(at - 1, 0) : at] + text[at + len(version) :][:1]
        if "." not in ends and not any(char.isdecimal() for char in ends):
            return True
        at = text.find(version, at + 1)
    return False


def excluded_citation_findings(docs, excluded):
    """Find excluded paths at component boundaries in shipped source text.

    A directory holding a file a `!` line lets through does ship. In a shipped
    file whose own directory is left out, a bare word is prose, not a sibling,
    unless it names a Markdown file.
    """
    from test_copier_shipping import _matcher

    match = _matcher(excluded)
    arriving = {
        parent.as_posix()
        for entry in excluded
        if entry.startswith("!")
        for parent in Path(entry[1:].strip("/")).parents
    }
    findings = []
    for relpath, text in docs:
        if _template_only_module(relpath, text):
            continue
        own = posixpath.dirname(relpath)
        inside = bool(own) and match(own + "/x")
        for number, line in enumerate(text.splitlines(), 1):
            targets = set()
            for token in _source_paths(line):
                path = token.rstrip(".")
                candidates = [path.lstrip("/")]
                if not inside or "/" in path or path.endswith(".md"):
                    candidates.append(posixpath.normpath(posixpath.join(own, path)))
                if any(target.rstrip("/") in arriving for target in candidates):
                    continue
                for target in candidates:
                    if match(target) or match(target.rstrip("/") + "/"):
                        targets.add(target)
                        break
            findings.extend(
                "%s:%s: names %s, which copier excludes" % (relpath, number, target)
                for target in sorted(targets)
            )
    return findings


def _span_names(cell):
    """Every inline-code span in *cell*, whole and split on whitespace."""
    named = set()
    for span in cs._BACKTICKED.findall(cell):
        named.add(span.strip())
        named.update(span.split())
    return named


def checklist_findings(guide, table, root, inventory):
    """Each task and each migration has a row of its own kind (a task row's
    Step cell opens with `task:`) whose Step cell names every item it runs or
    removes, the rows follow copier's order, and a script's row carries its
    exit codes. A row stands for one entry only, so a script that is both a
    task and a migration needs two rows."""
    header, rows = table
    step_col = header.index(_CHECKLIST_TABLE[0].lower())
    exit_col = header.index("exit")
    parsed = [
        (
            _TASK_MARK if row[step_col].lower().startswith(_TASK_MARK) else "",
            _span_names(row[step_col]),
            row,
        )
        for row in rows
        if step_col < len(row)
    ]
    findings, used, previous = [], set(), -1
    for kind, items in inventory["steps"]:
        mark = _TASK_MARK if kind == "task" else ""
        match = next(
            (
                i
                for i, (m, named, _row) in enumerate(parsed)
                if i not in used and m == mark and set(items) <= named
            ),
            None,
        )
        label = " ".join("`%s`" % i for i in items)
        if match is None:
            findings.append("%s: no %s row names %s" % (guide, kind, label))
            continue
        used.add(match)
        # Against the step copier runs just before, not every earlier one, so
        # one misplaced row is one finding.
        if match < previous:
            findings.append(
                "%s: the %s row for %s is out of copier's order -- it sits above "
                "the row of the step copier runs just before it" % (guide, kind, label)
            )
        previous = match
        row = parsed[match][2]
        cell = row[exit_col] if exit_col < len(row) else ""
        for item in items:
            if item not in inventory["scripts"]:
                continue
            codes, passes = exit_codes(Path(root) / item, root)
            if not codes and not passes:
                findings.append("%s: no exit code derived -- zero items" % item)
            findings.extend(_code_cell_findings(guide, cell, item, codes, passes))
    return findings


def upgrade_findings(guide, text, root, inventory):
    """Every task and migration has its own row, in copier's order, in the
    guide's checklist table (see checklist_findings); every `_exclude` entry
    has a row in its exclusion table; the guide states the copier version
    floor."""
    findings = []
    floor = inventory["min_copier_version"]
    if not _states_version(text, floor):
        findings.append(
            "%s: does not state the copier version floor %s that copier.yml "
            "`_min_copier_version` sets" % (guide, floor)
        )
    for columns, items, kind in (
        (_CHECKLIST_TABLE, inventory["checklist"], "task or migration"),
        (_EXCLUSION_TABLE, inventory["exclusions"], "exclusion"),
    ):
        if not items:
            findings.append("copier.yml: no %s derived -- zero items" % kind)
            continue
        table = cs._pipe_table(text, columns)
        if table is None:
            findings.append(
                "%s: no table with the columns %s" % (guide, ", ".join(columns))
            )
            continue
        if columns is _CHECKLIST_TABLE:
            findings.extend(checklist_findings(guide, table, root, inventory))
            continue
        named = set()
        for row in table[1]:
            for cell in row:
                named |= _span_names(cell)
        findings.extend(
            "%s: no %s row names `%s`" % (guide, kind, item)
            for item in sorted(set(items))
            if item not in named
        )
    return findings


@bounded(str(_ROOT))
def _answer_sets(root: str) -> list[dict[str, Any]]:
    """Every answer set copier.yml's validators allow, from the list
    `test_reference_drift_proof` judges the twin under (imported at call time: that
    module imports this one). Many sets, so they are derived once."""
    import test_reference_drift as reference
    import test_reference_drift_proof as reference_proof

    return reference_proof.answer_sets(reference.copier_questions(Path(root)))


def _twin_phrases(template: Any, answers: dict[str, Any]) -> dict[str, str]:
    """The `doc_drift.forbidden_phrases` map of the manifest twin *template*
    (compiled once: compiling dominates a render) as copier renders it under
    *answers*, parsed.

    A substring search of the source would credit an entry kept only in a
    `{# #}` comment or an `{% if %}` block, which the render lacks; the
    render is what a generated project reads. Raises on a name the answers
    leave undefined (StrictUndefined) and on a render that is not JSON."""
    rendered = json.loads(template.render(**answers))
    return dict(rendered[_BLOCK]["forbidden_phrases"])


def _twin_phrase_findings(source: str, entries: list[tuple[Any, str]]) -> list[str]:
    """Differences between keel's `forbidden_phrases` and the twin's render
    under every answer set, both directions: an entry the render lacks or
    words differently, and an entry the render holds that keel does not. A
    finding says in how many answer sets it holds, because an entry kept in an
    answer-dependent block is missing from only some."""
    ours = {regex.pattern: reason for regex, reason in entries}
    import test_reference_drift as reference

    sets = _answer_sets(str(_ROOT))
    assert sets, "a parity check over zero answer sets proves nothing"
    template = reference._jinja().from_string(source)
    counts: dict[str, int] = {}
    for answers in sets:
        theirs = _twin_phrases(template, answers)
        found = [
            "twin lacks or rewords %r" % p
            for p in sorted(ours)
            if theirs.get(p) != ours[p]
        ]
        found += ["twin adds %r" % p for p in sorted(set(theirs) - set(ours))]
        for finding in found:
            counts[finding] = counts.get(finding, 0) + 1
    return [
        "%s under %d of %d answer sets" % (finding, count, len(sets))
        for finding, count in sorted(counts.items())
    ]


def test_every_forbidden_phrase_ships_in_both_manifest_twins(policy):
    """A generated project refuses what keel refuses: the parsed render of the
    `.jinja` twin, under every answer set, holds exactly the
    `forbidden_phrases` keel reads, pattern and reason, in both directions.
    The expected set is the policy itself."""
    twin = _ROOT / "config" / "project.json.jinja"
    if not twin.is_file():
        pytest.skip(_TEMPLATE_ONLY)
    entries = policy["forbidden_phrases"]
    assert entries, "a parity check over zero phrases proves nothing"
    found = _twin_phrase_findings(twin.read_text(encoding="utf-8"), entries)
    assert found == [], "config/project.json.jinja renders %s" % found


def _manifest_with_slug(value: Any, keel_slug: str, project_slug: str) -> Any:
    """Build expected values with the answer's slug, leaving map keys intact."""
    if isinstance(value, str):
        return value.replace(keel_slug, project_slug)
    if isinstance(value, dict):
        return {
            key: _manifest_with_slug(child, keel_slug, project_slug)
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [_manifest_with_slug(child, keel_slug, project_slug) for child in value]
    return value


def _manifest_paths(ours: Any, theirs: Any, path: str = "") -> set[str]:
    """Return differing JSON Pointer paths; maps recurse and lists stay whole."""
    if isinstance(ours, dict) and isinstance(theirs, dict):
        found = set()
        for key in sorted(ours.keys() | theirs.keys()):
            child = path + "/" + key.replace("~", "~0").replace("/", "~1")
            if key not in ours or key not in theirs:
                found.add(child)
            else:
                found.update(_manifest_paths(ours[key], theirs[key], child))
        return found
    return {path} if type(ours) is not type(theirs) or ours != theirs else set()


def _manifest_exemption_error(
    entry: Any, questions: dict[str, Any], sets: list[dict[str, Any]]
) -> str:
    """Return the schema fault in an exemption, or an empty string."""
    if not isinstance(entry, dict) or set(entry) - {"reason", "matches_when"}:
        return "needs an object with reason and optional matches_when"
    reason = entry.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return "needs a non-blank reason"
    if "matches_when" not in entry:
        return ""
    if not isinstance(entry["matches_when"], list):
        return "matches_when must be a list of conditions"
    for condition in entry["matches_when"]:
        if not isinstance(condition, dict):
            return "each matches_when condition must be an object"
        answer = condition.get("answer")
        if not isinstance(answer, str) or answer not in questions:
            return "unknown Copier answer %r" % answer
        operators = set(condition) - {"answer"}
        if len(operators) != 1 or not operators <= {"is", "is_not", "has", "lacks"}:
            return (
                "condition needs exactly one op from is, is_not, has, lacks; got %r"
                % sorted(operators)
            )
        if operators & {"has", "lacks"} and any(
            not isinstance(answers[answer], list) for answers in sets
        ):
            return "has/lacks needs a list answer; %r is not list-valued" % answer
    return ""


def _manifest_condition_matches(
    condition: dict[str, Any], answers: dict[str, Any]
) -> bool:
    """Evaluate one validated condition against a completed Copier answer set."""
    value = answers[condition["answer"]]
    if "is" in condition:
        return bool(value == condition["is"])
    if "is_not" in condition:
        return bool(value != condition["is_not"])
    if "has" in condition:
        return condition["has"] in value
    return condition["lacks"] not in value


def _manifest_path_exists(manifest: Any, path: str) -> bool:
    """Whether an exact map path exists, including a null-valued leaf."""
    for segment in path[1:].split("/"):
        key = segment.replace("~1", "/").replace("~0", "~")
        if not isinstance(manifest, dict) or key not in manifest:
            return False
        manifest = manifest[key]
    return True


def _manifest_exemption_findings(
    path: str,
    entry: dict[str, Any],
    sets: list[dict[str, Any]],
    differences: list[set[str]],
    presence: list[bool],
) -> list[str]:
    """Judge the exemption's equality promise and whether it excuses any drift."""
    # A missing subtree is reported once at its root, but each leaf under it
    # still differs. Otherwise an unconditional leaf exemption would look stale
    # whenever an answer removes its parent (for example the frontend layer).
    differs = [
        path in paths
        or (present and any(path.startswith(changed + "/") for changed in paths))
        for paths, present in zip(differences, presence, strict=True)
    ]
    if "matches_when" not in entry:
        equal = [
            answers for answers, drift in zip(sets, differs, strict=True) if not drift
        ]
        if not equal:
            return []
        return [
            "%s matches under %d of %d answer sets; add matches_when; example: %s"
            % (path, len(equal), len(sets), json.dumps(equal[0], sort_keys=True))
        ]
    matches = [
        all(_manifest_condition_matches(c, answers) for c in entry["matches_when"])
        for answers in sets
    ]
    if not any(matches):
        return [
            "%s is a vacuous exemption: matches_when holds under 0 of %d answer sets"
            % (path, len(sets))
        ]
    forbidden = [
        answers
        for answers, drift, match in zip(sets, differs, matches, strict=True)
        if drift and match
    ]
    findings = []
    if forbidden:
        findings.append(
            "%s differs where matches_when holds under %d of %d answer sets; example: %s"
            % (
                path,
                len(forbidden),
                len(sets),
                json.dumps(forbidden[0], sort_keys=True),
            )
        )
    if not any(
        drift and not match for drift, match in zip(differs, matches, strict=True)
    ):
        findings.append(
            "%s is a stale exemption: differs under 0 non-matching answer sets (of %d total)"
            % (path, len(sets))
        )
    return findings


def _manifest_twin_findings(source: str, manifest: dict[str, Any]) -> list[str]:
    """Compare every render with exact exemptions and answer-specific promises."""
    import test_reference_drift as reference

    # No KEYS row, as for template.twins: a generated manifest has no template
    # block, and a required row failed four loader tests in every generated
    # project. The skip in the caller keeps generated projects out of here.
    block = manifest.get("template")
    allowed = block.get("manifest_differences") if isinstance(block, dict) else None
    if not isinstance(allowed, dict):
        return [
            "template.manifest_differences: keel's config/project.json must map "
            "each allowed manifest difference to its exemption object"
        ]
    questions = reference.copier_questions(_ROOT)
    sets = _answer_sets(str(_ROOT))
    assert sets, "a parity check over zero answer sets proves nothing"
    findings = []
    valid = {}
    for path, entry in allowed.items():
        if (
            not isinstance(path, str)
            or not path.startswith("/")
            or any(part[:1] not in ("0", "1") for part in path.split("~")[1:])
        ):
            error = "needs a JSON Pointer (~1 escapes / and ~0 escapes ~)"
        else:
            error = _manifest_exemption_error(entry, questions, sets)
        if error:
            findings.append("template.manifest_differences: %s %s" % (path, error))
        else:
            valid[path] = entry
    template = reference._jinja().from_string(source)
    counts: dict[str, int] = {}
    differences = []
    ours_present = {path for path in valid if _manifest_path_exists(manifest, path)}
    presence: dict[str, list[bool]] = {path: [] for path in valid}
    for answers in sets:
        rendered = json.loads(template.render(**answers))
        expected = _manifest_with_slug(
            manifest, manifest["name"], answers["project_slug"]
        )
        paths = _manifest_paths(expected, rendered)
        differences.append(paths)
        for path in valid:
            presence[path].append(
                path in ours_present or _manifest_path_exists(rendered, path)
            )
        for path in paths:
            counts[path] = counts.get(path, 0) + 1
    findings += [
        "%s differs under %d of %d answer sets" % (path, count, len(sets))
        for path, count in sorted(counts.items())
        if path not in valid
    ]
    for path, entry in sorted(valid.items()):
        findings += _manifest_exemption_findings(
            path, entry, sets, differences, presence[path]
        )
    return findings


def test_every_manifest_leaf_ships_in_both_manifest_twins(manifest):
    """Every generated manifest matches keel except at reasoned template paths."""
    twin = _ROOT / "config" / "project.json.jinja"
    if not twin.is_file():
        pytest.skip(_TEMPLATE_ONLY)
    found = _manifest_twin_findings(twin.read_text(encoding="utf-8"), manifest)
    assert found == [], "config/project.json.jinja renders %s" % found


def test_no_shipped_doc_cites_a_document_the_template_never_ships():
    excluded = never_shipped_docs(_ROOT)
    if excluded is None:
        pytest.skip(_TEMPLATE_ONLY)
    sources, _binaries = shipped_sources(_ROOT)
    findings = excluded_citation_findings(sources, excluded)
    assert not findings, "\n".join(findings)


def test_a_history_twin_carries_none_of_the_template_s_own_history(policy):
    if not (_ROOT / "copier.yml").is_file():
        pytest.skip(_TEMPLATE_ONLY)
    findings, pairs = leaked_history_findings(_ROOT, policy["history_paths"])
    assert pairs, (
        "no history file with a .md.jinja twin found -- a scan over zero pairs"
    )
    assert not findings, "\n".join(findings)


# --- rule (d): the upgrade guide (template only) ----------------------------------


def test_the_upgrade_guide_names_every_copier_migration_task_and_exclusion(
    entry, markdown
):
    inventory = copier_inventory(_ROOT)
    if inventory is None:
        pytest.skip(_TEMPLATE_ONLY)
    guide = entry["upgrade_guide"]
    assert guide in markdown, "%s does not exist" % guide
    findings = upgrade_findings(guide, markdown[guide], _ROOT, inventory)
    assert not findings, "\n".join(findings)


@pytest.mark.parametrize(
    "citation, cited",
    [
        ("`check_Q`", "check_Q"),
        ("check Q", "Q"),
        ("checks A, F and Q", "Q"),
        ("checks P–U", "Q"),
        ("checks P-U", "Q"),
        ("checks P to U", "Q"),
        ("checks A,\nF and Q", "Q"),
        ("checks P\nto U", "Q"),
        ("`check_nonesuch`", "check_nonesuch"),
        ("`check_AB`", "check_AB"),
        ("`check_A1`", "check_A1"),
        ("`check_A_helper`", "check_A_helper"),
        ("`check_Hx`", "check_Hx"),
        ("`check_VERSION`", "check_VERSION"),
    ],
)
def test_a_document_citing_a_check_that_does_not_exist_fails(
    tmp_path, manifest, policy, monkeypatch, citation, cited
):
    # A retired check may still have a definition; CHECKS decides whether it runs.
    monkeypatch.setattr(cs, "CHECKS", [(k, f) for k, f in cs.CHECKS if k != "Q"])
    for filename in ("guide.md", "guide.md.jinja"):
        doc = tmp_path / filename
        doc.write_text("The gate uses %s.\n" % citation, encoding="utf-8")
        with pytest.raises(AssertionError) as failure:
            gate.test_no_shipped_doc_cites_a_work_id_or_a_host_specific_string(
                manifest, policy, shipped_docs(tmp_path, policy["history_paths"])
            )
        assert filename in str(failure.value) and cited in str(failure.value)
        doc.unlink()


@pytest.mark.parametrize(
    "text, citations",
    [
        (
            "``` check_missing ```\nUses check_other.",
            [(1, "check_missing"), (2, "check_other")],
        ),
        ("```markdown\n```python\ncheck_missing\n```", []),
        (
            "~~~~text\n~~~\n~~~~ trailing\ncheck_missing\n~~~~\ncheck_other",
            [(6, "check_other")],
        ),
        ("- item\n\n  ```\n  check_missing\n  ```\ncheck_other", [(6, "check_other")]),
        ("> ```\n> check_missing\n> ```", []),
        ("- item\n\n    ```\n    check_missing\n    ```", []),
        (
            "- item\n2. ```\n   check_missing\n   ```\ncheck_other",
            [(5, "check_other")],
        ),
        (
            "> quote\n-\n  <?x\n  check_missing\ncheck_other",
            [(5, "check_other")],
        ),
        (
            "Prose <!-- hidden\ncheck_missing\n--> more\ncheck_other",
            [(4, "check_other")],
        ),
    ],
)
def test_check_citations_follow_shared_fence_boundaries(text, citations):
    findings = check_citation_findings([("guide.md", text)], set(), set())
    assert len(findings) == len(citations), findings
    for finding, (line, name) in zip(findings, citations, strict=True):
        assert finding.startswith("guide.md:%d: cites %s," % (line, name)), finding


@pytest.mark.parametrize("start", ["<details>", "<x-panel>"])
def test_check_citations_follow_blank_line_html_boundaries(start):
    documents = [("guide.md", start + "\ncheck_missing\n```\n\ncheck_other")]
    assert len(documents) == 1
    findings = check_citation_findings(documents, set(), set())
    assert len(findings) == 1, findings
    assert findings[0].startswith("guide.md:5: cites check_other,"), findings


def test_python_check_names_and_citation_exemptions(tmp_path):
    (tmp_path / "check_module.py").write_text(
        "def check_A1(): pass\n"
        "async def check_Hx(): pass\n"
        "class check_VERSION:\n"
        "    def check_A_helper(self): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "check_twin.py.jinja").write_text(
        "{% if\n enabled %}def check_unrendered(): pass{% endif %}\n"
        "{# a\n comment #}\n"
        "{{ preamble }}def check_twin_expression(): pass\n"
        "class check_twin_class:\n"
        "    async def check_twin_async(self): return '{{ value }}'\n"
        "def check_fused{{ suffix }}(): pass\n"
        "def {{ prefix }}check_prefixed(): pass\n"
        "def check_{{ middle }}ghost(): pass\n"
        "def f{{ suffix }}(): pass\n"
        "def check_kept{# a note #}(): pass\n",
        encoding="utf-8",
    )
    # Python binds the NFKC form: U+212A KELVIN SIGN spells check_Kelvin.
    (tmp_path / "check_kelvin.py").write_text(
        "def check_\u212aelvin(): pass\n", encoding="utf-8"
    )
    # A combining mark and a middle dot continue an identifier, and a
    # backslash continues the line, as Python's own grammar has it.
    (tmp_path / "check_grammar.py").write_text(
        "def check_e\u0301(): pass\n"
        "def check_l\u00b7l(): pass\n"
        "def \\\n check_cont(): pass\n"
        "async \\\n  def \\\n    check_async_cont(): pass\n",
        encoding="utf-8",
    )
    names = python_names(tmp_path)
    # An expression or statement tag at the edge of or inside a name leaves
    # that name unknown, never a guess; a comment renders to nothing.
    assert not names & {"check_fused", "check_prefixed", "check_ghost", "f"}
    assert {"check_kept", "check_Kelvin"} <= names
    assert {
        unicodedata.normalize("NFKC", "check_e\u0301"),
        "check_l\u00b7l",
        "check_cont",
        "check_async_cont",
    } <= names
    # A citation is read by the same grammar, and compared as Python binds it.
    assert not check_citation_findings(
        [("guide.md", "`check_e\u0301` and `check_l\u00b7l`")], set(), names
    )
    # A name that only ends in check_ is not a citation of one, however its
    # earlier part is spelt: a combining mark and a middle dot continue it.
    assert not check_citation_findings(
        [("guide.md", "`e\u0301check_missing` and `l\u00b7check_missing`")],
        set(),
        names,
    )
    assert {
        "check_module",
        "check_twin",
        "check_A1",
        "check_Hx",
        "check_VERSION",
        "check_A_helper",
        "check_unrendered",
        "check_twin_class",
        "check_twin_async",
        "check_twin_expression",
    } <= names
    assert not check_citation_findings(
        [("guide.md", "`%s`" % "`, `".join(sorted(names)))], set(), names
    )
    examples = (
        "module.check_missing; module.check_Q; check_missing=False; "
        "f(check_missing = 1); check_Q=1; a check WARN\n"
        "```python\ncheck_missing\ncheck Q\n```\n"
        "~~~text\ncheck_missing\n~~~\n"
    )
    assert check_citation_findings([("guide.md", examples)], set(), names) == []
    findings = check_citation_findings(
        [("guide.md", "check_missing == 1\nchecks U–P")], set(), names
    )
    assert len(findings) == 2 and all("guide.md:" in f for f in findings)
    spans = check_citation_findings(
        [("guide.md", "`check Q`\n`checks P-U`")], set(), names
    )
    assert [f.split(":")[:2] for f in spans] == [["guide.md", "1"], ["guide.md", "2"]]
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "check_broken.py").write_text("def (", encoding="utf-8")
    with pytest.raises(SyntaxError):
        python_names(broken)


def test_an_unparseable_python_twin_fails_closed_with_path_and_line(tmp_path):
    twin = tmp_path / "check_broken.py.jinja"
    twin.write_text(
        "{% if enabled %}\n{# note #}\ndef (\n{% endif %}\n", encoding="utf-8"
    )
    with pytest.raises(SyntaxError) as failure:
        python_names(tmp_path)
    assert failure.value.filename == str(twin)
    assert failure.value.lineno == 3


def _swap_after(text, openings, words):
    """*text* with the one of the two *words* that follows an opening replaced by
    the other, and how many were."""
    count = 0
    for opening in openings:
        head, *rest = text.split(opening)
        for part in rest:
            for word, other in (words, words[::-1]):
                if part.startswith(word):
                    part = other + part[len(word) :]
                    count += 1
                    break
            head += opening + part
        text = head
    return text, count


_READ_WORDS = ("is not read", "is read")
_SPACE_WORDS = ("with or without spaces", "only without spaces")


def _mark_openings(mark):
    return ["`%s` %s a name " % (mark, side) for side in ("before", "after")]


@pytest.mark.parametrize("mark", [".", "=", "=="])
def test_the_check_name_sentence_fails_when_a_mark_effect_is_inverted(manifest, mark):
    values = config_loader.resolve(
        manifest, config_loader.rows(_CHECK_NAME_GUIDE), config_loader.CONFIG_FILE
    )
    text = (_ROOT / values[_CHECK_NAME_GUIDE]).read_text(encoding="utf-8")
    _assert_check_name_sentence(text)
    inverted, count = _swap_after(text, _mark_openings(mark), _READ_WORDS)
    assert count == 1
    with pytest.raises(AssertionError, match="guide mark"):
        _assert_check_name_sentence(inverted)


@pytest.mark.parametrize("mark", [".", "=", "=="])
def test_the_check_name_sentence_fails_when_spacing_is_inverted(manifest, mark):
    values = config_loader.resolve(
        manifest, config_loader.rows(_CHECK_NAME_GUIDE), config_loader.CONFIG_FILE
    )
    text = (_ROOT / values[_CHECK_NAME_GUIDE]).read_text(encoding="utf-8")
    _assert_check_name_sentence(text)
    openings = [o + word + " " for o in _mark_openings(mark) for word in _READ_WORDS]
    inverted, count = _swap_after(text, openings, _SPACE_WORDS)
    assert count == 1
    with pytest.raises(AssertionError, match="guide mark"):
        _assert_check_name_sentence(inverted)


@pytest.mark.parametrize(
    "planted, exempt",
    [
        ("Delivered by CMP-1.S1 last week.", "Delivered by `CMP-1.S1` last week."),
        ("This works on this host only.", "```\nThis works on this host only.\n```"),
        # A port is read in raw text, so a fence does not exempt it; a
        # non-Markdown file that declares it does.
        ("Open http://127.0.0.1:59999 to see it.", None),
    ],
    ids=["work-id", "host-phrase", "undeclared-port"],
)
def test_a_planted_work_id_host_phrase_or_undeclared_port_reds_the_scan(
    tmp_path, manifest, policy, docs, planted, exempt
):
    mention = work_mention(manifest)
    source = dict(docs)["CONTRIBUTING.md"]
    doc = tmp_path / "CONTRIBUTING.md"

    def scan(text):
        # The copy is judged on its own tree: tmp_path holds no git work tree
        # and no non-Markdown file, so the port lookup walks it and finds none.
        doc.write_text(text, encoding="utf-8")
        found = shipped_docs(tmp_path, policy["history_paths"])
        return moment_and_host_findings(found, policy, mention, tmp_path)

    assert scan(source) == [], "the unplanted copy must be clean"
    findings = scan(source + "\n" + planted + "\n")
    assert len(findings) == 1, findings
    assert findings[0].startswith("CONTRIBUTING.md:"), findings
    if exempt is not None:
        assert scan(source + "\n" + exempt + "\n") == []
    else:
        port = _LOOPBACK_PORT.search(planted).group(1)
        (tmp_path / "serve.py").write_text("PORT = %s\n" % port, encoding="utf-8")
        assert scan(source + "\n" + planted + "\n") == []


def _planted_slice_id(manifest):
    """A concrete slice id built from the `work_naming` slice_id template."""
    return manifest["work_naming"]["slice_id"].replace("<n>", "1").replace("<m>", "1")


@pytest.mark.parametrize(
    "lines, expected",
    [
        # The span wraps across two lines: the id is code on both, no finding.
        (["Delivered as `see", "{id} here` today."], []),
        # Prose between two wrapped spans: the backticks on the middle line are
        # not a span, so the id is prose and is found on the middle line.
        (["Text `a", "b` then {id} then `c", "d` end."], [2]),
        # The id on the line after a wrapped span closes: the offset map must
        # name that line, not the line the span opened on.
        (["Text `a", "b` closes.", "Then {id} follows."], [3]),
        # An id fully on one line, outside any span, is found as before.
        (["Plain {id} prose."], [1]),
    ],
    ids=["id-in-wrapped-span", "id-between-spans", "id-after-span", "id-one-line"],
)
def test_the_work_id_scan_reads_code_spans_on_the_joined_paragraph(
    tmp_path, manifest, policy, lines, expected
):
    mention = work_mention(manifest)
    ident = _planted_slice_id(manifest)
    # A lead paragraph moves each case off line 1: a finding numbered from its
    # paragraph rather than its file then names the wrong line and fails.
    lead = ["Lead paragraph.", ""]
    text = "\n".join(line.replace("{id}", ident) for line in lead + lines) + "\n"
    findings = moment_and_host_findings([("GUIDE.md", text)], policy, mention, tmp_path)
    reds = [f for f in findings if "work id" in f]
    assert [int(f.split(":")[1]) for f in reds] == [n + len(lead) for n in expected], (
        findings
    )


_BLOCK_CASES = [
    # A stray backtick ends the block's own line and another follows the id on
    # the next line: joined, the pair would blank the id and the phrase.
    (["# T`", "Body {id}` here."], [2]),
    (["Title`", "=====", "Body {id}` here."], [3]),
    (["Title`", "-----", "Body {id}` here."], [3]),
    (["| a | b` |", "Body {id}` here."], [2]),
    # A thematic break ends the paragraph above it, so an opener there does
    # not pair with a backtick below it.
    (["Text `a", "***", "Body {id}` here."], [3]),
    (["Text `a", "___", "Body {id}` here."], [3]),
    (["- item `a", "---", "Body {id}` here."], [3]),
    # A quote opens a paragraph after a plain one; an unquoted line after a
    # quote is a lazy continuation, so a span wraps across the two.
    (["Text `a", "> Body {id}` here."], [2]),
    (["> Quote `a", "lazy {id}` b"], []),
    # A list item keeps its continuation lines, so a span may wrap inside it.
    (["- item `a", "  {id}` b"], []),
    (["- item `a", "  b` then {id}"], [2]),
    # A block opens 0 to 3 columns past the content column of the item it sits
    # in, so at the third level a break, an item or a heading at 4 spaces ends
    # the paragraph above it.
    (["- o", "  - i `a", "    ***", "    Body {id}` here."], [4]),
    (["- o", "  - i `a", "    - Body {id}` here."], [3]),
    (["- o", "  - i `a", "    # Body {id}` here."], [3]),
    # A deeper quote under a quote opens a paragraph of its own.
    (["> Quote `a", "> > Body {id}` here."], [2]),
    # Four columns past the content column of a top-level item is a
    # continuation line; so is a tab, which counts as four columns.
    (["- item `a", "    {id}` b"], []),
    (["Text `a", "\t***", "Body {id}` here."], []),
    # After a blank line, a column-0 paragraph closes the nested items above
    # it, so a 4-space `- x` in it is a continuation line, not an item.
    (["- o", "  - i", "    - j", "", "Top `a", "    - x` {id} `y"], [6]),
    # An item's content column follows its marker's width and gap: five or
    # more spaces after `10.` count as one, so its column is 4; after `-` it
    # is 2; and a tab after the marker runs to the next multiple of 4 columns
    # of the line.
    (["10.      o `a", "      - Body {id}` here."], [2]),
    (["-     o `a", "      - x` {id} `y"], [2]),
    (["-\to `a", "        - x` {id} `y"], [2]),
    # A quote's content may sit up to 3 spaces past its mark, so `>  >` is a
    # deeper quote; a list inside a quote keeps its columns line to line.
    (["> Quote `a", ">  > Body {id}` here."], [2]),
    (["> - o", ">   - i `a", ">     - Body {id}` here."], [3]),
    # An unquoted line under a quote sits outside the quote's items, so a
    # 4-space `- x` there is a lazy continuation, not a nested item.
    (["> - o `a", "    - x` {id} `y"], [2]),
    (["> - o", ">   - i `a", "    - x` {id} `y"], [3]),
    # A tab after a quote mark counts to the next multiple of 4 columns of the
    # line, and the mark takes one of them as its optional space.
    (["> t `a", ">\t  > x` {id} `y"], [2]),
    (["> Quote `a", "> \t> Body {id}` here."], [2]),
    (["> t", ">\t- Body `b", ">       - {id}` x"], [3]),
    # An unquoted line that is no lazy continuation closes the quote and its
    # items, so a 5-space `- x` under the paragraph after it continues it.
    (["> - o", "  # H", "  text `b", "     - x` {id} `y"], [4]),
    # A quote inside a list item keeps the item's column: the break at that
    # column ends the quote (a break is never lazy) and opens inside the item.
    (["10. o", "    > q `a", "    ***", "    Body {id}` here."], [4]),
    (["10. o", "    > - q `a", "    ***", "    Body {id}` here."], [4]),
    (["10. o", "    > q `a", "    > r {id}` b"], []),
    # A line 4 or more columns past its container's column, after a blank
    # line, is indented code: a block of its own that the first line under 4
    # columns past the container closes, so its backtick pairs with nothing.
    (["p", "", "    code `a", "Body {id}` here."], [4]),
    (["- o", "", "      code `a", "  Body {id}` here."], [4]),
    # A blank line keeps the items open, so the paragraph after it sits in
    # its item; a lazy line keeps the open items, so a sub-item after it opens
    # inside them.
    (["- o", "", "    p `a", "  {id}` b"], []),
    (["- o", "  - i `a", "lazy", "    - x {id}` y"], [4]),
    # Under a paragraph that holds text the same line is a continuation, in an
    # item as at the top level.
    (["Text `a", "    {id}` b"], []),
    (["- o `a", "      {id}` b"], []),
    # A blank quoted line ends the quoted paragraph, so the unquoted line
    # after it is no lazy continuation and its items are closed.
    (["> q", ">", "text `a", "> more {id}` b"], [4]),
    (["> - o", ">", "  text", "> p `a", ">     - x {id}` y"], []),
    # A setext underline needs a paragraph line with text above it: after a
    # blank line `===` is text, so the 4-space line after it continues it and
    # its backtick pairs with the one before the id.
    (["Lead.", "", "===", "    a `b", "c` {id} `d"], [5]),
    # A line that opens two containers (`- - o`, `1. - o`, `> - - o`) leaves
    # the innermost item's content column in force: the 6-space line after the
    # blank is a paragraph of the inner item, not indented code of the outer.
    (["- - o", "", "      a `", "    c` {id} `"], [4]),
    (["1. - o", "", "       a `", "     c` {id} `"], [4]),
    (["> - - o", ">", ">       a `", ">     c` {id} `"], [4]),
    # An item that holds a heading or a break is closed after it: the line
    # after it is no lazy continuation, so the 4-space line is plain text
    # under a paragraph, not an item.
    (["- # H", "x `", "    - y` {id} `"], [3]),
    (["- ***", "x `", "    - y` {id} `"], [3]),
    # Only an ordered item numbered 1 and holding text may interrupt a
    # paragraph; `10.` and an empty `*` are text of it.
    (["x `", "10. y` {id} `"], [2]),
    (["x `", "* ", "y` {id} `"], [3]),
    (["x `", "1. y` {id} `"], []),
    # A blank line keeps indented code open, so a span wraps across it.
    (["p", "", "    code `a", "", "    more` {id} `y"], [5]),
    # An unquoted line does not continue a quote's indented code: it is a
    # block of its own, so the backtick before it pairs with nothing after.
    (["> p", ">", ">     code `a", "      x` {id} `y"], []),
    # A quote mark 4 or more columns in is text, not a quote: it is indented
    # code, so the line under it is a paragraph of its own.
    (["> a", ">", "    > b `", "c` {id} `"], []),
    # A marker after a quote mark opens an item in that quote, which a
    # paragraph above does not limit: `10.` here is an item, and its nested
    # item and its quote close the paragraphs they follow.
    (["x", "> 10. y `", ">     - z` {id} `"], []),
    (["> x `", "10. y` {id} `"], []),
    (["- > q `", "  > r` {id} `"], [2]),
    # A marker takes the columns up to its content column and the rest of the
    # line keeps its own: five or more spaces after it leave indented code, so
    # its backtick pairs with nothing and the id in it is read; one to four
    # spaces leave item text, so the span wraps onto the next line. A tab
    # counts to the next multiple of 4 columns of the line.
    (["-      `{id}", "  2. `"], [1]),
    (["-     `{id}", "  2. `"], [1]),
    (["-    `{id}", "     2. `"], []),
    (["- `{id}", "  2. `"], []),
    (["-\t\t`{id}", "  2. `"], [1]),
    (["-\t`{id}", "    2. `"], []),
    # An empty item holds no text, so a line indented under it is no
    # continuation: at 4 columns past the item it is indented code.
    (["-  ", "      `{id}", "z `"], [2]),
    # A setext underline closes the paragraph it sits under inside an item,
    # but a line outside the paragraph's containers is lazy text: it never
    # underlines, so the span wraps across it.
    (["- y `a", "  ===", "  b {id}` c"], [3]),
    (["- y `a", "  ---", "  b {id}` c"], [3]),
    (["> y `a", "===", "b {id}` c"], []),
    (["- y `a", "      ===", "  b {id}` c"], []),
]
_BLOCK_IDS = [
    "atx-heading",
    "setext-equals",
    "setext-dashes",
    "table-row",
    "thematic-break-stars",
    "thematic-break-underscores",
    "thematic-break-after-item",
    "quote-after-text",
    "quote-lazy-continuation",
    "list-item-wrapped-span",
    "list-item-id-after-span",
    "third-level-thematic-break",
    "third-level-list-item",
    "third-level-heading",
    "quote-under-quote",
    "item-four-space-continuation",
    "tab-before-break-continues",
    "blank-closes-nested-items",
    "wide-ordered-marker",
    "wide-gap-counts-one",
    "tab-after-marker",
    "spaced-quote-under-quote",
    "list-inside-quote",
    "lazy-line-under-quoted-item",
    "lazy-line-under-nested-quoted-item",
    "tab-after-quote-mark",
    "tab-between-quote-marks",
    "tab-before-quoted-item",
    "unquoted-block-closes-quote",
    "quote-in-item-then-break",
    "list-in-quote-in-item-then-break",
    "quote-in-item-continues",
    "indented-code-after-blank",
    "indented-code-in-item",
    "blank-keeps-item-open",
    "lazy-line-keeps-items",
    "four-spaces-after-text-continues",
    "six-spaces-in-item-continues",
    "blank-quoted-line-ends-lazy",
    "blank-quoted-line-closes-items",
    "underline-after-blank-is-text",
    "two-markers-one-line",
    "ordered-then-bullet-one-line",
    "two-markers-in-quote",
    "item-heading-closes-item",
    "item-break-closes-item",
    "numbered-ten-continues-paragraph",
    "empty-item-continues-paragraph",
    "numbered-one-interrupts",
    "blank-keeps-indented-code-open",
    "unquoted-line-ends-quoted-code",
    "quote-mark-four-columns-in-is-code",
    "item-in-fresh-quote-may-be-ten",
    "unmatched-quote-leaves-ten-an-item",
    "quote-inside-item",
    "six-spaces-after-marker-is-code",
    "five-spaces-after-marker-is-code",
    "four-spaces-after-marker-is-text",
    "one-space-after-marker-is-text",
    "two-tabs-after-marker-is-code",
    "one-tab-after-marker-is-text",
    "empty-item-holds-no-text",
    "underline-closes-item-paragraph",
    "dashes-underline-closes-item-paragraph",
    "lazy-equals-is-not-an-underline",
    "four-columns-in-equals-is-not-an-underline",
]


@pytest.mark.parametrize("lines, expected", _BLOCK_CASES, ids=_BLOCK_IDS)
def test_a_heading_setext_title_or_table_row_ends_its_paragraph_for_the_work_id_scan(
    tmp_path, manifest, policy, lines, expected
):
    mention = work_mention(manifest)
    ident = _planted_slice_id(manifest)
    lead = ["Lead paragraph.", ""]
    text = "\n".join(line.replace("{id}", ident) for line in lead + lines) + "\n"
    findings = moment_and_host_findings([("GUIDE.md", text)], policy, mention, tmp_path)
    reds = [f for f in findings if "work id" in f]
    assert [int(f.split(":")[1]) for f in reds] == [n + len(lead) for n in expected], (
        findings
    )


@pytest.mark.parametrize(
    "lines, expected",
    [
        (["# T`", "Works on this host` only."], [2]),
        (["Title`", "=====", "Works on this host` only."], [3]),
        (["| a | b` |", "Works on this host` only."], [2]),
        (["- item `a", "  on this host` b"], []),
        (["Text `a", "***", "Works on this host` only."], [3]),
        (["Text `a", "> Works on this host` only."], [2]),
        (["- o", "  - i `a", "    ***", "    Works on this host` only."], [4]),
        (["p", "", "    code `a", "Works on this host` only."], [4]),
    ],
    ids=[
        "atx-heading",
        "setext",
        "table-row",
        "list-item-wrapped-span",
        "thematic-break",
        "quote-after-text",
        "third-level-thematic-break",
        "indented-code",
    ],
)
def test_a_block_line_does_not_pair_its_backtick_with_the_next_line_for_the_phrase_scan(
    tmp_path, manifest, policy, lines, expected
):
    mention = work_mention(manifest)
    lead = ["Lead paragraph.", ""]
    text = "\n".join(lead + lines) + "\n"
    findings = moment_and_host_findings([("GUIDE.md", text)], policy, mention, tmp_path)
    reds = [f for f in findings if "on this host" in f]
    assert [int(f.split(":")[1]) for f in reds] == [n + len(lead) for n in expected], (
        findings
    )


def test_a_quote_mark_is_dropped_only_from_the_start_of_a_line():
    # A `>` later in a line is text: dropping it would change the prose the
    # scans and the corpus read.
    assert [p[2] for p in _paragraphs([("G.md", 3, "a -> b <x> c")])] == [
        "a -> b <x> c"
    ]
    assert [p[2] for p in _paragraphs([("G.md", 3, "> > a -> b")])] == ["a -> b"]


# A report of a change names the moment it describes, so it is history. Each
# planted form pairs with a fragment of the manifest reason that refuses it.
# test_copier_generation.py plants this same list in a generated project, so a
# form added here is one its own gate must refuse too.
REPORT_FORMS = [
    ("The loader now uses a stricter reader.", "temporal implementation claim"),
    ("Now reads the manifest first.", "temporal implementation claim"),
    ("Since the rewrite the gate no longer accepts blank paths.", "temporal negative"),
    ("No longer rejects a blank path.", "temporal negative"),
    ("The key was renamed to timeout.", "passive modification report"),
    ("Was moved from the old file.", "passive modification report"),
    ("The flag has been renamed to timeout.", "passive modification report"),
    ("Has been moved from the old file.", "passive modification report"),
    ("The flag is no longer used.", "temporal negative"),
    ("IS NO LONGER USED by the gate.", "temporal negative"),
    ("The job now runs the gate first.", "temporal implementation claim"),
    ("NOW RUNS the gate first.", "temporal implementation claim"),
]


@pytest.mark.parametrize(
    "planted, reason",
    REPORT_FORMS,
    ids=[
        "now-lower",
        "now-upper",
        "no-longer-mid",
        "no-longer-upper",
        "renamed",
        "moved",
        "has-been-renamed",
        "has-been-moved-upper",
        "no-longer-used",
        "no-longer-used-upper",
        "now-runs",
        "now-runs-upper",
    ],
)
def test_a_planted_report_of_a_change_reds_the_scan_with_path_line_and_reason(
    tmp_path, manifest, policy, docs, planted, reason
):
    assert policy["forbidden_phrases"], "a scan with no phrase judges nothing"
    mention = work_mention(manifest)
    source = dict(docs)["CONTRIBUTING.md"]
    assert source.strip(), "the planted guide must be non-empty"
    doc = tmp_path / "CONTRIBUTING.md"

    def scan(text):
        doc.write_text(text, encoding="utf-8")
        found = shipped_docs(tmp_path, policy["history_paths"])
        assert found, "a pass over zero documents is a failure"
        return moment_and_host_findings(found, policy, mention, tmp_path)

    assert scan(source) == [], "the unplanted copy must be clean"
    text = source + "\n" + planted
    line = len(text.split("\n"))
    findings = scan(text + "\n")
    assert len(findings) == 1, findings
    assert findings[0].startswith("CONTRIBUTING.md:%d:" % line), findings
    assert reason in findings[0], findings
    for exempt in (
        "`%s`" % planted,
        "```\n%s\n```" % planted,
        "~~~\n%s\n~~~" % planted,
    ):
        assert scan(source + "\n" + exempt + "\n") == [], exempt
    history = tmp_path / "docs" / "design"
    history.mkdir(parents=True)
    (history / "plan.md").write_text(planted + "\n", encoding="utf-8")
    assert scan(source) == [], "a history document may report a change"


@pytest.mark.parametrize(
    "planted, reason",
    [
        ("The loader now\nuses a stricter reader.", "temporal implementation"),
        ("The loader NOW\n  USES a stricter reader.", "temporal implementation"),
        ("The gate no\nlonger accepts blanks.", "temporal negative"),
        ("The flag is no longer\nused.", "temporal negative"),
        ("The key has been\nrenamed to timeout.", "passive modification"),
        ("The job now\nruns the gate.", "temporal implementation"),
        ("- The job now\n  runs the gate.", "temporal implementation"),
        ("> The job now\n> runs the gate.", "temporal implementation"),
    ],
    ids=[
        "now-uses",
        "now-uses-upper-indented",
        "no-longer-accepts",
        "no-longer-used",
        "has-been-renamed",
        "now-runs",
        "list-item",
        "quote",
    ],
)
def test_a_report_hard_wrapped_across_two_lines_reds_at_its_first_line(
    tmp_path, manifest, policy, docs, planted, reason
):
    """The scan reads each paragraph with its line breaks joined, so where a
    hard wrap falls cannot hide a report; the finding names the line the
    match starts on."""
    source = dict(docs)["CONTRIBUTING.md"]
    first = len(source.split("\n")) + 1
    doc = tmp_path / "CONTRIBUTING.md"

    def scan(text):
        doc.write_text(text, encoding="utf-8")
        found = shipped_docs(tmp_path, policy["history_paths"])
        assert found, "a pass over zero documents is a failure"
        return moment_and_host_findings(found, policy, work_mention(manifest), tmp_path)

    assert scan(source) == [], "the unplanted copy must be clean"
    findings = scan(source + "\n" + planted + "\n")
    assert len(findings) == 1, findings
    assert findings[0].startswith("CONTRIBUTING.md:%d:" % first), findings
    assert reason in findings[0], findings
    assert "\n" not in findings[0], "a finding is one line"
    fenced = scan(source + "\n```\n" + planted + "\n```\n")
    assert fenced == [], "a fence is an illustration"


def _scan_planted(tmp_path, manifest, policy, docs, planted):
    """Findings for the shipped CONTRIBUTING.md with *planted* appended, after
    proving the unplanted copy is clean; also the line the plant starts on."""
    source = dict(docs)["CONTRIBUTING.md"]
    doc = tmp_path / "CONTRIBUTING.md"

    def scan(text):
        doc.write_text(text, encoding="utf-8")
        found = shipped_docs(tmp_path, policy["history_paths"])
        assert found, "a pass over zero documents is a failure"
        return moment_and_host_findings(found, policy, work_mention(manifest), tmp_path)

    assert scan(source) == [], "the unplanted copy must be clean"
    return scan(source + "\n" + planted + "\n"), len(source.split("\n")) + 1


@pytest.mark.parametrize(
    "planted, first_line_offset",
    [
        ("The agent runs on this\nhost only.", 0),
        ("The agent runs on\n  this   host only.", 0),
        ("The agent runs\non\nthis\nhost only.", 1),
        ("Look at this\nhost's disk.", 0),
    ],
    ids=["one-wrap", "indent-and-doubled-space", "wrap-every-word", "apostrophe"],
)
def test_a_literal_space_phrase_split_by_a_hard_wrap_reds_at_its_first_word(
    tmp_path, manifest, policy, docs, planted, first_line_offset
):
    """A configured phrase with a literal space is matched over the paragraph
    with each whitespace run read as one space, and the finding names the line
    the phrase starts on, not the line it ends on."""
    findings, first = _scan_planted(tmp_path, manifest, policy, docs, planted)
    assert len(findings) == 1, findings
    assert findings[0].startswith("CONTRIBUTING.md:%d:" % (first + first_line_offset))
    assert "a claim about one machine" in findings[0], findings
    assert "\n" not in findings[0], "a finding is one line"


@pytest.mark.parametrize(
    "planted",
    [
        "Quote `the loader now\nuses a reader` here.",
        "Quote `the loader now\n  uses a reader` and `a\nsecond` span.",
        "Quote ``the loader ` now\nuses a reader`` here.",
        "Quote `on this\nhost` here.",
        "`the loader now\nuses a reader`",
    ],
    ids=["one-span", "two-spans", "double-backtick", "phrase-in-span", "whole-line"],
)
def test_a_report_quoted_in_a_code_span_wrapped_across_lines_is_exempt(
    tmp_path, manifest, policy, docs, planted
):
    """Code spans are illustrations, as the line scan treated them, even where
    the span wraps."""
    findings, _first = _scan_planted(tmp_path, manifest, policy, docs, planted)
    assert findings == [], findings


@pytest.mark.parametrize(
    "planted, count",
    [
        ("A `span` is fine; the loader now\nuses a reader.", 1),
        ("A `a\nb` span, then the loader now\nuses a reader.", 1),
        ("A stray ` then the loader now\nuses it.", 1),
        ("A `` pair `\nthe loader now\nuses it.", 1),
        ("An escaped \\`tick the loader now\nuses it\\`.", 1),
        ("`x` the loader now\nuses `y` and the gate no\nlonger accepts z.", 2),
        ("Use `C:\\` then the loader now\nuses a reader, see `z`.", 1),
        ("A trailing `\\` is fine.\nThe loader now uses a reader, see `z`.", 1),
    ],
    ids=[
        "span-before",
        "wrapped-span-before",
        "unmatched-opener",
        "unequal-runs",
        "escaped-ticks",
        "two-reports-around-spans",
        "backslash-ends-span",
        "lone-backslash-span",
    ],
)
def test_a_real_wrapped_report_beside_code_spans_still_reds(
    tmp_path, manifest, policy, docs, planted, count
):
    findings, _first = _scan_planted(tmp_path, manifest, policy, docs, planted)
    assert len(findings) == count, findings


@pytest.mark.parametrize(
    "text, blanked",
    [
        ("a `b` c", "a     c"),
        ("a `b\nc` d", "a   \n   d"),
        ("a ``b ` c`` d", "a" + " " * 11 + "d"),
        ("a `b`` c", "a `b`` c"),
        ("a \\`b` c", "a \\`b` c"),
        ("a \\``b`` c", "a \\``b`` c"),
        ("a `C:\\` b `y`", "a " + " " * 5 + " b " + " " * 3),
    ],
    ids=[
        "one",
        "wrapped",
        "longer-run-inside",
        "unequal",
        "escaped",
        "half-escaped",
        "backslash-inside-span",
    ],
)
def test_blank_code_spans_follows_the_commonmark_run_rule(text, blanked):
    assert _blank_code_spans(text) == blanked
    assert len(_blank_code_spans(text)) == len(text), "offsets must not move"


@pytest.mark.parametrize(
    "text",
    [
        "A widget that is now\n\nUses are listed below.",
        "The step now\n## Uses of the gate",
        "The step now\n- uses nothing here",
        "A cell reads now\n| uses | x |",
    ],
    ids=["blank-line", "heading", "list-item", "table-row"],
)
def test_a_paragraph_break_between_two_words_is_not_a_hard_wrap(
    tmp_path, manifest, policy, docs, text
):
    """Joining stops at a blank line, heading, list item, table row or fence."""
    doc = tmp_path / "CONTRIBUTING.md"
    doc.write_text(dict(docs)["CONTRIBUTING.md"] + "\n" + text + "\n", encoding="utf-8")
    found = shipped_docs(tmp_path, policy["history_paths"])
    assert (
        moment_and_host_findings(found, policy, work_mention(manifest), tmp_path) == []
    )


def test_every_report_in_one_paragraph_is_a_finding_at_its_own_line(
    tmp_path, manifest, policy, docs
):
    """One paragraph may hold several reports that one expression refuses, so
    each match is a finding, not only the paragraph's first."""
    source = dict(docs)["CONTRIBUTING.md"]
    first = len(source.split("\n")) + 1
    doc = tmp_path / "CONTRIBUTING.md"
    doc.write_text(
        source + "\n" + "\n".join(form for form, _ in REPORT_FORMS) + "\n",
        encoding="utf-8",
    )
    found = shipped_docs(tmp_path, policy["history_paths"])
    assert found, "a pass over zero documents is a failure"
    findings = moment_and_host_findings(found, policy, work_mention(manifest), tmp_path)
    assert len(findings) == len(REPORT_FORMS), findings
    for offset, (form, reason) in enumerate(REPORT_FORMS):
        where = "CONTRIBUTING.md:%d:" % (first + offset)
        hit = [f for f in findings if f.startswith(where)]
        assert len(hit) == 1 and reason in hit[0], (form, findings)


def test_a_match_opening_on_a_line_break_is_reported_at_its_word(
    tmp_path, manifest, policy, docs
):
    """A home-directory pattern opens on the whitespace before the path; when a
    wrap puts the path at a line start, the finding names the path's line, not
    the line the break ends."""
    source = dict(docs)["CONTRIBUTING.md"]
    path_line = len(source.split("\n")) + 2
    doc = tmp_path / "CONTRIBUTING.md"
    doc.write_text(source + "\nSee\n/home/someone/notes for it.\n", encoding="utf-8")
    found = shipped_docs(tmp_path, policy["history_paths"])
    assert found, "a pass over zero documents is a failure"
    findings = moment_and_host_findings(found, policy, work_mention(manifest), tmp_path)
    assert len(findings) == 1, findings
    assert findings[0].startswith("CONTRIBUTING.md:%d:" % path_line), findings
    assert "home-directory" in findings[0], findings


def test_the_patterns_are_data_two_synthetic_policies_give_two_verdicts(tmp_path):
    def policy_for(pattern):
        return drift_policy(
            {
                "doc_drift": {
                    "history_paths": ["history/"],
                    "forbidden_phrases": {pattern: "a synthetic reason"},
                }
            }
        )

    found = [("guide.md", "A widget sits beside a gadget.\n")]
    never = work_mention(load_manifest(_ROOT))
    widget = moment_and_host_findings(found, policy_for(r"\bwidget\b"), never, tmp_path)
    gadget = moment_and_host_findings(found, policy_for(r"\bgadget\b"), never, tmp_path)
    assert [f.split(" -- ")[0] for f in widget] == ["guide.md:1: 'widget'"], widget
    assert [f.split(" -- ")[0] for f in gadget] == ["guide.md:1: 'gadget'"], gadget


@pytest.mark.parametrize(
    "path, phrase",
    [
        ("docs/reference/settings.md", "no longer reads"),
        ("docs/guides/limits-and-troubleshooting.md", "nothing was changed"),
    ],
    ids=["settings", "limits"],
)
def test_a_real_present_claim_in_the_corpus_stays_accepted(
    manifest, policy, path, phrase
):
    text = (_ROOT / path).read_text(encoding="utf-8")
    prose = "\n".join(cs._prose_lines(text))
    assert phrase in prose, "the present claim must sit in prose, not a span"
    found = [(path, text)]
    assert moment_and_host_findings(found, policy, work_mention(manifest), _ROOT) == []


def _default_only_test() -> str:
    """A Jinja test, on a scalar question, that holds under the question
    defaults and fails under some other answer set."""
    import test_reference_drift as reference

    questions = reference.copier_questions(_ROOT)
    defaults = reference.complete_answers(questions, {})
    sets = _answer_sets(str(_ROOT))
    for name, value in defaults.items():
        if isinstance(value, (bool, str)) and any(a[name] != value for a in sets):
            return "%s == %s" % (name, json.dumps(value))
    raise AssertionError("no scalar question has an answer other than its default")


def test_manifest_slug_substitution_walks_values() -> None:
    manifest = {
        "name": "template_slug",
        "template_slug": "unchanged",
        "nested": [{"path": "~/.cache/template_slug/template_slug-tests"}],
        "scalars": [None, True, False, 4, 2.5],
    }
    assert _manifest_with_slug(manifest, "template_slug", "answer_slug") == {
        "name": "answer_slug",
        "template_slug": "unchanged",
        "nested": [{"path": "~/.cache/answer_slug/answer_slug-tests"}],
        "scalars": [None, True, False, 4, 2.5],
    }
    assert manifest["name"] == "template_slug"
    assert manifest["nested"][0]["path"] == "~/.cache/template_slug/template_slug-tests"


@pytest.mark.parametrize(
    "entry, expected",
    [
        ("a reason", "needs an object"),
        ({"reason": " "}, "non-blank reason"),
        ({"reason": "why", "extra": True}, "needs an object"),
        ({"reason": "why", "matches_when": {}}, "must be a list"),
        ({"reason": "why", "matches_when": [True]}, "must be an object"),
        (
            {"answer": "missing_question", "is": True},
            "unknown Copier answer",
        ),
        ({"answer": "shell", "unknown": True}, "exactly one op"),
        ({"answer": "shell", "is": True, "is_not": False}, "exactly one op"),
        ({"answer": "shell"}, "exactly one op"),
        ({"answer": "shell", "has": True}, "needs a list answer"),
    ],
)
def test_manifest_exemptions_refuse_malformed_entries(
    entry: Any, expected: str
) -> None:
    if isinstance(entry, dict) and "answer" in entry:
        entry = {"reason": "why", "matches_when": [entry]}
    error = _manifest_exemption_error(entry, {"shell": {}}, [{"shell": True}])
    assert expected in error


@pytest.mark.parametrize(
    "condition, expected",
    [
        ({"answer": "scalar", "is": "chosen"}, True),
        ({"answer": "scalar", "is": "other"}, False),
        ({"answer": "scalar", "is_not": "other"}, True),
        ({"answer": "scalar", "is_not": "chosen"}, False),
        ({"answer": "items", "has": "chosen"}, True),
        ({"answer": "items", "has": "other"}, False),
        ({"answer": "items", "lacks": "other"}, True),
        ({"answer": "items", "lacks": "chosen"}, False),
    ],
)
def test_manifest_conditions_evaluate_each_closed_operator(
    condition: dict[str, Any], *, expected: bool
) -> None:
    answers = {"scalar": "chosen", "items": ["chosen"]}
    assert _manifest_condition_matches(condition, answers) is expected


@pytest.mark.parametrize(
    "conditions, differences, expected",
    [
        (None, [{"/parent"}, {"/parent/leaf"}], ""),
        (None, [set(), {"/parent/leaf"}], "add matches_when"),
        (None, [set(), set()], "add matches_when"),
        ([{"answer": "shell", "is": True}], [set(), {"/parent"}], ""),
        (
            [{"answer": "shell", "is": True}],
            [{"/parent/leaf"}, {"/parent"}],
            "differs where matches_when holds under 1 of 2 answer sets; example:",
        ),
        (
            [{"answer": "shell", "is": "unavailable"}],
            [set(), {"/parent"}],
            "vacuous exemption",
        ),
        ([{"answer": "shell", "is": True}], [set(), set()], "stale exemption"),
        (
            [{"answer": "shell", "is": True}],
            [{"/parent/leaf"}, set()],
            "stale exemption",
        ),
        (
            [{"answer": "shell", "is": True}, {"answer": "items", "has": "x"}],
            [{"/parent"}, {"/parent"}],
            "vacuous exemption",
        ),
        (
            [{"answer": "shell", "is": True}, {"answer": "items", "lacks": "x"}],
            [set(), {"/parent"}],
            "",
        ),
    ],
)
def test_manifest_exemptions_judge_every_answer_set(
    conditions: list[dict[str, Any]] | None,
    differences: list[set[str]],
    expected: str,
) -> None:
    entry: dict[str, Any] = {"reason": "intentional difference"}
    if conditions is not None:
        entry["matches_when"] = conditions
    answers = [{"shell": True, "items": []}, {"shell": False, "items": ["x"]}]
    findings = _manifest_exemption_findings(
        "/parent/leaf", entry, answers, differences, [True] * len(answers)
    )
    if expected:
        assert any("/parent/leaf" in f and expected in f for f in findings)
    else:
        assert findings == []


def test_a_missing_parent_cannot_credit_an_absent_exempted_child() -> None:
    ours = {"parent": {"null": None, "a/b~c": 1}}
    assert _manifest_path_exists(ours, "/parent/null")
    assert _manifest_path_exists(ours, "/parent/a~1b~0c")
    assert not _manifest_path_exists(ours, "/parent/absent")
    findings = _manifest_exemption_findings(
        "/parent/absent",
        {"reason": "not a real difference"},
        [{"shell": True}],
        [{"/parent"}],
        [False],
    )
    assert len(findings) == 1
    assert (
        "/parent/absent matches under 1 of 1 answer sets; add matches_when"
        in findings[0]
    )


@pytest.mark.parametrize(
    "plant",
    [
        "comment",
        "if-false",
        "extra-entry",
        "reworded",
        "answer-dependent-if",
    ],
)
def test_a_twin_entry_outside_the_render_reds_the_parity_check(policy, plant):
    """Each fault is invisible to a substring search of the source and red to
    the render: an entry kept only in a Jinja comment or a false block, an
    entry only the twin holds, an entry whose reason the twin rewords, and an
    entry kept in a block that holds under the question defaults only."""
    twin = _ROOT / "config" / "project.json.jinja"
    if not twin.is_file():
        pytest.skip(_TEMPLATE_ONLY)
    entries = policy["forbidden_phrases"]
    source = twin.read_text(encoding="utf-8")
    assert _twin_phrase_findings(source, entries) == [], "the unplanted twin is clean"
    regex, reason = entries[-1]
    line = "%s: %s" % (json.dumps(regex.pattern), json.dumps(reason))
    assert source.count(line) == 1, "the planted line must be in the twin once"
    # The comma that joins the last entry to the one before it moves with it,
    # so the planted twin still renders as JSON.
    at = source.index(line)
    before = source[:at].rstrip()
    assert before.endswith(","), "the last entry must follow another"
    held = source[len(before) - 1 : at + len(line)]
    if plant == "comment":
        bad = source.replace(held, "{# " + held + " #}")
    elif plant == "if-false":
        bad = source.replace(held, "{% if false %}" + held + "{% endif %}")
    elif plant == "extra-entry":
        bad = source.replace(held, held + ', "(?i)\\\\bplanted\\\\b": "r"')
    elif plant == "answer-dependent-if":
        bad = source.replace(
            held, "{% if " + _default_only_test() + " %}" + held + "{% endif %}"
        )
    else:
        bad = source.replace(
            line, "%s: %s" % (json.dumps(regex.pattern), json.dumps(reason + " x"))
        )
    assert bad != source, "the plant must change the twin"
    found = _twin_phrase_findings(bad, entries)
    assert len(found) == 1, found


def test_the_policy_is_read_through_the_loader(monkeypatch):
    resolved = []
    read = []
    real_resolve = config_loader.resolve
    real_read = config_loader.read

    def resolve_spy(loaded, keys, where, *args, **kwargs):
        keys = tuple(keys)
        resolved.append({key.path for key in keys})
        return real_resolve(loaded, keys, where, *args, **kwargs)

    def read_spy(root, relpath=config_loader.CONFIG_FILE):
        read.append(relpath)
        return real_read(root, relpath)

    monkeypatch.setattr(config_loader, "resolve", resolve_spy)
    monkeypatch.setattr(config_loader, "read", read_spy)
    drift_policy(load_manifest(_ROOT))
    assert read == [config_loader.CONFIG_FILE]
    assert resolved == [{(_BLOCK, _HISTORY_KEY), (_BLOCK, "forbidden_phrases")}]
    assert resolved[0] <= {key.path for key in config_loader.KEYS}


def test_a_loader_refusal_is_a_doc_drift_config_error():
    with pytest.raises(DocDriftConfigError, match="doc_drift.forbidden_phrases"):
        drift_policy(
            {"doc_drift": {"history_paths": ["h/"], "forbidden_phrases": ["x"]}}
        )


def test_a_planted_history_entry_in_a_twin_reds_the_scan(tmp_path):
    entry = "- **A template fix (KEEL-PLANTED-1).**"
    (tmp_path / "CHANGELOG.md").write_text(
        "## [Unreleased]\n\n%s\n" % entry, encoding="utf-8"
    )
    twin = tmp_path / "CHANGELOG.md.jinja"
    twin.write_text("## [Unreleased]\n- Generated.\n", encoding="utf-8")
    assert leaked_history_findings(tmp_path, ("CHANGELOG.md",)) == ([], 1)
    twin.write_text("## [Unreleased]\n%s\n- Generated.\n" % entry, encoding="utf-8")
    findings, pairs = leaked_history_findings(tmp_path, ("CHANGELOG.md",))
    assert pairs == 1 and len(findings) == 1, findings
    assert "CHANGELOG.md.jinja:2:" in findings[0] and "KEEL-PLANTED-1" in findings[0]


def test_a_planted_citation_of_a_never_shipped_document_reds_the_scan(exclusion_tree):
    findings = _planted_exclusion_findings(
        exclusion_tree, "CONTRIBUTING.md", "See `docs/secret.md` for why.\n"
    )
    assert len(findings) == 1 and "docs/secret.md" in findings[0], findings


@pytest.fixture
def exclusion_tree(tmp_path):
    if not (_ROOT / "copier.yml").is_file():
        pytest.skip(_TEMPLATE_ONLY)
    (tmp_path / "copier.yml").write_text(
        '_exclude: ["copier.yml", "docs/private/", "docs/secret.md"]\n'
        '_templates_suffix: ".jinja"\n_answers_file: ".copier-answers.yml"\n',
        encoding="utf-8",
    )
    cabinet = tmp_path / "docs" / "private"
    cabinet.mkdir(parents=True)
    (cabinet / "existing.md").write_text("private\n", encoding="utf-8")
    return tmp_path


def _planted_exclusion_findings(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    excluded = never_shipped_docs(root)
    assert excluded is not None
    return excluded_citation_findings([(path, target.read_text())], excluded)


def test_non_docs_exclusions_are_outside_the_citation_gate(exclusion_tree):
    config = exclusion_tree / "copier.yml"
    config.write_text(
        config.read_text().replace(
            '"docs/secret.md"', '"docs/secret.md", ".venv", "wiki/corpus.json"'
        ),
        encoding="utf-8",
    )
    text = "Use .venv and wiki/corpus.json.\n"
    (exclusion_tree / "guide.md").write_text(text, encoding="utf-8")
    venv = exclusion_tree / ".venv"
    venv.mkdir()
    (venv / "probe.py").write_text("# docs/private/existing.md\n")
    excluded = never_shipped_docs(exclusion_tree)
    assert excluded
    sources, binaries = shipped_sources(exclusion_tree, ["guide.md", ".venv/probe.py"])
    assert binaries == 0 and sources == [("guide.md", text)]
    assert excluded_citation_findings(sources, excluded) == []


def test_a_file_a_negation_lets_through_ships_and_may_be_cited(exclusion_tree):
    config = exclusion_tree / "copier.yml"
    config.write_text(
        config.read_text().replace(
            '"docs/private/"', '"docs/private/**\\n!docs/private/LOG.md"'
        ),
        encoding="utf-8",
    )
    text = "docs/private/LOG.md\ndocs/private/existing.md\n"
    findings = _planted_exclusion_findings(exclusion_tree, "guide.md", text)
    assert len(findings) == 1 and "existing.md" in findings[0], findings
    (exclusion_tree / "docs/private/LOG.md").write_text("Ours.\n")
    sources, _binaries = shipped_sources(
        exclusion_tree, ["docs/private/LOG.md", "docs/private/existing.md"]
    )
    assert sources == [("docs/private/LOG.md", "Ours.\n")]
    findings = _planted_exclusion_findings(
        exclusion_tree,
        "docs/private/LOG.md",
        "Ours, in docs/private/.\n[a record](existing.md)\n",
    )
    assert len(findings) == 1 and ":2: names" in findings[0], findings


def test_directory_exclusion_catches_existing_and_nonexistent_descendants(
    exclusion_tree,
):
    findings = _planted_exclusion_findings(
        exclusion_tree,
        "guide.md",
        "docs/private/existing.md\ndocs/private/nonexistent/record.md\n",
    )
    assert len(findings) == 2, findings
    assert "existing.md" in findings[0] and "nonexistent/record.md" in findings[1]
    (exclusion_tree / "probe.bin").write_bytes(b"docs/private/existing.md\0")
    (exclusion_tree / "plain.md").write_text("docs/private/existing.md\n")
    (exclusion_tree / "plain.md.jinja").write_text("A public twin.\n")
    excluded = never_shipped_docs(exclusion_tree)
    files = [
        p.relative_to(exclusion_tree).as_posix()
        for p in exclusion_tree.rglob("*")
        if p.is_file()
    ]
    sources, binaries = shipped_sources(exclusion_tree, files)
    assert binaries == 1
    assert {p for p, _text in sources} == {"guide.md", "plain.md.jinja"}
    assert len(excluded_citation_findings(sources, excluded)) == 2
    assert (
        excluded_citation_findings(
            [("guide.md", "docs/private-sibling/existing.md\n")], excluded
        )
        == []
    )
    with pytest.raises(DocDriftConfigError, match="zero shipped files"):
        shipped_sources(exclusion_tree, ["docs/private/existing.md"])
    for entries, message in (
        ("[]", "zero unconditional docs/ exclusions"),
        (
            '[".venv", "wiki/corpus.json"]',
            "zero unconditional docs/ exclusions",
        ),
        (
            '["docs/private/", "docs/private/*.md"]',
            r"docs/private/\*.md",
        ),
        (
            '["{% if enabled %}docs/private/{% endif %}"]',
            "zero unconditional docs/ exclusions",
        ),
        ('["docs/secret.md"]', "zero directory exclusions"),
    ):
        (exclusion_tree / "copier.yml").write_text("_exclude: " + entries + "\n")
        with pytest.raises(DocDriftConfigError, match=message):
            never_shipped_docs(exclusion_tree)


@pytest.mark.parametrize(
    "path,text",
    [
        ("probe.py", "# docs/private/existing.md\n"),
        ("probe.json", '{"path": "docs/private/existing.md"}\n'),
        ("Makefile", "# docs/private/existing.md\n"),
        ("guide.md.jinja", "{% if enabled %}docs/private/existing.md{% endif %}\n"),
        ("docs/adr/K-0001.md", "[decision](../private/existing.md)\n"),
        (
            "guide.md",
            "| Path | Arrives |\n|---|---|\n| `docs/private/existing.md` | never |\n",
        ),
        ("fenced.md", "```text\ndocs/private/existing.md\n```\n"),
    ],
)
def test_excluded_mentions_count_in_every_source_context(exclusion_tree, path, text):
    findings = _planted_exclusion_findings(exclusion_tree, path, text)
    assert len(findings) == 1 and "docs/private/existing.md" in findings[0], findings
    excluded = never_shipped_docs(exclusion_tree)
    sources, binaries = shipped_sources(exclusion_tree, [path])
    assert binaries == 0 and sources == [(path, text)]
    assert excluded_citation_findings(sources, excluded) == findings


def test_template_only_module_guard_is_the_whole_file_exemption(exclusion_tree):
    guard = (
        "import pytest\nfrom pathlib import Path\n"
        "_ROOT = Path(__file__).resolve().parents[2]\n"
        '_TEMPLATE_ONLY = "not a copier template — this is a generated project"\n'
        "pytestmark = [pytest.mark.integration, pytest.mark.skipif(\n"
        '    not (_ROOT / "copier.yml").is_file(), reason=_TEMPLATE_ONLY)]\n'
    )
    mention = "# docs/secret.md\n"
    assert (
        _planted_exclusion_findings(
            exclusion_tree, "tests/test_probe.py", guard + mention
        )
        == []
    )
    findings = _planted_exclusion_findings(
        exclusion_tree, "tests/test_probe.py", mention
    )
    assert len(findings) == 1, findings


# --- rule (d) is advisory: a change phrase at an opener is review's --------


@pytest.mark.parametrize(
    "text",
    [
        "2. Now run `make verify`, then commit.",
        "| Mode | Rerun |\n|---|---|\n| writer | fixed-point |",
        "Removed entries are reported by the audit.",
        "Added keys need a `KEYS` row.",
        "Moved files keep their history.",
    ],
    ids=["ordered-step", "table-cell", "removed", "added", "moved"],
)
def test_a_present_claim_at_an_opener_reds_no_gate_scan_and_review_reports_it(
    tmp_path, manifest, policy, docs, text
):
    """A past participle or "now" at an opener is as often a present claim as
    a report, so this gate leaves it to scripts/jobs/review_docs.py, whose
    advisory (`make doc-review`) reports it for a reader to judge."""
    (tmp_path / "CONTRIBUTING.md").write_text(
        dict(docs)["CONTRIBUTING.md"] + "\n" + text + "\n", encoding="utf-8"
    )
    found = shipped_docs(tmp_path, policy["history_paths"])
    mention = work_mention(manifest)
    assert moment_and_host_findings(found, policy, mention, tmp_path) == []
    letters = {letter for letter, _fn in cs.CHECKS}
    names = python_names(_ROOT)
    assert letters and names, "a citation scan must judge checks"
    assert check_citation_findings(found, letters, names) == []
    excluded = never_shipped_docs(_ROOT)
    if excluded is not None:
        assert excluded_citation_findings(found, excluded) == []
    phrases, _history = review_docs.opener_policy(str(_ROOT))
    reported = review_docs.change_openers(found, phrases)
    assert [path for path, _line, _phrase in reported] == ["CONTRIBUTING.md"]


@pytest.mark.parametrize(
    "pattern,reason",
    [
        ("HOSTILE[", "a reason"),
        ("(" * 600 + "HOSTILE" + ")" * 600, "a reason"),
        ("HOSTILE{4294967296}", "a reason"),
        ("HOSTILE{" + "9" * 5000 + "}", "a reason"),
        ("HOSTILE" + "x" * 65536, "a reason"),
        ("HOSTILE", ""),
        ("HOSTILE", ["HOSTILE"]),
    ],
    ids=[
        "syntax",
        "depth",
        "overflow",
        "decimal-limit",
        "size",
        "empty-reason",
        "wrong-reason",
    ],
)
def test_forbidden_pattern_faults_refuse_without_echoing(
    pattern: str, reason: object
) -> None:
    manifest = {
        "doc_drift": {
            "history_paths": ["history/"],
            "forbidden_phrases": {pattern: reason},
        }
    }
    with pytest.raises(DocDriftConfigError) as exc:
        drift_policy(manifest)
    message = str(exc.value)
    assert "config/project.json" in message and "doc_drift.forbidden_phrases" in message
    assert "correct" in message and "HOSTILE" not in message


def test_a_missing_or_malformed_doc_drift_block_fails_closed(manifest):
    broken = dict(manifest)
    broken.pop(_BLOCK, None)
    with pytest.raises(DocDriftConfigError, match="doc_drift"):
        drift_policy(broken)
    bad = dict(manifest, doc_drift={"history_paths": [], "forbidden_phrases": {}})
    with pytest.raises(DocDriftConfigError, match="history_paths"):
        drift_policy(bad)
    # The empty map alone, beside valid history paths: paired with an empty
    # history list above, the history guard fails first and hides this one.
    block = dict(manifest[_BLOCK], forbidden_phrases={})
    with pytest.raises(DocDriftConfigError, match="forbidden_phrases"):
        drift_policy(dict(manifest, doc_drift=block))
    for key in (
        "one_hop",
        "audiences",
        "limits_guide",
        "gate_target",
        "settings_reference",
        "features_reference",
    ):
        missing = dict(manifest, doc_drift=dict(manifest.get(_BLOCK) or {}))
        missing[_BLOCK].pop(key, None)
        with pytest.raises(DocDriftConfigError, match=key):
            entry_policy(missing)
    no_naming = dict(manifest)
    no_naming.pop("work_naming", None)
    with pytest.raises(DocDriftConfigError, match="work_naming"):
        work_mention(no_naming)


@pytest.mark.parametrize("taxonomy", [["src"], ["src", "missing"], []])
def test_taxonomy_parity_reads_nested_rows_and_names_absent_from_disk(taxonomy):
    text = (
        "## 2. Directory taxonomy\n\n"
        "| Dir | kind | What goes in | What does NOT |\n"
        "|-----|------|--------------|---------------|\n"
        "| `src/backend` | package | domain | UI |\n"
        "| `src/frontend` | package | UI | domain |\n"
        "\n## 3. Other table\n\n"
        "| Dir | kind | What goes in | What does NOT |\n"
        "|-----|------|--------------|---------------|\n"
        "| `unrelated` | doc | other | code |\n"
    )
    findings = taxonomy_findings(text, taxonomy)
    if taxonomy == ["src"]:
        assert findings == []
    else:
        assert len(findings) == 1
        assert "table only" in findings[0] and "gate only" in findings[0]
        assert ("missing" if taxonomy else "src") in findings[0]


@pytest.mark.parametrize(
    "rows, extra, passes",
    [
        (["src", "project-data"], ["project-data"], True),
        (["src", "project-data"], [], False),
        (["project-data"], ["project-data"], False),
        (["project-data"], ["project-data", "src"], False),
        (["src"], ["project-data"], True),
    ],
    ids=["declared", "undeclared", "missing-member", "member-in-extra", "unused-extra"],
)
def test_taxonomy_parity_allows_declared_project_rows(rows, extra, passes):
    text = (
        "## 2. Directory taxonomy\n\n"
        "| Dir | kind | What goes in | What does NOT |\n"
        "|-----|------|--------------|---------------|\n"
        + "".join("| `%s` | doc | project | template |\n" % name for name in rows)
    )
    findings = taxonomy_findings(text, ["src"], extra)
    assert (not findings) == passes, findings


@pytest.mark.parametrize(
    "name", ["ProjectData", "2-data", "project.data", "project data", "project_data"]
)
def test_taxonomy_parity_accepts_declared_directory_spellings(name):
    text = (
        "## 2. Directory taxonomy\n\n"
        "| Dir | kind | What goes in | What does NOT |\n"
        "|-----|------|--------------|---------------|\n"
        "| `src` | package | code | docs |\n"
        "| `%s/nested` | doc | project | template |\n" % name
    )
    assert taxonomy_findings(text, ["src"], [name]) == []


@pytest.mark.parametrize(
    "text",
    [
        "",
        "## 2. Directory taxonomy\n",
        "## 3. Other\n",
        "## 2. Directory taxonomy\n\n"
        "| Dir | kind | What goes in | What does NOT |\n"
        "|-----|------|--------------|---------------|\n",
        "## 2. Directory taxonomy\n\n"
        "| Dir | kind | What goes in | What does NOT |\n"
        "|-----|------|--------------|---------------|\n"
        "| unquoted | doc | prose | code |\n",
    ],
    ids=["no-section", "no-table", "wrong-section", "empty-table", "malformed-cell"],
)
def test_a_missing_taxonomy_table_cannot_pass(text):
    assert taxonomy_findings(text, [])


def _blank_first_audience(text):
    """*text* with the first roster row's Audience cell emptied, and that
    row's member."""
    header, rows = cs._roster_table(text)
    col = header.index("audience")
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.startswith("| " + rows[0][0] + " |"):
            cells = line.split("|")
            cells[col + 1] = " "
            lines[i] = "|".join(cells)
            return "\n".join(lines), rows[0][0]
    raise AssertionError("the first roster row was not found")


@pytest.mark.parametrize("fault", ["hop", "tree", "audience"])
def test_dropping_a_hop_a_tree_entry_or_an_audience_reds_the_entry_checks(
    manifest, entry, markdown, fault
):
    known = set(markdown)
    texts = dict(markdown)
    readme, roster = "README.md", entry["roster"]
    expected = shipping_toplevel_dirs(_ROOT, manifest)

    def judge(t):
        if fault == "hop":
            return one_hop_findings(entry["one_hop"], t, known)
        if fault == "tree":
            return layout_findings(
                readme, t[readme], entry["layout_heading"], expected, _ROOT, owed=True
            )
        return audience_findings(roster, t[roster], entry["audiences"])

    assert judge(texts) == [], "the unplanted tree must be clean"
    if fault == "hop":
        target = "CONTRIBUTING.md"
        assert target in entry["one_hop"][readme]
        texts[readme] = texts[readme].replace(target, "CONTRIBUTING")
    elif fault == "tree":
        target = "runtimes/"
        kept = [
            ln
            for ln in texts[readme].split("\n")
            if not ln.startswith(("├── runtimes/", "└── runtimes/"))
        ]
        assert len(kept) == texts[readme].count("\n"), "no single runtimes/ line"
        texts[readme] = "\n".join(kept)
    else:
        texts[roster], target = _blank_first_audience(texts[roster])
    findings = judge(texts)
    assert len(findings) == 1, findings
    assert target in findings[0], findings


def test_only_the_template_owes_a_layout_tree(entry):
    """A project's README may leave the tree out; one it keeps must be true."""
    heading = entry["layout_heading"]
    for owed in (True, False):
        bare = layout_findings(
            "README.md", "# Shop\n", heading, {"src"}, _ROOT, owed=owed
        )
        assert len(bare) == int(owed), bare
        tree = "## %s\n\n```\n├── docs/\n```\n" % heading
        false = layout_findings("README.md", tree, heading, {"src"}, _ROOT, owed=owed)
        assert len(false) == 1 and "omits src/" in false[0], false


def test_dropping_a_waivers_row_reds_it_though_the_guide_names_it_elsewhere(
    entry, markdown
):
    # A waiver is also named in prose (a symptom row, a blind spot), so a
    # rule that read the whole guide would not see its row go.
    guide = entry["limits_guide"]
    text = markdown[guide]
    waivers = derived_waivers(_ROOT)
    assert waivers, "no waiver derived -- zero items"
    assert waiver_findings(guide, text, waivers) == [], (
        "the unplanted guide must be clean"
    )
    for waiver in sorted(waivers):
        lines = text.split("\n")
        rows = [
            i for i, line in enumerate(lines) if line.startswith("| `%s` |" % waiver)
        ]
        assert len(rows) == 1, (waiver, rows)
        del lines[rows[0]]
        findings = waiver_findings(guide, "\n".join(lines), waivers)
        assert len(findings) == 1 and waiver in findings[0], (waiver, findings)


@pytest.mark.parametrize(
    "fault",
    [
        "generic-ok",
        "child_env.credentialed_values",
        "doc_drift.history_paths",
        "tests.isolation.exempt",
        "exit-code",
    ],
)
def test_removing_a_waiver_or_an_exit_code_from_the_limits_guide_reds_it(
    entry, markdown, fault
):
    # The four waivers come from four sources derived_waivers reads: a
    # checker's pragma, the child-process allowlist's keys, this gate's own
    # history exemption, and the isolation guard's exemptions.
    guide = entry["limits_guide"]
    text = markdown[guide]
    if fault != "exit-code":
        waivers = derived_waivers(_ROOT)
        assert fault in waivers, waivers

        def judge(t):
            return waiver_findings(guide, t, waivers)

        planted = text.replace("`%s`" % fault, fault)
        target = fault
    else:
        scripts = gate_scripts(_ROOT, entry["gate_target"])
        target = "scripts/check_structure.py"
        assert target in scripts

        def judge(t):
            return exit_code_findings(guide, t, _ROOT, scripts)

        lines = text.split("\n")
        # The generated table's row, not the hand-written one below the region.
        begin = lines.index(exit_code_table.BEGIN)
        end = lines.index(exit_code_table.END)
        rows = [
            i for i in range(begin, end) if lines[i].startswith("| `%s` |" % target)
        ]
        assert len(rows) == 1, rows
        cells = lines[rows[0]].split("|")
        codes = [code.strip() for code in cells[2].split(",")]
        cells[2] = " %s " % ", ".join(code for code in codes if code != "2")
        lines[rows[0]] = "|".join(cells)
        planted = "\n".join(lines)
    assert judge(text) == [], "the unplanted guide must be clean"
    assert planted != text
    findings = judge(planted)
    assert len(findings) == 1, findings
    assert target in findings[0], findings


def test_exit_codes_follows_a_named_member_and_reads_no_code_from_an_unknown_name(
    tmp_path,
):
    """A script is read through the names it binds its members to; a returned
    name nothing binds, or an int literal, yields no code, which
    exit_code_findings reports as zero items rather than passing."""
    script = tmp_path / "named.py"
    head = "from exit_codes import ExitCode, passthrough, report\n"
    values = {m.name: m.value for m in exit_code_table.read_members(str(_ROOT))}

    def member(name):
        return values[name]

    script.write_text(
        head + "def main(flag):\n"
        "    code = report(ExitCode.USAGE, 'a', 'b', 'c')\n"
        "    if flag:\n        return code\n"
        "    kind = ExitCode.FAILED if flag is None else ExitCode.RED_RECORD\n"
        "    if flag == 0:\n        return report(kind, 'a', 'b', 'c')\n"
        "    return ExitCode.OK\n"
    )
    assert exit_codes(script) == ({member("OK"), member("USAGE")}, False)
    script.write_text(
        head + "def main(flag):\n"
        "    return report(\n"
        "        ExitCode.FAILED if flag else ExitCode.RED_RECORD, 'a', 'b', 'c'\n"
        "    )\n"
    )
    assert exit_codes(script) == ({member("FAILED"), member("RED_RECORD")}, False)
    script.write_text(head + "def main():\n    return UNKNOWN\n")
    assert exit_codes(script) == (set(), False)
    script.write_text(
        head + "def main():\n    code = %d\n    return code\n" % member("RED_RECORD")
    )
    assert exit_codes(script) == (set(), False)
    script.write_text(head + "def main(child):\n    return passthrough(child)\n")
    assert exit_codes(script) == (set(), True)


@pytest.mark.parametrize("table", ["checklist", "exclusions"])
def test_removing_a_migration_or_an_exclusion_from_the_upgrade_guide_reds_it(
    entry, markdown, table
):
    inventory = copier_inventory(_ROOT)
    if inventory is None:
        pytest.skip(_TEMPLATE_ONLY)
    guide = entry["upgrade_guide"]
    text = markdown[guide]
    assert upgrade_findings(guide, text, _ROOT, inventory) == []
    lines = text.split("\n")
    assert inventory[table], "the mutation must judge an inventory item"
    is_step = table == "checklist"
    target = next(
        item
        for item in inventory[table]
        if not is_step or sum(item in items for _kind, items in inventory["steps"]) == 1
    )
    columns = _CHECKLIST_TABLE if is_step else _EXCLUSION_TABLE
    header, _rows = cs._pipe_table(text, columns)
    start = next(
        i
        for i, ln in enumerate(lines)
        if ln.startswith("|")
        and [c.strip().lower() for c in ln.strip().strip("|").split("|")] == header
    )
    end = next(
        (i for i in range(start, len(lines)) if not lines[i].startswith("|")),
        len(lines),
    )
    hits = [i for i in range(start + 2, end) if target in _backticked(lines[i])]
    assert len(hits) == 1, hits
    del lines[hits[0]]
    findings = upgrade_findings(guide, "\n".join(lines), _ROOT, inventory)
    assert len(findings) == 1, findings
    assert target in findings[0], findings


def _table_line_numbers(lines, columns):
    """The line indexes of the body rows of the first pipe table whose header
    carries every one of *columns*."""
    wanted = [c.lower() for c in columns]
    for i, ln in enumerate(lines):
        header = [c.strip().lower() for c in ln.strip().strip("|").split("|")]
        if ln.startswith("|") and all(c in header for c in wanted):
            end = next(
                (j for j in range(i + 2, len(lines)) if not lines[j].startswith("|")),
                len(lines),
            )
            return list(range(i + 2, end))
    raise AssertionError("no table with the columns %s" % ", ".join(columns))


@pytest.mark.parametrize(
    "fault", ["drop-task-row", "drop-last-migration-row", "swap-two-rows"]
)
def test_each_task_and_migration_has_its_own_row_in_the_order_copier_runs_it(
    entry, markdown, fault
):
    # restamp_docs.py is both the `_tasks` entry and the last `_migrations`
    # entry: one row must not stand in for the other, and the rows must keep
    # copier's order (the task while it renders, then each after-migration in
    # copier.yml's order).
    inventory = copier_inventory(_ROOT)
    if inventory is None:
        pytest.skip(_TEMPLATE_ONLY)
    guide = entry["upgrade_guide"]
    text = markdown[guide]
    assert upgrade_findings(guide, text, _ROOT, inventory) == []
    lines = text.split("\n")
    body = _table_line_numbers(lines, _CHECKLIST_TABLE)
    if fault == "drop-task-row":
        hits = [i for i in body if lines[i].startswith("| task:")]
        target = "restamp_docs.py"
        hits = [i for i in hits if target in lines[i]]
        assert len(hits) == 1, hits
        del lines[hits[0]]
    elif fault == "drop-last-migration-row":
        target = "restamp_docs.py"
        assert target in lines[body[-1]]
        del lines[body[-1]]
    else:
        first, second = body[-2], body[-1]
        target = "restamp_docs.py"
        assert "resolve_stamp_conflicts.py" in lines[first]
        assert target in lines[second]
        lines[first], lines[second] = lines[second], lines[first]
    findings = upgrade_findings(guide, "\n".join(lines), _ROOT, inventory)
    assert len(findings) == 1, findings
    assert target in findings[0], findings


def test_removing_the_copier_version_floor_from_the_upgrade_guide_reds_it(
    entry, markdown
):
    inventory = copier_inventory(_ROOT)
    if inventory is None:
        pytest.skip(_TEMPLATE_ONLY)
    guide = entry["upgrade_guide"]
    text = markdown[guide]
    floor = inventory["min_copier_version"]
    assert upgrade_findings(guide, text, _ROOT, inventory) == []
    planted = text.replace(floor, "the floor")
    assert planted != text
    findings = upgrade_findings(guide, planted, _ROOT, inventory)
    assert len(findings) == 1 and floor in findings[0], findings


def test_a_planted_prose_citation_in_the_upgrade_guide_reds_the_scan(exclusion_tree):
    findings = _planted_exclusion_findings(
        exclusion_tree, "docs/guides/upgrade.md", "See `docs/secret.md` for why.\n"
    )
    assert len(findings) == 1 and "secret.md" in findings[0], findings


def test_an_untracked_dot_directory_is_not_a_shipping_directory(tmp_path, manifest):
    # An editor's settings directory that git does not track ships nowhere;
    # only a dot-directory git tracks is part of the layout.
    if shutil.which("git") is None:
        pytest.skip("git is not installed -- the tracked set cannot be read")
    env = build_child_env()
    for args in (("init", "-q"),):
        subprocess.run(
            review_docs.git_argv(str(tmp_path), *args),
            cwd=str(tmp_path),
            env=env,
            check=True,
        )
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "w.yml").write_text("x\n", encoding="utf-8")
    (tmp_path / ".editor").mkdir()
    (tmp_path / ".editor" / "settings.json").write_text("{}\n", encoding="utf-8")
    subprocess.run(
        review_docs.git_argv(str(tmp_path), "add", ".github"),
        cwd=str(tmp_path),
        env=env,
        check=True,
    )
    found = shipping_toplevel_dirs(tmp_path, {"structure": {"extra_toplevel": []}})
    assert ".github" in found, found
    assert ".editor" not in found, found


@pytest.mark.parametrize(
    "data, docs, expected_count",
    [
        (b"PORT = 59\xff999\n", [("guide.md", "http://localhost:59999")], 2),
        (b"invalid: \xff\n", [("guide.md", "http://localhost:59999")], 1),
        (b"invalid: \xff\n", [("guide.md", "No host-specific setting.")], 1),
    ],
    ids=["cannot-erase-a-byte-to-declare-a-port", "after-port-is-found", "no-port"],
)
def test_invalid_utf8_is_a_named_byte_offset_finding(
    tmp_path, monkeypatch, manifest, policy, data, docs, expected_count
):
    (tmp_path / "a_valid.py").write_text(
        "# café\nPORT = 59999\n" if expected_count == 1 else "# café\n",
        encoding="utf-8",
    )
    (tmp_path / "z_invalid.py").write_bytes(data)
    monkeypatch.setattr(
        gate,
        "_non_markdown_files",
        lambda root: ["a_valid.py", "z_invalid.py"],
    )
    findings = moment_and_host_findings(docs, policy, work_mention(manifest), tmp_path)
    assert len(findings) == expected_count, findings
    assert any(
        "z_invalid.py" in finding
        and "UTF-8" in finding
        and "byte offset %d" % data.index(b"\xff") in finding
        for finding in findings
    ), findings


def test_non_ascii_utf8_and_nul_binaries_are_not_decode_findings(
    tmp_path, monkeypatch, manifest, policy
):
    (tmp_path / "serve.py").write_text("# café\nPORT = 59999\n", encoding="utf-8")
    (tmp_path / "asset.bin").write_bytes(b"\x00\xff")
    monkeypatch.setattr(
        gate,
        "_non_markdown_files",
        lambda root: ["serve.py", "asset.bin"],
    )
    assert (
        moment_and_host_findings(
            [("guide.md", "http://localhost:59999")],
            policy,
            work_mention(manifest),
            tmp_path,
        )
        == []
    )


def test_forbidden_backtracking_refuses_within_deadline(tmp_path: Path) -> None:
    pattern, value = "(a+)+$", "a" * 100 + "b"
    policy = drift_policy(
        {
            "doc_drift": {
                "history_paths": ["history/"],
                "forbidden_phrases": {pattern: "a reason"},
            }
        }
    )
    started = time.monotonic()
    with pytest.raises(AssertionError, match="doc_drift.forbidden_phrases.*timeout"):
        moment_and_host_findings(
            [("guide.md", value)],
            policy,
            work_mention(load_manifest(_ROOT)),
            tmp_path,
            timeout=0.2,
        )
    assert time.monotonic() - started < 5


def test_forbidden_match_then_backtrack_refuses_within_deadline(tmp_path: Path) -> None:
    """The pattern matches `x`, then backtracks on the tail the finder must
    still scan; no configured regex may run outside the bounded child."""
    pattern, value = r"x|(a+)+$", "x " + "a" * 40 + "b"
    policy = drift_policy(
        {
            "doc_drift": {
                "history_paths": ["history/"],
                "forbidden_phrases": {pattern: "a reason"},
            }
        }
    )
    started = time.monotonic()
    with pytest.raises(AssertionError, match="doc_drift.forbidden_phrases.*timeout"):
        moment_and_host_findings(
            [("guide.md", value)],
            policy,
            work_mention(load_manifest(_ROOT)),
            tmp_path,
            timeout=0.5,
        )
    assert time.monotonic() - started < 5


@pytest.mark.parametrize("name", ["README.md", "README.md.jinja"])
def test_keels_readme_gives_the_node_major_the_config_sets(name):
    """The number a reader installs before any config file is on their machine.
    A project's own README is not judged: this module stays in the template."""
    major = gate.load_manifest(_ROOT)["toolchain"]["node_major"]
    lines = (_ROOT / name).read_text(encoding="utf-8").splitlines()
    said = [
        line.split()[2] for line in lines if line[:8].rstrip("0123456789") == "- Node "
    ]
    assert said == [str(major)], (
        "%s gives Node %s; write the major config/project.json "
        "toolchain.node_major sets, %s" % (name, said, major)
    )
