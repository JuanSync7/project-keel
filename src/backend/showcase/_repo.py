"""
title: Showcase repository facade
layer: backend
public_api: yes
summary: Loads this repository's facts and corpus into the Showcase object the API serves. Data it cannot use raises ConfigUnreadable naming the file and the repair, before any export is written.

A file's body is served from the bytes that were judged, read once. A folder on the
visibility chain that cannot be listed stops the load; in an already loaded model it
is remembered, and no file is served.
"""

from __future__ import annotations

import json
import logging
import os
import posixpath
import re
import threading
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from dataclasses import replace
from typing import Any
from urllib.parse import unquote

from backend.shared import display_title
from backend.util import JsonTooDeep, check_json_depth

from . import _content, _data, _llms, _query
from ._models import (
    Check,
    DocGroup,
    Feature,
    Layer,
    Link,
    ModelAdapter,
    NodeDetail,
    Overview,
    PracticeItem,
    Principle,
    ProfileState,
    SearchHit,
    Stats,
    Step,
    Transport,
)
from .contracts import ConfigRules, LevelRules

# config/practices.json `practices[].row` for an entry that omits it
# (docs/reference/settings.md). A KEYS row in scripts/config_loader.py walks
# object keys only and cannot name a key inside each `practices` entry.
_UNNUMBERED_ROW = 9999
_LOG = logging.getLogger(__name__)

# What reading a file by its path can raise.
_UNREADABLE = (OSError, ValueError)


class _Reading:
    """What one reading of the tree has found: each name's content_state, and
    for each node file the bytes read once and the level they state now, by
    path, so a file shared by many nodes (a README.md on every chain, a module
    and its symbols) is read once."""

    def __init__(
        self, root: str, leave_out: tuple[str, ...], levels: LevelRules
    ) -> None:
        self._root = root
        self._levels = levels
        self._leave_out = leave_out
        self._walked: dict[str, list[str]] | None = None
        self.states: dict[str, tuple[str, str]] = {}
        # path -> (level stated now by the bytes read, the text of those bytes)
        self.found: dict[str | None, tuple[list[str | None] | None, str | None]] = {}
        # What the sections of one document, or the symbols of one module, share:
        # worked out for each of them it made an export quadratic.
        self.headings: dict[str, dict[int, int]] = {}
        self.docstrings: dict[str, dict[str | None, str]] = {}

    def walked(self) -> dict[str, list[str]]:
        """Every path the tree reaches each real file by, walked once per
        reading, with the build's own set of left-out directories
        (corpus_level.chain_walk): the paths corpus_level.served_chain ranks a
        file by, so a README.md that reaches a file only through a link is on
        its chain and one in a tree the build left out is not."""
        if self._walked is None:
            self._walked = self._levels.chain_walk(self._root, self._leave_out)
        return self._walked

    def state(self, name: str) -> tuple[str, str]:
        if name not in self.states:
            self.states[name] = self._levels.content_state(name)
        return self.states[name]


