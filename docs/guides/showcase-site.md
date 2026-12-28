---
schema: keel-doc/1
title: The showcase site (product demo, synced front-to-back)
kind: doc
form: explanation
layer: n/a
status: template
owner: TBD
tags: [showcase, demo, frontend, astro, fastapi, wiki, guide]
summary: How the docs/wiki frontend presents the template as a product and stays in sync with the backend.
id: docs-guides-showcase-site
created: 2026-06-19
updated: 2026-12-28
visibility: internal
canonical: true
---

# The showcase site (product demo)

The repository ships a small **product demo**: a minimalist, modern
documentation/wiki site that presents this project as a product —
its features, its deterministic checks, and a browsable index of every
doc, module, config, and script in the repo. It is deliberately built the
way the template tells you to build things: **a thin frontend over a thin
transport over a domain package**, with the contract stated once.

## What it shows

- **Overview** — the pitch, live headline counts (docs / modules / sections
  / symbols / dirs / checks), the three load-bearing conventions, and the
  layers/transports straight from `config/project.json`.
- **Features** — what the template gives you.
- **Checks** — the deterministic-check catalogue (the "template linter";
  see [`deterministic-checks.md`](deterministic-checks.md)), each with its
  gate, interpreter, command, and whether the script is present on disk.
- **Wiki** — the one-brain corpus (`wiki/corpus.json`) as a browsable tree
  with search and per-node detail (parent / sections / related), deep-linkable.
- **Use it** — the setup steps for your own project.

## How it stays synced (front ↔ back)

```
Astro pages ──fetch──▶ FastAPI /api/* ──▶ backend.showcase ──reads──▶ config/project.json
 (src/frontend/astro)   (api/rest_fastapi)   (src/backend/showcase)        wiki/corpus.json
```

1. **Domain** — `src/backend/showcase/` is a pure read model that loads the
   live `config/project.json` and `wiki/corpus.json` and exposes overview,
   features, the check catalogue, the corpus tree, node detail, and search as
   framework-free value objects.
2. **Transport** — `api/rest_fastapi/showcase_api.py` is a thin router under
   `/api` that calls the domain and serialises the result. It **reloads the
   model when `project.json` or `corpus.json` changes on disk**, so a rebuilt
   corpus is served without a restart.
3. **Frontend** — `src/frontend/astro/` fetches *relative* `/api/*` at runtime
   via the typed client in `src/lib/api.ts`; the dev server's proxy
   (`astro.config.mjs`) forwards those to the backend, so the browser talks to
   one origin and no host:port is hardcoded in the bundle. A badge pings `/health`.

`Showcase.markdown` rewrites relative Markdown links to documents in the served
corpus as `/wiki?id=<encoded-node-id>#fragment`.
It resolves each destination relative to the source document's directory and
keeps its fragment.
Inline links and reference definitions use the same rule.
Code spans are scoped to one paragraph, list item, heading or table cell.
Within that scope, the first complete code span, HTML comment, autolink or
raw HTML tag hides its contents from link parsing.
An opener without a closer remains plain text.
Inline link labels and destinations cannot cross a block boundary.
Reference definitions begin a block, including within a blockquote, and accept
a destination on the same or following line with an optional title.
Prose that resembles a definition keeps its authored spelling.
The destination must pass the live visibility check in the same tree reading.
Links in code, absolute URLs, mail links and destinations outside the served
corpus keep their authored spelling.
The static exporter prefixes that path with its existing `--base-url`, so
both `/wiki` and `/wiki/` resolve links under a project subdirectory.
The frontend renders these destinations as supplied.
The static export and the live API use the same domain renderer.
The live API emits root-relative wiki URLs; the project config has no live-site
base-path setting.
The standalone llms exporter applies its `--base-url` to both the index and
links within full document bodies.
Fragments keep their spelling, but the Markdown renderer assigns no heading ids,
so a retained `#part` does not provide a heading landing point.

So the loop is real: change a doc → `make site-data` (rebuild the corpus) →
reload the page → the wiki, counts, and search reflect it. No frontend rebuild. A gate
also rebuilds a stale corpus before it runs.

## What the site never shows

