"""
title: Integration — the settings reference and feature catalogue gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate on the settings reference and the feature list catches each planted fault: a missing section, a key listed twice or not at all, a size without a proper unit, and a feature that names nothing.

It also plants a read of the environment that nobody judged. The gate itself,
test_reference_drift.py, ships to projects; its proof stays in the template (ADR
K-0033).

It also holds what only the template can judge. Every copier question has its row. Each
Default cell is compared with the value the file holds, or with its twin rendered under
copier's default answers. The rendered project.json is judged under every answer set
copier.yml allows, and each Ships cell against copier.yml's excludes.
"""

import itertools
import json
import posixpath
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(_ROOT / "tests"))

import check_structure as cs  # noqa: E402
import child_env_copy  # noqa: E402
import config_loader  # noqa: E402
import test_reference_drift as gate  # noqa: E402
from exit_codes import ExitCode  # noqa: E402
from test_doc_drift import (  # noqa: E402
    _TWIN_SUFFIX,
    DocDriftConfigError,
    entry_policy,
)
from test_doc_drift_proof import _TEMPLATE_ONLY, _span_names  # noqa: E402
from test_reference_drift import (  # noqa: E402
    _ALWAYS,
    _CHOICES_KEY,
    _CLI_HEADING,
    _COLUMNS,
    _DEFAULT_KEY,
    _DYNAMIC,
    _ENV_HEADING,
    _FEATURE_KEY,
    _GATE_TEST_GROUP,
    _JINJA_EXPR,
    _JSON_SUFFIX,
    _LIST_ELEMENT,
    _MAINTAINERS,
    _MAKE_HEADING,
    _MAKE_KEY,
    _SHARED_GROUP,
    _SHIPS_CLAUSE,
    _SHIPS_FORMS,
    _SIZE_UNITS,
    _WHEN,
    _WILDCARD,
    _all_rows,
    _choice_values,
    _compiled,
    _covers,
    _default_span,
    _expected_default,
    _feature_rows,
    _first_span,
    _is_bool,
    _is_multiselect,
    _is_template,
    _jinja,
    _names,
    _ships,
    answers_valid,
    cli_findings,
    cli_flags,
    cli_readers,
    complete_answers,
    copier_questions,
    env_findings,
    env_readers,
    env_unjudged,
    feature_findings,
    gate_tests,
    json_configs,
    json_heading_findings,
    json_key_paths,
    json_row_findings,
    make_findings,
    make_variables,
    row_covers,
    row_segments,
    section_rows,
    shared_script_modules,
    ships_claim,
    ships_findings,
    ships_for_paths,
    ships_value_findings,
    size_unit_findings,
)

import bounded_cache  # noqa: E402
import optional_deps  # noqa: E402
import script_copy  # noqa: E402
import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration

derived = gate.derived
features = gate.features
inventory = gate.inventory
manifest = gate.manifest
sections = gate.sections
settings = gate.settings
_COPIER_HEADING = "copier questions"
_WHEN_KEY = "when"
_MANIFEST_TWIN = "config/project.json.jinja"
_MISSING = object()


def _is_computed(spec):
    return isinstance(spec, dict) and spec.get(_WHEN_KEY) is False


def question_domain(spec):
    """The answers to try for one question, one per effect a gate can see:
    both values of a yes/no question, each choice of a select, and for a
    multiselect no choice, each choice alone and every choice; a free-text
    question keeps its default."""
    choices = _choice_values(spec)
    if _is_bool(spec):
        return [True, False]
    if _is_multiselect(spec):
        every = [list(choices)] if len(choices) > 1 else []
        return [[]] + [[c] for c in choices] + every
    if choices:
        return list(choices)
    return [spec.get(_DEFAULT_KEY) if isinstance(spec, dict) else spec]


def answer_sets(questions):
    """Every combination of the asked questions' domains that copier.yml's
    validators accept, each completed over the defaults: the answers a
    generated project can hold, read from copier.yml, never typed here."""
    asked = [
        (name, question_domain(spec))
        for name, spec in questions.items()
        if not _is_computed(spec)
    ]
    names = [name for name, _domain in asked]
    found = []
    for combo in itertools.product(*[domain for _name, domain in asked]):
        answers = complete_answers(questions, dict(zip(names, combo, strict=True)))
        if answers_valid(questions, answers):
            found.append(answers)
    if not found:
        raise DocDriftConfigError(
            "copier.yml: no combination of its answers passes its validators"
        )
    return found


# --- copier questions -----------------------------------------------------


def _literal_text(value):
    return value if isinstance(value, str) else json.dumps(value)


def question_prunes(name, inventory):
    """Every path `_exclude` prunes, or a `_migrations` entry removes, under a
    condition that names the question *name*."""
    prunes = {
        p for p, c in inventory["exclude_conditions"].items() if c and _names(name, c)
    }
    prunes |= {
        p for p, c in inventory["migration_conditions"].items() if _names(name, c)
    }
    return prunes


def copier_findings(doc, rows, questions, inventory):
    """The rows are copier.yml's questions; a literal default is the Default
    cell's code span; each row names, as a code span, every path `_exclude`
    prunes and every path a `_migrations` entry removes under a condition on
    that question."""
    findings = []
    if not questions:
        return ["%s: copier.yml asks zero questions" % doc]
    keyed = {row["key"]: row for row in rows}
    findings += [
        "%s: `## %s` has no row for the question `%s`" % (doc, _COPIER_HEADING, name)
        for name in sorted(set(questions) - set(keyed))
    ]
    findings += [
        "%s: `## %s` row `%s` is not a copier.yml question"
        % (doc, _COPIER_HEADING, name)
        for name in sorted(set(keyed) - set(questions))
    ]
    for name in sorted(set(keyed) & set(questions)):
        row, spec = keyed[name], questions[name]
        default = spec.get(_DEFAULT_KEY) if isinstance(spec, dict) else None
        if not (isinstance(default, str) and _JINJA_EXPR in default):
            want = _literal_text(default)
            if _default_span(row) != want:
                findings.append(
                    "%s: `## %s` row `%s` states Default %r; copier.yml's is `%s`"
                    % (doc, _COPIER_HEADING, name, row["Default"], want)
                )
        named = set()
        for cell in row.values():
            named |= _span_names(cell)
        findings += [
            "%s: `## %s` row `%s` does not name `%s`, which its answer prunes"
            % (doc, _COPIER_HEADING, name, path)
            for path in sorted(question_prunes(name, inventory) - named)
        ]
    return findings


