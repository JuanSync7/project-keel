"""
title: Unit — the document frontmatter's one owner file, held equal to the gate
kind: tests
layer: n/a
summary: config/document_frontmatter/document-frontmatter.schema.json, which `document_frontmatter.schema` names, is the one definition of the frontmatter every governed document carries. check_A does not read it: a gate must judge a document in a tree whose config is broken, and ADR-K-0028 keeps the known versions in code, so this test holds the two equal: the required keys, the known `schema:` stamps, and the `form`, `layer` and `visibility` words. Kinds and their statuses stay in scripts/document_kinds_data.py, which a project extends through `document_kinds.extra`, and the file names that registry and lists none of them. Each failure names the file to edit.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402

pytestmark = pytest.mark.unit

_KEY = ("document_frontmatter", "schema")


def _owner():
    """(the owner file's path, the parsed file), both through the config loader."""
    rel = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(_KEY),
        "config/project.json",
        environ={},
    )[_KEY]
    return rel, config_loader.read(str(_ROOT), rel)


def test_the_owner_file_requires_the_keys_check_a_requires():
    rel, schema = _owner()
    assert tuple(schema["required"]) == cs.REQUIRED_KEYS, (
        "%s `required` and scripts/check_structure.py REQUIRED_KEYS differ; "
        "make them the same" % rel
    )
    assert set(schema["required"]) <= set(schema["properties"]), rel


@pytest.mark.parametrize(
    "key, words, where",
    [
        ("schema", corpus_level.known_doc_stamps(), "corpus_level.DOC_FORMAT_VERSIONS"),
        ("form", sorted(cs.FORMS), "check_structure.FORMS"),
        ("layer", sorted(cs.LAYERS), "check_structure.LAYERS"),
        ("visibility", cs.VISIBILITY_ORDER, "check_structure.VISIBILITY_ORDER"),
    ],
)
def test_the_owner_file_and_the_gate_hold_the_same_words(key, words, where):
    rel, schema = _owner()
    stated = schema["properties"][key]["enum"]
    assert stated == list(words), (
        "%s `properties.%s.enum` and scripts/ %s differ; make them the same"
        % (rel, key, where)
    )


@pytest.mark.parametrize("key", ["kind", "status"])
def test_the_owner_file_points_at_the_kind_registry_and_copies_no_word_of_it(key):
    rel, schema = _owner()
    row = schema["properties"][key]
    assert "enum" not in row, rel
    assert "scripts/document_kinds_data.py" in row["description"], rel