class Showcase:
    """A read model of the template as a product, assembled from in-memory data.

    Pure and disk-free: construct it with already-loaded ``project`` and
    ``corpus`` dicts (so unit tests need no filesystem). ``load_showcase`` is the
    thin shell that reads the live repo and builds one. Every accessor returns
    frozen value objects (``_models``) the transport layer serialises as-is.

    ``served_visibilities`` is config/project.json
    ``corpus.served_visibilities`` as the caller resolved it: the corpus is
    cut to those levels once, here, so no accessor can name a node at another.
    ``config`` and ``levels`` are the project's own rules, passed in because
    src/ imports nothing from scripts/: the modules scripts/config_loader.py
    and scripts/corpus_level.py (``contracts.ConfigRules``, ``LevelRules``).
    With a ``root``, every accessor also asks the level the node's file
    states on disk now (``config_loader.is_served_now``) over the README.md
    chain the corpus build ranks it by, links included, so a file
    reclassified after the corpus was built is neither shown nor read, and
    no title, path, summary, link or count of it is returned by any route.
    The chain is made over the tree the build walked: the corpus records the
    directories its walk left out (``leave_out``), and a corpus with nodes
    and no usable record raises ConfigUnreadable naming the rebuild. A level
    that cannot be read serves nothing. A judgement is a snapshot of the
    bytes read once and served from that read: a README.md on the chain that
    tightens after it is seen by the next request. With no ``root`` the
    model reads no file, so the corpus level is the only one.
    An incomplete visibility-chain walk is logged once and cached until this
    model is replaced; repairing directory access requires a model reload.
    """

    def __init__(
        self,
        *,
        name: str,
        project: dict[str, Any],
        corpus: dict[str, Any],
        practices: dict[str, Any] | None = None,
        present_scripts: frozenset[str] = frozenset(),
        root: str = "",
        served_visibilities: Collection[str],
        config: ConfigRules | None = None,
        levels: LevelRules | None = None,
    ) -> None:
        self._config, self._rules = config, levels = _passed(config, levels)
        self._name = name
        self._project = project or {}
        config.resolve(
            self._project,
            config.rows(
                ("name",),
                ("layers",),
                ("transports",),
                ("models",),
                ("practices", "profiles"),
                ("layers", "frontend", "stack"),
                ("layers", "frontend", "root"),
            ),
            config.CONFIG_FILE,
        )
        self._leave_out = _recorded_leave_out(root, corpus or {}, config, levels)
        self._corpus = _query.served(
            corpus or {"nodes": []}, served_visibilities, config
        )
        self._practices = practices or {}
        self._present = present_scripts
        self._root = root
        self._served = frozenset(served_visibilities)
        self._by_id = {n["node_id"]: n for n in self._corpus.get("nodes", [])}
        self._docs_by_path = {
            n["path"]: n
            for n in self._by_id.values()
            if n.get("kind") == "doc" and isinstance(n.get("path"), str)
        }
        # path -> (key, level stated now), see _judge.
        self._levels: dict[
            str,
            tuple[
                tuple[tuple[str, tuple[str, str]], ...],
                list[str | None] | None,
            ],
        ] = {}
        self._tls = threading.local()
        self._reading_lock = threading.Lock()
        self._walk_refusal: Exception | None = None
        self._walk_refusal_lock = threading.Lock()

    @contextmanager
    def reading(self) -> Iterator[None]:
        """Hold one reading of the tree open: every accessor called inside
        reads each file once and shares what it found, so a caller that asks
        for many nodes in turn (the static export, llms-full.txt) does not
        read the tree again for each. An accessor called outside one opens
        its own, so nothing a request reads outlives it. Per thread, and one
        thread at a time: a reading is thousands of short system calls, and
        four at once took six times as long as the same four in turn (measured
        over this repo's own corpus)."""
        if getattr(self._tls, "reading", None) is not None:
            yield
            return
        with self._reading_lock:
            self._tls.reading = _Reading(self._root, self._leave_out, self._rules)
            try:
                yield
            finally:
                self._tls.reading = None

    def _served_now(self, n: dict[str, Any]) -> bool:
        # Asked on every read, not once at load: the router reloads only when
        # the config or the corpus changes, and a reclassified file changes
        # neither.
        if not self._root:
            return True
        with self.reading():
            now, _ = self._judge(n.get("path"), self._tls.reading)
        return self._config.is_served_now(n, self._served, now)

    def _judge(
        self, path: str | None, reading: _Reading
    ) -> tuple[list[str | None] | None, str | None]:
        # (the level the file states now, the text of the bytes that stated
        # it): the file is read once, judged from those bytes and the text
        # decoded from them is what a body is made of, so the path is never
        # opened a second time between a judgement and what it serves. A level
        # that cannot be read has no text.
        #
        # Parsing every Python file's docstring on each request costs about a
        # second over this repo's own corpus (measured), so the parsed level
        # is kept, keyed on the digest of the file's bytes and of each
        # README.md on its chain, read again on every judgement. Never on size
        # or times: a rewrite of the same length inside one timestamp tick
        # leaves both as they were, and an absent README.md and a dangling one
        # stat alike. A level is kept only when every README.md on its chain
        # reads or is absent; for any other state (a directory, a dangling
        # link, an unreadable name) it is worked out again, and stated_in
        # serves nothing for it. It is kept only if the READMEs are the same
        # after it was worked out as before.
        # The chain is the one the corpus build ranks the node by
        # (corpus_level.served_chain over corpus_level.chain_walk with the
        # directories the build left out): the README.md of every directory a
        # link reaches the file from counts too, so reclassifying one of them
        # is seen. The walk that finds those links is repeated on each
        # reading, never kept: a link added later changes the chain.
        if not path or self._walk_refusal is not None:
            return None, None
        if path in reading.found:
            return reading.found[path]
        full = os.path.join(self._root, path)
        try:
            with open(full, "rb") as fh:
                data = fh.read()
        except _UNREADABLE:  # noqa: DROP001 -- a file that cannot be read states no level, so it serves nothing
            reading.found[path] = (None, None)
            return reading.found[path]
        try:
            walked = reading.walked()
        except self._rules.ChainWalkRefused as exc:
            # Retrying for every node repeats an expensive walk without making
            # its incomplete chain usable. Only a fresh model may try again.
            with self._walk_refusal_lock:
                if self._walk_refusal is None:
                    self._walk_refusal = exc
                    _LOG.warning(
                        "visibility chain cannot be walked: %s; serving no files until model reload",
                        exc,
                    )
            reading.found[path] = (None, None)
            return reading.found[path]
        names = [full, *self._rules.served_chain(full, self._root, walked)]
        key = ((full, self._rules.content_state_of(data)),) + tuple(
            (name, reading.state(name)) for name in names[1:]
        )
        keepable = all(
            state[0] in (self._rules.CONTENT_READ, self._rules.CONTENT_ABSENT)
            for _, state in key[1:]
        )
        kept = self._levels.get(path)
        if keepable and kept is not None and kept[0] == key:
            now = kept[1]
        else:
            now = self._rules.stated_in(self._root, path, data, walked)
            if keepable and key[1:] == tuple(
                (name, self._rules.content_state(name)) for name in names[1:]
            ):
                self._levels[path] = (key, now)
        text = None
        if now is not None:
            try:
                text = self._rules.decode_text(data)
            except ValueError:  # noqa: DROP001 -- bytes that are not UTF-8 state no level, so now is None above
                text = None
        reading.found[path] = (now, text)
        return reading.found[path]

    def _live(self) -> dict[str, Any]:
        """The corpus cut to the nodes served now: the one view every accessor
        that returns a node's title, path, summary, link or count reads, so
        none can name a node the file's level on disk now hides."""
        with self.reading():
            return _query.keep(self._corpus, self._served_now, self._config)

    # -- curated narrative ---------------------------------------------------
    def features(self) -> tuple[Feature, ...]:
        """The product features for the features page. The prose is curated;
        each link is kept only when its target is a node served now (see
        ``_linked``)."""
        with self.reading():
            return tuple(
                replace(f, links=self._linked(f.links)) for f in _data.FEATURES
            )

    def principles(self) -> tuple[Principle, ...]:
        """The governing conventions for the conventions page; links as for
        ``features``."""
        with self.reading():
            return tuple(
                replace(p, links=self._linked(p.links)) for p in _data.PRINCIPLES
            )

    def _linked(self, links: tuple[Link, ...]) -> tuple[Link, ...]:
        # A curated link names a corpus node by id (a doc, or a section of it
        # as `doc#anchor`), so it is a title-less pointer to a node the
        # showcase may no longer serve: the entry's text stays, curated by the
        # project, and a link whose target is not a node of the view served
        # now is dropped, whether the corpus never held it, the build hid it
        # or its file's level hides it now. Dropped, not redirected: a link to
        # a page that answers 404 helps no one, and a stand-in would name
        # what the view hides.
        with self.reading():
            return tuple(
                ln
                for ln in links
                if ln.href in self._by_id and self._served_now(self._by_id[ln.href])
            )

    def checks(self) -> tuple[Check, ...]:
        """The deterministic-check catalogue, each flagged present/absent on disk."""
        return tuple(
            replace(c, present=(c.script in self._present)) for c in _data.CHECKS
        )

    def setup_steps(self) -> tuple[Step, ...]:
        """The 'use it in your own project' guide."""
        return _data.SETUP_STEPS

    # -- derived overview ----------------------------------------------------
    def overview(self) -> Overview:
        """Identity + layers + transports + headline counts (live from the repo)."""
        live = self._live()
        kinds = _query.count_kinds(live)
        groups = _query.doc_tree(live)
        stats = Stats(
            docs=kinds.get("doc", 0),
            modules=kinds.get("module", 0),
            sections=kinds.get("section", 0),
            symbols=kinds.get("symbol", 0),
            directories=len(groups),
            checks=len(_data.CHECKS),
        )
        return Overview(
            name=self._name,
            # Derived from the manifest name, never a literal: a generated project
            # that answers to the TEMPLATE's name in its own overview page is the
            # defect, and a hardcode here is invisible because the adjacent `name`
            # field was always correct.
            title=display_title(self._name),
            tagline=_data.TAGLINE,
            summary=_data.SUMMARY_TEMPLATE.format(title=display_title(self._name)),
            conventions=_data.CONVENTIONS,
            layers=self._layers(),
            transports=self._transports(),
            stats=stats,
        )

    def _layers(self) -> tuple[Layer, ...]:
        self._config.resolve(
            self._project,
            self._config.rows(
                ("layers", "frontend", "stack"), ("layers", "frontend", "root")
            ),
            self._config.CONFIG_FILE,
        )
        out = []
        for name, spec in self._project.get("layers", {}).items():
            if name.startswith("_") or not isinstance(spec, dict):
                continue
            out.append(
                Layer(
                    name=name,
                    language=spec.get("language") or "",
                    path=spec.get("path") or spec.get("root") or "",
                    stack=spec.get("stack") or "",
                    available=tuple(spec.get("available", []) or ()),
                )
            )
        return tuple(out)

    def _transports(self) -> tuple[Transport, ...]:
        t = self._project.get("transports") or {}
        enabled = set(t.get("enabled", []) or [])
        out = []
        for name, directory in sorted((t.get("available") or {}).items()):
            out.append(
                Transport(name=name, directory=directory, enabled=name in enabled)
            )
        return tuple(out)

    def model_adapters(self) -> tuple[ModelAdapter, ...]:
        """The model/provider adapters this project makes available (from the manifest).

        Projected from config/project.json's optional ``models`` block (default +
        available) exactly like transports — so the read model stays pure and never
        imports the ``models/`` adapter layer. Empty when the block is absent.
        """
        m = self._project.get("models") or {}
        default = m.get("default")
        out = []
        for name, directory in sorted((m.get("available") or {}).items()):
            out.append(
                ModelAdapter(name=name, directory=directory, default=(name == default))
            )
        return tuple(out)

    def practice_items(self) -> tuple[PracticeItem, ...]:
        """The coding practices this project recognises (from config/practices.json).

        Projected from the registry's ``practices`` array like ``model_adapters`` —
        so the read model stays pure and never imports the ``scripts/`` checks or
        the ``config/`` layer. Sorted by ``row``; empty when the registry is absent.
        A non-integer row raises ConfigUnreadable without quoting its value.
        """
        out = []
        for p in self._practices.get("practices") or []:
            if not isinstance(p, dict):
                continue
            row = p.get("row", _UNNUMBERED_ROW)
            # bool is an int subclass, and int() would read "2" or truncate 1.5.
            if type(row) is not int:
                # The value can be a credential pasted into the registry.
                raise self._config.ConfigUnreadable(
                    "config/practices.json",
                    [
                        "config/practices.json: invalid practice row; repair it with an integer"
                    ],
                ) from None
            out.append(
                PracticeItem(
                    id=p.get("id", ""),
                    row=row,
                    scope=p.get("scope", ""),
                    tier=p.get("tier", ""),
                    status=p.get("status", ""),
                    title=p.get("title", ""),
                    mechanism=p.get("mechanism", ""),
                )
            )
        return tuple(sorted(out, key=lambda x: (x.row, x.id)))

    def domain_profiles(self) -> tuple[ProfileState, ...]:
        """The domain coding-practice profiles this project defines, each flagged
        on/off. Definitions (tags + the practices they activate) come from
        config/practices.json ``profiles``; the on/off flags from
        config/project.json ``practices.profiles``. All off keeps the template
        domain-neutral; empty when the registry is absent. Sorted by name.
        """
        defs = self._practices.get("profiles") or {}
        flags = ((self._project.get("practices") or {}).get("profiles")) or {}
        out = []
        for name, spec in defs.items():
            if str(name).startswith("_") or not isinstance(spec, dict):
                continue
            out.append(
                ProfileState(
                    name=name,
                    tags=tuple(spec.get("tags", []) or ()),
                    activates=tuple(spec.get("activates", []) or ()),
                    enabled=flags.get(name) is True,
                )
            )
        return tuple(sorted(out, key=lambda x: x.name))

    # -- corpus navigation (delegates to pure _query) ------------------------
    def doc_tree(self) -> tuple[DocGroup, ...]:
        """Docs grouped by top-level directory, for the wiki sidebar."""
        return _query.doc_tree(self._live())

    def node(self, node_id: str) -> NodeDetail | None:
        """One corpus node with its resolved neighbours, or None if unknown or
        if its file now states a level outside the served ones, or none that
        can be read."""
        n = self._by_id.get(node_id)
        with self.reading():
            if n is None or not self._served_now(n):
                return None
            # Only the node and the nodes it names are judged: the export asks
            # for every node in turn, and a cut of the whole corpus per node
            # is quadratic.
            near = _query.keep(
                _query.around(self._corpus, self._by_id, node_id),
                self._served_now,
                self._config,
            )
            return _query.node_detail(near, node_id)

    def search(self, query: str, limit: int = 10) -> tuple[SearchHit, ...]:
        """Rank the nodes served now against a free-text query. A query with no
        term the ranker can match answers empty before the tree is read."""
        if not _query.has_terms(query):
            return ()
        return _query.search(self._live(), query, limit)

    def markdown(self, node_id: str, *, base_url: str = "") -> str:
        """Return a node's renderable markdown body, read LIVE from its source file.

        Docs return their body (minus frontmatter); sections return their slice;
        modules/symbols return their docstring as Markdown. Reading
        on demand (rather than storing bodies in the corpus) keeps the corpus
        small and the content perfectly in sync with the file on disk. Returns
        "" for an unknown node and for a node whose file now states a level
        outside the served ones or none that can be read, a file that cannot
        be read included; a Showcase with no root reads no file and returns
        the corpus excerpt. The file is read once: the body is made of the
        bytes the judgement was made on, so a file replaced after the
        judgement is judged anew by the next request and never served by this
        one.
        ``base_url`` prefixes wiki link destinations for a static site's base
        path; the default links to the site root.
        """
        n = self._by_id.get(node_id)
        if n is None:
            return ""
        if not self._root:
            return str(n.get("text_excerpt", ""))
        with self.reading():
            reading = self._tls.reading
            path = n.get("path")
            now, text = self._judge(path, reading)
            if text is None or not self._config.is_served_now(n, self._served, now):
                return ""
            kind = n.get("kind")
            if kind in ("module", "symbol"):
                if path not in reading.docstrings:
                    reading.docstrings[path] = _content.docstrings(text)
                # Rendered AS markdown (its `backtick` terms become code), not a
                # verbatim fenced block that would show the backticks literally.
                name = (
                    (n.get("anchor") or n.get("title") or "")
                    if kind == "symbol"
                    else None
                )
                return str(reading.docstrings[path].get(name, ""))
            if kind in ("doc", "section"):
                body = _content.strip_frontmatter(text, self._rules.opens_frontmatter)
                if kind == "section":
                    if path not in reading.headings:
                        reading.headings[path] = _content.heading_levels(body)
                    body = _content.section_slice(
                        body, n.get("lineno"), reading.headings[path]
                    )

                def destination(target: str) -> str:
                    if re.match(r"(?:[a-zA-Z][a-zA-Z0-9+.-]*:|/|#)", target):
                        return target
                    path, fragment_mark, fragment = target.partition("#")
                    path, query_mark, query = path.partition("?")
                    path = re.sub(
                        r"\\([!\"#$%&'()*+,\-./:;<=>?@\[\]^_`{|}~\\])", r"\1", path
                    )
                    resolved = posixpath.normpath(
                        posixpath.join(
                            posixpath.dirname(n.get("path") or ""), unquote(path)
                        )
                    )
                    doc = self._docs_by_path.get(resolved)
                    if doc is None or not self._served_now(doc):
                        return target
                    return (
                        _llms._link(base_url, doc["node_id"])
                        + ("&" + query if query_mark else "")
                        + fragment_mark
                        + fragment
                    )

                return _content.rewrite_links(body, destination)
        return str(n.get("text_excerpt", ""))

    # -- agent front door (llms.txt convention) ------------------------------
    def llms_index(self, base_url: str = "", tree_url: str = "/api/wiki/tree") -> str:
        """Render the llms.txt map (links + summaries) for agents.

        ``tree_url`` overrides the corpus-graph link for a static export
        (``/api/wiki/tree.json``), where the live endpoint does not exist.
        """
        with self.reading():
            return _llms.render_index(
                self.overview(), self.doc_tree(), base_url, tree_url
            )

    def llms_full(self, base_url: str = "") -> str:
        """Inline every doc body, with wiki links under ``base_url``."""
        with self.reading():
            docs = [
                (ref, self.markdown(ref.node_id, base_url=base_url))
                for g in self.doc_tree()
                for ref in g.docs
            ]
            return _llms.render_full(self.overview(), docs)