def _relative_links(text):
    for line in cs._prose_lines(text):
        for m in cs._MD_LINK.finditer(line):
            target = (m.group(1) or m.group(2) or "").strip()
            if (
                target
                and not cs._URL_SCHEME.match(target)
                and not target.startswith("#")
            ):
                yield target


def excluded_link_findings(doc, text, exclude_conditions):
    """No relative link lands on a path copier.yml `_exclude`s under any
    answer: the catalogue ships to every project, and such a link would not
    resolve in the projects that lack the path (cite it as a code span)."""
    findings = []
    for target in _relative_links(text):
        rel_path = posixpath.normpath(
            posixpath.join(posixpath.dirname(doc), target.split("#", 1)[0])
        )
        covering = sorted(e for e in exclude_conditions if _covers(e, rel_path))
        if covering:
            findings.append(
                "%s: links to %s, which copier.yml excludes (%s); cite it as a code span"
                % (doc, target, ", ".join(covering))
            )
    return findings


def _render_manifest(answers, source):
    """*source*, the manifest's jinja twin, rendered under *answers* and
    parsed; a name the answers do not define raises (StrictUndefined)."""
    return json.loads(_compiled(source).render(**answers))


@bounded_cache.bounded(str(_ROOT))
def _rendered_paths(answers_json, source):
    """The key paths of *source* rendered under the answers *answers_json*
    holds. Cached: the twins below judge the same renders again."""
    return frozenset(json_key_paths(_render_manifest(json.loads(answers_json), source)))


def _paths_under(answers, source):
    return _rendered_paths(json.dumps(answers, sort_keys=True), source)


def _twin_source():
    return (_ROOT / _MANIFEST_TWIN).read_text(encoding="utf-8")


def manifest_renders(questions, source):
    """[(answers, key paths)] of *source* rendered under every answer set
    copier.yml allows (`answer_sets`)."""
    return [
        (answers, _paths_under(answers, source)) for answers in answer_sets(questions)
    ]


def rendered_findings(doc, heading, rows, questions, source):
    """Against *source* rendered under every answer set copier.yml allows:
    each path some render holds matches exactly one row; a row matching no
    rendered path ships to keel maintainers only, and a row that does not
    says so; a row matching a path of every render (not necessarily the same
    path: an open map may be empty in one and keyed in another) ships always;
    any other ships `when ...`, with a claim that holds for the render under each answer
    it names and excludes (`ships_value_findings`)."""
    renders = manifest_renders(questions, source)
    full = set().union(*(paths for _answers, paths in renders))
    minimal = set.intersection(*(set(paths) for _answers, paths in renders))
    if not minimal < full:
        return [
            "%s: `## %s`: no answer renders a key of its own -- zero items"
            % (doc, heading)
        ]
    findings = json_row_findings(doc, heading, rows, full, exhaustive=False)
    claimed = []
    for row in rows:
        segs = row_segments(row["key"])
        covered = {p for p in full if row_covers(segs, p)}
        in_full = bool(covered)
        # Per render, not over the intersection: an open map empty under one
        # answer (`e2e.exempt`) and keyed under another holds no path common
        # to both, yet its `<name>` row matches a path of every render.
        in_minimal = all(not covered.isdisjoint(paths) for _answers, paths in renders)
        want = _ALWAYS if in_minimal else (_WHEN if in_full else _MAINTAINERS)
        cell = _ships(row)
        if (want == _WHEN and not cell.startswith(_WHEN)) or (
            want != _WHEN and cell != want
        ):
            findings.append(
                "%s: `## %s` row `%s` says Ships %r; the rendered twin ships it %s"
                % (doc, heading, row["key"], row["Ships"], want.strip())
            )
        elif want == _WHEN:
            claimed.append(row)

    def ships_under(row, answers):
        segs = row_segments(row["key"])
        return any(row_covers(segs, p) for p in _paths_under(answers, source))

    return findings + ships_value_findings(
        doc, heading, claimed, questions, ships_under
    )


def _gated_plant(source, questions):
    """*source* with one key no row names, gated on a choice added to the
    last multiselect question of *questions*: (planted source, questions with
    that choice)."""
    name = [n for n, spec in questions.items() if _is_multiselect(spec)][-1]
    choice = "%s_planted" % _choice_values(questions[name])[-1]
    planted = dict(questions)
    planted[name] = dict(
        questions[name], **{_CHOICES_KEY: [*_choice_values(questions[name]), choice]}
    )
    gate = '{%% if "%s" in %s %%}"%s_undocumented": 1,{%% endif %%}' % (
        choice,
        name,
        choice,
    )
    # After the opening brace's line: straight after the brace, `{{%` would
    # open a jinja expression.
    opening = source.index("\n", source.index("{")) + 1
    return source[:opening] + gate + source[opening:], planted


def test_settings_rows_cover_the_rendered_project_json(settings, sections, inventory):
    questions = copier_questions(_ROOT)
    if questions is None or not _is_template(inventory):
        pytest.skip(_TEMPLATE_ONLY)
    doc, _text = settings
    heading = _MANIFEST_TWIN[: -len(_TWIN_SUFFIX)]
    source = _twin_source()
    rows, findings = section_rows(doc, sections, heading)
    findings += rendered_findings(doc, heading, rows, questions, source)
    assert not findings, "\n".join(findings)
    # Twins: one row each of `when`, `always` and maintainers-only, given the
    # wrong Ships word.
    for word, wrong in (
        (_WHEN, _ALWAYS),
        (_ALWAYS, _WHEN + "x"),
        (_MAINTAINERS, _ALWAYS),
    ):
        victim = next(r for r in rows if _ships(r).startswith(word))
        flipped = [dict(r, Ships=wrong) if r is victim else r for r in rows]
        found = rendered_findings(doc, heading, flipped, questions, source)
        assert len(found) == 1, (word, found)
    # Twin: a `when` row whose claim names the excluded answer instead.
    victim = next(r for r in rows if _ships(r).startswith(_WHEN))
    name, _ships_under, other = ships_claim(victim["Ships"], questions)
    value = other[0][name]
    wrong = "when `%s` is `%s`" % (name, value) if isinstance(value, str) else None
    if wrong is None:
        wrong = "when `%s` is %s" % (name, json.dumps(value))
    flipped = [dict(r, Ships=wrong) if r is victim else r for r in rows]
    found = rendered_findings(doc, heading, flipped, questions, source)
    assert len(found) == 1, found
    # Twin: a key gated on a choice copier.yml newly offers is judged, because
    # the answer sets come from copier.yml; a name no answer defines raises.
    planted, more = _gated_plant(source, questions)
    found = rendered_findings(doc, heading, rows, more, planted)
    assert len(found) == 1, found
    jinja2 = optional_deps.importorskip("jinja2", extra="template")
    with pytest.raises(jinja2.UndefinedError):
        rendered_findings(
            doc, heading, rows, questions, "{% if unasked %}{% endif %}" + source
        )


