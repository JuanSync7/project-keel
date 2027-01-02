---
schema: keel-doc/1
title: Triage agent
kind: agent
layer: backend
status: template
owner: TBD
public_api: agents/triage/__init__.py
tags: [agent, example, llm]
summary: Example LLM 'brain' that triages an event payload into a short summary.
id: agents-triage-readme
created: 2026-06-17
updated: 2027-01-02
visibility: internal
canonical: true
---

# Triage agent

Example LLM 'brain' that triages an event payload into a short summary.

An example agent **brain**: it triages an event payload (a failure, a
diff, a log) into a short summary. A thin doer in `scripts/hooks/` or
`scripts/jobs/` calls `triage(...)`, which returns a frozen `Triage`.

It holds reasoning/prompt only: it asks `models/` for a backend by
name and never hardcodes a provider. Per the repo rules it **defaults
to a dry run** — `triage(payload).text` is the prompt it *would* send;
pass `execute=True, max_model_calls=1` to actually run a model. A blank
reply raises `models.IncompleteReply`.

| Parameter | Default | What it does |
|-----------|---------|--------------|
| `execute` | `False` | `False` gives back the prompt with `dry_run=True` and calls no model; `True` runs it |
| `model` | `None` | The registry name of the model to run on (`models.get_model`); `None` is the registry default |
| `backend` | `None` | An already-built `ModelBackend` to run on instead of a name. It is not for choosing a model by name: use `model` for that. The eval harness (`evals/_doers.py`) is its consumer: replay drives this real prompt through a backend that answers with a recorded response, and live through one that counts calls against the cap. Passing both `model` and `backend` raises `ValueError` |
| `max_model_calls` | `None` | The approved model-call count; required for `execute=True` when no `backend` is supplied. A supplied count also caps an injected backend through `CountedModel` |

| Field of `Triage` | What it holds |
|-------------------|---------------|
| `text` | The model's reply, unchanged; in a dry run, the prompt that would be sent |
| `dry_run` | `True` when no model was called, so `text` is a prompt and not an answer |

The prompt is `prompt.md`, sent as it is written with the payload in its one
`{payload}` slot; a file with no slot, or with two, raises `ValueError`. An edit
to it changes what the model is asked, so `make eval` then reports
`stale-recording` for the cases in `evals/datasets/example.jsonl`.
`tools.md` states that the agent has no tools.
