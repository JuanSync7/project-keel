---
schema: keel-doc/1
title: Keel internal records
kind: doc
form: index
layer: n/a
status: template
owner: TBD
tags: [keel, plans, records]
summary: Maintainer plans and run records, which Copier leaves out of generated projects, and the changelog, the one file here a generated project receives.
id: docs-internals-readme
created: 2026-11-07
updated: 2026-12-25
visibility: internal
canonical: true
---

# Keel internal records

This cabinet holds keel's maintainer plans and run records.
One `copier.yml` exclusion leaves it out of generated projects, but for the
changelog: a project starts its own at the same path (R-DOC-17).
For shipped documentation, start at the [documentation index](../README.md).

| Record | Purpose |
|--------|---------|
| [Changelog](CHANGELOG.md) | Every released version and the unreleased entries, assembled from `changelog.d/`. |
| [Documentation quality](documentation-quality.md) | Documentation checks, review rules and their implementation record. |
| [Downstream feedback](downstream-feedback.md) | Feedback from adopters, the queue and maintainer rulings. |
| [Campaigns](campaigns/) | One plan document per campaign, with its slice table and decisions. |
| [Hardening plan](keel-hardening-plan.md) | The template's hardening worklist and its decisions. |
| [Make next steps](make-next-steps.md) | Make target effect labels and the gate runner's worklist. |
| [Autonomous run, 2026-10-24](runs/2026-10-24-autonomous.md) | The unattended run's decisions and delivery record. |
