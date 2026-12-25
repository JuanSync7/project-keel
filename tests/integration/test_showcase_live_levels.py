"""
title: Integration — the showcase asks the live tree on every read
kind: tests
layer: backend
summary: Over a scratch project whose guide the corpus says is public, every route of the showcase router stops naming the guide and its section, however what the file or a README.md on its chain states changes after the corpus build and after the router answered once. The case table crosses each surface (overview counts, tree, search by title and by body, the node, its section, a served node's refs, features, principles, llms.txt, llms-full.txt, and each static export file that carries corpus facts) with each change: the level rewritten in the file, in its own directory's README.md, in an ancestor's, in the README.md of a directory a link reaches the file from (also as a dangling link, and as an equal-length rewrite), the file deleted, unreadable or replaced by a directory, a README.md replaced by a directory, by bytes that are not UTF-8 or by a dangling link, a README.md added as a dangling link where none was, and an equal-length rewrite whose modification time is set back. Another row plants an alias of the guide in a declared excluded tree, under a README.md the build never walked, with a served-levels list that has a gap, and no route may serve what the build hides; the corpus must record the tree its build left out or be refused, the view's chain of every node of this repo equals the build's, a body is the bytes judged and a query with no term walks nothing. A filesystem whose timestamps do not tick is simulated by an os.stat that freezes the file's times, so a level kept by file metadata would serve the old answer.
"""

import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

import optional_deps
from hermetic_git import git_env

optional_deps.importorskip("fastapi", extra="transport")  # optional transport dep
optional_deps.importorskip("httpx", extra="dev")  # backs FastAPI's TestClient

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "api" / "rest_fastapi"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import build_corpus  # noqa: E402
import build_llms_txt  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import export_showcase_static  # noqa: E402
from showcase_api import build_showcase_router  # noqa: E402

pytestmark = pytest.mark.integration

_CODEWORD = "CODEWORD-ZEBRA"
_RULES = {"config": config_loader, "levels": corpus_level}
# The guide's node id is a curated link target (src/backend/showcase/_data.py),
# so features and principles can name it too, and its one section is the
# anchor the conventions page links to.
GUIDE_ID = "conventions"
SECTION_ID = "conventions#2-directory-taxonomy"
GUIDE = "docs/deep/pubguide.md"


def test_an_unlistable_alias_directory_refuses_the_guide(tmp_path, monkeypatch):
    from backend.showcase import load_showcase

    root = _project(tmp_path)
    showcase = load_showcase(
        str(root), served_visibilities={"public", "internal"}, **_RULES
    )
    assert showcase.node(GUIDE_ID) is not None
    (root / "z/README.md").write_text(_readme("confidential"), encoding="utf-8")
    scandir = os.scandir
    refused = []

    def cannot_list_alias(path):
        if os.fspath(path) == str(root / "z"):
            refused.append(path)
            raise PermissionError("cannot list alias directory")
        return scandir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "scandir", cannot_list_alias)
        node = showcase.node(GUIDE_ID)
    assert refused, "the walk must encounter the listing failure"
    assert node is None


def _readme(level):
    return "---\ntitle: Dir\nvisibility: %s\n---\n# Dir\n" % level


# The configuration of the project whose build leaves a tree out: a
# non-contiguous allow-list (a stricter level served beside the loosest, none
# between), and one declared excluded tree, `ex/`, that git ignores.
_EXCLUDED_CONFIG = {
    "corpus": {"served_visibilities": ["public", "restricted"]},
    "structure": {"excluded_trees": {"ex": "a built copy of the docs"}},
}