def _leaf(sources, segments):
    """The value at *segments* in the first of *sources* that holds it, or
    _MISSING."""
    for data in sources:
        node = data
        for seg in segments:
            if not isinstance(node, dict) or seg not in node:
                node = _MISSING
                break
            node = node[seg]
        if node is not _MISSING:
            return node
    return _MISSING


def _json_span(span):
    """*span* parsed as a JSON list or object, else None."""
    try:
        value = json.loads(span)
    except ValueError:  # noqa: DROP001 -- None when the span is not a JSON list or object, as documented
        return None
    return value if isinstance(value, (dict, list)) else None


def json_default_findings(doc, heading, rows, sources):
    """Each row naming one literal key path states the value the first of
    *sources* holding that path has there: a scalar as one of the Default
    cell's code spans (a string bare, anything else as JSON), and a list or
    object as the cell's first code span when that span is JSON. A row with a
    `<name>` or `[]` segment names many values and is not judged; a section
    with no judged row is a finding (zero items)."""
    findings, judged = [], 0
    for row in rows:
        segs = row_segments(row["key"])
        if any(_WILDCARD.match(s) or s == _LIST_ELEMENT for s in segs):
            continue
        value = _leaf(sources, segs)
        if value is _MISSING:
            continue
        if isinstance(value, (dict, list)):
            stated = _json_span(_default_span(row) or "")
            if stated is None:
                continue
            judged += 1
            if stated != value:
                findings.append(
                    "%s: `## %s` row `%s` states Default %r; the file holds `%s`"
                    % (doc, heading, row["key"], row["Default"], json.dumps(value))
                )
            continue
        judged += 1
        want = value if isinstance(value, str) else json.dumps(value)
        if want not in _span_names(row["Default"]):
            findings.append(
                "%s: `## %s` row `%s` states Default %r; the file holds `%s`"
                % (doc, heading, row["key"], row["Default"], want)
            )
    if not judged:
        findings.append(
            "%s: `## %s` judges no Default against the file -- zero items"
            % (doc, heading)
        )
    return findings


def default_sources(heading, questions):
    """What a JSON config holds by default: its jinja twin rendered with
    copier.yml's default answers when it has one, then the file itself (a
    key only another answer renders keeps keel's value)."""
    sources = []
    twin = _ROOT / (heading + _TWIN_SUFFIX)
    if twin.is_file():
        sources.append(
            _render_manifest(
                complete_answers(questions, {}), twin.read_text(encoding="utf-8")
            )
        )
    sources.append(json.loads((_ROOT / heading).read_text(encoding="utf-8")))
    return sources


def test_json_rows_state_the_default_value(settings, sections, inventory):
    questions = copier_questions(_ROOT)
    if questions is None or not _is_template(inventory):
        # A project's own values are its choices; the reference states keel's
        # defaults, which only the template's files and copier.yml hold.
        pytest.skip(_TEMPLATE_ONLY)
    doc, _text = settings
    findings, scalar, compound = [], None, None
    for heading in json_configs():
        rows, errs = section_rows(doc, sections, heading)
        sources = default_sources(heading, questions)
        findings += errs + json_default_findings(doc, heading, rows, sources)
        for row in rows:
            segs = row_segments(row["key"])
            value = _leaf(sources, segs)
            if any(_WILDCARD.match(s) or s == _LIST_ELEMENT for s in segs):
                continue
            if scalar is None and isinstance(value, (int, str)):
                scalar = (heading, rows, sources, row)
            if compound is None and _json_span(_default_span(row) or "") is not None:
                compound = (heading, rows, sources, row)
    assert not findings, "\n".join(findings)
    assert scalar and compound, "no scalar or JSON Default to plant -- zero items"
    # Twins: a scalar Default and a JSON Default each stating another value.
    for (heading, rows, sources, victim), wrong in (
        (scalar, "`%s_changed`" % _default_span(scalar[3])),
        (compound, "`%s`" % json.dumps([_default_span(compound[3])])),
    ):
        broken = [dict(r, Default=wrong) if r is victim else r for r in rows]
        found = json_default_findings(doc, heading, broken, sources)
        assert len(found) == 1, found


# --- copier questions -----------------------------------------------------


def test_settings_rows_list_every_copier_question(settings, sections, inventory):
    questions = copier_questions(_ROOT)
    if questions is None or not _is_template(inventory):
        pytest.skip(_TEMPLATE_ONLY)
    doc, _text = settings
    rows, findings = section_rows(doc, sections, _COPIER_HEADING)
    findings += copier_findings(doc, rows, questions, inventory)
    assert not findings, "\n".join(findings)
    dropped = [r for r in rows if r["key"] != sorted(questions)[-1]]
    assert len(copier_findings(doc, dropped, questions, inventory)) == 1
    unasked = "%s_unasked" % sorted(questions)[0]
    assert unasked not in questions
    extra = dict(rows[0], key=unasked)
    assert len(copier_findings(doc, [*rows, extra], questions, inventory)) == 1
    # Twin: a row that stops naming one path its answer prunes.
    pruning = [q for q in sorted(questions) if question_prunes(q, inventory)]
    assert pruning, "no question prunes a path -- zero items"
    name = pruning[0]
    span = "`%s`" % sorted(question_prunes(name, inventory))[0]
    unnamed = [
        {c: v.replace(span, "") for c, v in r.items()} if r["key"] == name else r
        for r in rows
    ]
    assert len(copier_findings(doc, unnamed, questions, inventory)) == 1


