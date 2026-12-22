"""
title: Showcase markdown extraction
layer: backend
public_api: no
summary: Pure helpers that pull a node's renderable markdown body out of source text.
"""

from __future__ import annotations

import ast
import re

_HEADING = re.compile(r"^(#{1,6})\s")
# Import layers keep the checker above the domain; agreement tests hold this
# local scan to check_structure._unfenced_lines until a shared lower-layer helper exists.
# CommonMark 6.6 permits > inside quoted values; a whole tag ends type 7's start.
# Type-1 open names are excluded even when self-closing; closing names qualify.
HTML_BLOCK_TYPE_7 = re.compile(
    r"^ {0,3}(?:"
    r"<(?!(?:script|pre|style|textarea)(?:[ \t\f\r/>]))[a-z][a-z0-9-]*"
    r"(?:[ \t\f\r]+[a-z_:][a-z0-9_.:-]*"
    r"(?:[ \t\f\r]*=[ \t\f\r]*(?:[^ \t\f\r\"'=<>`]+|\"[^\"]*\"|'[^']*'))?)*"
    r"[ \t\f\r]*/?>|</[a-z][a-z0-9-]*[ \t\f\r]*>)[ \t]*$",
    re.IGNORECASE | re.ASCII,
)
HTML_BLOCK_TYPE_6_TAGS = (
    "address",
    "article",
    "aside",
    "base",
    "basefont",
    "blockquote",
    "body",
    "caption",
    "center",
    "col",
    "colgroup",
    "dd",
    "details",
    "dialog",
    "dir",
    "div",
    "dl",
    "dt",
    "fieldset",
    "figcaption",
    "figure",
    "footer",
    "form",
    "frame",
    "frameset",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "head",
    "header",
    "hr",
    "html",
    "iframe",
    "legend",
    "li",
    "link",
    "main",
    "menu",
    "menuitem",
    "nav",
    "noframes",
    "ol",
    "optgroup",
    "option",
    "p",
    "param",
    "search",
    "section",
    "source",
    "summary",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "title",
    "tr",
    "track",
    "ul",
)