def _project(root, *, excluded=False):
    """The scratch project: a public guide under docs/deep/, a public
    README.md in its directory, one in z/ whose alias.md links to the guide,
    and a public anchor outside both that links to and is the parent of the
    guide's node. The corpus is built and left as built. With *excluded* the
    project is a git work tree that declares `ex/` an excluded tree (absent
    at the build, as an ignored tree is in a fresh clone) and serves
    `public` and `restricted` only."""
    files = {
        "config/project.json": json.dumps(_EXCLUDED_CONFIG) if excluded else "{}",
        GUIDE: (
            "---\ntitle: Pubguide\nkind: guide\nsummary: About pubguide.\n"
            "id: %s\nowner: alice\nvisibility: public\n---\n# Pubguide\n\n"
            "## 2. Directory taxonomy\n\n%s\n" % (GUIDE_ID, _CODEWORD)
        ),
        "docs/deep/README.md": _readme("public"),
        "z/README.md": _readme("public"),
        "notes/anchor.md": (
            "---\ntitle: Anchor\nkind: guide\nsummary: About the anchor.\n"
            "id: anchor\nowner: alice\nvisibility: public\n---\n# Anchor\n"
        ),
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    os.symlink(str(root / GUIDE), str(root / "z" / "alias.md"))
    with pytest.MonkeyPatch.context() as mp:
        if excluded:
            (root / ".gitignore").write_text("ex/\n", encoding="utf-8")
            for key, value in git_env(str(root)).items():
                mp.setenv(key, value)
            subprocess.run(
                ["git", "init", "-q"],
                cwd=str(root),
                env=git_env(str(root)),
                check=True,
            )
        corpus = build_corpus.build_corpus(str(root))
    nodes = corpus["nodes"]
    ids = {n["node_id"] for n in nodes}
    assert {GUIDE_ID, SECTION_ID, "anchor"} <= ids, sorted(ids)
    anchor = next(n for n in nodes if n["node_id"] == "anchor")
    anchor["links"] = [{"to": GUIDE_ID, "kind": "mentions"}]
    anchor["children"] = [GUIDE_ID]
    next(n for n in nodes if n["node_id"] == GUIDE_ID)["parent"] = "anchor"
    (root / "wiki").mkdir(exist_ok=True)
    (root / "wiki" / "corpus.json").write_text(json.dumps(corpus), encoding="utf-8")
    return root


def _client(root):
    app = FastAPI()
    app.include_router(build_showcase_router(str(root)))
    return TestClient(app, raise_server_exceptions=False)


# -- the changes ---------------------------------------------------------------
def _rewrite_same_stamp(path, old, new):
    """Rewrite *old* as *new*, of the same length, and set the modification
    time back; asserts both really are as they were, which is all a writer
    can restore (the change time moves)."""
    assert len(old) == len(new)
    seen = path.stat()
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8"
    )
    os.utime(path, ns=(seen.st_atime_ns, seen.st_mtime_ns))
    now = path.stat()
    assert (now.st_size, now.st_mtime_ns) == (seen.st_size, seen.st_mtime_ns)


def _replace_by_directory(path):
    path.unlink()
    path.mkdir()


def _replace_by_dangling_link(path):
    if path.exists() or path.is_symlink():
        path.unlink()
    os.symlink(str(path.parent / "nothing-here"), str(path))


CHANGES = {
    "own level": lambda r: (r / GUIDE).write_text(
        (r / GUIDE)
        .read_text(encoding="utf-8")
        .replace("visibility: public\n", "visibility: confidential\n"),
        encoding="utf-8",
    ),
    "own README": lambda r: (r / "docs/deep/README.md").write_text(
        _readme("confidential"), encoding="utf-8"
    ),
    "ancestor README": lambda r: (r / "docs/README.md").write_text(
        _readme("confidential"), encoding="utf-8"
    ),
    "file deleted": lambda r: (r / GUIDE).unlink(),
    "file unreadable": lambda r: (r / GUIDE).write_bytes(
        b"---\ntitle: x\n---\n\xff\xfe"
    ),
    "file is a directory": lambda r: _replace_by_directory(r / GUIDE),
    "README is a directory": lambda r: _replace_by_directory(r / "docs/deep/README.md"),
    "README unreadable": lambda r: (r / "docs/deep/README.md").write_bytes(
        b"---\nvisibility: public\n---\n\xff\xfe"
    ),
    "README dangling link": lambda r: _replace_by_dangling_link(
        r / "docs/deep/README.md"
    ),
    "new README dangling link": lambda r: _replace_by_dangling_link(
        r / "docs/README.md"
    ),
    "alias README": lambda r: (r / "z/README.md").write_text(
        _readme("confidential"), encoding="utf-8"
    ),
    "alias README dangling link": lambda r: _replace_by_dangling_link(
        r / "z/README.md"
    ),
    "same-size alias README level": lambda r: _rewrite_same_stamp(
        r / "z/README.md", "visibility: public\n", "visibility: secret\n"
    ),
    "same-size own level": lambda r: _rewrite_same_stamp(
        r / GUIDE, "visibility: public\n", "visibility: secret\n"
    ),
    "same-size README level": lambda r: _rewrite_same_stamp(
        r / "docs/deep/README.md", "visibility: public\n", "visibility: secret\n"
    ),
    "alias README in an excluded tree": lambda r: _alias_in_excluded_tree(r),
}

