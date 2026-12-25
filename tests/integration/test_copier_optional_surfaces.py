"""
title: Integration — optional surfaces stay declined across template updates
summary: Checks the optional-surface question, exclusion, retirement condition and document conditions in process, including default byte parity with the current plain documents. The real copy/update cases live in test_copier_generation.py, which is already in tests.ship_set.
"""

from pathlib import Path
from typing import Any, cast

import pytest
from test_reference_drift import complete_answers, copier_questions

import optional_deps

yaml = optional_deps.importorskip("yaml", extra="template")
jinja_sandbox = optional_deps.importorskip("jinja2.sandbox", extra="template")
copier = optional_deps.importorskip("copier", extra="template")

_ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (_ROOT / "copier.yml").is_file(),
        reason="template-only: needs copier.yml (absent in generated projects)",
    ),
]


def _config() -> dict[str, Any]:
    return cast(dict[str, Any], yaml.safe_load((_ROOT / "copier.yml").read_text()))


def _answers(selection: list[str]) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        complete_answers(
            copier_questions(_ROOT),
            {"project_name": "project_keel", "optional_surfaces": selection},
        ),
    )


def _render(text: str, selection: list[str]) -> str:
    engine = jinja_sandbox.SandboxedEnvironment(keep_trailing_newline=True)
    return cast(str, engine.from_string(text).render(**_answers(selection)))


def test_declined_containers_are_excluded() -> None:
    excluded = [_render(entry, []) for entry in _config()["_exclude"]]
    assert "containers" in excluded, "declined containers still ship"


# The first release already asked these, so every project that can update holds
# an answer to them and copier never judges their lines without one.
_ASKED_SINCE_FIRST_RELEASE = {
    "project_name",
    "showcase",
    "frontend_stack",
    "backend_python",
    "transports",
    "profiles",
}


def _dropped_without_an_answer(entries: list[str]) -> list[str]:
    """Each path an exclude line drops only because one answer is missing."""
    engine = jinja_sandbox.SandboxedEnvironment(keep_trailing_newline=True)
    answers = _answers(["containers"])
    later = [
        name
        for name, question in _config().items()
        if not name.startswith("_")
        and isinstance(question, dict)
        and name not in _ASKED_SINCE_FIRST_RELEASE
    ]
    assert "optional_surfaces" in later
    out = []
    for entry in entries:
        kept = engine.from_string(entry).render(**answers)
        for name in later:
            older = {k: v for k, v in answers.items() if k != name}
            path = engine.from_string(entry).render(**older)
            if path and path != kept:
                out.append("%s without %s" % (path, name))
    return out


def test_a_project_older_than_a_question_keeps_what_the_default_keeps() -> None:
    """copier renders the merge base from the OLD version with this version's
    exclude lines and the answers recorded then, so a line that drops a path when
    its answer is missing makes every older project's update conflict there."""
    assert _dropped_without_an_answer(_config()["_exclude"]) == []


def test_an_exclude_line_with_no_default_is_named() -> None:
    entry = "{% if 'containers' not in optional_surfaces %}containers{% endif %}"
    assert _dropped_without_an_answer([entry]) == [
        "containers without optional_surfaces"
    ]


def test_question_keeps_existing_output_by_default() -> None:
    question = _config()["optional_surfaces"]
    assert question["type"] == "str"
    assert question["multiselect"] is True
    assert question["choices"] == ["containers"]
    assert question["default"] == ["containers"]
    assert "validator" not in question
    assert "containers" not in [
        _render(entry, question["default"]) for entry in _config()["_exclude"]
    ]


def test_copier_refuses_an_unknown_surface(tmp_path: Path) -> None:
    template = tmp_path / "template"
    template.mkdir()
    (template / "copier.yml").write_text(
        yaml.safe_dump({"optional_surfaces": _config()["optional_surfaces"]})
    )
    with pytest.raises(ValueError, match="Invalid choice for 'optional_surfaces'"):
        copier.run_copy(
            str(template),
            str(tmp_path / "project"),
            data={"optional_surfaces": ["unknown"]},
            defaults=True,
            quiet=True,
        )


@pytest.mark.parametrize("twin", ["README.md.jinja", "docs/README.md.jinja"])
def test_document_rows_follow_the_selection(twin: str) -> None:
    text = (_ROOT / twin).read_text()
    assert "containers/" in _render(text, ["containers"])
    assert "containers/" not in _render(text, [])


@pytest.mark.parametrize("twin", ["README.md.jinja", "docs/README.md.jinja"])
def test_default_surface_blocks_match_the_current_plain_file(twin: str) -> None:
    # These documents have unrelated, intentional template/project differences.
    # Compare every block this question controls against its current plain text.
    opening, closing = "{% if 'containers' in optional_surfaces -%}", "{% endif -%}"
    _, *parts = (_ROOT / twin).read_text().split(opening)
    assert parts
    assert all(closing in part for part in parts), twin
    blocks = [opening + part.split(closing)[0] + closing for part in parts]
    plain = (_ROOT / twin.removesuffix(".jinja")).read_text()
    for block in blocks:
        assert _render(block, _config()["optional_surfaces"]["default"]) in plain


def test_decline_has_a_matching_keep_edited_retirement() -> None:
    migrations = _config()["_migrations"]
    matching = [
        entry
        for entry in migrations
        if "--prune" in entry["command"] and "containers" in entry["command"]
    ]
    assert len(matching) == 1
    migration = matching[0]
    assert migration["command"][1] == "scripts/jobs/keep_edited_retired.py"
    assert "--finish-with" in migration["command"]
    assert (
        _render(migration["when"].replace("_stage", "'after'"), ["containers"])
        == "False"
    )
    assert _render(migration["when"].replace("_stage", "'after'"), []) == "True"
