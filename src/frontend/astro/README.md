---
schema: keel-doc/1
title: Frontend — Astro (showcase site)
kind: package
layer: frontend
status: template
owner: TBD
public_api: src/frontend/astro/src/pages
tags: [showcase, wiki, docs, frontend]
summary: Type-strict Astro + Tailwind v4 docs/wiki site that renders the template live from the backend.
id: src-frontend-astro-readme
created: 2026-06-17
updated: 2027-01-02
visibility: internal
canonical: true
---

# Frontend — Astro (showcase site)

A minimalist, modern documentation/wiki site that **showcases
this project as a product** and stays **in sync with the backend**:
it fetches everything (overview, features, the deterministic-check
catalogue, the doc/code corpus) live from the REST API, so when the repo
changes the site reflects it on the next load. See the worked guide:
[`docs/guides/showcase-site.md`](../../../docs/guides/showcase-site.md).

## Run it (front + back, synced)

```bash
make site-data    # build wiki/corpus.json (the data the site reads)
make run-api      # FastAPI on transports.rest.port (default 8000)
make run-web      # Astro on :4321; proxies /api to the backend
```

Same-origin by default: the client fetches relative `/api` and the dev server
proxies it to the backend, so nothing host-specific is baked into the bundle.
Env knobs — `API_PROXY_TARGET` (proxy destination; `make run-web` reads
`transports.rest.port` from `config/project.json` through `scripts/config_get.py`
and uses it for the default proxy URL. A direct `npm run dev` bypasses that
export, so `astro.config.mjs` uses the loader's shipped default port, 8000,
when the variable is unset; set `API_PROXY_TARGET` for a custom port in that mode), `ASTRO_ALLOWED_HOSTS` (open the dev server by FQDN),
and `PUBLIC_API_BASE` (only to hit a cross-origin API directly, bypassing the
proxy).

## Pages (`src/pages/` — routes)

- `index.astro` — overview: live stats, the load-bearing conventions, layers/transports.
  Overview and feature feeds load independently; each failed feed shows errors
  in its own sections while the healthy feed renders.
- `features.astro` — the product features.
- `architecture.astro` — architecture: one source, two audiences.
  Each diagram has its own error boundary, so one failed render leaves the
  other diagram and API feeds available.
- `conventions.astro` — the conventions every file, package, and agent obeys.
- `checks.astro` — the deterministic-check catalogue (the "template linter").
- `wiki.astro` — browse the corpus: directory tree, search, node detail
  (deep-linkable via `?id=`). Only the latest request for each pane can render
  a result or error; superseded node requests cannot change history or scroll.
  Search input invalidates pending sidebar requests before the debounce delay.
- `setup.astro` — "use it in your own project".

## Internals (`src/lib/`)

- `api.ts` — the typed FE↔BE contract (interfaces mirror the backend payload)
  and fetch client. The client removes trailing slashes from `PUBLIC_API_BASE`
  before joining live endpoint paths, including the health check.
  Static browsing and search share an in-flight node-map fetch
  and cache successful data. A failed fetch clears that cache and reports the
  error; the next browse or search retries it.
- `dom.ts` / `components.ts` — small, XSS-safe client-render helpers (no framework).
- `identity.ts` — the project name, read from `config/project.json` at build time; the header, page titles and footer show it.
- `links.ts` — prefixes internal paths with the site base, so links work at `/` or `/<repo>/`.
- `md.ts` — renders a Markdown string to sanitized HTML for the wiki node view.
- `search.ts` — ranks the snapshot for a query in static mode. It must give the live API's
  hits and order: `search.test.ts` and `tests/unit/backend/test_showcase.py` read the same
  cases, `tests/fixtures/showcase-search.json`.
- `requests.ts` — gives each pane its own request sequence so a superseded
  response cannot update that pane; fetching stays in `api.ts`.

- **Type-strict:** extends `astro/tsconfigs/strict`, plus
  `noUncheckedIndexedAccess` / `noImplicitOverride`. Commands:
  `npm run dev | build | preview | lint | typecheck | test:unit | test:e2e |
  test:e2e:browsers`.
- **Tests:** `test:unit` runs Vitest over `src/**/*.test.ts` (for example
  `src/lib/links.test.ts` holds `links.ts` to its base-path rule); `test:e2e` builds the site, serves
  it with `astro preview` under its base path and drives it in headless
  chromium: the home page (`e2e/home.spec.ts`), the two diagrams the
  architecture page draws (`e2e/diagrams.spec.ts`), and a wiki entry whose
  Markdown carries hostile HTML (`e2e/wiki.spec.ts`). Both fail on zero tests.
  `test:e2e:browsers` downloads the chromium `test:e2e` drives; run it once
  before the journey, or `make fe-browsers` for every app.
  `src/lib/wiki.test.ts` exercises the page's actual request handlers with
  deferred responses, and `src/lib/api.test.ts` covers API-base normalization,
  static-cache retries after network, HTTP and JSON failures, and shared
  concurrent loads. `src/lib/feeds.test.ts` runs the home and architecture page
  scripts with each home feed or diagram rejected in turn.
- **Under a coding agent,** Astro puts `astro dev` and `astro preview` in the
  background and the command returns; `npx astro dev stop` and
  `npx astro preview stop` end them. `test:e2e` keeps its server in the
  foreground with `--ignore-lock`.
- **`overrides` in `package.json`** lifts the parsers that the typography plugin
  and the SVG optimizer pin to releases with an advisory. Remove an entry when
  `npm audit` stays clean without it.
- **Node:** the ESLint plugin for `.astro` files asks for Node 24.16 or later
  within Node 24. An older Node 24 gets an `EBADENGINE` warning from
  `npm ci` and nothing fails.
- **Tailwind v4:** via `@tailwindcss/vite`; `@import "tailwindcss"` in `src/styles/global.css`.
- **Client islands are explicit:** the live data fetch is genuine interactivity, done in small `<script>` islands that call `src/lib/api.ts`.