# The changes that need the project of `_project(excluded=True)`.
EXCLUDED_PROJECT = {"alias README in an excluded tree"}


def _alias_in_excluded_tree(root):
    """The guide is reclassified confidential, which the build's chain hides
    under the allow-list, and an alias of it appears in the excluded tree
    under a README.md that states `restricted`: a walk that enters the tree
    ranks the guide by that README.md, whose level is served, and would serve
    what the build hides."""
    guide = root / GUIDE
    guide.write_text(
        guide.read_text(encoding="utf-8").replace(
            "visibility: public\n", "visibility: confidential\n"
        ),
        encoding="utf-8",
    )
    (root / "ex").mkdir()
    (root / "ex" / "README.md").write_text(_readme("restricted"), encoding="utf-8")
    os.symlink(str(guide), str(root / "ex" / "alias.md"))


# -- the surfaces ---------------------------------------------------------------
def _strings(value, *, keys=False):
    if isinstance(value, dict):
        for k, v in value.items():
            if keys:
                yield k
            yield from _strings(v, keys=keys)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v, keys=keys)
    elif isinstance(value, str):
        yield value


def _names_guide(text, *, keys=False):
    """True when *text* names the guide: its title, path, codeword, or its
    node or section id as a value of the JSON it holds (or a key, *keys*)."""
    if "pubguide" in text.lower() or _CODEWORD in text:
        return True
    try:
        parsed = json.loads(text)
    except ValueError:  # noqa: DROP001 -- not JSON: llms files, judged by their text
        return False
    return any(
        s == GUIDE_ID or s.startswith(GUIDE_ID + "#")
        for s in _strings(parsed, keys=keys)
    )


def _get(path):
    def surface(client, root, phase):
        r = client.get(path)
        assert r.status_code in (200, 404), (path, r.status_code)
        return r

    return surface


# The static export's files that carry corpus facts; models, practices,
# profiles, checks and setup read none, so no change to a node can reach them.
EXPORTED = (
    "api/overview.json",
    "api/features.json",
    "api/principles.json",
    "api/wiki/tree.json",
    "api/wiki/nodes.json",
    "llms.txt",
    "llms-full.txt",
)


def _exported(name):
    """The static export's file *name*, from one export of the project per
    phase, so each change is seen by an export run after it."""

    def surface(client, root, phase):
        out = root / ("export-" + phase)
        if not out.exists():
            assert (
                export_showcase_static.main(
                    ["--root", str(root), "--out-dir", str(out)]
                )
                == 0
            )
        text = (out / name).read_text(encoding="utf-8")
        return types.SimpleNamespace(
            status_code=200, text=text, json=lambda: json.loads(text)
        )

    return surface


SURFACES = {
    "overview": _get("/api/overview"),
    "tree": _get("/api/wiki/tree"),
    "search by title": _get("/api/search?q=pubguide&limit=50"),
    "search by body": _get("/api/search?q=codeword+zebra&limit=50"),
    "node": _get("/api/wiki/node?id=%s" % GUIDE_ID),
    "section": _get("/api/wiki/node?id=%s" % SECTION_ID.replace("#", "%23")),
    "node refs": _get("/api/wiki/node?id=anchor"),
    "llms.txt": _get("/llms.txt"),
    "llms-full.txt": _get("/llms-full.txt"),
    "features": _get("/api/features"),
    "principles": _get("/api/principles"),
    **{"export %s" % name: _exported(name) for name in EXPORTED},
}


