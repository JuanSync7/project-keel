"""
title: Showcase markdown extraction
layer: backend
public_api: no
summary: Pure helpers that extract renderable Markdown and rewrite link destinations outside code through the caller's served-document resolver.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable
from heapq import merge

_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]|$)")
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

# What ast.parse raises for a text that is not a module.
_UNPARSEABLE = (SyntaxError, ValueError)


def _fence_scan(  # noqa: C901
    text: str,
    *,
    for_links: bool = False,
    blocks: list[tuple[int, int]] | None = None,
    heading_levels: dict[int, int] | None = None,
) -> tuple[list[str], int]:
    """Return (lines, 1-based EOF opener or 0), blanking fences and HTML 1-7.

    Section mode also blanks inline comments within one cmark-gfm paragraph.
    Link mode blanks indented code and leaves inline constructs to one scan
    where the first complete opener wins.

    Its twin is `_fence_scan` in scripts/markdown_reader.py, which this layer may
    not import: a change here is made there too, and
    tests/integration/test_showcase_content_scan.py compares both results.
    """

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
    paragraph_start = 0
    table = False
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

        if for_links and not paragraph and leading(line) >= 4:
            boundaries.append(len(out))
            out.append("")
            continue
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
        if not paragraph:
            paragraph_start = len(out)
            table = False
        # A GFM delimiter row makes the preceding paragraph a table. Its
        # body rows cannot become the text of a following setext heading.
        cells = re.compile(r"(?<!\\)(?:\\\\)*\|")
        if paragraph and cells.search(out[-1]):
            columns = body.strip().strip("|").split("|")
            if len(columns) == len(cells.split(out[-1].strip().strip("|"))) and all(
                re.fullmatch(r"[ \t]*:?-+:?[ \t]*", col) for col in columns
            ):
                table = True
        underline = bool(
            paragraph and leading(line) <= 3 and re.fullmatch(r"(?:=+|-+)[ \t]*", body)
        )
        if heading_levels is not None and not containers:
            atx = _HEADING.match(line)
            if atx:
                heading_levels[len(out)] = len(atx.group(1))
            elif underline and not table:
                # Definitions precede heading text without ending the paragraph.
                # Parse the full prefix so destinations on later lines count too.
                prefix = "\n".join(out[paragraph_start:])
                definitions = _reference_definitions(prefix, prefix, [(0, len(prefix))])
                start = paragraph_start
                if definitions:
                    start += prefix.count("\n", 0, definitions[-1][2]) + 1
                if start < len(out):
                    heading_levels[start] = 1 if body[0] == "=" else 2
        continues = bool(body) and not (
            (leading(line) <= 3 and (heading(body) or thematic(body)))
            or (not paragraph and leading(line) >= 4)
            # Setext underlines end a paragraph, including the one- and
            # two-dash forms that cannot be thematic breaks or list items.
            or underline
        )
        if not paragraph or not continues:
            boundaries.append(len(out))
        paragraph = continues
        out.append(raw)
    # Block precedence keeps comment markers in code from consuming prose.
    # An inline comment must close within its paragraph: block and container
    # boundaries end that scope, while lazy continuation lines stay inside it.
    boundaries.append(len(out))
    if blocks is not None:
        offsets = [0]
        for raw in text.split("\n"):
            offsets.append(offsets[-1] + len(raw) + 1)
        blocks.extend(
            (offsets[start], min(len(text), offsets[end] - 1))
            for start, end in zip(boundaries, boundaries[1:], strict=False)
            if start < end
        )
    if for_links:
        return out, opened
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


def strip_frontmatter(text: str, opens: Callable[[str], bool]) -> str:
    """Return the markdown body after a leading --- frontmatter block (if any).
    *opens* says whether a text's first line is the block's marker
    (scripts/corpus_level.py opens_frontmatter)."""
    if not opens(text):
        return text
    lines = text.splitlines(keepends=True)
    for i in range(1, len(lines)):
        if opens(lines[i]):
            return "".join(lines[i + 1 :])
    return text  # unterminated block -> treat the whole thing as body


def _inline_ranges(prose: str, start: int, end: int) -> list[tuple[int, int]]:
    """Return one inline scope per block, or per GFM table cell."""
    lines = prose[start:end].split("\n")
    # GFM splits on unescaped pipes before parsing inline code, even when a
    # pipe is inside a code span. Ordinary paragraph pipes do not split scope.
    cells = re.compile(r"(?<!\\)(?:\\\\)*\|")
    container = r"^(?: {0,3}>[ \t]?| {0,3}(?:[-+*]|[0-9]{1,9}[.)])[ \t]+)*[ \t]*"
    table = False
    offset = start
    ranges = []
    for index, line in enumerate(lines):
        if index + 1 < len(lines):
            header = re.sub(container, "", line)
            separator = re.sub(container, "", lines[index + 1])
            columns = separator.strip().strip("|").split("|")
            if (
                cells.search(header)
                and len(columns) == len(cells.split(header.strip().strip("|")))
                and all(re.fullmatch(r"\s*:?-+:?\s*", col) for col in columns)
            ):
                if offset > start:
                    ranges.append((start, offset - 1))
                table = True
        if table:
            cell_start = offset
            for pipe in cells.finditer(line):
                ranges.append((cell_start, offset + pipe.end() - 1))
                cell_start = offset + pipe.end()
            ranges.append((cell_start, offset + len(line)))
        offset += len(line) + 1
    return ranges if table else [(start, end)]


# cmark-gfm refuses a destination nested deeper than this; without the limit a
# run of unclosed openers is rescanned to the end of its block from each one.
_MAX_DESTINATION_PARENS = 32


def _link_destination(
    text: str, start: int, *, limit: int | None = None
) -> tuple[int, int, int] | None:
    """Return destination offsets and the offset after its enclosing angle."""
    angle = text[start : start + 1] == "<"
    start += int(angle)
    end, depth = start, 0
    limit = len(text) if limit is None else limit
    while end < limit:
        char = text[end]
        if char == "\\" and end + 1 < limit:
            end += 2
            continue
        if angle:
            if char in "<>\n":
                break
        elif char.isspace() or (char == ")" and not depth):
            break
        elif char == "(":
            depth += 1
            if depth > _MAX_DESTINATION_PARENS:
                return None
        elif char == ")":
            depth -= 1
        end += 1
    if end == start or depth or (angle and text[end : end + 1] != ">"):
        return None
    return start, end, end + int(angle)


def _inline_prose(text: str) -> str:
    """Blank complete code, comments, autolinks and tags in opener order."""
    tag = re.compile(
        r"(?:</[A-Za-z][A-Za-z0-9-]*[ \t\n\f\r]*>|<[A-Za-z][A-Za-z0-9-]*"
        r"(?:[ \t\n\f\r]+[A-Za-z_:][A-Za-z0-9_.:-]*"
        r"(?:[ \t\n\f\r]*=[ \t\n\f\r]*(?:[^ \t\n\f\r\"'=<>`]+|\"[^\"]*\"|'[^']*'))?)*"
        r"[ \t\n\f\r]*/?>)"
    )
    autolink = re.compile(
        r"<(?:[A-Za-z][A-Za-z0-9+.-]{1,31}:[^<>\x00-\x20]*|"
        r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
        r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)>"
    )
    # Index runs independently of HTML: an earlier code opener can consume a
    # backtick that would otherwise belong to an attribute or comment.
    runs = list(re.finditer(r"`+", text))
    following: dict[int, int] = {}
    code_ends: dict[int, int] = {}
    for run in reversed(runs):
        length = run.end() - run.start()
        code_ends[run.start()] = following.get(length, 0)
        following[length] = run.end()
    comment_ends = iter(re.finditer("-->", text))
    comment_end = next(comment_ends, None)
    chars = list(text)
    pos = 0
    while pos < len(text):
        end = 0
        if text[pos] == "\\":
            pos += 2
            continue
        if text[pos] == "`":
            end = code_ends.get(pos, 0)
            if not end:
                while pos < len(text) and text[pos] == "`":
                    pos += 1
                continue
        elif text.startswith("<!--", pos):
            while comment_end is not None and comment_end.start() < pos + 4:
                comment_end = next(comment_ends, None)
            if comment_end is not None:
                end = comment_end.end()
        elif text[pos] == "<":
            match = autolink.match(text, pos) or tag.match(text, pos)
            if match:
                end = match.end()
        if end:
            for index in range(pos, end):
                if chars[index] != "\n":
                    chars[index] = " "
            pos = end
        else:
            pos += 1
    return "".join(chars)


def _inline_destinations(
    body: str, prose: str, start: int, end: int
) -> list[tuple[int, int]]:
    """Return destinations of links whose full syntax stays in one block."""
    labels: list[tuple[int, bool]] = []
    targets = []
    whitespace = re.compile(r"[ \t\n]*")
    closing = re.compile(
        r"""(?:\s+(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\((?:\\.|[^)\\])*\)))?\s*\)"""
    )
    pos = start
    while pos < end:
        char = prose[pos]
        if char == "\\":
            pos += 2
            continue
        if char == "[":
            labels.append((pos, False))
        elif char == "!" and prose[pos + 1 : pos + 2] == "[":
            labels.append((pos + 1, True))
            pos += 1
        elif char == "]" and labels:
            _, image = labels.pop()
            if prose[pos + 1 : pos + 2] == "(" and not image:
                space = whitespace.match(body, pos + 2, end)
                assert space is not None
                parsed = _link_destination(body, space.end(), limit=end)
                if parsed is not None:
                    left, right, after = parsed
                    close = closing.match(body, after, end)
                    if close:
                        targets.append((left, right))
                        # A parsed inner link invalidates all enclosing labels.
                        labels.clear()
                        pos = close.end()
                        continue
        pos += 1
    return targets


def _reference_definitions(
    body: str, prose: str, blocks: list[tuple[int, int]]
) -> list[tuple[int, int, int]]:
    """Return (destination, start, end) for definitions at block starts."""
    prefix = r"(?: {0,3}>[ \t]?| {0,3}(?:[-+*]|[0-9]{1,9}[.)])[ \t]+)* {0,3}"
    definition = re.compile(
        r"(?P<prefix>" + prefix + r")\[(?!\^)(?P<label>(?:\\.|[^\[\]\\\n])+)\]:[ \t]*"
    )
    title = r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\((?:\\.|[^()\\])*\))"""
    targets = []
    for start, end in blocks:
        text = prose[start:end]
        authored = body[start:end]
        pos = 0
        while match := definition.match(text, pos):
            original = definition.match(authored, pos)
            if (
                original is None
                or original.end() != match.end()
                or not match["label"].strip()
            ):
                break
            target = match.end()
            if authored[target : target + 1] == "\n":
                continuation = re.match(prefix + r"[ \t]*", authored[target + 1 :])
                assert continuation is not None
                if continuation.group().count(">") != match["prefix"].count(">"):
                    break
                target += 1 + continuation.end()
            parsed = _link_destination(authored, target)
            if parsed is None:
                break
            _, _, after = parsed
            line_end = authored.find("\n", after)
            if line_end < 0:
                line_end = len(authored)
            if not re.fullmatch(
                r"(?:[ \t]+" + title + r")?[ \t]*", authored[after:line_end]
            ):
                break
            targets.append((start + target, start + pos, start + line_end))
            pos = line_end + 1
    return targets