def _fence_scan(text: str) -> tuple[list[str], int]:
    """Return (lines, 1-based EOF opener or 0), blanking fences, HTML 1-7 and inline comments within one cmark-gfm paragraph. Does not model inline code spans hiding a comment opener."""

    def leading(line: str) -> int:
        """The number of leading spaces in a tab-expanded line."""
        return len(line) - len(line.lstrip(" "))

    def quote_prefix(line: str) -> int:
        """The width of a blockquote prefix, or zero."""
        indent = leading(line)
        if indent <= 3 and line[indent : indent + 1] == ">":
            end = indent + 1
            return end + (line[end : end + 1] == " ")
        return 0

    def list_prefix(line: str) -> tuple[int, int | None]:
        """(content column, first number) for an item, or (0, None)."""
        indent = leading(line)
        if indent > 3 or not line[indent:]:
            return 0, None
        end, first = indent + 1, None
        if line[indent] not in "-+*":
            end = indent
            while end < len(line) and "0" <= line[end] <= "9":
                end += 1
            # CommonMark limits ordered markers to nine digits; treating a
            # longer number as a marker would give prose a false content column.
            if not 1 <= end - indent <= 9 or line[end : end + 1] not in (".", ")"):
                return 0, None
            first = int(line[indent:end])
            end += 1
        if line[end:] and line[end] != " ":
            return 0, None
        padding = leading(line[end:])
        if not line[end:].strip(" ") or padding > 4:
            padding = 1
        return end + padding, first

    def thematic(line: str) -> bool:
        """Whether a line is a thematic break."""
        body = line.replace(" ", "")
        return len(body) >= 3 and body[0] in "-*_" and body == body[0] * len(body)

    def heading(line: str) -> bool:
        """Whether a line starts an ATX heading."""
        end = 0
        while end < len(line) and line[end] == "#":
            end += 1
        return 1 <= end <= 6 and (end == len(line) or line[end] == " ")

    def fence_run(line: str) -> tuple[str, str]:
        """A fence run and its suffix, or an empty run."""
        indent = leading(line)
        body = line[indent:]
        if indent > 3 or not body or body[0] not in "`~":
            return "", ""
        end = 0
        while end < len(body) and body[end] == body[0]:
            end += 1
        return (body[:end], body[end:]) if end >= 3 else ("", "")

    def html_end(line: str, *, interrupt: bool = False) -> tuple[str, ...]:
        """HTML terminators, ("",) for blank-ended types 6/7, or ()."""
        if leading(line) > 3:
            return ()
        body = line.lstrip(" ")
        tags = ("script", "pre", "style", "textarea")
        lower = body.lower()
        for tag in tags:
            start = "<" + tag
            if lower.startswith(start) and (
                len(body) == len(start) or body[len(start)] in " >"
            ):
                return tuple("</" + name + ">" for name in tags)
        if body.startswith("<!--"):
            return ("-->",)
        if body.startswith("<?"):
            return ("?>",)
        if body.startswith("<![CDATA["):
            return ("]]>",)
        if body.startswith("<!") and (
            "A" <= body[2:3] <= "Z" or "a" <= body[2:3] <= "z"
        ):
            return (">",)
        tag_match = re.match(r"</?([A-Za-z][A-Za-z0-9-]*)(?=[ \t\f\r>]|/>|$)", body)
        if tag_match and tag_match.group(1).lower() in HTML_BLOCK_TYPE_6_TAGS:
            return ("",)
        if not interrupt and HTML_BLOCK_TYPE_7.fullmatch(line):
            return ("",)
        return ()

    def interrupts(line: str) -> bool:
        """Whether a line can interrupt a paragraph in a missing container."""
        # Indented text continues a paragraph, even when its text resembles a
        # block start; otherwise a lazy line would wrongly end its container.
        if leading(line) > 3:
            return False
        body = line.lstrip(" ")
        run, suffix = fence_run(line)
        column, _first = list_prefix(line)
        # CommonMark's empty-item and start-at-one limits apply only when the
        # paragraph is the last open container. A missing item or quote ends
        # before a new list starts, whatever its first number or content.
        return bool(
            (run and (run[0] != "`" or "`" not in suffix))
            or heading(body)
            or thematic(body)
            or quote_prefix(line)
            or html_end(line, interrupt=True)
            or column
        )

    # Columns are relative to the parent: dropping a quote or item must also
    # drop its descendants, even when their absolute indentation still fits.
    containers: list[tuple[str, int, bool]] = []
    boundaries = [0]
    out, fence, opened, paragraph = [], "", 0, False
    html: tuple[str, ...] = ()
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.expandtabs(4).rstrip("\r")
        matched = 0
        for index, (kind, column, empty) in enumerate(containers):
            if empty and not line.strip(" "):
                break
            width = quote_prefix(line) if kind == "quote" else column
            if kind == "item" and not line.strip(" "):
                width = min(leading(line), column)
            # An item's full content column is required: accepting partial
            # indentation would attach an outside block to the wrong item.
            elif not width or (kind == "item" and leading(line) < column):
                break
            containers[index] = (kind, column, False)
            line = line[width:]
            matched += 1
        if matched < len(containers):
            # Only paragraph text can omit a container's prefix. In particular,
            # fence content and HTML never borrow paragraph laziness.
            if paragraph and line.strip(" ") and not interrupts(line):
                out.append(raw)
                continue
            boundaries.append(len(out))
            containers = containers[:matched]
            fence, opened, html, paragraph = "", 0, (), False

        if fence:
            boundaries.append(len(out))
            run, suffix = fence_run(line)
            if (
                run
                and run[0] == fence[0]
                and len(run) >= len(fence)
                and not suffix.strip(" ")
            ):
                fence, opened = "", 0
            out.append("")
            continue
        # A blank belongs to the following block, unlike a marker end line.
        if html == ("",) and not line.strip(" "):
            html = ()
        if html:
            boundaries.append(len(out))
            # Type-1 end tags are case-insensitive HTML, unlike the literal
            # terminators of types 2 to 5; each still hides its entire end line.
            if html != ("",) and any(
                end in line.lower() if end.startswith("</") else end in line
                for end in html
            ):
                html = ()
            out.append("")
            continue

        while True:
            width = quote_prefix(line)
            if width:
                containers.append(("quote", width, False))
            else:
                width, first = list_prefix(line)
                # Thematic breaks win over item markers; otherwise spaced
                # dashes would create containers and change later indentation.
                if thematic(line.lstrip(" ")) or (
                    paragraph
                    and (first not in (None, 1) or not line[width:].strip(" "))
                ):
                    width = 0
                if not width:
                    break
                containers.append(("item", width, not line[width:].strip(" ")))
            boundaries.append(len(out))
            line = line[width:]
            paragraph = False

        html = html_end(line, interrupt=paragraph)
        if html:
            boundaries.append(len(out))
            # HTML blocks can end on their start line, so a complete comment
            # must hide that line's trailing text without consuming later prose.
            if html != ("",) and any(
                end in line.lower() if end.startswith("</") else end in line
                for end in html
            ):
                html = ()
            out.append("")
            paragraph = False
            continue
        run, suffix = fence_run(line)
        if run and (run[0] != "`" or "`" not in suffix):
            boundaries.append(len(out))
            fence, opened, paragraph = run, number, False
            out.append("")
            continue
        body = line.lstrip(" ")
        continues = bool(body) and not (
            (leading(line) <= 3 and (heading(body) or thematic(body)))
            or (not paragraph and leading(line) >= 4)
            # Setext underlines end a paragraph, including the one- and
            # two-dash forms that cannot be thematic breaks or list items.
            or (paragraph and leading(line) <= 3 and re.fullmatch(r"(?:=+|-+) *", body))
        )
        if not paragraph or not continues:
            boundaries.append(len(out))
        paragraph = continues
        out.append(raw)
    # Block precedence keeps comment markers in code from consuming prose.
    # An inline comment must close within its paragraph: block and container
    # boundaries end that scope, while lazy continuation lines stay inside it.
    boundaries.append(len(out))
    prose = []
    for index, start in enumerate(boundaries[:-1]):
        end = boundaries[index + 1]
        if start == end:
            continue
        paragraph_text = re.sub(
            r"<!--.*?-->",
            lambda match: "\n" * match.group().count("\n"),
            "\n".join(out[start:end]),
            flags=re.DOTALL,
        )
        prose.extend(paragraph_text.split("\n"))
    return prose, opened


