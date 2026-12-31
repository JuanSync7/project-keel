"""
title: Integration — showcase section scanner agreement
summary: Compare both results of the two scans, the blanked lines and the line an unclosed fence opens on, over repository documents and list/HTML regressions without importing private package symbols.
"""

import runpy
from pathlib import Path

import check_structure as cs
import pytest

import source_tree

pytestmark = pytest.mark.integration


def test_section_scan_agrees_with_checker_for_repository_documents():
    root = Path(__file__).resolve().parents[2]
    # The source-level agreement check complements the public markdown tests;
    # import layers prohibit the domain from importing the checker directly.
    scan = runpy.run_path(str(root / "src/backend/showcase/_content.py"))["_fence_scan"]
    documents = [
        p
        for p in source_tree.glob_outside_left_out(root, root, "**/*")
        if p.name.endswith((".md", ".md.jinja"))
        and p.is_file()
        and p.resolve().is_relative_to(root)
    ]
    samples = [p.read_text(encoding="utf-8") for p in documents]
    samples += [
        "## A\n\n" + middle + "\n\n## B\nb"
        for middle in [
            "- ```sh\n  x\n  ```",
            "1. ```sh\n   x\n   ```",
            "<!--\n```sh\n-->",
            "- ```sh\n  x",
            "```sh\nx",
            "~~~~\nx\n~~~",
            "> ```sh\n> x",
            "<!--\n## h\n-->",
        ]
    ]
    for body in samples:
        assert scan(body) == cs._fence_scan(body)
    assert documents


def test_both_scans_know_the_same_html_block_tags():
    """A tag one of them lacks ends a paragraph for the other alone, so the text
    below it is blanked in one reading and prose in the other."""
    root = Path(__file__).resolve().parents[2]
    twin = runpy.run_path(str(root / "src/backend/showcase/_content.py"))
    tags = twin["HTML_BLOCK_TYPE_6_TAGS"]
    assert sorted(tags) == sorted(cs.markdown_reader.HTML_BLOCK_TYPE_6_TAGS)
    for tag in tags + ("source",):
        body = "text\n<%s>\n## h\n\n## B" % tag
        assert twin["_fence_scan"](body) == cs._fence_scan(body), tag


@pytest.mark.parametrize("marker", ["`", "~"])
@pytest.mark.parametrize("length", range(3, 6))
@pytest.mark.parametrize("indent", range(5))
@pytest.mark.parametrize("info", ["", "python", " python extra", "`invalid`"])
@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize("container", ["", "- ", "> "])
def test_section_scan_agrees_for_generated_fence_shapes(
    marker, length, indent, info, closed, container
):
    root = Path(__file__).resolve().parents[2]
    scan = runpy.run_path(str(root / "src/backend/showcase/_content.py"))["_fence_scan"]
    prefix = "  " if container == "- " else container
    lines = [
        "## Before",
        "",
        container + " " * indent + marker * length + info,
        prefix + "# comment",
        prefix + "body",
    ]
    if closed:
        lines.append(prefix + " " * indent + marker * length)
    lines.extend(["", "## After", "tail"])
    body = "\n".join(lines)
    assert scan(body) == cs._fence_scan(body)