def rewrite_links(body: str, destination: Callable[[str], str]) -> str:
    """Rewrite Markdown link destinations outside code, preserving other bytes.

    Inline links and reference definitions share destination syntax. Inline
    images keep their source paths. The caller decides which targets it can serve.
    """
    blocks: list[tuple[int, int]] = []
    visible, _ = _fence_scan(body, for_links=True, blocks=blocks)
    prose = "\n".join(
        line.ljust(len(raw))
        for raw, line in zip(body.split("\n"), visible, strict=True)
    )
    references = _reference_definitions(body, prose, blocks)
    # Definitions are block syntax: their labels and titles are never parsed
    # as inline links or paired with backticks in the following paragraph.
    chars = list(prose)
    for _, start, end in references:
        for index in range(start, end):
            if chars[index] != "\n":
                chars[index] = " "
    prose = "".join(chars)
    targets = []
    for target_start, _, _ in references:
        parsed = _link_destination(body, target_start)
        if parsed is not None:
            targets.append(parsed[:2])
    inline_targets: list[tuple[int, int]] = []
    for block_start, block_end in blocks:
        for start, end in _inline_ranges(prose, block_start, block_end):
            inline = _inline_prose(prose[start:end])
            inline_targets.extend(
                (start + left, start + right)
                for left, right in _inline_destinations(
                    body[start:end], inline, 0, end - start
                )
            )
    pieces: list[str] = []
    previous = 0
    # Each scan yields disjoint destinations in source order; merging their
    # two streams avoids sorting and copying the document once per edit.
    for start, end in merge(targets, inline_targets):
        target = body[start:end]
        rewritten = destination(target)
        if rewritten != target:
            pieces.extend((body[previous:start], rewritten))
            previous = end
    pieces.append(body[previous:])
    return "".join(pieces)