def test_feature_ships_match_copier_excludes(features, derived, inventory):
    if not _is_template(inventory):
        pytest.skip(_TEMPLATE_ONLY)
    doc, text = features
    readers, _labels, _counts = derived
    rows, findings = _feature_rows(features)
    conditions = inventory["exclude_conditions"]
    questions = copier_questions(_ROOT)
    for section in sorted({r["section"] for r in rows}):
        findings += ships_findings(
            doc,
            section,
            [r for r in rows if r["section"] == section],
            readers,
            conditions,
            questions,
        )
    findings += excluded_link_findings(doc, text, conditions)
    assert not findings, "\n".join(findings)
    _assert_ships_twin(doc, rows[0]["section"], rows, readers, inventory)
    # Twin: a derived row whose `when` names another answer than the one that
    # ships it, which the question does offer.
    victim = next(
        r
        for r in rows
        if r["key"] in readers
        and _ships(r).startswith(_WHEN)
        and " and " not in _ships(r)
        and _SHIPS_CLAUSE.match(_ships(r)).group(4)
    )
    name, _yes, other = ships_claim(victim["Ships"], questions)
    value = other[0][name]
    named = value[0] if isinstance(value, list) else value
    wrong = [
        dict(r, Ships="%s%s=%s" % (_WHEN, name, str(named).lower()))
        if r is victim
        else r
        for r in rows
    ]
    found = ships_findings(
        doc, victim["section"], wrong, readers, conditions, questions
    )
    assert len(found) == 1, found
    # Twin: a row pruned by two questions names both, each with its answer.
    both = next(r for r in rows if r["key"] in readers and " and " in _ships(r))
    first, _joined, second = _ships(both).partition(" and ")
    for claim in (first, _WHEN + second, _ships(both).replace("!=", "=")):
        wrong = [dict(r, Ships=claim) if r is both else r for r in rows]
        found = ships_findings(
            doc, both["section"], wrong, readers, conditions, questions
        )
        assert len(found) == 1, (claim, found)
    pruned = sorted(e for e in conditions if (_ROOT / e).is_file())[0]
    planted = text + "\n[pruned](%s)\n" % posixpath.relpath(
        pruned, posixpath.dirname(doc)
    )
    assert len(excluded_link_findings(doc, planted, conditions)) == 1


# Every spelling of a size unit, the plural before its singular.
_UNIT_WORDS = [
    unit
    for long, short in (
        ("kibibyte", "KiB"),
        ("mebibyte", "MiB"),
        ("gibibyte", "GiB"),
        ("kilobyte", "KB"),
        ("megabyte", "MB"),
        ("gigabyte", "GB"),
    )
    for unit in (long + "s", long, short)
]


@pytest.mark.parametrize(
    ("suffix", "binary", "decimal"),
    [
        ("_kb", "kibibytes", "kilobytes"),
        ("_kb", "KiB", "KB"),
        ("_mb", "mebibytes", "megabytes"),
        ("_mb", "MiB", "MB"),
        ("_gb", "gibibytes", "gigabytes"),
        ("_gb", "GiB", "GB"),
    ],
)
def test_a_size_row_with_a_decimal_or_missing_unit_is_one_finding(
    settings, sections, suffix, binary, decimal
):
    doc, _text = settings
    rows, errs = _all_rows(doc, sections)
    victim = next(row for row in rows if row["key"].endswith(tuple(_SIZE_UNITS)))
    assert not errs, errs
    # Mutate a real row's cells, so the proof also exercises the table reader.
    good = {}
    for col in _COLUMNS:
        good[col] = victim[col]
        for unit in _UNIT_WORDS:
            good[col] = good[col].replace(unit, "")
    key = victim["key"][:-3] + suffix
    good["Key"] = "`%s`" % key
    good["Valid values"] = binary
    table = "\n".join(
        [
            "| " + " | ".join(_COLUMNS) + " |",
            "| " + " | ".join("---" for _ in _COLUMNS) + " |",
            "| " + " | ".join(good[col] for col in _COLUMNS) + " |",
        ]
    )
    baseline = {"size settings": table}
    assert size_unit_findings(doc, baseline) == []
    for unit in (
        decimal,
        "",
        "MiB" if suffix != "_mb" else "GiB",
        binary + " and " + decimal,
    ):
        planted = {
            heading: body.replace(binary, unit) for heading, body in baseline.items()
        }
        findings = size_unit_findings(doc, planted)
        assert len(findings) == 1, findings
        assert key in findings[0]


def test_a_json_config_without_its_section_is_one_finding(settings, sections):
    doc, _text = settings
    configs = json_configs()
    # Measured from the findings already there, so a real drift fails the
    # coverage test alone.
    base = len(json_heading_findings(doc, sections, configs))
    victim = next(c for c in reversed(configs) if c in sections)
    dropped = {h: b for h, b in sections.items() if h != victim}
    assert len(json_heading_findings(doc, dropped, configs)) == base + 1
    extra = dict(sections, **{"config/unread%s" % _JSON_SUFFIX: ""})
    assert len(json_heading_findings(doc, extra, configs)) == base + 1


def test_a_settings_key_listed_twice_is_one_finding(settings, sections):
    doc, _text = settings
    body = sections[_MAKE_HEADING]
    rows, findings = section_rows(doc, sections, _MAKE_HEADING)
    assert rows, findings
    line = _row_line(body, rows[-1]["key"])
    # The copy goes first, so a dict that kept the last row would keep the
    # real one and judge nothing wrong.
    copy = line.replace(rows[-1]["Default"], " `changed` ", 1)
    planted = body.replace(line, copy + "\n" + line, 1)
    got, found = section_rows(doc, {_MAKE_HEADING: planted}, _MAKE_HEADING)
    assert len(found) == len(findings) + 1, found
    assert [r["key"] for r in got] == [r["key"] for r in rows]