def _passed(
    config: ConfigRules | None, levels: LevelRules | None
) -> tuple[ConfigRules, LevelRules]:
    """Both rules, or TypeError saying what to pass: a call written before the
    showcase stopped importing scripts/ gives neither."""
    if config is None or levels is None:
        raise TypeError(
            "backend.showcase imports nothing from scripts/: pass "
            "config=config_loader and levels=corpus_level, both from "
            "`from scripts import config_loader, corpus_level`"
        )
    return config, levels


def _recorded_leave_out(
    root: str, corpus: dict[str, Any], config: ConfigRules, levels: LevelRules
) -> tuple[str, ...]:
    """The real paths of the directories the corpus build's walk left out, from
    the corpus's own record of them: the live walk makes the build's walk from
    it, so a node is ranked by the chain the build ranked it by. A reader below
    scripts/ cannot ask git which trees the checkout leaves out. With no root
    no file is read and nothing is walked; a corpus with no node judges
    nothing; any other corpus with no usable record cannot be judged, and
    raises ConfigUnreadable naming the rebuild."""
    if not root or not corpus.get("nodes"):
        return ()
    try:
        return levels.leave_out_from_record(root, corpus.get("leave_out"))
    except ValueError as exc:
        raise config.ConfigUnreadable(
            "wiki/corpus.json",
            [
                "wiki/corpus.json: its `leave_out` record is missing or unusable "
                "(%s); `make verify` rebuilds the corpus" % exc
            ],
        ) from exc