def strip_frontmatter(text: str) -> str:
    """Return the markdown body after a leading --- frontmatter block (if any)."""
    if not text.startswith("---"):
        return text
    lines = text.split("\n")
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "\n".join(lines[i + 1 :])
    return text  # unterminated block -> treat the whole thing as body


def section_slice(body: str, lineno: int | None) -> str:
    """Return the markdown of one section: its heading down to the next heading
    of the same or higher level. ``lineno`` is 1-based within ``body`` (the
    post-frontmatter body), matching build_corpus's section lineno, which
    counts `str.splitlines` lines: a form feed or a Unicode line separator
    ends one of those and does not end a markdown line, so the number is
    turned into an offset before the body is read as markdown lines."""
    pieces = body.splitlines(keepends=True)
    if not isinstance(lineno, int) or lineno < 1 or lineno > len(pieces):
        return body
    offset = sum(len(piece) for piece in pieces[: lineno - 1])
    lines = body.split("\n")
    start = body.count("\n", 0, offset)
    first = body[offset:].split("\n", 1)[0]
    m = _HEADING.match(first)
    level = len(m.group(1)) if m else 6
    out = [first]
    headings, _ = _fence_scan(body)
    for index in range(start + 1, len(lines)):
        hm = _HEADING.match(headings[index])
        if hm and len(hm.group(1)) <= level:
            break
        out.append(lines[index])
    return "\n".join(out).strip("\n")


def module_docstring(text: str) -> str:
    """Return a Python module's docstring, or ''."""
    try:
        return ast.get_docstring(ast.parse(text)) or ""
    except (SyntaxError, ValueError):  # noqa: DROP001 -- the showcase renders an empty docstring for a module that does not parse
        return ""


def symbol_docstring(text: str, name: str) -> str:
    """Return the last documented definition for ``name``, falling back to stubs."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):  # noqa: DROP001 -- the showcase renders an empty docstring for a module that does not parse
        return ""
    for node in reversed(tree.body):
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and node.name == name
        ):
            doc = ast.get_docstring(node)
            if doc:
                return doc
    return ""


__all__ = [
    "strip_frontmatter",
    "section_slice",
    "module_docstring",
    "symbol_docstring",
]