def _row_line(text, key):
    return next(
        ln
        for ln in text.split("\n")
        if ln.startswith("|") and _first_span(ln.split("|")[1]) == key
    )


def _single_leaf_path(paths, keys):
    """A path of two or more segments, listed by a row of its own literal key,
    that is its parent's only child of that depth, so a `<name>` row beside it
    overlaps it and nothing else."""
    for path in sorted(paths):
        if len(path) < 2 or _LIST_ELEMENT in path or ".".join(path) not in keys:
            continue
        siblings = [p for p in paths if len(p) == len(path) and p[:-1] == path[:-1]]
        if siblings == [path]:
            return path
    return None


def test_an_open_map_a_project_filled_is_covered_by_its_own_row(settings, sections):
    """keel ships some maps empty and documents the shape of an entry in the
    map's one row, so a project that fills one is judged against that row. An
    entry in a map keel ships filled still needs a row of its own."""
    doc, _text = settings
    heading = "config/project.json"
    rows, errs = section_rows(doc, sections, heading)
    assert not errs
    shipped = json.loads((_ROOT / heading).read_text(encoding="utf-8"))
    shipped["secrets"]["scanner"]["exclusions"] = {"a/b.json": {"rule": "why"}}
    shipped["launcher"]["credentials"] = {"n": {"model_adapter": None, "names": ["V"]}}
    paths = json_key_paths(shipped)
    assert json_row_findings(doc, heading, rows, paths, exhaustive=False) == []
    assert len(json_row_findings(doc, heading, rows, paths, exhaustive=True)) == 3
    shipped["secrets"]["scanner"]["nope"] = {"a": "b"}
    paths = json_key_paths(shipped)
    assert len(json_row_findings(doc, heading, rows, paths, exhaustive=False)) == 1


def test_an_unlisted_or_doubly_listed_key_is_one_finding(settings, sections):
    doc, _text = settings
    candidates = []
    for heading in json_configs():
        if (_ROOT / heading).is_file():
            paths = json_key_paths(
                json.loads((_ROOT / heading).read_text(encoding="utf-8"))
            )
            rows, _ = section_rows(doc, sections, heading)
            victim = _single_leaf_path(paths, {row["key"] for row in rows})
            if victim:
                candidates.append((heading, paths, victim))
    assert candidates, "no key path to plant against -- zero items"
    heading, paths, victim = candidates[0]
    rows, _ = section_rows(doc, sections, heading)
    assert json_row_findings(doc, heading, rows, paths, exhaustive=True) == []
    key = ".".join(victim)
    line = _row_line(sections[heading], key)
    planted = {
        "dropped": sections[heading].replace(line + "\n", ""),
        "overlapped": sections[heading].replace(
            line,
            line
            + "\n"
            + line.replace("`%s`" % key, "`%s.<name>`" % ".".join(victim[:-1]), 1),
        ),
        "unknown": sections[heading].replace(
            line, line + "\n" + line.replace("`%s`" % key, "`%s.nope`" % victim[0], 1)
        ),
    }
    for label, section in planted.items():
        got, errs = section_rows(doc, {heading: section}, heading)
        findings = errs + json_row_findings(doc, heading, got, paths, exhaustive=True)
        assert len(findings) == 1, (label, findings)


def test_an_unjudged_use_of_the_environment_is_a_finding_unless_its_file_is_excused(
    tmp_path,
):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "child.py").write_text(
        "import os\nenv = dict(os.environ)\n", encoding="utf-8"
    )
    (tmp_path / "scripts" / "named.py").write_text(
        "import os\nh = os.environ.get('HOME')\n", encoding="utf-8"
    )
    found = env_unjudged(tmp_path, {})
    assert len(found) == 1, found
    assert found[0].startswith("scripts/child.py:2: "), found
    assert "whole-environment" in found[0], found
    excused = {
        "config_reads": {
            "generic": {"scripts/child.py": {"reason": "builds an env", "sites": 1}}
        }
    }
    assert env_unjudged(tmp_path, excused) == []


@pytest.mark.parametrize("edited", [False, True])
def test_a_packaged_copy_reads_the_environment_as_its_source_while_current(
    tmp_path, edited
):
    script_copy.copy_with_imports(
        tmp_path,
        _ROOT,
        [
            "scripts/child_env.py",
            "scripts/config_loader.py",
            "scripts/module_identity.py",
        ],
    )
    manifest = json.loads((_ROOT / "config/project.json").read_text("utf-8"))
    manifest["packaged_child_env"]["path"] = "src/kce"
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest), "utf-8")
    assert child_env_copy.main([], root=str(tmp_path)) == ExitCode.OK
    if edited:
        with open(tmp_path / "src/kce/scripts/child_env.py", "ab") as fh:
            fh.write(b"# one more line\n")
    found = env_unjudged(tmp_path, manifest)
    assert bool([f for f in found if f.startswith("src/kce/")]) == edited, found
    assert not [f for f in found if not f.startswith("src/kce/")], found


def test_a_feature_dropped_invented_or_mislabelled_is_one_finding(
    features, derived, manifest, inventory
):
    doc, _text = features
    readers, labels, _counts = derived
    rows, _ = _feature_rows(features)
    exhaustive = _is_template(inventory)
    # Each twin is measured from the findings the catalogue already has, so a
    # project's own drift fails the catalogue test alone, not this one too.
    base = len(feature_findings(doc, rows, readers, labels, exhaustive))
    victim = _MAKE_KEY % entry_policy(manifest)["gate_target"]
    assert victim in readers, "the gate target %s is no annotated target" % victim
    dropped = [r for r in rows if r["key"] != victim]
    assert len(feature_findings(doc, dropped, readers, labels, exhaustive)) == base + 1
    row = next(r for r in rows if r["key"] == victim)
    invented = _MAKE_KEY % ("%s-undeclared" % entry_policy(manifest)["gate_target"])
    assert invented not in readers
    extra = dict(row, key=invented, Ships=_ALWAYS)
    assert (
        len(feature_findings(doc, [*rows, extra], readers, labels, exhaustive))
        == base + 1
    )
    # Twin: in a generated project a row Ships prunes is not a finding; in the
    # template every derived-shaped row must name something. The strict judge is
    # measured as a delta: a generated project already holds rows its answers
    # pruned, which the strict judge counts and the project's own judge does not.
    pruned = dict(extra, Ships="when x")
    assert (
        feature_findings(doc, [*rows, pruned], readers, labels, exhaustive=False) == []
    )
    strict = len(feature_findings(doc, rows, readers, labels, exhaustive=True))
    assert (
        len(feature_findings(doc, [*rows, pruned], readers, labels, exhaustive=True))
        == strict + 1
    )
    label = labels[victim]
    other = "[local]" if label != "[local]" else "[tree]"
    flipped = [
        dict(r, Feature=r[_FEATURE_KEY].replace("`%s`" % label, "`%s`" % other))
        if r is row
        else r
        for r in rows
    ]
    assert len(feature_findings(doc, flipped, readers, labels, exhaustive)) == base + 1