The read model holds only the corpus nodes at a level in the read checkout's
`config/project.json` `corpus.served_visibilities`, `public` and `internal` by
default (CONVENTIONS §1). `Showcase` cuts the corpus when it is built, and
every read cuts it again to the nodes whose file states a served level now
(`config_loader.is_served_now`), so node detail, search, the doc tree, links,
children, parent, counts and both llms files read the same cut. A node at any other level is absent rather than
redacted, and so is a corpus row with no `visibility` field (a document that
states no level is built as `internal`, so it is served): `/api/wiki/node` answers 404
`unknown node`, as for an id the corpus never had. A document
reclassified after the corpus was built, or one whose level cannot be read now
(deleted, a directory, not UTF-8, no frontmatter), is absent from every route
the same way: the node route answers 404, and no search hit, tree entry,
neighbour ref, count, curated feature or principle link, `/llms.txt` line or
`/llms-full.txt` heading names it, though the router keeps the model it
loaded. A curated entry whose link is dropped stays, without that link: its
text is the project's own prose, and a link to a page that answers 404 helps
no one. The level is judged over the `README.md` chain the corpus build ranks
the node by, which includes the `README.md` of every directory a link reaches
the file from, so reclassifying that one is seen. The view makes that walk over
the tree the build walked: `build_corpus.py` records the directories it left
out (`structure.excluded_trees` entries git ignores, and `tests.cache_dir`) as
`leave_out` in `wiki/corpus.json`, the live walk skips exactly those, and a
corpus with nodes and no usable `leave_out` is refused (the router answers
500, each job exits 14, nothing is written) until `make verify` rebuilds it.
Un-excluding a tree, or git tracking a file under one, is seen only after that
rebuild. Each read takes the SHA-256
of the file and of each `README.md` on the chain and parses again only when
one differs; size and times are never consulted, since a rewrite of the same
length inside one timestamp tick leaves them as they were. A `README.md` that
is a directory, a dangling link or unreadable serves nothing, as does a file
in any of those states. A body is the bytes the judgement was made on, read
once and never from a second open of the path, so a file replaced between the
two cannot be served; a judgement is a snapshot, and a `README.md` on the chain
that tightens after it is seen by the next request. One request reads the tree once (a walk of every
file, about 0.03 s over this repo), and the static export holds one reading
for all its nodes. The router reloads when the SHA-256 of
`config/project.json`, `config/practices.json` or `wiki/corpus.json` changes
or one stops reading, so a config narrowed with its modification time set back
is served narrowed. An unreadable `config/project.json` is refused with 500
by the served-levels loader. A missing `config/practices.json` or
`wiki/corpus.json` renders as empty; one that is there and cannot be read as a
JSON object is refused with 500, and each job exits 14, naming the file.
The router reads the key on
each reload, and the export and llms jobs on each run, so a project that serves
only `public` changes the key, not code. A level outside the vocabulary is a
config fault: the router answers 500 and each job exits 14 with nothing
written. `tests/e2e/test_showcase_journey.py` serves a scratch corpus with a
confidential README and finds its text in no route and no exported file.

## Agent front door (`llms.txt`)