def heading_levels(body: str) -> dict[int, int]:
    """The level of each heading of *body*, by its 0-based markdown line."""
    levels: dict[int, int] = {}
    _fence_scan(body, heading_levels=levels)
    return levels


def section_slice(body: str, lineno: int | None, levels: dict[int, int]) -> str:
    """Return the markdown of one section: its heading down to the next heading
    of the same or higher level. ``levels`` is ``heading_levels(body)``, passed
    in so a document's sections share one scan. ``lineno`` is 1-based within
    ``body`` (the post-frontmatter body), matching build_corpus's section lineno, which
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
    level = levels.get(start, 6)
    out = [first]
    for index in range(start + 1, len(lines)):
        if index in levels and levels[index] <= level:
            break
        out.append(lines[index])
    return "\n".join(out).strip("\n")


def docstrings(text: str) -> dict[str | None, str]:
    """The docstrings of a Python module: its own under None, and under each
    top-level name the one of that name's last documented definition."""
    try:
        tree = ast.parse(text)
    except _UNPARSEABLE:  # noqa: DROP001 -- the showcase renders an empty docstring for a module that does not parse
        return {}
    found: dict[str | None, str] = {None: ast.get_docstring(tree) or ""}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            doc = ast.get_docstring(node)
            if doc:
                found[node.name] = doc
    return found


__all__ = [
    "strip_frontmatter",
    "rewrite_links",
    "heading_levels",
    "section_slice",
    "docstrings",
]