def _write(root, relpath, text):
    path = root / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_gate_tests_and_shared_script_modules_are_derived(tmp_path):
    # A planted tree: one module a script imports, one a non-script module
    # imports by its dotted name, one only a test imports, one nobody imports,
    # and gate-shaped test files inside and outside the gate directory.
    _write(
        tmp_path,
        st.CONFIG,
        json.dumps(
            {
                st.LAYERS_BLOCK: {
                    "search_roots": ["", "scripts/", "tests/"],
                    "order": [["scripts"], ["models"], ["tests"]],
                }
            }
        ),
    )
    _write(tmp_path, "scripts/lib.py", "X = 1\n")
    _write(tmp_path, "scripts/user.py", "import lib\n")
    _write(tmp_path, "scripts/kernel.py", "Y = 1\n")
    _write(tmp_path, "models/adapter.py", "from scripts import kernel\n")
    _write(tmp_path, "scripts/test_only.py", "Z = 1\n")
    _write(tmp_path, "tests/unit/test_x.py", "import test_only\n")
    _write(tmp_path, "scripts/alone.py", "W = 1\n")
    _write(tmp_path, "tests/integration/test_a_gate.py", "\n")
    _write(tmp_path, "tests/integration/test_b.py", "\n")
    _write(tmp_path, "tests/integration/sub/test_c_gate.py", "\n")
    _write(tmp_path, "tests/unit/test_d_gate.py", "\n")
    assert gate_tests(tmp_path) == {"tests/integration/test_a_gate.py"}
    assert shared_script_modules(tmp_path) == {"scripts/lib.py", "scripts/kernel.py"}


@pytest.mark.parametrize("sites", [1, 3])
def test_settings_generic_site_count_drift_is_red(tmp_path, sites):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "child.py").write_text(
        "import os\nos.environ[first]\nos.environ[second]\n", encoding="utf-8"
    )
    manifest = {
        "config_reads": {
            "generic": {"scripts/child.py": {"reason": "builds env", "sites": sites}}
        }
    }
    found = env_unjudged(tmp_path, manifest)
    assert len(found) == 2, found
    assert "scripts/child.py:2:" in found[0]
    assert "scripts/child.py:3:" in found[1]


def ships_grammar_findings(doc, rows, questions):
    """Each Ships cell is `always`, `keel maintainers only` or a `when` clause
    `ships_claim` reads (`when <question>[=<value>]`, `!=<value>`, or `is
    [not] <value>`, two joined by ` and `); where copier.yml is readable (*questions* not None) the
    question is one it asks and the value one it offers."""
    findings = []
    for row in rows:
        cell = _ships(row)
        if cell in (_ALWAYS, _MAINTAINERS):
            continue
        clauses = cell.replace("`", "").strip().split(" and ")
        clauses[1:] = [_WHEN + clause for clause in clauses[1:]]
        if not all(_SHIPS_CLAUSE.match(clause) for clause in clauses):
            findings.append(
                "%s: row `%s` says Ships %r; write always, %s, %s"
                % (doc, row["key"], row["Ships"], _MAINTAINERS, _SHIPS_FORMS)
            )
        elif questions is not None:
            claim = ships_claim(cell, questions)
            if isinstance(claim, str):
                findings.append(
                    "%s: row `%s` says Ships %r: %s"
                    % (doc, row["key"], row["Ships"], claim)
                )
    return findings


def test_every_gate_test_and_shared_script_module_has_a_row(features, derived):
    doc, _text = features
    readers, labels, counts = derived
    rows, _ = _feature_rows(features)
    groups = {_GATE_TEST_GROUP: gate_tests(_ROOT)}
    groups[_SHARED_GROUP] = shared_script_modules(_ROOT)
    base = len(feature_findings(doc, rows, readers, labels, exhaustive=True))
    for group, members in sorted(groups.items()):
        assert members, "no %s derived from the tree -- zero items" % group
        assert counts.get(group) == len(members), (group, counts.get(group))
        assert members <= set(readers), sorted(members - set(readers))
        # Twin: a member whose row is dropped is exactly one more finding.
        victim = sorted(members)[0]
        dropped = [r for r in rows if r["key"] != victim]
        assert len(dropped) == len(rows) - 1, "%s has no row to drop" % victim
        found = feature_findings(doc, dropped, readers, labels, exhaustive=True)
        assert len(found) == base + 1, found


def test_every_ships_cell_is_well_formed(features):
    doc, _text = features
    rows, findings = _feature_rows(features)
    questions = copier_questions(_ROOT)
    findings += ships_grammar_findings(doc, rows, questions)
    assert not findings, "\n".join(findings)
    victim = rows[0]["key"]
    broken = [dict(r, Ships="sometimes") if r["key"] == victim else r for r in rows]
    said = ships_grammar_findings(doc, broken, questions)
    assert len(said) == 1
    # The finding names every form the reader takes, so the fix it asks for
    # is one the reader accepts.
    for form in ("[=<value>]", "!=<value>", "is [not] <value>"):
        assert form in said[0], said
    if questions is not None:
        unasked = sorted(questions)[0] + "_unasked"
        assert unasked not in questions
        wrong = [
            dict(r, Ships=_WHEN + unasked) if r["key"] == victim else r for r in rows
        ]
        assert len(ships_grammar_findings(doc, wrong, questions)) == 1
        # Twin: a value the question does not offer.
        offered = next(
            n for n, spec in sorted(questions.items()) if _choice_values(spec)
        )
        unoffered = "%s-unoffered" % _choice_values(questions[offered])[0]
        wrong = [
            dict(r, Ships="%s%s=%s" % (_WHEN, offered, unoffered))
            if r["key"] == victim
            else r
            for r in rows
        ]
        assert len(ships_grammar_findings(doc, wrong, questions)) == 1