def _leaks(surface, response, before):
    if surface in ("overview", "export api/overview.json"):
        # The guide is a doc with one section: both counts fall when it goes.
        stats, was = response.json()["stats"], before.json()["stats"]
        return (stats["docs"], stats["sections"]) >= (was["docs"], was["sections"]) or (
            stats["sections"] >= was["sections"]
        )
    if surface in ("node", "section"):
        # The route answers a hidden id as unknown and echoes the id asked.
        return response.status_code == 200
    return _names_guide(response.text, keys=surface == "export api/wiki/nodes.json")


def _can_see(surface, response):
    if surface in ("overview", "export api/overview.json"):
        return response.json()["stats"]["sections"] > 0
    if surface in ("node", "section"):
        return response.status_code == 200
    return _names_guide(response.text, keys=surface == "export api/wiki/nodes.json")


@pytest.fixture(scope="module")
def after(tmp_path_factory):
    """{change: ({surface: response before}, {surface: response after})}:
    each change run once, on its own project, against a router that answered
    every surface before it."""
    made = {}

    def run(change):
        if change not in made:
            root = _project(
                tmp_path_factory.mktemp("live"), excluded=change in EXCLUDED_PROJECT
            )
            client = _client(root)
            was = {n: s(client, root, "before") for n, s in SURFACES.items()}
            for name, response in was.items():
                assert _can_see(name, response), "the probe sees %s" % name
            CHANGES[change](root)
            made[change] = (
                was,
                {n: s(client, root, "after") for n, s in SURFACES.items()},
            )
        return made[change]

    return run


@pytest.mark.parametrize("change", sorted(CHANGES))
@pytest.mark.parametrize("surface", sorted(SURFACES))
def test_no_surface_names_a_guide_the_tree_no_longer_serves(after, surface, change):
    was, now = after(change)
    assert not _leaks(surface, now[surface], was[surface]), (surface, change)


def test_the_build_records_the_trees_it_left_out_and_the_view_walks_the_same(
    tmp_path,
):
    """The corpus names the directories its build's walk left out, root
    relative, and a project that declares none records an empty list: the live
    view takes the build's path set from the corpus, since it cannot ask git."""
    plain = json.loads(
        (_project(tmp_path / "plain", excluded=False) / "wiki/corpus.json").read_text(
            encoding="utf-8"
        )
    )
    assert plain["leave_out"] == []
    kept = _project(tmp_path / "kept", excluded=True)
    left = json.loads((kept / "wiki/corpus.json").read_text(encoding="utf-8"))
    assert left["leave_out"] == ["ex"], "the entry was refused: the proof is vacuous"


@pytest.mark.parametrize(
    "record",
    [None, "ex", ["/abs"], ["../up"], ["a//b"], [3], ["b", "a"], ["a", "a"]],
    ids=[
        "absent",
        "string",
        "absolute",
        "parent",
        "empty part",
        "int",
        "unsorted",
        "repeat",
    ],
)
@pytest.mark.parametrize("surface", ["router", "static", "llms"])
def test_a_corpus_that_does_not_record_what_its_build_left_out_serves_nothing(
    tmp_path, record, surface
):
    """The recorded set is what makes the live walk the build's walk. A corpus
    with nodes whose record is absent (one built before the record existed) or
    cannot be a record cannot be judged, so the view refuses it, naming the
    file and the rebuild, on every route and in both export jobs, and writes
    no file; a repaired corpus serves again."""
    from scripts import config_loader

    from backend.showcase import load_showcase

    root = _project(tmp_path)
    path = root / "wiki" / "corpus.json"
    good = path.read_text(encoding="utf-8")
    corpus = json.loads(good)
    if record is None:
        del corpus["leave_out"]
    else:
        corpus["leave_out"] = record
    path.write_text(json.dumps(corpus), encoding="utf-8")
    with pytest.raises(config_loader.ConfigUnreadable, match=r"corpus\.json.*rebuild"):
        load_showcase(str(root), served_visibilities={"public", "internal"}, **_RULES)
    if surface == "router":
        client = _client(root)
        for route in ("/api/wiki/tree", "/api/overview", "/llms.txt"):
            assert client.get(route).status_code == 500, route
    else:
        job = {"static": export_showcase_static, "llms": build_llms_txt}[surface]
        out = root / job.__name__
        before = {
            p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()
        }
        assert job.main(["--root", str(root), "--out-dir", str(out)]) == 14
        assert not out.exists()
        assert {
            p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()
        } == before
    path.write_text(good, encoding="utf-8")
    if surface == "router":
        assert client.get("/api/wiki/tree").status_code == 200
    else:
        assert load_showcase(
            str(root), served_visibilities={"public", "internal"}, **_RULES
        ).node(GUIDE_ID)


