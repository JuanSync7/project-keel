---
title: triage — toolset
kind: agent
layer: backend
status: template
owner: TBD
public_api: none
tags: [agent, toolset, manifest]
summary: States that agents/triage may invoke no tool.
id: agents-triage-tools
created: 2027-01-02
updated: 2027-01-02
visibility: internal
canonical: true
---

# triage — toolset

This agent may invoke NO tool. It sends one prompt to a model and returns the
reply. To give it a tool, add a table row here that links the tool's spec in
`agents/tools/`, and add this agent to that spec's `## Used by` (the binding is
bidirectional).