def _read_json(path: str, config: ConfigRules) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        check_json_depth(data)
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data
    except (RecursionError, JsonTooDeep) as exc:
        raise config.ConfigUnreadable(
            path,
            ["%s is nested too deeply; repair the file or rebuild the corpus" % path],
        ) from exc
    except FileNotFoundError as exc:
        if not os.path.lexists(path):
            return {}  # An absent generated view is allowed; a broken link is not.
        raise config.ConfigUnreadable(
            path, ["%s cannot be read; repair the file or rebuild the corpus" % path]
        ) from exc
    except (OSError, ValueError) as exc:
        raise config.ConfigUnreadable(
            path,
            [
                "%s cannot be read as a JSON object; repair the file or rebuild the corpus"
                % path
            ],
        ) from exc


def load_showcase(
    root: str,
    *,
    served_visibilities: Collection[str],
    config: ConfigRules | None = None,
    levels: LevelRules | None = None,
) -> Showcase:
    """Read config/project.json + wiki/corpus.json + config/practices.json into a Showcase.

    ``served_visibilities`` comes from the caller, which reads
    ``corpus.served_visibilities`` through scripts/config_loader.py: the domain
    takes the allowlist as a value and never picks a default for it.
    ``config`` and ``levels`` are the modules scripts/config_loader.py and
    scripts/corpus_level.py; a call without them raises TypeError naming both.

    The corpus is a generated view; if it is missing, the Showcase is still
    usable (empty corpus) so the overview/features/checks pages render and the
    operator sees that the index needs rebuilding (scripts/jobs/build_corpus.py).
    The practices registry is optional too (empty when absent).
    A present file that cannot be read as a JSON object, or a corpus without
    the shape corpus_level.shape_fault defines, raises ConfigUnreadable before
    any export writes. Every node is validated, hidden nodes included.
    An unlistable visibility-chain directory raises ConfigUnreadable naming
    the directory before any export
    writes; an already-loaded model caches a refused walk for its lifetime
    and withholds all files until the model is loaded again.
    A file nested beyond 100 JSON containers raises ConfigUnreadable,
    naming the file and how to repair or rebuild it.
    """
    config, levels = _passed(config, levels)
    project = _read_json(os.path.join(root, "config", "project.json"), config)
    corpus = _read_json(os.path.join(root, "wiki", "corpus.json"), config)
    fault = levels.shape_fault(corpus)
    if os.path.lexists(os.path.join(root, "wiki", "corpus.json")) and fault:
        raise config.ConfigUnreadable(
            "wiki/corpus.json",
            ["wiki/corpus.json: %s; rebuild the corpus" % fault],
        )
    try:
        levels.chain_walk(root, _recorded_leave_out(root, corpus, config, levels))
    except levels.ChainWalkRefused as exc:
        raise config.ConfigUnreadable(
            exc.directory,
            [
                "visibility chain cannot be walked: %s; restore directory listing access"
                % exc.directory
            ],
        ) from exc
    practices = _read_json(os.path.join(root, "config", "practices.json"), config)
    present = frozenset(
        c.script for c in _data.CHECKS if os.path.isfile(os.path.join(root, c.script))
    )
    # An unnamed manifest falls back to the project directory's own name — real
    # information about THIS project — not to the template's name.
    name = project.get("name") or os.path.basename(os.path.abspath(root))
    return Showcase(
        name=name,
        project=project,
        corpus=corpus,
        practices=practices,
        present_scripts=present,
        root=root,
        served_visibilities=served_visibilities,
        config=config,
        levels=levels,
    )


__all__ = ["Showcase", "load_showcase"]