def test_every_node_of_this_repos_corpus_has_the_chain_the_build_ranked_it_by():
    """The live view and the build take one path set: the walk the build ranks
    nodes by (check_structure.walked_paths) and the walk the view makes from
    the corpus's recorded left-out trees give every file the same chain, and
    a Showcase over the in-memory corpus serves each node at its own corpus
    level. The corpus is built here, not read from wiki/corpus.json, which is
    untracked and may be stale. (This repo declares no excluded tree, so the
    record is empty: the planted case is the table row above.)"""
    import check_structure
    from scripts import corpus_level

    from backend.showcase import Showcase

    root = str(_ROOT)
    corpus = build_corpus.build_corpus(root)
    leave_out = corpus_level.leave_out_from_record(root, corpus["leave_out"])
    live = corpus_level.chain_walk(root, leave_out)
    built = check_structure.walked_paths(root)
    assert built, "the walk reads nothing: the proof is vacuous"
    assert live == built
    for node in corpus["nodes"]:
        full = os.path.join(root, node["path"])
        assert corpus_level.served_chain(full, root, live) == corpus_level.served_chain(
            full, root, built
        ), node["node_id"]
    by_level = {}
    for node in corpus["nodes"]:
        by_level.setdefault(node["visibility"], []).append(node["node_id"])
    assert by_level, "the corpus has no node"
    for level, ids in by_level.items():
        sc = Showcase(
            name="keel",
            project={},
            corpus=corpus,
            root=root,
            served_visibilities={level},
            **_RULES,
        )
        with sc.reading():
            unserved = [i for i in ids if sc.node(i) is None]
        assert not unserved, (level, unserved[:5])


@pytest.mark.parametrize("surface", ["markdown", "llms-full", "static"])
def test_a_body_is_the_bytes_that_were_judged_never_a_second_read_of_the_path(
    tmp_path, monkeypatch, surface
):
    """A writer on the same host can replace the file between the judgement
    and a second open of its path. The judgement is made on the bytes read
    once and the body is those bytes: the file is replaced the moment the
    guide is judged served, and what comes back is the judged text, never the
    replacement; the next request judges the replacement and serves nothing."""
    from scripts import config_loader

    from backend.showcase import Showcase, load_showcase

    root = _project(tmp_path)
    sc = load_showcase(str(root), served_visibilities={"public", "internal"}, **_RULES)
    guide = root / GUIDE
    real = config_loader.is_served_now
    swapped = []
    armed = surface != "static"

    # Metadata is exported before bodies; arm at the public node accessor so
    # the replacement tests the snapshot shared by node detail and markdown.
    real_node = Showcase.node

    def exporting_node(self, node_id):
        nonlocal armed
        armed = True
        return real_node(self, node_id)

    if surface == "static":
        monkeypatch.setattr(Showcase, "node", exporting_node)

    def judging(node, served, stated):
        result = real(node, served, stated)
        if armed and node["node_id"] == GUIDE_ID and result and not swapped:
            swapped.append(1)
            guide.write_text(
                guide.read_text(encoding="utf-8")
                .replace("visibility: public\n", "visibility: confidential\n")
                .replace(_CODEWORD, "CODEWORD-HIDDEN"),
                encoding="utf-8",
            )
        return result

    monkeypatch.setattr(config_loader, "is_served_now", judging)

    def exported():
        out = root / "export"
        assert (
            export_showcase_static.main(["--root", str(root), "--out-dir", str(out)])
            == 0
        )
        nodes = json.loads((out / "api/wiki/nodes.json").read_text(encoding="utf-8"))
        assert "CODEWORD-HIDDEN" not in "\n".join(
            (out / name).read_text(encoding="utf-8") for name in EXPORTED
        )
        return "\n".join(node["markdown"] for node in nodes.values())

    ask = {
        "markdown": lambda: sc.markdown(GUIDE_ID),
        "llms-full": sc.llms_full,
        "static": exported,
    }[surface]
    body = ask()
    assert swapped, "the guide was never judged served: the probe is vacuous"
    assert _CODEWORD in body
    assert "CODEWORD-HIDDEN" not in body
    assert _CODEWORD not in ask()