def test_a_drifted_make_variable_row_is_one_finding(settings, sections):
    doc, _text = settings
    assigned, referenced = make_variables(_ROOT)
    rows, _ = section_rows(doc, sections, _MAKE_HEADING)
    victim = sorted(referenced - set(assigned))[0]
    dropped = [r for r in rows if r["key"] != victim]
    assert len(make_findings(doc, dropped, assigned, referenced, exhaustive=True)) == 1
    unknown = "%s_UNSET" % victim
    assert unknown not in set(assigned) | referenced
    extra = dict(
        next(r for r in rows if r["key"] == victim), key=unknown, Ships=_ALWAYS
    )
    assert (
        len(make_findings(doc, [*rows, extra], assigned, referenced, exhaustive=True))
        == 1
    )
    soft = sorted(n for n, ops in assigned.items() if any(op == "?=" for op, _ in ops))[
        0
    ]
    broken = [dict(r, Default="`changed`") if r["key"] == soft else r for r in rows]
    assert len(make_findings(doc, broken, assigned, referenced, exhaustive=True)) == 1


def _assert_ships_twin(doc, heading, rows, readers, inventory):
    """Twin: the first row whose readers do not all ship, claimed always."""
    questions = copier_questions(_ROOT)
    conditions = inventory["exclude_conditions"]
    victim = next(
        r
        for r in rows
        if r["key"] in readers
        and ships_for_paths(readers[r["key"]], conditions, questions)[0] != _ALWAYS
    )
    flipped = [dict(r, Ships=_ALWAYS) if r is victim else r for r in rows]
    found = ships_findings(doc, heading, flipped, readers, conditions, questions)
    assert len(found) == 1, found


def test_a_drifted_environment_row_is_one_finding(
    settings, sections, inventory, manifest
):
    doc, _text = settings
    readers = env_readers(_ROOT, manifest)
    rows, _ = section_rows(doc, sections, _ENV_HEADING)
    victim = sorted(readers)[0]
    dropped = [r for r in rows if r["key"] != victim]
    assert len(env_findings(doc, dropped, readers, exhaustive=True)) == 1
    # Twin: a row no reader names is a finding until its Type says `dynamic`.
    unread = "%s_UNREAD" % victim
    assert unread not in readers
    extra = dict(
        next(r for r in rows if r["key"] == victim),
        key=unread,
        Type="string",
        Ships=_ALWAYS,
    )
    assert len(env_findings(doc, [*rows, extra], readers, exhaustive=True)) == 1
    extra["Type"] = "string; %s" % _DYNAMIC
    assert env_findings(doc, [*rows, extra], readers, exhaustive=True) == []
    _assert_ships_twin(doc, _ENV_HEADING, rows, readers, inventory)


def test_a_drifted_flag_row_is_one_finding(settings, sections, inventory):
    doc, _text = settings
    flags, _ = cli_flags(_ROOT)
    rows, _ = section_rows(doc, sections, _CLI_HEADING)
    victim = sorted(flags)[0]
    dropped = [r for r in rows if r["key"] != victim]
    assert len(cli_findings(doc, dropped, flags, exhaustive=True)) == 1
    _assert_ships_twin(doc, _CLI_HEADING, rows, cli_readers(flags), inventory)
    unknown = "%s-undeclared" % victim
    assert unknown not in flags
    extra = dict(
        next(r for r in rows if r["key"] == victim), key=unknown, Ships=_ALWAYS
    )
    assert len(cli_findings(doc, [*rows, extra], flags, exhaustive=True)) == 1
    computed = sorted(k for k, v in flags.items() if _expected_default(v) == "")[0]
    blank = [dict(r, Default="—") if r["key"] == computed else r for r in rows]
    assert len(cli_findings(doc, blank, flags, exhaustive=True)) == 1
    bare = sorted(k for k, v in flags.items() if v is None)[0]
    claimed = [dict(r, Default="`x`") if r["key"] == bare else r for r in rows]
    assert len(cli_findings(doc, claimed, flags, exhaustive=True)) == 1
    literal = sorted(k for k, v in flags.items() if _expected_default(v))[0]
    broken = [dict(r, Default="`changed`") if r["key"] == literal else r for r in rows]
    assert len(cli_findings(doc, broken, flags, exhaustive=True)) == 1


