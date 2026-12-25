"""
title: Showcase REST routes
layer: backend
public_api: no
summary: Thin FastAPI router exposing backend.showcase as JSON + the agent llms.txt files.
"""

from __future__ import annotations

import os
import runpy
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse

_REPO = str(Path(__file__).resolve().parents[2])
_imports = runpy.run_path(str(Path(_REPO) / "scripts" / "import_paths.py"))
with _imports["project_imports"](_REPO):
    from scripts import config_loader, corpus_level

    from backend.showcase import load_showcase, to_jsonable


class _Markdown(PlainTextResponse):
    """Markdown text; its media type is what openapi.json declares."""

    media_type = "text/markdown"


def build_showcase_router(root: str) -> APIRouter:
    """Return a router that serves the live showcase read model.

    Thin transport only (api/ rules): every handler validates input, calls into
    ``backend.showcase``, and shapes the response. The model is reloaded whenever
    the content of config/project.json, config/practices.json or
    wiki/corpus.json changes on disk, or one of them stops reading, so both the human
    wiki (/api/*) and the agent front door (/llms.txt) stay in sync with the repo.
    Each reload reads ``corpus.served_visibilities`` from *root*'s config, so a
    node at any other level is absent from every route; a refused value raises
    ``config_loader.ConfigError`` and the route answers 500, never the corpus.
    """
    router = APIRouter()
    _watched = (
        os.path.join(root, "config", "project.json"),
        os.path.join(root, "config", "practices.json"),
        os.path.join(root, "wiki", "corpus.json"),
    )
    _cache: dict = {}

    def current():
        # What the model was loaded under is compared by content, never by
        # time: a config narrowed inside one timestamp tick, or with its
        # modification time set back, has the mtime the wider one had, and a
        # config that stops reading (a directory, an unreadable file) is a
        # state of its own, so the model loaded under the earlier one is
        # never reused and the reload then refuses what it cannot read.
        sig = tuple(corpus_level.content_state(f) for f in _watched)
        loaded = _cache.get("loaded")
        if loaded is None or loaded[0] != sig:
            served = config_loader.served_visibilities(root)
            loaded = (
                sig,
                load_showcase(
                    root,
                    served_visibilities=served,
                    config=config_loader,
                    levels=corpus_level,
                ),
            )
            # Publish the signature and its model together, after a successful
            # load, so overlapping reloads cannot leave a mismatched pair.
            _cache["loaded"] = loaded
        return loaded[1]

    # -- human/agent JSON API ------------------------------------------------
    @router.get("/api/overview")
    def overview():
        return to_jsonable(current().overview())

    @router.get("/api/features")
    def features():
        return to_jsonable(list(current().features()))

    @router.get("/api/principles")
    def principles():
        return to_jsonable(list(current().principles()))

    @router.get("/api/models")
    def models():
        return to_jsonable(list(current().model_adapters()))

    @router.get("/api/practices")
    def practices():
        return to_jsonable(list(current().practice_items()))

    @router.get("/api/profiles")
    def profiles():
        return to_jsonable(list(current().domain_profiles()))

    @router.get("/api/checks")
    def checks():
        return to_jsonable(list(current().checks()))

    @router.get("/api/setup")
    def setup():
        return to_jsonable(list(current().setup_steps()))

    @router.get("/api/wiki/tree")
    def wiki_tree():
        return to_jsonable(list(current().doc_tree()))

    @router.get("/api/wiki/node")
    # `alias="id"` keeps the PUBLISHED query parameter name while the Python
    # parameter stops shadowing the builtin -- openapi.json is unchanged, so no
    # client breaks (pinned by `make check-openapi`).
    def wiki_node(node_id: str = Query(..., alias="id", description="corpus node_id")):
        sc = current()
        detail = sc.node(node_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="unknown node %r" % node_id)
        payload = to_jsonable(detail)
        payload["markdown"] = sc.markdown(
            node_id
        )  # renderable body, live from the file
        return payload

    @router.get("/api/search")
    def search(
        q: str = Query("", description="free-text query"),
        limit: int = Query(10, ge=1, le=50),
    ):
        return to_jsonable(list(current().search(q, limit)))

    # -- agent front door (llms.txt convention), served at the site root -----
    @router.get("/llms.txt", response_class=PlainTextResponse)
    def llms_txt():
        return PlainTextResponse(current().llms_index())

    @router.get("/llms-full.txt", response_class=_Markdown)
    def llms_full_txt():
        return _Markdown(current().llms_full())

    return router


__all__ = ["build_showcase_router"]