# -- a filesystem whose timestamps do not tick ---------------------------------
def test_a_level_rewritten_inside_one_timestamp_tick_is_read_again(
    tmp_path, monkeypatch
):
    """Coarse filesystems and NFS can give a rewrite the old modification
    and change times. Every stat of the guide and its README.md answers the
    times it had when first read, and the rewrite keeps its size and inode
    (an in-place write of the same length), so a level kept by that metadata
    would be served again; one kept by the bytes is read again."""
    root = _project(tmp_path)
    client = _client(root)
    assert _can_see("search by title", client.get("/api/search?q=pubguide&limit=50"))
    frozen = {}
    real_stat = os.stat

    def stat(path, *args, **kwargs):
        result = real_stat(path, *args, **kwargs)
        if not str(path).endswith((".md", ".json")):
            return result
        seen = frozen.setdefault(str(path), result)
        fields = {k: getattr(result, k) for k in dir(result) if k.startswith("st_")}
        for k in ("st_mtime", "st_mtime_ns", "st_ctime", "st_ctime_ns"):
            fields[k] = getattr(seen, k)
        return types.SimpleNamespace(**fields)

    monkeypatch.setattr(os, "stat", stat)
    for path in (root / GUIDE, root / "docs/deep/README.md"):
        os.stat(str(path))  # the times a coarse clock gives every later stat
    guide = root / GUIDE
    guide.write_text(
        guide.read_text(encoding="utf-8").replace(
            "visibility: public\n", "visibility: secret\n"
        ),
        encoding="utf-8",
    )
    r = client.get("/api/search?q=pubguide&limit=50")
    assert not _names_guide(r.text)


def test_a_reading_walks_the_tree_once_for_every_node_asked_inside_it(
    tmp_path, monkeypatch
):
    """The static export asks for every node in turn; a walk of the tree per
    node is quadratic, so one `reading` shares the walk (and the bytes read)
    between the accessors called inside it, and an accessor called outside
    one opens its own."""
    from scripts import corpus_level

    from backend.showcase import load_showcase

    root = _project(tmp_path)
    sc = load_showcase(str(root), served_visibilities={"public", "internal"}, **_RULES)
    walks = []
    real = corpus_level.sorted_tree

    def counted(*args, **kwargs):
        walks.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(corpus_level, "sorted_tree", counted)
    ids = [GUIDE_ID, SECTION_ID, "anchor"]
    with sc.reading():
        assert all(sc.node(i) is not None for i in ids)
    assert len(walks) == 1
    walks.clear()
    assert all(sc.node(i) is not None for i in ids)
    assert len(walks) == len(ids)