# What each setting that ships empty may hold, in the shape its own row in
# docs/reference/settings.md documents.
_REASON = "a reason"
_FILLED = {
    "config/project.json": {
        "canary.answer_sets.default": {"showcase": False},
        "changelog_fragments.categories": ["added"],
        "child_env.credentialed_values": {"HTTPS_PROXY": _REASON},
        "ci_pipeline.github_on.pull_request": {"branches": ["main"]},
        "ci_pipeline.github_on.push": {"branches": ["main"]},
        "defence_record.exempt": {"docs/design/old.md": _REASON},
        "dependency_audit.accepted": {
            "react-vite": {
                "GHSA-2222-3333-4444": {
                    "package": "left-pad",
                    "reason": _REASON,
                    "review_by": "2027-01-31",
                }
            }
        },
        "derived_files": {
            "totals": {
                "build": ["scripts/totals.py"],
                "outputs": ["docs/totals.txt"],
                "check": ["scripts/totals.py --check"],
            }
        },
        "document_kinds.extra": {"runbook": {"homes": ["ops"], "statuses": ["draft"]}},
        "document_kinds.extra_homes": {"spec": ["ops"]},
        "e2e.apps": {
            "admin": {
                "dir": "api/admin",
                "app": "serve:app",
                "factory": False,
                "kind": "fastapi-openapi",
            }
        },
        "e2e.exempt": {"rest GET /health": _REASON},
        "e2e.server.env": {"SHOP_REGION": "eu"},
        "e2e.server.secret_env": ["SHOP_TOKEN"],
        "evals.live.model_options": {"model": "gpt-4o-mini"},
        "format_owners.reasons": {"exit-codes": _REASON},
        "launcher.credentials": {"sim": {"model_adapter": None, "names": ["SIM_KEY"]}},
        "launcher.local_only": {"sim": _REASON},
        "make_targets.effect_proof_timeouts": {"trace": 60},
        "make_targets.empty_test_selections": {"smoke": _REASON},
        "make_targets.pattern_rule_exempt": {
            "docs/Makefile:%": {"reason": _REASON, "count": 1}
        },
        "make_targets.write_shape_exempt": {"publish-docs": _REASON},
        "make_targets.write_shapes": ["-ship"],
        "models.allowed_hosts.openai-compatible": ["models.example.com"],
        "models.options": {"claude-code-headless": {"model": "claude-opus-4-8"}},
        "reference_fragments.sets": [
            {"output": "docs/a.md", "head": "docs/a.d/head.part", "folder": "docs/a.d"}
        ],
        "secrets.scanner.exclusions": {"tests/fake.txt": {"generic-api-key": _REASON}},
        "shell.excluded_paths": {"ops/vendor": _REASON},
        "status_transitions.exempt": {"docs-old": _REASON},
        "structure.excluded_trees": {"ops/vendor": _REASON},
        "structure.extra_toplevel": ["hardware"],
        "test_quality.realness.exempt": {"tests/unit/test_a.py::test_a": _REASON},
        "tests.isolation.exempt.network": {"tests/unit/test_a.py::test_a": _REASON},
        "tests.isolation.exempt.stores": {"tests/unit/test_a.py::test_a": _REASON},
        "tests.isolation.exempt.writes": {"tests/unit/test_a.py::test_a": _REASON},
        "tests.isolation.stores": ["var/store"],
        "tests.ship_set": ["tests/unit/test_a.py"],
        "traceability.gaps": {"REQ-0001": _REASON},
        "transports.rest.cors_origins": ["https://shop.example.com"],
    },
    "config/practices.json": {},
}


def _put(data, key, value):
    *parents, last = key.split(".")
    for parent in parents:
        data = data[parent]
    data[last] = value


def _empty_keys(data):
    """The dotted key of every empty object and list in *data*."""
    found = set()

    def walk(node, prefix):
        if isinstance(node, dict):
            items = [(k, v) for k, v in node.items() if k != "_comment"]
            if not items:
                found.add(".".join(prefix))
            for key, value in items:
                walk(value, (*prefix, key))
        elif node == []:
            found.add(".".join(prefix))

    walk(data, ())
    return found


def test_every_setting_that_ships_empty_may_be_filled_as_documented(settings, sections):
    """A project that uses a setting the way its row says owes no further row.
    The table above is held to the empty settings, so a new one needs its shape."""
    doc, _text = settings
    questions = copier_questions(_ROOT)
    rendered = _render_manifest(complete_answers(questions, {}), _twin_source())
    sources = {
        "config/project.json": rendered,
        "config/practices.json": json.loads(
            (_ROOT / "config" / "practices.json").read_text(encoding="utf-8")
        ),
    }
    for heading, source in sources.items():
        assert set(_FILLED[heading]) == _empty_keys(source), heading
        rows, errs = section_rows(doc, sections, heading)
        assert not errs, errs
        for key, value in _FILLED[heading].items():
            _put(source, key, value)
        config_loader.resolve(source, _loader_rows(_FILLED[heading]), heading)
        paths = json_key_paths(source)
        assert json_row_findings(doc, heading, rows, paths, exhaustive=False) == []
        # A misspelt key at the top, and one beside the rows of a block's fields.
        for typo in (("no_such_block", "key"), ("layers", "app", "pth")):
            found = json_row_findings(
                doc, heading, rows, paths | {typo}, exhaustive=False
            )
            assert len(found) == 1 and ".".join(typo) in found[0], found


def _loader_rows(keys):
    return config_loader.rows(
        *(k.path for k in config_loader.KEYS if ".".join(k.path) in keys)
    )


def test_what_a_project_adds_owes_no_row(
    settings, sections, manifest, features, derived
):
    """The template owes a row for each variable, flag and feature; a project's
    own are its own, and a row that is false is still a finding there."""
    doc, _text = settings
    assigned, referenced = make_variables(_ROOT)
    readers, flags = env_readers(_ROOT, manifest), cli_flags(_ROOT)[0]
    rows = {
        h: section_rows(doc, sections, h)[0]
        for h in (_MAKE_HEADING, _ENV_HEADING, _CLI_HEADING)
    }
    catalogue, _ = _feature_rows(features)
    found = {
        owed: [
            make_findings(
                doc, rows[_MAKE_HEADING], assigned, referenced | {"STOCK_FILE"}, owed
            ),
            env_findings(
                doc, rows[_ENV_HEADING], {**readers, "SHOP_REGION": {"x.yml"}}, owed
            ),
            cli_findings(doc, rows[_CLI_HEADING], {**flags, "x.py --shop": None}, owed),
            feature_findings(
                features[0],
                catalogue,
                {**derived[0], "make stock": ["Makefile"]},
                {**derived[1], "make stock": "[read]"},
                owed,
            ),
        ]
        for owed in (True, False)
    }
    assert [len(f) for f in found[True]] == [1, 1, 1, 1], found[True]
    assert found[False] == [[], [], [], []]


@pytest.mark.parametrize("answer", ["github", "gitlab", "both"])
def test_the_readme_tree_names_only_the_ci_files_that_ship(answer: str) -> None:
    source = _ROOT / "README.md.jinja"
    if not source.is_file():
        pytest.skip(_TEMPLATE_ONLY)
    text = (
        _jinja()
        .from_string(source.read_text(encoding="utf-8"))
        .render(
            ci_pipeline=answer,
            optional_surfaces=[],
            transports=[],
            project_name="p",
            project_slug="p",
            project_title="P",
            frontend_stack="astro",
            showcase=True,
            project_description="d",
        )
    )
    tree = [line.split()[1] for line in text.splitlines() if line.startswith("├── ")]
    assert (".github/" in tree) is (answer != "gitlab")
    assert (".gitlab-ci.yml" in tree) is (answer != "github")