The same backend serves the **agent-facing** projection at the site root, following
the [`llms.txt` convention](https://llmstxt.org):

- **`/llms.txt`** — a curated map: an H1 + summary, then the corpus docs grouped by
  directory as markdown link lists (the agent reads this first), served as
  `text/plain; charset=utf-8`.
- **`/llms-full.txt`** — every served document's body inlined, so an agent can
  ingest the whole served corpus in one fetch.

Both are rendered from the same corpus the wiki uses (the `Showcase.llms_index`
and `Showcase.llms_full` methods), served live, and also written to `wiki/llms.txt` /
`wiki/llms-full.txt` by `make site-data` (job: `scripts/jobs/build_llms_txt.py`) for
static hosting. This is the "build the wiki for humans **and** agents" split: the
Astro pages are the human projection; `llms.txt` + the `/api/*` JSON + `corpus.json`
are the agent projection of the one source.

## Run it

```bash
make site-data    # build wiki/corpus.json (the data the site reads)
make run-api      # FastAPI on transports.rest.port (default 8000)
make run-web      # Astro dev on :4321; proxies /api to the backend
```

The `:4321` port holds for the `astro` frontend stack, which is the one that
carries the showcase pages; `react-vite` serves on its own dev port.

**Same-origin by default — nothing host-specific is baked in.** The client
fetches *relative* `/api/...`, and the dev server proxies those to the backend,
so the browser only ever talks to the Astro origin (no cross-port/CORS/firewall
surprises). The knobs, all via the environment:

- `API_PROXY_TARGET` — where the dev server forwards `/api` and `/health`.
  `make run-web` reads `config/project.json` `transports.rest.port` through
  `scripts/config_get.py` and uses it for the default proxy URL. A direct
  `npm run dev` bypasses that export, so `src/frontend/astro/astro.config.mjs`
  falls back to the loader's shipped default port, 8000, when the variable is
  unset. Set `API_PROXY_TARGET` for a custom port in that mode.
  `test_standalone_astro_proxy_fallback_matches_the_rest_default` in
  `tests/integration/test_gate_scope.py` holds the fallback to the loader default.
- `ASTRO_ALLOWED_HOSTS` — comma-separated hostnames allowed to reach the dev
  server (or `true` for any); needed to open it by FQDN rather than localhost.
- `PUBLIC_API_BASE` — set this only to point the browser *directly* at a
  cross-origin API (bypassing the proxy); leave unset for same-origin. The API
  must list the page's origin in config/project.json
  `transports.rest.cors_origins`. The `astro` stack ships its dev server's two
  there, `http://localhost:4321` and `http://127.0.0.1:4321`; add yours when
  the page is served from another host or port.

## Deploy it statically (GitHub Pages)

GitHub Pages can't run the FastAPI backend, so the site ships in a **static
mode**: a build step snapshots the *same* read model the API serves into static
JSON, and the frontend reads those files instead of a live backend.

- **Snapshot** — `scripts/jobs/export_showcase_static.py` (run via `make
  site-static`) calls `load_showcase()` — the exact domain the REST router uses —
  and writes `src/frontend/<stack>/public/api/*.json` (the first frontend app the
  Makefile discovers), a `wiki/nodes.json` (every node + rendered markdown,
  fetched once and cached — one corpus-bounded file), plus `llms.txt` +
  `llms-full.txt`. One source of truth; no logic duplicated. `.gitignore` covers
  that output for every stack, so `make site-static` is `[local]` and the gate
  runner proves it leaves the tree alone (CONVENTIONS §7).
- **Frontend** — `src/frontend/astro/src/lib/api.ts` has two modes: *live*
  (default; fetch `/api/*`) and *static* (`PUBLIC_DATA_MODE=static`; read the
  snapshot under the site base). Search runs client-side over `nodes.json`
  (`lib/search.ts`) and gives the API's hits and order; both are held to the cases
  in `tests/fixtures/showcase-search.json`. Internal links go through
  `lib/links.ts` `withBase()` so they work under a project-page base.
- **Base path** — a project site serves at `/<repo>/`, so the build needs
  `PUBLIC_BASE_PATH=/<repo>`, and the export's `--base-url` (Makefile `BASE_URL`)
  **must match it** so the `llms.txt` links resolve. The workflow derives both
  from the repo name; a user/org page (`<name>.github.io`) or a committed
  `public/CNAME` (a UI-set custom domain needs the file committed too) deploys at
  the root.
- **Trigger** — `.github/workflows/pages.yml` builds the corpus, exports the
  snapshot, runs `npm run build` in static mode, and deploys. It's a thin
  vendor adapter (the doers are the `scripts/jobs/` jobs + Astro). A project
  whose `ci_pipeline` is `gitlab` does not get it: GitLab never runs it.

The workflow grants `contents: read` by default.
The build job adds `pages: read` for `configure-pages` to read the existing
site configuration; automatic Pages enablement stays disabled.
`upload-pages-artifact` uses the artifact service without a repository write grant.
Only the deploy job receives `pages: write` and `id-token: write`.
`tests/integration/test_ci_pipeline_gate.py` checks this permission split.

One-time: repo **Settings → Pages → Source = "GitHub Actions"**. Build locally
with `make site-static BASE_URL=/<repo>` then
`PUBLIC_DATA_MODE=static PUBLIC_BASE_PATH=/<repo> npm --prefix src/frontend/astro run build`.
(`make site-static` outputs are gitignored — regenerated on each build.)

## Why this layout (and not a monolith)

The demo obeys the same rules it documents: the frontend holds **no business
logic** (it renders API results), the transport stays **thin** (no domain
logic in handlers), and the FE↔BE contract is **stated once** — Python value
objects in `src/backend/showcase/`, mirrored by TypeScript interfaces in
`src/frontend/astro/src/lib/api.ts`. Swapping Astro for another framework, or
REST for another transport, is a new thin adapter, not a rewrite.

## Tests

- `tests/unit/backend/test_showcase.py` — the read model, in-memory (no disk).
- `tests/integration/test_showcase_repo.py` — `load_showcase` over the real repo.
- `tests/integration/test_showcase_api.py` — the REST router via `TestClient`.
- `tests/integration/test_showcase_live_levels.py` — every route and export file stops naming a node whose file or README.md chain now states a level the project does not serve.