@pytest.mark.parametrize("query", ["", "   ", "?! -", "a 1 _"])
def test_a_query_with_no_search_term_answers_empty_before_any_walk(
    tmp_path, monkeypatch, query
):
    """A query the ranker cannot tokenise matches nothing whatever the tree
    holds, so the empty answer comes before the walk and the hashing of the
    whole tree that judging every node costs."""
    from scripts import corpus_level

    from backend.showcase import load_showcase

    root = _project(tmp_path)
    sc = load_showcase(str(root), served_visibilities={"public", "internal"}, **_RULES)
    walks = []
    real = corpus_level.sorted_tree

    def counted(*args, **kwargs):
        walks.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(corpus_level, "sorted_tree", counted)
    assert sc.search(query) == ()
    assert walks == []
    assert len(sc.search("pubguide")) == 1, "the probe: a real term does walk"
    assert walks


# -- the router's reload: the configuration the model was loaded under ---------
_EVERY = '{"corpus": {"served_visibilities": ["public", "internal"]}}'


def _levels_project(root, config=_EVERY):
    """A scratch project with a public doc and an internal one, the config
    serving both, and its corpus built."""
    for rel, text in {
        "config/project.json": config,
        "docs/open.md": _doc("open", "public"),
        "docs/inner.md": _doc("inner", "internal"),
    }.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    corpus = build_corpus.build_corpus(str(root))
    (root / "wiki").mkdir(exist_ok=True)
    (root / "wiki" / "corpus.json").write_text(json.dumps(corpus), encoding="utf-8")
    return root


def _doc(doc_id, level):
    return (
        "---\ntitle: %s\nkind: guide\nsummary: About %s.\nid: %s\n"
        "owner: alice\nvisibility: %s\n---\n# %s\n"
        % (doc_id, doc_id, doc_id, level, doc_id)
    )


def _tree_ids(client):
    r = client.get("/api/wiki/tree")
    assert r.status_code == 200, r.status_code
    return sorted(d["node_id"] for g in r.json() for d in g["docs"])


def test_a_config_narrowed_with_its_size_and_mtime_kept_is_served_narrowed(tmp_path):
    """The router reloads when what it loaded under changes. A writer that
    narrows the served levels, pads the file back to its length and sets the
    modification time back leaves the size and mtime as they were; the model
    loaded under the wider config is not reused, because the config's bytes
    are compared, not its time."""
    root = _levels_project(tmp_path)
    client = _client(root)
    assert _tree_ids(client) == ["inner", "open"]
    config = root / "config" / "project.json"
    seen = config.stat()
    narrowed = '{"corpus": {"served_visibilities": ["public"]}}'
    config.write_text(narrowed.ljust(len(_EVERY)), encoding="utf-8")
    os.utime(config, ns=(seen.st_atime_ns, seen.st_mtime_ns))
    now = config.stat()
    assert (now.st_size, now.st_mtime_ns) == (seen.st_size, seen.st_mtime_ns)
    assert _tree_ids(client) == ["open"]
    assert client.get("/api/wiki/node?id=inner").status_code == 404
    assert "About inner" not in client.get("/llms-full.txt").text


@pytest.mark.parametrize("how", ["directory", "unreadable", "bad json"])
def test_a_config_that_cannot_be_read_serves_nothing_and_a_repaired_one_serves_again(
    tmp_path, how
):
    root = _levels_project(tmp_path)
    client = _client(root)
    assert _tree_ids(client) == ["inner", "open"]
    config = root / "config" / "project.json"
    if how == "directory":
        config.unlink()
        config.mkdir()
    elif how == "unreadable":
        if os.geteuid() == 0:
            pytest.skip("root reads a file whatever its mode")
        config.chmod(0)
    else:
        config.write_text("{", encoding="utf-8")
    for path in (
        "/api/wiki/tree",
        "/api/overview",
        "/llms.txt",
        "/api/wiki/node?id=open",
    ):
        for _ in range(2):  # the second request must not reuse the first's model
            r = client.get(path)
            assert r.status_code == 500, (path, r.status_code)
            assert "About" not in r.text, path
    if how == "directory":
        config.rmdir()
    else:
        config.chmod(0o644)
    config.write_text(_EVERY, encoding="utf-8")
    assert _tree_ids(client) == ["inner", "open"]
