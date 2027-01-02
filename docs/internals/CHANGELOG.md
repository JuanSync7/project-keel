# Changelog

All notable changes. Format: Keep a Changelog.

Generated projects record the template ref they came from in
`.copier-answers.yml` (tracked, not ignored — see 0.1.0). Generate a **named**
version rather than a bare commit:
`copier copy --trust --vcs-ref v0.3.0 gh:JuanSync7/project-keel my-project`
(`--trust` since 0.2.0, below).

## [Unreleased]

- **The gRPC judge test runs in every project (KEEL-GRPC-2).**
  `test_an_enabled_grpc_transport_judges_its_packages` no longer skips without
  `api/grpc`, because every project carries the `grpc` extra; a generated REST-only
  project must collect and pass it. The generated README's `.[dev]` comment names
  the gRPC packages when the project answers gRPC.

- **The report-of-a-change scan reads wrapped sentences and more forms
  (KEEL-VOCAB-2).** `doc_drift.forbidden_phrases` now also refuses "has been
  renamed to", "is no longer used" and "now runs", and the gate reads each
  paragraph with its line breaks joined, so a hard wrap cannot hide a report.
  The manifest-twin parity test compares the parsed render in both directions.

- **A shipped document may not report a change (KEEL-VOCAB-1).**
  `doc_drift.forbidden_phrases` refuses the compound forms "now uses", "no longer
  accepts" and "was renamed to" in shipped prose, and the gate reads the block
  through `scripts/config_loader.py`. Bare change openers stay advisory.
  A generated project's own prose gate gives the same verdict on a planted report
  (CMP-24.S2, `tests/integration/test_copier_generation.py`), and CONVENTIONS
  section 15 states the scope of `change_comments.phrases` and of
  `doc_drift.forbidden_phrases`.

- **The gRPC transport's packages are a `grpc` extra (KEEL-GRPC-1).**
  `grpcio`, `grpcio-tools` and `protobuf` join `pyproject.toml` as the `grpc`
  extra and `transports.extras` maps `grpc` to it, so `make check-venv` judges
  them and `tests/optional_deps.py` owes them while gRPC is enabled. A test holds
  every transport's `requirements.txt` equal to its extra. A project that answers
  gRPC has its `dev` extra reach `grpc`, so the CI install step covers what
  check-venv demands.

- **Document mechanisms share path and section parsing (KEEL-CFGCRASH-19).**
  Checks T and U resolve whitespace and paths containing spaces alike, so a
  leading space cannot hide an unreachable policy. Writer proofs share the parser.

- **Practices sections share mechanism whitespace rules (KEEL-CFGCRASH-18).**
  Trailing spaces and tabs resolve; inner non-digits still exit CONFIG.
  Reachable non-string practice ids are refused with one FAILURE finding,
  including ids that can be displayed safely.

- **Floor and policy conversions refuse safely (KEEL-CFGCRASH-1, CMP-15.S3).**
  Numeric Python floor parts fully match `[0-9]{1,4}` and faults exit CONFIG.
  ADR widths fit both spaces' file-name byte limits before allocation.
  ADR and work-policy pattern syntax, recursion and overflow faults give one
  key-naming FAILURE finding without pattern or exception text.

- **Wiki retrieval refuses unreadable reports before synthesis (KEEL-ERR-2).**
  The shared `ToolReportUnreadable` names the query tool, status, root, stderr
  and remedy before backend construction in both modes; MCP returns
  `isError=true` without a model call. Empty lists, served citations and plain
  `RuntimeError` for a nonzero query remain covered by controls.

- **Practices section faults refuse safely (KEEL-CFGCRASH-1, CMP-15.S2).**
  Sections fully match `[0-9]{1,4}` before conversion. Invalid practices sections
  and loader-refused practices files exit CONFIG, or USAGE for a conflict hunk;
  source proof sections stay one FAILURE finding. Non-string ids and references
  get grammar findings, and refusal provenance resets on every run.

- **Refactor recovery and human discard are explicit (KEEL-ROLLBACK-2).**
  `--recover` replays or cleans the journal without reading stdin or a spec.
  Human-only `--discard-journal --yes` abandons evidence without touching targets.
  Restoration runs even when the applied-state re-save fails. Committed recovery
  checks every target against `intended_sha256`; a mismatch refuses with
  `JournalConflict` and retains the journal for reconciliation. Subprocess SIGKILL
  cases prove recovery and its second-run fixed point at each transaction cut.

- **Every shipped document has a reachable index link (KEEL-CABINET-1).** The documentation
  index links guides, decisions, specifications and repository labels from the
  root README. Its template twin omits maintainer records and answer-pruned
  documents; a reachability gate rejects orphans and empty graphs.

- **Blank-line HTML blocks cannot open or hide code fences (KEEL-FENCE-HTML-1).**
  Both Markdown scanners recognize CommonMark HTML block types 6 and 7, end
  them before a blank line, and preserve their paragraph interruption rules.
  One data module holds the fixed type-6 tag names; grammar copies stay pinned.

- **Interrupted refactors recover their whole change set (KEEL-ROLLBACK-2).**
  A durable undo journal restores original bytes and modes before the next spec;
  the gate waits for its process-group id to be durable, and failed commit
  publication keeps rollback replayable unless the applied re-save also fails;
  committed recovery then refuses any target mismatch. Both agents log recovery
  and stop on conflicting evidence or lock contention. A downstream
  project must add `refactor.journal_path` as an ignored, untracked path
  (the template uses `.evidence/refactor-journal.json`).

- **Writer destinations stay inside their authorized root (KEEL-PATH-CONTAIN-1).**
  Scanner installation, scanner records, static export, docs migrations and
  corpus/index jobs, baseline recording, snapshots, audit copies, canary runs
  and AAD schema generation refuse resolved escapes and symlink loops before mutation.
  Batch stamp jobs preflight every destination; retirement guards restoration
  and deletion. Writers use the checked destination. Internal links remain usable;
  an explicit absolute export directory remains allowed. Checks apply at call
  time and do not catch a link swapped before the write.
  The structure gate refuses a frontend root outside the project, including an absolute root (`test_frontend_escape`).

- **A generated project starts its changelog empty (KEEL-LAND-FIX-1).**
  Six template fixes had also copied their entry into `CHANGELOG.md.jinja`;
  the twin is the generated project's own history, so the document-drift gate
  now fails a twin that repeats an entry of the template's changelog.
- **The generated README quotes the project title (KEEL-ANSWERS-2).**
  A title with a colon or a double quote round-trips through the README
  frontmatter, and one table of version clauses holds the backend and toolchain
  answer grammars to the same verdict.
- **An unreadable file below a directory pytest skips no longer stops the e2e
  coverage gate (KEEL-MARKATTACH-2).**
  A file there that does not decode or parse is named in a warning with its
  path and reason, and the scan goes on; a readable endpoint marker there is
  still a finding, and a collected file that fails to parse still raises.
- **The exit gate sees a status bound to an attribute, subscript or augmented
  target (KEEL-EXITDROP-2).**
  `ns.status = main()`, `d["s"] = main()` and `s += main()` in an entry block
  are a dropped status unless that same target is handed to `finish`; targets
  are compared by syntax tree, and the finding keeps its wording.
- **Mypy ratchet records match their enforcement (KEEL-RATCHET-DOC-1).**
  Re-measure the pending roots and record their costs. The settings reference
  states the positive-integer and exit-condition checks and the absence of a
  measuring gate; the Python style guide names the configured type-check scope.
  A reader-backed drift test rejects the former measuring-test claim.
- **Whole-value checks reject trailing newlines (KEEL-GATEVAL-NL-1).**
  Gate arguments, environment values and configured names use fullmatch;
  a refused gate argument is no longer echoed.
  A source-scanning gate rejects dollar-anchored match calls outside
  explicit multiline scans, with synthetic cases proving detection.
- **Memory size settings name their binary units (KEEL-SIZE-UNIT-1).**
  Document memory caps and scratch floors in mebibytes (MiB), and launcher
  memory requests in gibibytes (GiB), matching the existing readers.
  A reference drift gate rejects decimal or missing unit labels on size keys.
- **The Stop hook finds the project interpreter in worktrees (KEEL-HOOKVENV-1).**
  The Python 3.6-safe `scripts/project_python.py` launcher uses the current
  tree's venv, then the main checkout's, preserving arguments, stdin and the
  script's exit status.
  Missing venvs name both paths and the build remedy; bare or unusual
  fallback layouts refuse without guessing.
- **Full test gates refuse narrowed runs (KEEL-TESTSEL-1).**
  The selection guard refuses command-line and shlex-parsed `PYTEST_ADDOPTS`
  tokens unless the configured flag/value allowlist recognises them as
  harmless, including clustered short flags and their values. Unknown options,
  selection tokens and malformed quoting refuse through the exit helper;
  warning-filter values containing `::` pass. Tier targets and direct pytest may narrow without gate evidence.
- **Practice check references use registry ids (KEEL-CHECKID-1, CMP-19.S3).**
  A practice's `enforced_by` cites a structure check as `check:CHECK-O`; a
  bare letter is refused with an error naming the id spelling to write.
- **Every structure check names an id and a failing twin (KEEL-CHECKID-1, CMP-19.S1).**
  A closed data registry covers all 26 checks. The integration gate rejects
  missing or stale rows, unresolved twin files or functions, empty twins and
  zero rows judged. Seven short temporary-tree twins complete the existing
  fault-injection coverage without changing check behavior.
  CMP-19.S2 requires each twin to fail when its check is silent.
- **Shipped source paths respect unconditional docs/ exclusions (KEEL-CABINET-1).**
  The document-drift gate reads all shipped text sources with Copier's matcher,
  including history, tables and fences, and counts NUL-containing binaries.
  Only test modules with the copier-absent module skip guard are exempt.
  Keel-only records now sit in `docs/internals/`, which one Copier exclusion leaves out.
- **Private package imports survive constant fallbacks (KEEL-PRIVATTR-2).**
  check_D resolves imports with only None or scalar constant fallbacks in
  except handlers; other bindings remain unresolved. The guide states the
  limits for rebinding, getattr, star imports and private data folders.
- **Private submodule attribute access fails check_D (KEEL-PRIVATTR-1).**
  Imported chains such as `pkg._sub`, including aliases and dotted imports,
  respect the package boundary. Binding resolution excludes shadowing locals
  and parameters; private attributes without a submodule on disk and a
  package's own access remain allowed.

- **Generated-suite checks use the shipped workers (KEEL-VERIFYTIME-1, L1).**
  The nested test gate runs the generated project's own `make test` with its
  caller's interpreter, keeping the worker policy in the shipped recipe, and
  drops an outer make's flags, level and junit path first, so an outer
  `make -i` cannot turn a red generated suite into exit 0.
- **Document forms are explicit (Backlog: KEEL-GENRE-1).** Every `kind: doc`
  source and template twin carries `form` from `scripts/check_structure.py`
  `FORMS`; `check_A` refuses missing or invalid forms, forms on other kinds,
  and a tree with `docs/` but zero judged `kind: doc` documents.

- **The config loader refuses recursion (KEEL-CFGCRASH-1, CMP-15.S1).**
  Decoder recursion names the file as ConfigUnreadable, and recursion copying
  a configured value names its source and key as WrongValue. Rendering uses
  `<hidden: nested too deep to show>` after the `@` redaction check, and deep
  refused or repeated members deduplicate by identity without deep equality.
- **Child-env and launcher conversions refuse safely (KEEL-CFGCRASH-1, CMP-15.S4).**
  Recursive and overflowing credential patterns produce a refusal naming the
  key and label without pattern or compiler text. Launcher load thresholds
  are range-checked before float conversion, so oversized integers end as CONFIG.
- **ADR-K-0021 is accepted.** Imports flow up the layer order in
  config/project.json `import_layers.order`, as 0.3.0 enforces.
- **ADR-K-0022 is accepted.** One config loader in the bottom import layer,
  a variable over the file only where a key's row names it, and exit 14 for a
  config fault.
- **ADR-K-0026 is proposed.** An agent edit cannot reach the code that judges
  it.
- **ADR-K-0027 is proposed.** A generated project's own gate finding warns
  until a hard date, from a record that only shrinks.

- **ADR-K-0028, ADR-K-0030 and ADR-K-0031 are accepted.** One
  `family/n` value names a document's format version; a declared git-ignored tree
  is left out of every walk; and `src/` code reaches the child-process
  allowlist through a copy keel writes and verifies. ADR-K-0030 narrows
  ADR-K-0014's rule that no key waives a template check, to a tree git does
  not carry.
- **ADR-K-0038 and three amendments are accepted** (2027-01-01): a project owes no
  row, heading or trigger for what it adds; the amendments of ADR-K-0021 (an unlisted
  package counts as the `src/backend` layer) and ADR-K-0033 (one more gate split),
  and the `re` allowlist amendment of ADR-K-0027, whose record stays proposed.
### Added
- **Index and practice verdicts require readable tool reports (KEEL-ERR-2,
  CMP-17.S2).** Both agents preserve the shared `ToolReportUnreadable` for
  malformed reports; failed owner status and structure crashes also stop the
  index run. The practice CLI reports FAILURE with the error's three parts;
  nonzero queries keep WalkRefused and USAGE. Readable negative gate and apply
  verdicts stay valid. Absent-corpus accountability JSON is `[]` with its
  notice on stderr. No persisted report needs repair: failed reads write none;
  rebuild a corpus with `make site-data` to replace earlier misleading results.
- **Regular expression exceptions only shrink.** A tree gate counts source
  references through static imports, aliases and project re-exports. The
  manifest records a concrete reason and exact count per file; growth fails
  with every site line and a parser/string-operation remedy, and shrinkage requires lowering the record. Generated projects retain only shipped exceptions and
  judge additional uses through the existing expiring tier. Its finding
  identities remain stable when current or recorded counts change; class
  bodies resolve local bindings in execution order.
- **Test helpers read policy through the config loader (KEEL-SRCTREE-CFG-1).**
  The config-reads gate also walks the Python helpers directly under
  `config_reads.test_helpers_root`, leaving `conftest.py`, `test_*.py` and
  nested modules out. The five helpers' six reads use declared loader rows,
  keep their validation and raise their own errors on a loader refusal;
  `ci_adapters.py` refuses a non-object `ci_pipeline` by name. The allowlist
  and its ceiling stay at six.
- **Review and style-rule reports share a named refusal (KEEL-ERR-2,
  CMP-17.S1).** `scripts/tool_reports.py` rejects blank, non-JSON, deeply nested
  and wrong-shaped reports with `ToolReportUnreadable`, re-exported by the doc
  reviewer, naming the tool, status, root, stderr and remedy. Unreadable style
  rules end the CLI and executing hook with FAILURE; the dry hook states the
  error and succeeds. Query refusals and empty execute rules keep RulesRefused,
  and readable nonzero gate and apply reports keep their verdicts.
- **Shipped documents fail on citations of checks that do not exist.** The
  document-drift gate names the document, line and cited check, retains
  definitions from Python template twins, reads a defined and a cited name by
  Python's identifier grammar (`str.isidentifier`, NFKC), and holds the style guide's
  check-name sentence to each mark's effect and spacing. Shared fence scanning
  follows CommonMark opener and closer rules within the container limits
  stated in the style guide, so a false enforcement claim fails `make verify`
  (KEEL-DOC-2).
- **A narrow `except` that only drops the error, `contextlib.suppress` and
  `ignore_errors=True` need a reason.** `tests/integration/test_swallowed_error_gate.py`
  judges them through `scripts/expiring_tier.py`, as the tier checks
  `dropped-error-narrow` and `dropped-error-call`: keel is red at once, and a
  generated project warns until config/project.json `expiring_tier.expires`.
  A `# noqa: DROP001`, `DROP002` or `DROP003` on the construct gives the
  reason; pyproject.toml lists those codes under ruff's `external`, so ruff
  keeps their suppressions.
- **A narrow `except` that only returns or assigns a fixed value needs a
  reason.** `dropped-error-narrow` in
  `tests/integration/test_swallowed_error_gate.py` fails a handler of a
  narrower type whose body only returns or assigns a fixed value, `None`
  included, in place of the error, because the caller reads that value as a
  result. A function whose documented result for that input is the value
  gives it with `# noqa: DROP001 -- <reason>`; the 96 such handlers in keel
  carry one.
- **A boolean is declared and passed by keyword.** pyproject.toml selects
  ruff `FBT`, so a boolean parameter is keyword-only and a call passes every
  boolean by name. ruff found 176 such sites in keel; all were converted
  except one PyYAML override, which keeps its signature with a reasoned
  `# noqa: FBT002`.
- **Every test function shows it can fail (KEEL-TESTQ-1).**
  `tests/integration/test_assertion_quality_gate.py` reads every test function
  under config/project.json `test_quality.assertions.roots` and fails one with
  no assertion, any statically true assertion or reflexive self-comparison,
  or a handler in its body that only passes, continues or holds `...`.
  It judges every assertion in a helper it reaches within
  `test_quality.assertions.helper_depth`, once round a cycle, even when the
  test or another helper also has a real assertion.
  Repeated paths report each tautology's source once per test.
  It resolves helpers and pytest expectations through lexical bindings;
  comprehension targets stay local while walrus targets bind outside them,
  so a call through a target is never followed as a helper, and an assertion
  method called through one still counts.
  Raises and warns expectations count only as entered `with` items or calls
  with a positional callable after the expected type and any regex pattern.
  TestCase assertion methods and fail calls count through aliases and local
  inheritance; log expectations count only as entered `with` items.
  Simple positional assertTrue, assertFalse and assertEqual arguments share
  the assertion expression judge.
  The judge folds bounded literal arithmetic, comparison and boolean
  operations through the syntax tree without `eval` or executing user code.
  Unsupported, invalid or over-bound operations stay unknown.
  Known false expressions remain real failing checks.
  When truth is unknown, identical operands are reflexive only for `==`, `is`,
  `<=` and `>=`; membership is not reflexive and comparisons containing calls stay real.
  Invalid gate policy raises SourceTreeError with the loader's lines and key names.
  Three keel tests assert their result, one reads its binary fixture in a
  helper, and two that pass by not raising carry a reasoned
  `test_quality.assertions.exempt` entry.
- **An e2e test drives the dependency it claims, not a mock of it
  (KEEL-TESTQ-1).** `tests/integration/test_realness_gate.py` tiers every
  test function under config/project.json `test_quality.realness.roots`
  (`tests/e2e`) through `tests/realness.py`: `mock`, `fake`, `in_process`,
  `real`, or `unknown` when nothing is replaced. It reads the names a test
  uses, the fixtures it requests and their own requests, and every autouse
  fixture of its module and `conftest.py` chain, and fails a `mock` test
  with the signal that put it there (`fixture:client->fixture:mocker`).
  The libraries and fixtures it tiers live in `tests/realness_data.py`.
  `test_quality.realness.exempt` excuses a test with a reason; a stale
  excuse and a run over zero test functions are red.
- **A cache holds at most the configured number of entries.** pyproject.toml
  bans `functools.cache` and `functools.lru_cache` through ruff `TID251`; a test
  module caches through `tests/bounded_cache.py` `bounded`, whose maximum is
  config/project.json `tests.cache_max_entries` (256). The three caches in keel
  moved onto it.
- **Commented-out code fails the lint.** pyproject.toml selects ruff `ERA001`.
- **Review sees a thought that opens by reporting a change.**
  `scripts/jobs/review_docs.py` reports, as an advisory
  `OPENER` line that fails no mode, a paragraph, list item, heading, table cell
  or sentence that opens with a config/project.json `change_comments.phrases`
  phrase, in `.md.jinja` twins too, and `make doc-review` sends each to the doc
  reviewer. It is advisory because a past participle or "now" at an opener is
  as often a present claim ("2. Now run `make verify`", "Removed entries are
  reported") as a report. The period after a step's number quoted or
  parenthesised in prose, the "2." of `("2. Now run X")`, ends no sentence,
  nor does a stop followed by a lower-case word, the "e.g." of "e.g. now", while
  closing emphasis or a quote after a stop still ends one; a table row splits
  only at a pipe no backslash escapes; a
  heading's or a table cell's own number (`## 3. Removed checks`) is not its
  first word; and a phrase counts only as a whole word ("Nowhere" is not
  "now"). A phrase in mid-sentence and a count stated in prose are left to
  review (KEEL-DOC-2).
- **A template file cannot go missing from a generated project without a reason.**
  `tests/integration/test_copier_shipping.py` judges every file copier can see
  with copier's own path matcher under each answer set
  `tests/integration/test_reference_drift.py` enumerates (free-text questions
  at their defaults; a multiselect with no choice, each choice alone and every
  choice). A file copier.yml `_exclude` leaves out needs a row with a non-blank
  Why in the exclusion table of `docs/guides/generate-and-upgrade.md`. A row
  that names no entry fails, because its file arrives. An entry that leaves out
  no file under any of those answer sets fails too, unless a `.gitignore` line
  spells its path (a leading or trailing `/` aside; a glob that only covers it
  does not count) or it is a copier default. The scratch entry is `/tmp`,
  anchored at the root like `.gitignore`'s `/tmp/`, so a `tmp` directory deeper
  in a project ships. `tests/integration/test_copier_generation.py` checks the
  judgment against three real renders.
- **The MCP Q&A server's total spend is capped, not only each question's.**
  `mcp/qa_server.py` holds its questions together to config/project.json
  `agents.max_session_model_calls`, read once at start and counted by
  `models.SessionBudget`: a question whose `agents.max_model_calls`, added to
  the calls the process has made, would pass the total gets a tool error
  naming the key, the total and the calls made, and no model call; a
  per-question count over a nonzero total stops the server with exit 14
  before it serves, naming both keys. The key
  ships as `0` in keel and in a generated project, so the owner approves the
  total as well as each question's count. `agents.wiki_navigator.answer`
  gains `backend_factory`, which the server uses to count each call.
- **`make test` runs the suite on parallel workers.** Its recipe passes
  pytest-xdist `-n auto`, and `tests/conftest.py` answers the count with
  config/project.json `tests.workers` (`4`; 0 is one process), so `make
  verify` does too. The isolation guard's unused-exemption check is judged by
  the controller over every worker's record, and a worker that ends without
  its record fails the run. `pytest-xdist` joins the `dev` extra; a tier
  target and a direct `pytest` stay in one process, and
  `--expiring-tier-record` refuses `-n`.
- **CI runs on GitHub, GitLab or both, from one step list.** The copier
  question `ci_pipeline` (`github`, `gitlab` or `both`, default `github`)
  picks the adapters a project ships: `.github/workflows/ci.yml`,
  `.gitlab-ci.yml`, or both. config/project.json `ci_pipeline.steps` is the
  ordered list of commands CI runs. Each adapter is hand-written, and
  `tests/integration/test_ci_pipeline_gate.py` fails one whose steps, order or
  env differ from that list, and a GitLab file, read with a YAML parser,
  whose top-level keys, `test` job keys or variables differ from the file
  keel ships in any key or value; a key set twice is a fault naming both
  lines. The GitHub judge compares the complete YAML shape with the configured
  workflow, including `on:` triggers and job-level or step-level `if:`
  conditions; extra or missing keys, jobs, steps or env entries, changed
  values and scalar types are faults naming `ci.yml` and the key path.
  Duplicate keys name `ci.yml`, the repeated key and both lines; unreadable
  YAML names `ci.yml` and the parser diagnostic, including its location.
  An answers file that answers `ci_pipeline` twice is a fault
  naming both lines, since YAML reads the last. Each adapter keel writes carries the line
  `# keel-adapter: <name>` (`ci_pipeline.marker`). When an update changes the
  answer, `scripts/jobs/keep_edited_retired.py` removes an adapter that is no
  longer chosen only if the file is byte-equal to what keel last rendered (the
  GitLab twin rendered with the project's answers). An edited file is kept,
  marker line or not, and one stderr line names it, says why and says to
  `git rm` it, because CI runs it beside the chosen adapter until then. An
  adapter the old answer never chose is the project's own file: the job reads
  that answer from the answers file the project's last commit holds and
  leaves such a file alone, without a line. The GitLab job's image is `ci_pipeline.gitlab_image`,
  filled from `toolchain`. Its default is a placeholder host, because keel has
  verified no public image that carries both the Python and the Node version.
  An owner sets it before the GitLab job can run. The GitLab file sets
  `GIT_DEPTH: "0"`, the counterpart of the GitHub job's `fetch-depth: 0`.
  Keel has not run the GitLab adapter on a GitLab runner.
- **Each install source can point at a company mirror.** config/project.json
  `install_sources` has `python_index` (pip's `--index-url` in every workflow's
  `pip install` and in the command `make check-venv` prints), `npm_registry`
  (`--registry` for `make fe-install` and the Pages workflow's `npm ci`) and
  `browser_download_host` (`PLAYWRIGHT_DOWNLOAD_HOST` for `make fe-browsers`),
  printed by `scripts/install_sources.py`. Each is null by default, so no flag
  is passed and the tool's own `pip.conf`, `.npmrc` or default host holds. A
  URL must be https with a host, a valid port if any, and no `@`, `?`, `#`,
  backslash, whitespace or control character; a refused value is exit 14 and
  is never shown when it holds an `@`. The command `make check-venv` prints
  quotes the index as one shell word. The scanner's mirror
  stays `secrets.scanner.release_url`. A generated project carries the block.
- **Test scratch lives in memory when the host can hold it.**
  `tests/conftest.py` now takes config/project.json `tests.memory_scratch_root`
  (`/dev/shm/project_keel-tests`, `-<uid>` appended, mode 0700) before
  `tests.scratch_root`, when its parent exists and has
  `tests.memory_scratch_min_free_mb` (`4096`) free, and the directory is
  this user's with mode 0700; `KEEL_TEST_SCRATCH` still wins over both.
  pytest's `scratch:` header line names the root in use and why memory was
  passed over. A generated project carries both keys; null turns memory off.
- **A generated project's own gate finding warns until a date.**
  `scripts/expiring_tier.py` judges the findings of the config-reads gate's two
  finding tests and of the exit gate's helper and shared-module tests. In the
  template repository every finding is red. In a generated project a finding
  config/project.json `expiring_tier.baseline` records warns, as an
  `ExpiringTierWarning`, until `expiring_tier.expires`, and is red from that
  day; an unrecorded finding and an entry no finding matches are red at once.
  `make gate-baseline` (`scripts/record_gate_baseline.py`, `[tree,write]`)
  writes the file from what those tests see and may add entries only when
  `.copier-answers.yml` `_commit` has moved. `expiring_tier.expires` may be
  no later than `scripts/expiring_tier_data.py` `CEILING`, 2027-01-31, which
  copier rewrites on every update. **Action required:** after
  `copier update`, run `make gate-baseline` once and commit
  `config/gate-baseline.json`; until then a project's own finding in those
  gates is red, naming the target. The config-reads gate no longer skips in
  a generated project.
- **The REST transport's packages are declared, and a stale venv fails first.**
  `pyproject.toml` gains a `transport` extra (FastAPI, uvicorn, pydantic) that
  `dev` names through the project's own `<project>[transport]` entry, so
  `pip install -e ".[dev]"` installs it and CI drops its separate
  `pip install -r api/rest_fastapi/requirements.txt` step. `make check-venv`
  (`scripts/check_venv.py`), the first prerequisite of `make check-all` and so
  the first step of `make verify`, fails with the
  exact pip command when an installed distribution does not satisfy the core
  dependencies, config/project.json `venv.extras` or the extra an enabled
  transport names in the new `transports.extras` map. `tests/optional_deps.py`
  reads the same map, so a REST test fails instead of skipping on a missing
  FastAPI in any project that enables `rest`, not only in CI.
- **Shell scripts have lint, format and test gates.** `make lint-sh`,
  `make fmt-check-sh` (both ride `make lint`), `make fmt-sh` and `make test-sh`
  (a `make verify` goal of its own) run the tools config/project.json `shell`
  names through one adapter, `scripts/shell_gate.py`: shellcheck, shfmt and
  bats today, behind the roles `shell.linter`, `shell.formatter` and
  `shell.test_runner`. A file is a shell script by its suffix or its shebang.
  A missing tool is exit 11 naming it, never a skip, and keel installs none
  yet. Shell scripts with no test file, or test files with zero tests, are
  exit 13, and so is a project with no shell file unless
  `shell.no_scripts` states why it has none; that reason left in place once
  a shell file exists is exit 14. `shell.excluded_paths` keeps a
  vendored script, or a directory of them, out of every shell gate with its
  reason; an entry that covers no file is exit 14. The new copier question `shell` (default yes) sets
  `shell.enabled`, and no makes every shell target say so and run no tool.
  A shell file is held to the Python rules too: `check_O` requires the
  `# title:` and `# summary:` lines in the comment block that opens it, and
  `check_V` reads `effect:`, `rerun:` and `rerun_proof:` there; a shell
  script outside `tests/` states its `effect:` every time, because no
  detector reads shell. A shell script reads the exit codes from
  `scripts/exit_codes.sh`, which `make exit-codes` (with the table) and
  `make exit-codes-sh` (alone) generate from `scripts/exit_codes.py` and
  `make check-exit-codes` fails when stale: an
  `EXIT_<NAME>` variable per member, `exit_fail` for the three-part failure
  line and `exit_passthrough` for a wrapped tool's status. It ships whatever
  the answer `shell`, and no shell tool judges it, with no `shell.excluded_paths`
  entry.
  `tests/integration/test_exit_gate.py` fails a shell script that does not
  source it or ends with a bare `exit 3`, `exit $?` or `exit`, a script
  that renames a status (`exit_passthrough` or `return` of anything but
  `"$?"`, a member or a name only ever assigned `$?`), an `exit` disguised as
  `"exit"`, `\exit`, `command exit` or `builtin exit`, and an ending before
  the line that sources the helper, at its file and line, and a project with no shell script unless `shell.no_scripts`
  states why or `shell.enabled` is false, which switches the shell tools
  only: every other finding holds whatever it says. A use of a held status
  other than `name=$?` and a plain read warns and never fails, in the
  template and in every project, as the check `exit-held-status`
  (`scripts/expiring_tier_data.py` `WARN_ONLY`), because the rule still
  flags ordinary scripts such as `rc=0; cmd || rc=$?`.
- **An agent `--execute` run is held to an approved model-call cap.**
  `scripts/doc_review.py`, `scripts/refactor_practice.py` and the two Stop
  hooks refuse an execute run with exit 2 before any model is built when its
  bound (`--max-chunks`, `--max-nodes`, or one call for triage) is over
  config/project.json `agents.max_model_calls`, or is negative and bounds
  nothing; the key ships as `0`, which approves none, and a value the
  loader refuses is exit 14 (`scripts/model_budget.py`). With no `--model`,
  each names on stderr the registry default it will use
  (`models.choose_model`). The doc-review Stop hook gains `--max-chunks`.
- **An agent run is held to its approved count of model calls as it runs.**
  Every call goes through `models.CountedModel` (`models/budget.py`), and the
  call past the run's bound is never made: the CLIs and Stop hooks end it
  with exit 1 naming the count. A saved run resumes only on the model the
  run names and with no more calls left than its bound, else exit 2 naming
  the snapshot. `agents/index_enforcer` `enforce()` holds its gap fill the
  same way, to the `max_model_calls` its caller passes, and refuses a fill
  with none (`ValueError`). `mcp/qa_server.py` holds each question to
  `agents.max_model_calls`, so the shipped `0` answers with a tool error.
- **Every agent has a replayed eval with a known-good response.** The doc
  reviewer, index enforcer, practice refactor and wiki navigator each export
  their one model call as a step on an injected backend (`propose`,
  `summarize_gap`, `propose`, `synthesize`), which the agent's own plan also
  calls; `evals/_doers.py` gains a doer per agent, named after its package,
  whose case text is a JSON object holding exactly the step's inputs; and
  `evals/datasets/` ships two authored cases per agent that `make eval`
  replays with no model call. `tests/integration/test_evals_gate.py` fails an
  agent with no doer or no case, and a case whose scorer passes an empty
  answer.
- **An agent edit cannot reach the code that judges it.**
  `scripts/apply_refactor.py` refuses, before any write and so in a dry run
  too, an edit to a path config/project.json `agents` protects: a path under
  `agents.protected_paths` (the checks, tests, config, ADRs and agents), a
  name or glob in `agents.protected_names` in any directory (`Makefile`,
  `AGENT.md`, `*.test.*`, `tsconfig*.json`, `.gitignore`), with
  `agents.editable_names` carving `README.md` back out, and, beneath the list,
  any file git does not track (`.git`, `.venv`, `node_modules`, an ignored
  file). A path is judged case-folded on itself and on its realpath, two
  spellings of one file compose as one, and the block must protect
  config/project.json. Each agent run binds its edit to the chunk's own file
  with the new `--allow` flag, and the gate is the caller's `--gate`, never
  the spec's. It does not reach an interactive agent's direct edit, which
  needs hooks or permission rules
  ([ADR-K-0026](../adr/keel/K-0026-agent-edits-cannot-reach-the-judge.md)).
- **Each toolchain version has one home, and the tree is held to it.**
  config/project.json `toolchain` names the Node major (`node_major`), the
  Python CI installs (`python`) and the runner images a workflow may use
  (`runner_images`). `scripts/check_toolchain.py versions` prints the first two
  for each workflow's `toolchain` step; `tests/integration/test_toolchain_gate.py`
  fails a setup-node or setup-python step that spells a version instead of
  reading that step, a `runs-on` label the list does not name, a configured
  Python below `layers.backend.python` or `requires-python`, and an
  `fe-install` recipe that installs before it checks Node.
- **Every frontend app commits a lockfile that matches its manifest.**
  `tests/integration/test_frontend_lockfile_gate.py` asks git for each
  `package.json` the Makefile's `FE_APPS` names and fails one whose
  `package-lock.json` is untracked or absent, or whose root entry records other
  dependencies than the manifest, so CI's npm installs the tree its author
  tested.
- **`make canary` renders each configured project and runs its whole gate.**
  In the keel template, `scripts/canary.py` renders each config/project.json
  `canary.answer_sets` set twice, fresh and as a `copier update` from the
  previous release tag, and runs that project's own `make verify`; one line per
  set and path says which step failed, and a failed project is kept with its
  log. CONTRIBUTING.md's Release steps run it before the push, the farm sizes
  it through `launcher.long_scripts`, and `.github/workflows/canary.yml` runs it
  weekly. A generated project's `make canary` names the template checkout and
  exits 2. docs/guides/generate-and-upgrade.md says how to read a canary
  line and rerun a kept project, and
  [ADR-K-0023](../adr/keel/K-0023-canary-gates-a-release-not-a-commit.md),
  proposed, records that a red canary blocks a release push and nothing else.
- **A configured value missing or wrong has its own exit code, 14.**
  `ExitCode.CONFIG` is the refusal of `scripts/config_loader.py`, the one
  table of declared config keys and the one read of a config file: an unset
  key with a default says so once in a `[using default]` line, and every
  unset required key and every wrong value is named before it refuses.
- **A direct read of a config file or a declared variable is red outside the
  loader.** `tests/integration/test_config_reads_gate.py` walks the code roots
  config/project.json `config_reads.roots` names and fails an open of
  `config/project.json` or `config/practices.json`, or a read of a variable the
  config declares, anywhere but `scripts/config_loader.py`. The files that
  still read directly are listed in `config_reads.allowed` with a reason, and
  the list can only shrink. In the template repository a finding is red; in
  a generated project the two finding tests judge through the expiring tier
  below, so a project's own reader warns until a date once it is recorded;
  `docs/guides/generate-and-upgrade.md` says what to do.
- Design and spec documents carry a five-column defence record, checked by `tests/integration/test_defence_record_gate.py` through the expiring tier. The shared Markdown reader preserves escaped pipes, accepts a heading level and reports the selected table's row locations and consumed lines. Sections use the shared heading reader, including closed ATX headings. Unconsumed table-looking record lines outside code fail. A campaign named by a document's H1 uses a document-level record. Malformed spec requirements become tiered findings without hiding other specs; their baseline identities exclude source line numbers. Fixtures define their own project settings and documents. Zero documents requires a reason. Documents that predate the rule may have reasoned `defence_record.exempt` entries; stale paths, wrong kinds, existing records and blank reasons fail. Template-only exemptions have declared manifest differences. Question quality and answer truth remain review judgments.
- **The docs quote the loader's lines, and a test holds them to it.**
  Each defaulted key's row in `docs/reference/settings.md` quotes its
  `[using default]` line, and `docs/guides/limits-and-troubleshooting.md` shows
  both line shapes and what to do about each;
  `tests/integration/test_config_default_lines_docs.py` fails a quoted line the
  loader does not write.
- **A test reaches only what its tier allows.** `tests/isolation_guard.py`,
  a Python audit hook `tests/conftest.py` installs, fails a test that connects
  or sends past its tier's network rule, writes or changes a file's mode,
  owner or times outside its scratch, or opens a sqlite
  database outside it or a store config/project.json `tests.isolation.stores`
  lists, naming the test, the phase, the event, the target and the fix, even
  when the test caught the error. A tier's rule is a row of
  `tests.isolation.tiers`; `unit` allows no network, `integration` and `e2e`
  allow loopback. A reach a test needs is a reasoned entry in
  `tests.isolation.exempt`, and one whose test reached nothing fails the run.
  The `store_copy` fixture hands a test its own copy of a listed store.
  `tests/integration/test_isolation_gate.py` runs the guard over planted cases
  in a scratch project;
  [ADR-K-0024](../adr/keel/K-0024-what-a-test-may-reach.md), proposed,
  records the decision. Defence-in-depth, not a sandbox: a child process is
  not audited.
- **The docs state the guard, and a test holds them to it.**
  `tests/AGENT.md`, `tests/README.md` and `docs/guides/dev-loops.md` name the
  guard, each key it reads, each axis and the `store_copy` fixture, and
  `docs/guides/limits-and-troubleshooting.md` shows the guard's failure line,
  its unused-exemption line and each scratch-root refusal;
  `tests/integration/test_isolation_docs.py` derives each from the guard and
  fails a document that drops one.
- **A value under a secret name is red in any file a commit could carry.**
  `tests/integration/test_committed_secrets_gate.py`, with no outside tool,
  takes the secret names from the `scripts/config_loader.py` `KEYS` rows
  marked `secret=True` and fails a JSON or dotenv file (config/project.json
  `secrets.json_files`, `secrets.dotenv_files`) that gives one a value other
  than the empty value, naming the file, line and key and never the value. A
  `models.credential_env` name with no secret row is red too.
- **A credential-shaped string is red at commit, in `make verify` and in CI.**
  `scripts/scan_secrets.py` is the gitleaks adapter: it runs the scanner
  config/project.json `secrets.scanner` pins, which `make secrets-install`
  installs and records, and a `secrets.scanner.name`
  it has no adapter for is exit 14. The `secret scan (staged, or every
  commit when nothing is staged)` pre-commit hook scans what a commit adds or
  changes, and every commit when `pre-commit run --all-files` stages nothing;
  `make secret-scan`, a `[local]` goal of `make verify`, and CI scan every
  commit, so a value a later commit deleted is still red. A finding is
  `file:line rule`, never the value, and exit 1 means a finding only. A
  missing or unrecorded scanner, or one whose status and report disagree, is
  exit 11; a scan over zero files or log options that reach no commit is exit
  13; a git failure is exit 2; none is a skip. An exclusion names one rule in
  one file with a reason, and an unused one is exit 14. The keyed gate reads
  a file through a byte-order mark and CR line ends, and judges a committed
  symlink only through its target.
  docs/guides/deterministic-checks.md lists what each layer catches, what
  neither sees and each bypass tried;
  docs/guides/limits-and-troubleshooting.md "A credential was committed" says
  to rotate the credential first;
  [ADR-K-0025](../adr/keel/K-0025-committed-secrets-keyed-gate-and-scanner.md),
  proposed, records the decision.
- **A tool card's flags are its script's flags, and the edit policy's docs
  are held to the doer.** `tests/integration/test_tool_card_drift.py` fails a
  `*.tool.md` whose `## Args` table lacks a flag its script declares, names
  one it does not, or states another literal default;
  `tests/integration/test_edit_policy_docs.py` fails the apply_refactor card or
  `docs/guides/coding-practices.md` when either drops an `agents` key, and
  `docs/guides/limits-and-troubleshooting.md` when its symptom table stops
  quoting a refusal `plan_edits` raises.

- The manual `pre-commit install` step installs the commit-msg subject hook alongside the pre-commit checks. The hook refuses subjects outside the declared grammar, exempts git merges and autosquash messages, and leaves Revert subjects subject to the policy.
- Every governed document carries `schema: keel-doc/1` as its first frontmatter key. `check_A` refuses a missing stamp, an unknown family and an unknown version with three distinct messages, and `scripts/jobs/stamp_docs.py` writes the stamp, as a copier migration and with a `--check` mode. A project that edited the first frontmatter key of a shipped document gets an ordinary conflict at the stamp line on its next update: the update names the file, and you resolve it by keeping both lines with the stamp first.
- A tool spec's own frontmatter keys and its `tool_effect` vocabulary live in one owner file, `config/tool_spec/tool-spec.schema.json`, which `config/project.json` `tool_spec.schema` names and `check_F` reads through the config loader; the `TOOL_EFFECTS` list in `scripts/check_structure.py` is gone. A missing or malformed file is an error naming `tool_spec.schema`, and a tree with no `*.tool.md` needs none. A generated project's `tool_effect` words are the file's enum: to add a word, add it there and name it in a spec's `## Side effects` in upper case.
- A gate holds each of the eight formats issue 39 names to one owner file or a written reason it has none. `config/project.json` `format_owners` lists them (`scripts/format_owners.py` `FORMATS` is the closed list) under `owners`, mapped to the config key that holds the file's path, or under `reasons`; `tests/integration/test_format_owners_gate.py` fails a format in both maps or neither, an id outside the list, a key that holds no repo-relative path, a file the config loader cannot read and two formats that share a file. The tool spec, the module header, the eval case and report, the gate record and the traceability matrix have owner files; document frontmatter and the agent surface carry a reason.
- A module header's keys and its `effect` and `rerun` words live in one owner file, `config/module_header/module-header.schema.json`, which `config/project.json` `module_header.schema` names and `check_O` and `check_V` read through the config loader; the `_EFFECTS` and `_RERUNS` lists and the key list in `scripts/check_structure.py` are gone. A missing or malformed file is an error naming `module_header.schema`, and no built-in list stands in. A generated project's header words are the file's enums: to add one, add it there.
- A project whose `src/` code starts child processes declares `packaged_child_env.path` in `config/project.json` and runs `make child-env-copy`: keel writes and verifies a copy of the child-environment helper inside the product package, and check_X accepts the import name derived from that path; `make check-child-env-copy` is in `check-all`.
- `config/project.json` `e2e.apps` declares an HTTP app beyond a transport's own (a second FastAPI app, an MCP server's HTTP mode) as a name, the directory its module is imported from (a link that leads outside the project is refused), its `module:attribute` (its module must be found under that directory: a name that clashes with an already imported module such as `json` is refused), a `factory` flag and a `kind`, the deriver that reads its routes (`fastapi-openapi` is the only one; any other word is refused). `tests/integration/test_e2e_coverage.py` derives its operations from the app's OpenAPI document under that name, as `<name> <METHOD> <path>`, and fails one that no `@pytest.mark.endpoint` scenario names or `e2e.exempt` excuses. A declared app is never skipped: a missing framework, a missing directory or a module that fails to import fails the gate naming the app, the cause and the fix. The key is optional and defaults to no apps, so a project that does not declare one changes nothing.
- BREAKING for a package whose `__all__` lists a name that the module does not bind. `scripts/standard_checks.py` judges the `__all__` rule from the syntax tree on any repository root, with `--root DIR` and `--roots DIR...` and no `config/project.json` needed. It exits 13 when it finds nothing to judge and when a folder or `__init__.py` it cannot read is left unjudged, and 1 when a file fails. `check_C` calls the same function, so it no longer finds `__all__` by substring: a comment or a string that holds the word fails it, as do an `__all__` that is computed or not a list or tuple of string literals, and one that lists a name twice. A name passes when an import, def, class or assignment with a value binds it in the module body or in an `if`, `try` or `with` block there, including `if TYPE_CHECKING:` and `except ImportError: x = None`, or a module-level `__getattr__` serves it, and nothing can unbind it; a submodule file or folder beside the `__init__.py` passes too. A name that nothing in the module binds fails as "does not bind". These newly fail as "cannot be judged", each with its line, because the tree cannot show the name bound on every path (fix: bind the name by a plain top-level statement, or remove it from `__all__`): a name bound only by a loop, a `match`, a `with` target or a walrus, or by a function that says `global`; and a name that is the target of a `del` or of `except ... as`. A name only a star import may supply is a warning, not an error. An arbitrary namespace edit can remove a name, so when the module holds one every listed name, plainly bound or not, cannot be judged, with the line of the edit and the fix of removing the dynamic namespace edit or keeping the `__init__.py` free of it: any reference to `exec`, `eval`, `globals`, `vars` or `locals` at any depth, in a def or class body too, and a store, delete or method call, a `setattr` or a `delattr` on `sys.modules` or a module taken from it. `__all__` itself is judged only when the name occurs exactly once in the module, at any depth, as the one top-level assignment; any other occurrence (a read, a method call, a class body, a function or lambda, a comprehension, a parameter or a local of that name, a `global` or `nonlocal` line, an import or def of it) cannot be judged, with its line and the fix of writing it once as one literal, so a local named `__all__` is not told from the module's.
- **A second Python release tests keel's suite.** The keel-only GitHub
  `python-second` workflow tests another Python release on pull requests and pushes
  to main. `toolchain.python_second` names it, is optional and is null in generated
  projects; the toolchain gate requires a compatible release of another MAJOR.MINOR
  than `toolchain.python` and a matching installer.
- **Recorded optional surfaces** — `optional_surfaces` keeps container labels by default and lets a project decline them through Copier; matching exclusions, document conditions and keep-edited retirement preserve that answer across updates. Retirement judges top-level directories before removing files, removes labels last only after other removals succeed, and restores missing HEAD labels with their saved bytes and mode whenever any project file, edited label, link or unreadable file stays. Existing files and links are never overwritten, labels HEAD lacks are not invented, and failed restorations are reported. Nested paths retain per-file pruning and reruns preserve the tree. Copier validates the available choices. The showcase directs projects to record their selection through Copier. Wiki and evals remain required pending changes to their corpus and configuration contracts. See [Generate and upgrade](../guides/generate-and-upgrade.md#optional-surfaces).
- **`make check` refuses a leftover merge-conflict marker.** `copier update`
  exits 0 after it leaves conflicts, and the gate passed a tree that still held
  them. check_Q now reads every text file a commit could carry, front matter,
  source and hidden directories included, and names the file and line of a
  marker, a half-resolved hunk's too. A setext underline, marker text inside or
  indented in a line, and a binary file pass. The grammar is
  `scripts/jobs/conflict_guard.py`'s, which gains `outer_marker_lines`.
- `make setup` and `make doctor`, one command each for what the Quickstart listed as eight. `make doctor` prints one line per thing the machine needs, `ok`, `warning` or `problem` with its fix, through the existing checks. `make setup` creates `.venv`, installs the gate's packages, both commit hooks, the secret scanner and each frontend app's packages and browser, only where a check says one is missing, then runs the doctor. It never commits, never overwrites a `.venv` or another tool's hook, and a second run changes nothing. `make help` opens with the standard targets.
- [Agent and playbook contract](../design/agent-and-playbook-contract.md) maps agent files, runtime guarantees, and tool bindings to their enforcing mechanisms and limits.
- **CI runs the LangGraph engine** (`.github/workflows/runtimes.yml`,
  template checkout only): the runtime tests on the oldest release the
  `langgraph` extra allows and on the newest, then the agents' own cases on that
  engine. They always skipped before, since the base install leaves LangGraph
  out. `langgraph` is a surface of `KEEL_REQUIRED_EXTRAS`, so a project that
  selects the engine can make a missing install fail in its own pipeline.
- A model adapter's server and model are config. `models.options` maps an
  adapter to the `base_url` and `model` `get_model` builds it with, such as
  `{"openai-compatible": {"base_url": "https://llm.example/v1", "model": "house-model"}}`,
  where both were constructor defaults no shipped agent passed. It ships
  empty, so nothing changes until a project sets it, and a caller's argument
  still wins. The endpoint's host must be in `models.allowed_hosts` as before,
  and an entry no adapter would use is refused by name.
- `make test-fast` runs the collected Python suite minus `tests.ship_set` on the configured workers before `make test-ship` in every fix or review round. The selection is derived from the ship set, refuses empty or stale inputs, and passes pytest failures through. Generated projects declare no ship set and use `make test`.
- **One contract suite judges every runtime engine**
  (`tests/unit/runtimes/test_runtime_equivalence.py`). Each case states the
  result it expects and runs on each engine, so the in-process engine is judged
  with nothing installed, where the whole module skipped without LangGraph.
- Gate governed document status transitions against every ancestor of their stable id within the project root and outside excluded trees, preserving findings after committed rollbacks and allowing correction without rewriting history; pin git history options, ship reasoned, nonstale exemptions and state skips for unavailable history or no committed governed documents.
- Bind document kinds to their homes and own status lists through `scripts/document_kinds_data.py`; `tests/integration/test_document_kinds_gate.py` rejects unknown kinds, misplaced documents, invalid lifecycle statuses and empty inventories. Projects add kinds through `document_kinds.extra`, give a shipped kind more folders through `document_kinds.extra_homes`, and cannot rebind kinds keel ships (CMP-7.S2).
- Heading contracts bind root README and new ADR headings to ordered kind-registry rows, with matching folder README skeletons and a template-only K- ADR cutoff. `tests/integration/test_heading_contract_gate.py` judges findings through the `heading-contract` expiring tier.
- The module header and the tool spec name their format version once, in their owner files: `x-format-version` is `keel-module/1` in `config/module_header/module-header.schema.json` and `keel-tool-spec/1` in `config/tool_spec/tool-spec.schema.json`. No module and no tool spec gains a line. `check_O`, `check_V` and `check_F` refuse a version they do not know, naming the file and `copier update`, and read an owner file that names none as version 1, so a project's own copy keeps working.
- The frontmatter of a governed document has one definition file, `config/document_frontmatter/document-frontmatter.schema.json`, named by the new key `config/project.json` `document_frontmatter.schema`: the required keys, the known `schema:` stamps and the `form`, `layer` and `visibility` words. `check_A` judges as before and keeps its own copy; `tests/unit/scripts/test_document_frontmatter_owner.py` fails when the two differ, so a project that changed those words in `scripts/check_structure.py` makes the same change in the file. All eight formats of `format_owners` now have an owner file.
- **A `_comment` in a JSON file under `config/` is at most 160 characters.**
  check_H fails a longer one in keel, at any depth and in a `.json.jinja` twin, and
  names the file, the key path and where the detail belongs. In a generated
  project it only warns. The long comments of `config/practices.json` and
  `config/own-hosts.example.json` are now one sentence each, and what they said
  about a setting is in `docs/reference/settings.md` (#87).

- Keel's own unit tests run every week, and on demand, on the oldest Python it claims,
  `requires-python`'s floor (issue #52), through `scripts/check_toolchain.py versions
  --python floor`. The job is in the keel-only `.github/workflows/canary.yml`, so no
  project receives it.
- **A service that needs a secret to start passes the shipped tests.**
  config/project.json `e2e.server.env` gives each REST server a test starts its
  plain variables, and `e2e.server.secret_env` names the ones whose value the
  harness makes at random for each server. A scenario reads them from
  `rest_server.env` and sends a header with `request(..., headers=...)`. The
  committed-secret gate judges each of those names, so a value for one is red.
- **A project's own routes and startup have a file no update touches.**
  `api/rest_fastapi/app.py` mounts the `router` of `project_api.py` when a project
  writes that file, and the router's `lifespan` runs at startup. The template ships
  no `project_api.py`, so `copier update` leaves it alone while it updates `app.py`.
  `/health` stays above that router, so a catch-all route in it cannot hide the probe.
  A project that added its routes to `app.py` changes nothing.
- **A reader for your service's settings and secrets.** Declare a dataclass, and
  `backend.util.read_settings` fills it from the environment. Every missing or wrong
  variable is named at once, a `Secret` never shows its value, and `serve.py` and
  `make run` stop with exit 14 for a refused one. `serve.py` reads only the classes
  `project_api.py` lists in `required_settings`. CONVENTIONS §8 states one rule for
  which reader a value has. The example TOMLs nothing read, two in `config/` and one in
  `models/config/`, are gone: an update removes yours unless you changed it, and
  a `models/config/` you keep needs its row back in `models/README.md`
  (`docs/adr/keel/K-0036-a-service-reads-its-settings-into-a-dataclass.md`).
- **`GET /ready` says whether the REST server can do its work.** It runs the checks
  `api/rest_fastapi/project_api.py` lists in `ready_checks`, answers 503 naming each
  that failed or took over two seconds, and logs why. With no check it answers 200.
  A GET `/ready` route in your own `project_api.py` replaces it. One you wrote in `app.py`
  is matched after keel's: move it to `project_api.py`, or
  `tests/unit/api/test_rest_app.py` names the pair.
- **A container image of the REST service.** With `containers` chosen, a project gets
  `containers/Dockerfile`, its ignore file and a test that needs no Docker. The
  image runs `serve.py` as a user that is not root, on the configured Python and port,
  and its health check asks `/health`. Only four folders and `pyproject.toml` can enter
  the build, and the showcase's `/api/*` stays out because it answers without a token. A
  project with its own `containers/Dockerfile` meets a conflict there on update: `docs/guides/generate-and-upgrade.md`, "Optional surfaces", says what to do.
- **`transports.rest.ready_seconds` sets how long `GET /ready` waits.** It
  defaults to 2, the number that stood in `api/rest_fastapi/app.py`, a file
  each update rewrites. A service whose database check needs longer sets the
  key in `config/project.json`; a refused value is exit 14 before the server
  starts.
- **Pages from agent-kit, pinned and checked.** `make agent-kit ITEM=<id>@<version>` copies a
  playbook from the public repository `JuanSync7/agent-kit` into `.agents/skills/`, and
  `make verify` fails a copy that was edited, with no network. A project starts with
  none. keel pins three for its own work, and the root `AGENTS.md` says which page to
  open for which request. It says
  nothing to a project that pins none (ADR K-0039).
- **A git that never answers no longer holds a gate for ever.** Each git call
  of `scripts/git_tree.py` ends after `structure.git_timeout_seconds`, 300 unless
  the project sets it, and the failure names the command and the key. An existing
  project without the key gets 300 and one line on stderr that says so.
- **Keel's own type-check debt cannot grow unseen.** `tests/integration/test_type_debt.py`
  counts the strict mypy errors of each root in `rulesets.mypy.ratchet`: more than
  the recorded number fails, fewer asks for the lower one.
  The places that hide such an error, a `# type: ignore` for one, have a recorded
  number of their own.
  `rulesets.mypy.measured_with` names the mypy the numbers belong to. The test stays
  in the template.
### Changed
- **Fenced examples in lists and blockquotes follow CommonMark containers
  (KEEL-FENCE-CONTAINERS-1).** Document checks resume prose at a container's
  end, use each item's content column and each fence closer's own indent,
  and ignore every line held by HTML blocks of types 1 to 5. A line starting
  with a complete `<!-- ... -->` is an HTML block, so its trailing text is
  hidden too. Complete inline comments are blanked within one paragraph; an
  HTML comment opener inside fenced code hides no prose after the fence.
- **Assertion credit requires generator consumption and a bound TestCase
  receiver (KEEL-TESTQ-2).**
  The assertion-quality gate counts a generator's deferred calls only when
  consumed by iteration, unpacking, delegation or a configured bare callee in
  its declared argument position.
  `test_quality.assertions.consumers` maps names to `only` or `first`.
  Keywords and argument unpacking reject the call.
  Any binding in the test scope or a nearer enclosing function rejects a
  consumer name, including uses in called nested helpers; class bodies are skipped.
  A custom consumer may have one module binding, a definition or import.
  A second module binding rejects it.
  Any module binding of a Python builtin name rejects that consumer.
  Synchronous consumers do not credit async generator expressions, and
  asynchronous consumers do not credit sync generator expressions.
  Async clauses and awaits in the generator's own body determine its protocol;
  an await in its first iterable or the body of a nested lambda, function,
  class or generator does not. Lambda defaults and nested generators' first
  iterables belong to the enclosing scope; eager async comprehensions suspend it.
  A TestCase receiver is its instance method's first positional parameter
  without a default, or a singly bound alias or target over a receiver display.
  Static and class methods and unrelated or multiply bound names get no credit.
  Bindings include assignments, parameters, iteration targets, context and
  exception targets, imports, definitions, pattern captures and `del` targets.
  Nested `nonlocal` and `global` writes count in their owning scope.
  Called nested helpers resolve receivers and generator aliases through their
  enclosing functions. Tuple, list and starred assignment unpacking consumes
  a generator's deferred body.

- **A `TBD` owner inherits a configured default owner, and is an error
  without one.** check_F warned on every run about each `kind: tool` or
  `kind: agent` document whose frontmatter `owner` was `TBD`, six times in
  keel. Such a document now answers to config/project.json
  `accountability.default_owner`, read through `scripts/config_loader.py`,
  whose default is `null`; with no default set, each one is a check_F error
  naming the document and the key, with no warning first. check_F judges the
  key on every run, so a refused value is an error even when no document
  needs it. `TBD` in any letter case is the placeholder, for check_F, the
  key's bound and the corpus alike, and a tool or agent owner outside the
  CONVENTIONS §12 grammar, such as `"TBD"` or `TBD # later`, is an error
  naming the document and the grammar. Keel and generated projects ship
  `platform-team`, the role the tool specs already name. A missing `owner`
  still warns.
- **The corpus gives a `TBD` node the default owner too.** check_F let a
  `TBD` tool or agent document inherit `accountability.default_owner` while
  `scripts/jobs/build_corpus.py` recorded the same document as unowned.
  build_corpus now reads the key through `scripts/config_loader.py` and fills
  it where, and only where, a node's owner chain ends on a `TBD` in any letter
  case, with the new `owner_source` value `default` and `owner_origin` the
  nearest place a `TBD` stands. A real owner anywhere on the chain still wins,
  so a module walks past a `TBD` package `README.md` to an owned one above it.
  An owner outside the CONVENTIONS §12 grammar, such as a quoted or commented
  `TBD`, names no owner and is not the placeholder, as check_F reads it. A node
  whose chain names no owner, a written null, a `null` default or a tree with no
  config file stays `none`, and a refused default exits 14 from build_corpus
  and check_corpus. `scripts/accountability_report.py` counts the default
  nodes on their own line, listed by their `TBD`, apart from the owned and the
  unowned, and its `--json` lists the unowned and unknown-owner nodes, not
  the default ones; with no corpus it prints `[]` and exits 13. The wiki marks
  a default owner as a placeholder, `owner: platform-team (default)`, from the
  node's `owner_source`.
- **The generation suite renders each answer set once per test module.**
  `tests/integration/test_copier_generation.py` renders through
  `tests/render_cache.py`, one copier render per distinct answer set and day
  from the clean clone. Each test gets its own copy under its `tmp_path`. The
  shared render is read-only, so a test that writes into it fails with
  PermissionError. Nothing is cached across runs. On one host the file went
  from 3063 s to 2584 s with the same 89 tests. The renders come from the
  clean clone, so a template file that was never `git add`ed is invisible to
  these tests, as it already was to the update tests. dev-loops.md now says which
  make target is the inner loop and which is the full gate. A generated
  project ships neither file.
- **The gate runner's time limit comes from config.**
  `scripts/run_make_target.py` gives make `--timeout` seconds, else
  config/project.json `make_targets.gate_timeout_seconds` (`14400`; a full
  `make verify` measured 3 h 12 min on the slowest host, where the old fixed
  1800 s cut it off). `make_targets.gate_stop_grace_seconds` (`15`) is the wait
  between SIGTERM and SIGKILL, longer than the `e2e.server.stop_timeout_s`
  (`10`) a test's own stop of its e2e server takes, so the runner's SIGKILL
  cannot end pytest before pytest ends the server. Both keys are optional; a
  value that is not a whole number from 1 to 604800 (the timeout) or from 1 to
  3600 (the grace) exits 14, so a huge value no longer crashes with
  OverflowError. `scripts/run_make_target.py --timeout` and
  `scripts/apply_refactor.py --timeout`, which now defaults to the same
  configured limit, refuse a value outside the timeout's range with exit 2,
  before make runs or any edit is made. So `scripts/apply_refactor.py` and the agents' baseline
  gate now wait up to 14400 s per gate call, not 1800 s; a hung gate in an
  agent run holds it eight times longer before it is ended.
- **The transports' and runtime's limits are configured, not typed in.**
  config/project.json `runtimes.max_steps` caps one plan run (10000),
  `transports.grpc.port` and `transports.grpc.workers` set the gRPC server's
  port (50051) and threads (8), and `models.timeout_seconds` gives each model
  adapter that calls out its time limit (`openai-compatible` 60 seconds), each
  read through scripts/config_loader.py with a bound it refuses past. An
  adapter missing from `models.timeout_seconds` is a config error naming it,
  never left unbounded; an empty map is refused, and a refusal names each
  adapter it refuses. Every seconds key, these and
  `tests.child_timeout_seconds` and `transports.serve.shutdown_grace_seconds`,
  stops at 2073600 (24 days), which every kind of wait takes.
- **A model reply and the model CLI are bounded.** `openai-compatible` reads
  a reply body in pieces up to config/project.json `models.max_reply_bytes`
  (8 MiB) and refuses one byte more, never reading the rest. Its time limit,
  `models.timeout_seconds.openai-compatible`, is a deadline for the whole
  call: the connect, the send and every read of the reply wait only the time
  left, so a server answering a byte at a time no longer holds a call past it.
  `claude-code-headless` runs its CLI through the new
  scripts/resource_limits.py `run_bounded`, in a session of its own, and
  sends the whole session SIGKILL when it outlives
  `models.timeout_seconds.claude-code-headless` (600 seconds) or writes past
  the reply cap on either stream, raising `ChildTimedOut` or
  `ChildOutputTooLarge`, both a `RuntimeError` naming the key. The call waits
  on the CLI's own exit, then gives its pipes one 2-second drain window: a
  process the CLI left holding a pipe, or its stdin unread, costs that window
  and no more, the CLI's own status is returned rather than a timeout, and no
  pipe or pipe thread outlives the call.
- **An agent's tool child and the MCP action doer are bounded.** `_run` in
  the four agents that start tools (doc_reviewer, index_enforcer,
  practice_refactor, wiki_navigator) and `_run_doer` in mcp/action_server.py
  start their child through scripts/resource_limits.py `run_tool`, which is
  `run_bounded` under config/project.json `agents.tool_timeout_seconds`
  (15000) and `agents.tool_max_output_bytes` (64 MiB); past either the
  child's session is sent SIGKILL and the call raises `ChildTimedOut`
  or `ChildOutputTooLarge` naming the key, which `scripts/doc_review.py`,
  `scripts/refactor_practice.py` and `scripts/hooks/on_stop_doc_review.py`
  report as exit 1 rather than a traceback. The time limit stops at
  2073600 (24 days) like every seconds key, and one shorter than
  `make_targets.gate_timeout_seconds` plus twice
  `make_targets.gate_stop_grace_seconds` plus
  `agents.tool_gate_margin_seconds` (150) is a config fault (exit 14): a
  timed-out gate run waits its grace once for make's session and once more
  for make's output, the margin covers the tool child's start, the gated
  apply's `plan_edits`, writes and rollback (scripts/apply_refactor.py),
  and the gate runner's start and its two tree snapshots, and a tool
  child can be the gate runner, and a SIGKILL to it before its own stop would
  cut make's SIGTERM grace short, lose the runner's structured result and
  leave an applied edit not rolled back. A margin that puts that sum past
  2073600, the time limit's own ceiling, is a config fault
  too, the line naming the margin key and the most it can be. The
  keys are read from the tree the tool acts on, whose gate keys the gate
  runner reads: the `--root` of `scripts/doc_review.py` and
  `scripts/refactor_practice.py`, and the served root of each MCP server.
  The action and Q&A servers read both keys at start and refuse a bad value
  before they serve. No module under agents/ or mcp/ may import
  subprocess, so a new tool runner goes through the same limit
  (tests/integration/test_agent_tool_limits.py).
- **Every server stops cleanly on SIGTERM, under a memory cap.** The REST
  entry is now api/rest_fastapi/serve.py (what `make run-api` runs), the MCP
  servers start through mcp/protocol.py `run_stdio_server`, and gRPC's
  `serve` does the same: each caps its address space at config/project.json
  `transports.serve.memory_cap_mb` (4096 MB, RLIMIT_AS; null for none) and
  names a shutdown owner, scripts/resource_limits.py `shutdown_owner`, that
  takes the first SIGTERM or SIGINT, writes `<server>: stopping on <signal>`,
  lets the calls in flight finish for `transports.serve.shutdown_grace_seconds`
  (8), and exits 0; a second signal sends SIGKILL to the session of
  every `run_bounded` child still running, which a signal to the server never
  reaches, then ends the process by that signal (128 plus its number in a
  shell). An MCP server
  stops between requests. A setting any of the three refuses, such as a
  memory cap of 0, exits CONFIG (14) with one line naming the key, through
  the exit helper, before the server caps memory or serves.
- **`make verify` is red until `make secrets-install` has run once.** A fresh
  clone has no scanner record, so `make secret-scan` exits 11 naming the
  install. The README Quickstart now commits the generated project, installs
  the pre-commit hooks and runs `make secrets-install` before the first
  `make verify`. CI adds `secrets` to `KEEL_REQUIRED_EXTRAS`, so a scanner
  test that cannot run there fails instead of skipping. `make canary` runs
  `make secrets-install` in each project before its `make verify`.
  Upgrading: run `make secrets-install` once after `copier update`;
  docs/guides/generate-and-upgrade.md says why no hook reinstall is needed.
- **The secret scanner installs from a pinned release, with no Go and no
  build.** `make secrets-install` now runs `scripts/install_scanner.py`: it
  fetches the archive config/project.json `secrets.scanner.release_assets`
  pins for this platform from `secrets.scanner.release_url`, installs it under
  the per-user `secrets.scanner.install_root` only when its sha256 is the
  pinned one, copied from the vendor's checksums file, and records it; a
  second run fetches nothing. The commit hook is now a local hook, so a commit
  needs no Go toolchain, and every scan, the hook's included, runs the
  recorded program and never one on PATH. `secrets.scanner.hook_repo` and
  `scripts/scan_secrets.py --locate` are gone. The hook's id is now
  `secret-scan`, not `gitleaks`, so a `SKIP=gitleaks` in a script or CI
  setting no longer skips it: rename it to `SKIP=secret-scan`. The archive
  stays beside the program, and a rerun proves the program from it, so a
  swapped program is installed again. `secrets.scanner.rev` and
  `secrets.scanner.name` must each be one path part, and the installer
  refuses a name other than the adapted scanner's, as the scan does. A local
  file the installer cannot read or write is exit 2 naming it, not a network
  fault. A host that cannot reach the vendor repoints `secrets.scanner.release_url` at a mirror. The scanner's
  own config and ignore file, `.gitleaks.toml` and `.gitleaksignore`, join
  `agents.protected_names`, so an agent edit cannot add one. Upgrading: run
  `make secrets-install` once after `copier update`, before the next commit.
- **check_S reads which READMEs are rosters from config/project.json.** The
  new `rosters.readmes` list, not a README's `## What ships here` heading,
  switches the roster check on: a listed README without the heading and a
  headed README the list does not name are errors, so an edit that drops the
  heading fails instead of silencing the check. A project that adds its own
  roster README lists it there.
- **`apply_refactor` no longer reads a spec's gate.** `--gate` defaults to
  `verify`, and a spec that names a gate is refused (exit 2) rather than
  used, so a model reply cannot choose to skip the gate.
- **CI installs Node 24, and `make fe-install` refuses another major.**
  The workflows read the Node major and the Python from config/project.json
  `toolchain` through their `toolchain` step, where they spelled `22` and
  `3.11`; `make fe-install` runs `scripts/check_toolchain.py node` first and
  stops, before npm runs, under a Node whose major is not `toolchain.node_major`.
  copier asks `toolchain_python`, the release CI installs, after
  `backend_python` and renders it into `toolchain.python`; its validator
  refuses a release the floor does not allow, so a project generated with a
  raised floor arrives with a release that satisfies it. A project that raised
  `layers.backend.python` above `3.11` before this answers `toolchain_python`
  on its next `copier update` (under `--defaults`, with
  `--data toolchain_python=<release>`).
- **CI runs on `ubuntu-24.04`, not `ubuntu-latest`.** Every workflow pins
  the runner image, so a move of the `ubuntu-latest` label cannot change the
  machine the gate runs on; a new image is an entry in config/project.json
  `toolchain.runner_images` and a workflow edit, and
  `tests/integration/test_toolchain_gate.py` fails a `runs-on` the list does
  not name.
- **The scripts, the evals, the OpenAI-compatible adapter and the MCP
  question server read config through the loader.** `scripts/child_env.py`,
  `scripts/run_date.py`, `scripts/gate_evidence.py`,
  `scripts/exit_code_table.py`, `scripts/check_practices.py`,
  `scripts/run_make_target.py`, `evals/_config.py`, `evals/_run.py`,
  `models/openai_compatible.py` and `mcp/qa_server.py` leave
  `config_reads.allowed`, which lists ten files in keel.
- **A config fault in `gate_evidence.py`, `exit_code_table.py`,
  `check_practices.py` or `run_evals.py` exits 14, not 2.** A script or a
  wrapper that tested for 2 on a bad `evidence`, `doc_drift`, `practices` or
  `evals` value must test for 14 as well.
- **`check_practices.py` refuses a config/practices.json it cannot read.** It
  used to scan with no practices and exit 0; a byte-order mark at the start of
  either config file is now refused, as everywhere else.
- **Four settings print their default when unset.** An absent
  `child_env.login_name_schemes` (`[]`), `evidence.run_date` (`null`, the
  channel off) or `practices.profiles` (`{}`), and an unset `KEEL_MCP_MODEL`
  (`null`, the registry default), each write one `[using default]` line to
  stderr. An explicit `evidence.run_date: null` now switches the channel off
  rather than being refused, and a whitespace-only path or model name is
  refused.
- **A copier job that imports `scripts/child_env.py` also refuses over a
  conflicted config/practices.json.** `child_env.py` now reads through
  `scripts/config_loader.py`, which declares both config files in
  `PROJECT_READS`, so `scripts/jobs/conflict_guard.py` counts both among the
  job's reads.
- **Test scratch lives under `tests.scratch_root`, not the system temporary
  directory.** `tests/conftest.py` points `tempfile`, `TMPDIR`, pytest's
  basetemp and the hermetic git directory at config/project.json
  `tests.scratch_root` (`~/.cache/project_keel/tests`; `KEEL_TEST_SCRATCH`
  overrides it) before any test module is imported, and stops pytest with
  exit 4 on a root that is relative or sits under the system temporary
  directory or inside the checkout; a root that holds the checkout is
  accepted, and the checkout stays outside it. `pyproject.toml` keeps a failed test's
  directory and removes a passed one's, which needs pytest 7.3, now the `dev`
  extra's floor. `child_env.names` lists `KEEL_TEST_SCRATCH`, so a nested
  pytest keeps its caller's root. On a host whose home directory is a network
  mount, set `KEEL_TEST_SCRATCH` to local disk.
- **The unit-test rule names its mechanism.** `tests/AGENT.md` and the
  `tests/unit` row of CONVENTIONS.md §2 said a unit test touches no network,
  disk or process; they now point at `tests.isolation.tiers.unit` and the
  guard that fails a reach past it.

- Commit subjects follow one configured matcher in the history gate and the message-file CLI. Generated projects begin with `chore: generate project`.
- `make test` schedules its configured workers with `--dist worksteal`, so idle
  workers take queued tests from busy workers. The full gate allows only this
  scheduler, and the dev dependency requires pytest-xdist 3.2 or later.
- `make test-ship` runs its configured renderer modules on `tests.workers`
  pytest-xdist workers with `-n auto --dist worksteal` because the ship set
  is the heaviest part of the suite. A count of 0 runs the set in one process.
- BREAKING: keel's exit-code members for status 0 and status 1 are named `OK`
  and `FAILED`, the standard's names, in place of `SUCCESS` and `FAILURE`.
  The numbers, the meanings and the what-to-do-next texts are unchanged, and
  there is no alias for the old names. A Python script of an adopting project
  that still says `ExitCode.SUCCESS` or `ExitCode.FAILURE` raises
  `AttributeError` at that line. What a shell script that still names
  `$EXIT_SUCCESS` or `$EXIT_FAILURE` does depends on the script; each case
  here was run under bash with the old variable unset. Under `set -u` the
  shell stops the script with a message that names the variable. Without
  `set -u` the variable expands to nothing and no message names it: the
  quoted `exit "$EXIT_FAILURE"` and `exit_fail "$EXIT_FAILURE" ...` end 2,
  and the unquoted `exit $EXIT_FAILURE` ends with the status of the command
  before it, which can be 0. Search the project's own scripts for the four
  old names before running them, and replace `ExitCode.SUCCESS` with
  `ExitCode.OK`, `ExitCode.FAILURE` with `ExitCode.FAILED`,
  `$EXIT_SUCCESS` with `$EXIT_OK` and `$EXIT_FAILURE` with
  `$EXIT_FAILED`, in the `${EXIT_...}` spelling too.
- BREAKING: the agent-rules file is `AGENTS.md`, not `AGENT.md`, and every
  `CLAUDE.md` is a regular file holding exactly `@AGENTS.md` and a newline,
  never a symlink; check_I fails any other `CLAUDE.md`, a `CLAUDE.md` with no
  `AGENTS.md` beside it and an `AGENTS.md` with no `CLAUDE.md`. This breaks a
  project's own tooling that names `AGENT.md` or reads `CLAUDE.md` for rules
  or frontmatter: point it at `AGENTS.md`. `copier update` renames each
  `AGENT.md` the project left as keel rendered it, carries one the project
  edited to `AGENTS.md` and names it on stderr, only where the project had no
  entry of its own at that `AGENTS.md`, the `AGENTS.md` on disk differs from what the
  template renders there, or from the edited text, in nothing but its frontmatter
  `updated:` value (the only bytes of that `AGENTS.md` the carry removes that
  neither of the two holds are that value), and the `AGENT.md` is not
  in a directory reached through a link (otherwise it keeps the `AGENT.md` and names it with
  the `AGENTS.md` path beside it and the hand step), and replaces each `CLAUDE.md`
  symlink keel rendered with the one-line file. It leaves a directory the
  project added, such as its own `agents/<name>/`, as it was: there, rename
  `AGENT.md` to `AGENTS.md` and replace the `CLAUDE.md` symlink with the
  one-line file by hand. check_I names each `CLAUDE.md` that is still a
  symlink.
- The `claude-code-headless` model backend starts the Claude Code CLI text-only:
  no built-in tool, no user, project or local settings file, no hook, plugin,
  skill or MCP server, no permission prompt, no saved session, and an empty
  temporary working directory, so what the model may do no longer depends on the
  settings the CLI finds on the host. A project that relied on that CLI reading
  its own `.claude/` settings, tools or MCP servers during a model call loses
  that; run such work as an agent session, not through `get_model`.
- BREAKING: check_W judges every definition of `WRITE_GUARD` in every walked
  makefile. WRITE_GUARD must be defined exactly once as
  `override WRITE_GUARD = ...` (or `:=`), outside every conditional branch.
  A second definition is refused even when its value is a sound guard.
- BREAKING: a saved agent run is resumed only by the request that made it. The runtime contract takes `identity=`, the fields of the request (the root, the practice and a digest of its `config/practices.json` definition, the gate, the bound, the authorisation flags), a checkpointer records it in every snapshot, and `Runtime.run` refuses a resume, in both runtimes, as `runtimes.ResumeRefused` naming the differing field when the identity differs, when the snapshot records none or when the resume names none. Before, `models.approve_resume` checked only the model and the calls left, so a snapshot left by one practice under one gate was resumed by a request for another and ran for the old one under the new one's name; `practice_refactor`, `doc_reviewer` and `index_enforcer` now declare their fields (the index enforcer's `execute` and `fix_gaps` are judged earlier, by `models.approve_same_flags`, and refuse as `models.RunNotApproved`, not `ResumeRefused`), and the three CLIs end a refusal with exit 2. A project that calls `Runtime.run` with `resume=` passes the same `identity=` on both calls; a snapshot written before this change is refused, so remove it (`wiki/.runtime/`) to start afresh.
- `make check-openapi` and `make check-aad` no longer exit 0 when they could not run
  (FastAPI or pydantic absent, or an interpreter older than `layers.backend.python`). With
  `rest` in `transports.enabled` they fail and name the `transports.extras` extra to
  install; with it not enabled they exit `NOTHING_JUDGED` (13). The pre-commit `openapi` and
  `aad-schema` hooks on a host whose `python3` is older than the floor therefore fail
  instead of passing: run them under the project interpreter. A test of an optional
  surface skips only when its module is absent; a module that is there and fails to import
  now raises. `layers.backend.python` is a declared `KEYS` row, read through the loader.
- BREAKING: every requirement in a spec now carries three field lines, and
  `make trace` exits 2, naming the file, line, requirement and field, for one
  that lacks any of them (requirement wording follows the owner's rule: EARS
  sentence, status, rationale; the id and title are the heading, the criteria
  stay `- AC-<n>:` lines, and the test link stays `@pytest.mark.req`). Below
  each requirement heading in your `docs/specs/*.md`, add, at the left margin,
  `- EARS: <sentence>`, `- Status: <word>` and `- Rationale: <text>`. The
  sentence is one of config/project.json `traceability.ears_patterns`
  (`The <system> shall <response>`, `When <trigger>, the <system> shall
  <response>`, `While <state>, the <system> shall <response>`, `If
  <condition>, then the <system> shall <response>` or `Where <feature>, the
  <system> shall <response>`), the status is one of `traceability.statuses`
  (`proposed`, `accepted`, `implemented`, `withdrawn`), and none has a
  default. `copier update` adds the three keys to the `traceability` block (resolve
  the hunk if you edited that block) and brings the shipped
  `docs/specs/example-feature.md` if you did not edit it; a requirement of
  your own is edited by hand. docs/specs/README.md gives the grammar.
- BREAKING: a heading in a `kind: spec` document is an ATX heading only
  (`## REQ-0001 Title`), and `make trace` exits 2, naming the file and line,
  for a line of only `=` or only `-` (up to three spaces of indent) directly
  under a text line, because a renderer reads it as a heading underline or as a
  break and the gate cannot tell which. A heading written as text with `---`
  or `===` under it, and a break glued to the line above it, are both refused.
  Hand step: rewrite each underlined heading in your `docs/specs/*.md` as
  `## Title` (`#` for a `===` underline), and put a blank line before a
  `---` that is a break. A `kind` other than `spec` is not held to this. A
  missing or mistyped `traceability.statuses`, `traceability.ears_patterns` or
  `traceability.ears_modal` now exits 14 (a config fault, with the loader's
  line) instead of 2. docs/specs/README.md gives the grammar.
- check_M reads every spelling of a ruff ignore from the parsed `pyproject.toml`,
  not only the `[tool.ruff.lint.per-file-ignores]` table. A per-file ignore
  written as an inline table, a dotted key, `extend-per-file-ignores` or one of
  ruff's legacy top-level keys must now be declared in
  `rulesets.ruff.per_file_ignores` like the table form, and an `ignore` or
  `extend-ignore` code that reaches a declared `extend_select` family is an
  error unless a `# practice-ok` sits on its line. A `pyproject.toml` that does
  not parse is an error, and so is an interpreter with no TOML reader (the 3.6
  pre-commit one): run `make check` under Python 3.11 or install `tomli`. A
  project that already carries such an ignore declares it in
  `config/practices.json` or waives it on its line.
- BREAKING: check_W holds a makefile to what its reader models, and the write guard to
  one definition. A recipe after a `;` on an annotated rule line, a
  `.RECIPEPREFIX` assignment, an `include` named through a variable or wildcard
  (check_P reports it too, as an error where it was a warning) and a
  `WRITE_GUARD` definition inside an `if` block are errors naming their line.
  Any eval call, target-specific variable assignment, double-colon rule or
  target with two recipes is also an error. Pattern rules require a
  `make_targets.pattern_rule_exempt` entry keyed by `makefile:target`, with a
  nonblank `reason` and positive pinned `count`; stale counts are errors.
  Blanket `define` refusal is pending because the template uses one.
  The gate runner refuses when its makefile walk or grammar checks report any
  diagnostic, including an unread include, before starting make.
  `WRITE_GUARD` must be defined exactly once as `override WRITE_GUARD = ...` (or
  `:=`): a plain or `?=` definition can be replaced by a value on make's
  command line or under `make -e`. A project whose Makefile defines the guard
  without `override` adds the word; one that needs an `include $(VAR)` names
  the file literally.
- BREAKING: check_M refuses a `ruff.toml` or `.ruff.toml` anywhere in the tree and an
  `extend` key in `[tool.ruff]`, because ruff would apply a configuration the
  check does not judge: keep ruff's settings in `pyproject.toml`. A per-file
  ignore with no `rulesets.ruff.per_file_ignores` declaration is an error, and
  so is a declaration of the wrong type (it used to stop the run with a
  traceback). A waiver or key spelled with quotes or spaces in the TOML is read
  as the same key.
  A tracked nested `pyproject.toml` with a real `tool.ruff` table is refused too.
  TOML key paths retain their parsed components, so `["tool.ruff.lint"]` cannot
  stand in for `[tool.ruff.lint]`. A tracked Python file with a file-level
  `# ruff: noqa` comment must match the declared `rulesets.ruff.per_file_ignores`
  paths; comments are read with `tokenize`, leaving string contents alone.
- BREAKING: check_W refuses inline Makefile recipes even on unannotated rules.
  An empty recipe after the `;` stays accepted. Move each inline recipe to a
  tab-indented line and declare its effect.
  check_M accepts a file-level `# ruff: noqa: CODE[, CODE...]` only when every
  code is declared for that path in `rulesets.ruff.per_file_ignores`; bare
  suppressions and comments outside this comma-separated grammar are refused.
- BREAKING: JSON read through the configuration loader,
  project audit and no-app migration, project identity, showcase JSON files,
  practice-refactor model replies, tool reports (`tool_reports.py`), regex-child
  replies (`bounded_match.py`), refactor journals (`apply_refactor.py`), query
  corpora (`query_corpus.py`), and doc-reviewer visibility corpora and model
  replies, HTTP model responses (`models/openai_compatible.py`), MCP protocol
  input (`mcp/protocol.py`), traceability matrix schemas (`trace_requirements.py`),
  scanner records and findings (`scan_secrets.py`), launcher own-hosts and durations
  (`launch.py`), long-script durations (`long_scripts.py`), dependency manifests
  and audit reports (`audit_dependencies.py`), accountability corpora
  (`accountability_report.py`), edit specs (`apply_refactor.py`), checked corpora
  (`jobs/check_corpus.py`), index-enforcer corpora, browser-runner package metadata
  (`preflight.py`) and interpreter probe replies (`run_make_target.py`) is refused past 100 nested objects or arrays, with scalars at depth zero. The decoded value is checked iteratively;
  the refusal follows the reader's existing malformed-JSON error path on every
  supported Python version. Configuration copies and diagnostic rendering use
  the same limit for values built in code. Keep project JSON at or below this
  limit before updating.
- BREAKING: the gRPC server listens on `transports.grpc.host`, `127.0.0.1` by
  default, where `api/grpc/server.py` listened on every interface without TLS
  and had no setting. A project whose gRPC clients are on other machines or in
  other containers must set the key to `0.0.0.0` or `::`.
- Require directory label links in both documentation indexes, public-package
  imports in tests, and generated-document stamps retained from the working-tree
  output so freshness restamping and byte checks converge. See
  [agent rules](../../AGENTS.md), [Python style](../guides/python-style.md) and
  [documentation style](../guides/doc-style.md).
- Every CI job keel ships ends when a step hangs. `.github/workflows/ci.yml`
  sets `timeout-minutes: 300` and `.gitlab-ci.yml` `timeout: 5h`, the Pages
  workflow 30 minutes to build and 15 to deploy, the scheduled review 30.
  They ran to the service's own limit, six hours on GitHub. A project whose
  suite needs longer sets its own number:
  `tests/integration/test_ci_pipeline_gate.py` fails a `ci.yml` job with none,
  never one with another.
- **`make check` refuses a `created` or `updated` that is not a calendar date
  written bare as `YYYY-MM-DD`** (check A). `CONVENTIONS.md` said it did; the check
  read only that the key was there, so `created: banana` and
  `updated: 9999-99-99` passed. The error names the file, the key and the value.
  A project whose document holds a placeholder, a quoted date or a trailing
  comment there turns red until it writes the date.
- **`copier update` merges an edit into a file keel renamed**
  (`scripts/jobs/keep_edited_retired.py --carry`). An edited `AGENT.md` used
  to replace the new `AGENTS.md`, which dropped what the template had changed
  there. The project's edit and the template's change now both arrive, and a
  line both changed is left as a conflict. A new migration
  (`--list-carried`, which writes nothing) names each carried file again near
  the end of the update, and `make audit-project` calls such a file carried,
  not deleted, and lists its conflict.
- **The `langgraph` extra asks for LangGraph 0.2.54 or newer.** It allowed
  0.2.0, where a fan-out could not be imported; until 0.2.54 no paused or
  crashed run could be resumed, because LangGraph refused the graph.
- BREAKING: the REST API lets no other origin read it unless
  `transports.rest.cors_origins` lists that origin. `api/rest_fastapi/app.py`
  allowed every origin with no setting. A project on the Astro stack ships its
  dev server's two, `http://localhost:4321` and `http://127.0.0.1:4321`; any
  other ships none. A page behind the dev proxy, or served beside the API, is
  on the API's own origin and needs no entry. **Action required:** a project
  whose deployed frontend calls the API from another origin lists it, or
  writes `["*"]` for the old behaviour.
- **The documentation reviewer and the practice refactorer run one edit loop.**
  `agents/gated_edits.py` holds the baseline, propose, apply, rollback and
  resume code that `agents/doc_reviewer/` and `agents/practice_refactor/` each
  had a copy of. Both agents behave as they did, and a run saved before this
  change resumes. A reply nested past the depth limit still skips the chunk in
  the first and ends the run in the second.
- The child-environment credential check refuses an authorization header that names a scheme when its name or value is quoted, as JSON, shell and Python text write it.
- **A document's `summary:` is one sentence, with no length limit.**
  `CONVENTIONS.md` asked for at most 120 characters; no check held it and about 60
  shipped documents were longer.
- **keel no longer reads playbooks from the private vault.** `playbooks/`,
  `make sync-playbook-copies`, `make check-playbook-copies`,
  `scripts/playbook_copies.py`, `scripts/playbook_lock.py` and the
  `playbook_copies` block of `config/project.json` are removed, in keel and in a
  generated project; the public repository `JuanSync7/agent-kit` is the one source
  once it has a release (ADR K-0032). No release shipped the reader, so only a
  project generated from an unreleased commit has it. With no pin, an update
  removes it and there is nothing to do. With a pin, the update stops on a conflict
  in `config/project.json`: delete the `playbook_copies` block, then run the command
  the message prints. Your copies and `playbooks.lock.json` stay, each named on
  stderr. Then run `git rm -r playbooks`, or keep the directory by adding
  `playbooks` to `structure.extra_toplevel`; no gate skips a copy now, so the
  exit-code and import-layer gates judge it like your own code.
- **Every script says how it ended, success included (#42).** The last stderr line
  of a process that ends through `scripts/exit_codes.py` or `scripts/exit_codes.sh`
  is `<prog>: exit <code> <NAME>: <meaning>`; on a failure the meaning is the
  `<what>: <on>; <next>` text that `report` or `exit_fail` was given. An argparse
  exit and an uncaught exception end on it too. stdout is unchanged. In an
  existing project a caller that takes an empty stderr for a success, or matches a
  failure at the start of the line, must change, and a shell script's own `EXIT`
  trap must start with `exit_line "$?"` or `tests/integration/test_exit_gate.py`
  fails it.

- **The changelog lives at `docs/internals/CHANGELOG.md`** in keel and in every
  generated project (R-DOC-17). `config/project.json` `changelog.path` names it
  for check_Q, `scripts/assemble_fragments.py` and `scripts/canary.py`.
  `copier update` moves an edited root changelog with its text unchanged and
  names both paths; a project that already holds its own file there keeps both
  and is told to merge them. check_Q now also refuses a `CHANGELOG.md` at the
  repository root and an entry above the preamble. See
  [Generate and upgrade](../guides/generate-and-upgrade.md#your-changelog-moves-to-docsinternals).

- **The Markdown reader is a module of its own, `scripts/markdown_reader.py`.**
  Fences, HTML blocks, paragraphs, code spans, headings, anchors, numbered
  sections and link targets left `scripts/check_structure.py`, which imports them
  and hands on every old name, so a project check or script that reads one from
  `check_structure` needs no change. `scripts/jobs/review_docs.py` reads prose
  through the module too, in place of its own copy. No finding changes. A script
  that replaces such a name on `check_structure` to change how the reader itself
  works must replace it on `markdown_reader`. A project that copies
  `check_structure.py` alone to run it elsewhere copies the new file too. If you
  edited the Markdown part of `check_structure.py`, the update leaves a conflict
  there: take keel's side and make your edit in `markdown_reader.py`.
- `check_C` reads every `__init__.py` under the code roots outside `src/` too (`tests`, `api`, `models`, `mcp`, `agents`, `demo`, `scripts`, `runtimes`, `evals`) and warns when one breaks the `__all__` rule. The exit status is unchanged. There an `__init__.py` that is empty or holds only a docstring is not judged, and none is required; under `src/` both stay errors. Fix a warning by writing `__all__` once as one literal list of the names the module binds.
- **`import backend.showcase` works with only `src/` on the path.** The showcase
  imported `scripts/config_loader.py` and `scripts/corpus_level.py`, which no
  installed project has. Its callers now pass them in, and nothing keel ships under
  `src/` imports from `scripts/`. `make run-api`, `make site-data` and
  `make site-static` behave as before, refusals and exit codes included. **If your
  own code calls `load_showcase(...)` or `Showcase(...)`**, the old call raises a
  `TypeError` that says what to add: `config=config_loader, levels=corpus_level`,
  both from `from scripts import config_loader, corpus_level`. Your own code under
  `src/` may still import a shared script; no gate changed for it (issue #84).
- **Corpus search reads the whole docstring of a module.** `scripts/query_corpus.py`
  searched a module's title, tags, summary and first 400 characters, so moving a long
  `summary:` line into the docstring made the module harder to find. A module node now
  carries `body`, its docstring below the header, which search counts below the title
  and summary and does not print. Words that only ask (`where`, `how`, `is`) no longer
  count, equal scores put the shorter description first, and a file under `tests/`
  scores half unless the question asks for tests. **Run `make site-data` once after
  updating**: until then search uses the old excerpt, and `make check-corpus` names
  the stale corpus if you have one (issue #87).
- **The tests of keel's own tools stay in the template.** A generated project no
  longer receives the tests that prove keel's scripts, its test helpers, and the
  recipes and jobs it ships: `tests/unit/scripts/`, keel's `tests/unit/test_*.py`
  and about 40 modules of `tests/integration/`, with the helpers only they use. keel's
  suite runs them as before. Every test that judges a file you write still arrives.
  A minimal project drops from 669 files to 497 and from about 243,000 lines to
  150,000. The integration modules that left were most of the time `make verify`
  spent in tests: run one file at a time in a minimal project on a busy machine
  they took more than 20 minutes. **Your next `copier update` removes each of these
  tests you never changed**, keeps and names one you did change, and leaves your own
  tests in those directories alone. A changed one it kept gets no more updates and may
  need its row in `pattern_allowlist.allowed` put back, or a helper that left. If you
  edit a tool keel ships, `docs/guides/generate-and-upgrade.md` shows how to copy its
  test from the version you run. Tests that did judge your files moved: the spend cap
  check is in `tests/integration/test_agent_spend_cap_gate.py` (**if you added a row to
  `tests/unit/scripts/test_agent_spend_cap.py`, add it to that file**), the transport
  requirements check in `test_transport_requirements_gate.py`, the check of the goals
  your documents list for `make verify` in `test_makefile_docs_gate.py`, and the check
  that pytest agrees which test names a requirement in `test_requirement_trace_gate.py`.
  Cases you added to `tests/integration/test_idempotence.py` stay there; keel's own left
  that file. A `rerun_proof:` or `enforced_by` may name a test that
  stayed behind as `template-test:<path>`, which a project resolves on the
  `_commit` in `.copier-answers.yml`; one of yours that names a removed test with
  `test:` fails `make check`, which names it (issue #74, ADR-K-0033).
- **The comments in `config/project.json` are one line each.** 45 long `_comment`
  values are one sentence and a pointer to `docs/reference/settings.md`, which
  holds what they said: 74 of its rows gained text. The file is 90,000 characters in keel,
  from 146,000, and 52,000 in a default project, from 107,000. No value changes.
  **On update**, a project that changed no comment merges cleanly. An edited
  comment conflicts once. From v0.3.0 a setting on the line straight after a
  comment can conflict too, as it did before this change. The upgrade guide says how to
  resolve each (issue #87).
- **A project's effect proof runs only the make targets it changed.**
  `tests/integration/test_make_target_effects.py` ran every `[local]` target in every
  project, targets keel had already run. It now runs a target you added, one whose rule
  or whose programs you changed, and nine whose effect a config file decides.
  `config/shipped-targets.json` holds what keel shipped, and copier writes it when it
  generates or updates a project: **commit the new file after your next
  `copier update`**. With no usable record every target runs, so removing it is how to
  prove them all. `docs/guides/deterministic-checks.md` lists what is and is not seen.
  In a minimal project the test took 138 s and now takes 14 s
  (issue #74, ADR-K-0034).
- **A project's gates arrive without the cases that prove them.** Fifteen gate
  tests are split: `test_<name>.py` judges the project's files and ships, and
  `test_<name>_proof.py` plants the faults and stays in the template. A minimal
  project loses about 11,300 lines and no gate. **On update**, a project that changed
  none of the moved cases merges cleanly. A changed one, or a test added at the end
  of such a file, is one conflict whose new side is empty (issue #74, ADR K-0033).
- **Three gates that ship to every project do less repeated work.**
  `tests/integration/test_config_reads_gate.py` parses a module many files import once,
  `tests/integration/test_conflict_entry_points.py` copies the tree again only after an
  entry point wrote in its copy, and `tests/integration/test_empty_selection.py` finds
  the scripts its scratch projects need once and starts two pytest runs once instead of
  once per case. Each still judges what it judged (issue #74).
- **A project's gate tests no longer carry tests only the template can run.** Thirteen
  tests that read `copier.yml` or a `.jinja` twin skipped in every project. They are
  in `test_<name>_proof.py` with the checker code only they use, so a minimal project
  loses about 1,170 more lines. **On update**, an edit to one of them conflicts as the
  upgrade guide says (issue #74, ADR-K-0033).
- **A module's `summary:` is one or two plain sentences, at most 300 characters.** Every
  Python module outside `tests/` was rewritten to that. The other facts moved into
  paragraphs below the header, where `scripts/query_corpus.py` still finds them. `check_O`
  refuses a longer summary in the template. **On update**, `make check` in a generated
  project warns for each of its own modules over the limit and never fails for it. A
  project that edited the docstring of a shipped module may get a conflict there.
- **`make verify` and `make check` take less time.** On a 4-core machine the
  whole test suite of a freshly generated minimal project takes 80 to 90 s
  instead of 114 to 129 s, and its `make check` 4.5 s instead of 6.4 s. The
  structure gate, the corpus build and the tree-wide gate tests read each
  syntax tree once instead of once per question; every test case still runs.
  `make verify` does not yet finish in a minute there. (issue #74)
- **`make verify` runs the test suite beside its other goals.** On a 4-core
  machine it took about 103 s instead of 125 s in a freshly generated minimal
  project (the median of three readings each way). `preflight` still runs first
  and alone. The goals keep their own output, one after another, and `test` is
  now the last of them, in the output and in `.evidence/verify.json`. A failing
  goal ends the test run at once. The record and the exit code are those of the
  same goals run in turn. `make verify GATE_ALONGSIDE=` runs them that way.
  Ctrl-C, SIGTERM and SIGHUP now end every process of a running goal, and a goal
  of `make verify` no longer reads the terminal. (issue #74)
- **Two more gates arrive without the cases that prove them.**
  `test_config_reads_gate.py` and `test_test_package_imports.py` still judge a
  project's files. Their planted faults moved to `test_<name>_proof.py`, which stays
  in the template, so a minimal project loses about 1,020 lines and no gate.
  **On update**, a project that changed none of the moved cases merges cleanly; the
  upgrade guide says what an edited one does (issue #74, ADR-K-0033).
- **Keel's own CI runs its test suite on five machines at once.**
  `.github/workflows/suite-shards.yml` deals the suite out with
  `tests/suite_shards.py`, and its last job, `suite`, fails unless the shares
  together finished every collected case exactly once. On one machine the suite
  took 61 and 102 minutes for the same commit. A push whose branch has an open
  pull request no longer runs the suite a second time. A generated project gets
  neither file and runs `make test` in `ci.yml` as before; that step now carries
  an `if:` that holds only where `suite-shards.yml` is absent.
- **A commit's two slowest Python checks do less work, with the same findings.**
  `scripts/check_structure.py` lists a module's nodes without contexts and
  operators, asks for a node by its class, resolves a name only when an import
  binds it, reads a section citation from its own line, and reads each recipe
  once. `scripts/config_loader.py` names the paths of a config file only when the
  file holds a non-finite number, and `scripts/jobs/review_docs.py` builds two
  child environments for one git read, not three.
- **A test that may be skipped is no longer proof of a requirement.** `make trace`
  counts a `@pytest.mark.req` test only when nothing visible in its source may
  skip it: not a condition, an `importorskip`, a `pytest.skip()` in its body, a
  helper or a fixture, and not an `xfail`, whose test may fail while the suite
  stays green. The `tests/optional_deps.py` guard of an enabled transport's
  extra never skips, so tests behind it count. A fixture is found as pytest finds
  it, by its `name=` in the class, the file and the nearest `conftest.py`, and a
  seeded sample of generated tests holds the reader to a real pytest run. It reads
  no run's record, so every machine gives one answer. `attached_markers` and
  `collection_rule`, which only keel's tests called, left `scripts/pytest_markers.py`:
  use `marked_tests` and `full_rule`. A
  requirement that only such a test names is `uncovered`, and the message gives
  the test, the line of the skip and what to do. In an existing project
  `make gate-baseline` records each one after the update; it warns until
  `expiring_tier.expires` and then fails.
- **A changed source rebuilds the files made from it, and nothing asks you to run a
  build command.** `scripts/refresh.py` runs before every gate that judges a derived
  file and in the commit hook `derived-files`, which replaces the hooks `aad-schema`
  and `openapi`. It names each committed file it rebuilt; the hook then stops the
  commit once, for you to add them. With `CI` or `RALPH` set a committed file is only
  checked. Your own derived files go in `config/project.json` `derived_files`; a stale
  one fails the gate. A rebuild that would drop text a person or a model wrote, that
  fails, that runs past `make_targets.refresh_timeout_seconds` or that you stop puts
  every file back and says which. After a killed run your hand edit may no longer be in
  the file, and the gate still passes: copy it back from the path the next run prints.
  Keel's builders pass what they read as `expected=` to `scripts/atomic_write.py`, which
  fails if the file changed since; a builder of yours that writes back a file it read must
  too. While a merge is in progress, a document the other side wrote keeps its `updated:` date
  (`docs/adr/keel/K-0035-a-changed-source-rebuilds-its-derived-files.md`).
  If a script of yours sets `SKIP=openapi` or `SKIP=aad-schema`, name
  `derived-files`.
- **A generated project is lighter: the tests of the agents keel ships stay in the
  template.** `tests/unit/agents/`, four modules that drive `doc_reviewer`,
  `practice_refactor` and `index_enforcer`, and the live eval run against a stub model
  server prove keel's own tools, so keel's suite runs them and a project does not
  (ADR-K-0033). Five gates arrive without the cases that prove them: the effect labels
  of make targets, document freshness, the pip cache, transport imports and agent tool
  limits. Each still judges your files. A minimal project drops from 500 files and
  about 140,900 lines to 485 files and about 133,200. **Your next `copier update`
  removes each of these tests you never changed**, keeps and names one you did change,
  and leaves your own tests alone. If you edit one of these agents, the upgrade guide
  shows how to copy its test from the version you run.
- REST `POST /things` refuses a `value` outside 32 bits with 422, the range the gRPC message
  carries; it was accepted, and gRPC and a JavaScript client could not carry it.
- **A test that may be skipped no longer proves an endpoint or a second run.** The endpoint gate
  (`tests/integration/test_e2e_coverage.py`) and `tests/integration/test_idempotence.py` hold
  their tests to the rule `make trace` uses. If one of yours names an endpoint or `@covers` a
  writer and has a `skipif`, an `importorskip` or an `xfail`, let it always run, or give the
  endpoint an `e2e.exempt` reason. The helper `_require` is gone: delete its call from your cases.
- The generated GitLab job is `interruptible`, so a newer pipeline on the same ref cancels the
  running one, as the GitHub workflow already does.
- **`make help` in a generated project lists what a project can run.** `new`,
  `audit-project`, `canary`, `test-ship` and `test-fast` need the template checkout and
  end with a refusal in a project. One closing line names them; in the template they
  are listed as before.
- **The child-process analysis of check_X is a module of its own, `scripts/spawn_flow.py`.**
  `scripts/check_structure.py` still finds and parses the files and reports, and
  no finding changes. It hands on the names it uses itself, `nodes` among them; a
  project script that reads another name of that analysis imports it from
  `spawn_flow`. A project that copies `check_structure.py` alone to run it
  elsewhere copies the new file too. If you edited the analysis that moved,
  the update leaves a conflict in `check_structure.py`: take keel's side and make
  your edit in `spawn_flow.py`. An edit to a function `check_structure.py` still
  defines stays there.
- **The default shutdown grace is 8 seconds.** With 10, a plain `docker stop`, which
  kills after 10, killed a REST server that still held an async or a streaming request.
  `copier update` brings the 8 into config/project.json
  `transports.serve.shutdown_grace_seconds` when you never edited that line, and asks you
  to resolve a conflict when you did. To keep 10, write it back, and stop the server with
  more time than that: `docker stop -t 15`.
- BREAKING: the gRPC server refuses calls past `transports.grpc.maximum_concurrent_rpcs` instead of queuing them without end. Left out, the limit is 32 or the worker count if that is higher; a set value below the worker count is refused. **Action:** if your project sets `transports.grpc.workers` above 32, set `maximum_concurrent_rpcs` to at least that value when you update, or leave the key out. The key was `transports.grpc.max_concurrent_calls`, with a default of 64, on the main branch between releases (no release had it). The old name is not read: a file that still sets it makes the server refuse to start with a line that names both keys. **Action:** rename it, or delete it to take the default.
- A generated project no longer receives the tests that only prove keel's own tools: the planted-fault cases of its gates, the end-to-end runs of the doc reviewer, the practice refactorer and the agent resume and stop paths, and, without the `edge_nginx` transport, the nginx edge test; the gates that judge your files still ship.
- A finding no baseline records says to fix it first, and only then that code which existed before the rule may be recorded with `make gate-baseline` until the expiry date.
- `config/project.json` gives each REST and gRPC server setting a line of its own, so a project that changed only a port takes the next update's new setting with no conflict. A project that changed either server before this update resolves one conflict there: take the `after updating` side and write its own value back.
- A commit prints no warning about keel's own `changed_tests.py` and `shell_gate.py`: each says that the write is in the child process it starts, a sentence that ends check_V's *unverified* warning for a module of yours too, if it visibly starts one. The README gives the Node version as a number.
- `make verify` runs 58 fewer tests in a project, counted against commit 3248f6cb: 35 cases of the eval run, 21 of the model-call deadline and 2 of the empty-selection guard, which prove keel's own tools on made-up input, stay in the template (ADR K-0033). Each test that judges your files still arrives. An update removes `tests/integration/test_model_call_deadline.py` if you never changed it, and keeps and names it if you did; the cases leave the other files unless you changed one, which is a conflict to resolve. Your suite no longer proves that these tools work on your machine or Python, or after you edit one; "Tests of keel's own tools" in `docs/guides/generate-and-upgrade.md` shows how to copy a test.
- **Three of keel's own rules no longer stop a project's own code.** In a generated
  project a file under `src/` may use `re`; its entry block ends with
  `sys.exit(main())`, which works from a checkout and installed; and a new
  `src/<package>` needs no `import_layers.order` entry, because it counts as the
  `src/backend` layer. Outside `src/`, a use of `re` prints the
  `pattern_allowlist.allowed` entry that allows it. What a baseline records and is
  still a finding keeps warning after the update. An entry for something these rules
  now allow under `src/` matches no finding any more; `make gate-baseline` drops it.
- **What a project adds owes no row in keel's reference tables.** Your own make target,
  workflow, script or flag, or a variable your own code reads, needs no row in `docs/reference/settings.md` or
  `features.md`, and a setting filled in the shape its row documents passes. A key no
  row covers and a row that is false still fail. Your README's headings and layout tree
  are yours, and `data/` in `.gitignore` is accepted.
- **The first change needs one page.** `CONTRIBUTING.md` opens with what a new
  package needs: the module docstring, `__all__` and the commit subject, ready
  to paste. The README sends a first reader there, and
  `CONVENTIONS.md` is the reference. A generated README asks for your product
  in its first line. `make new-test` creates the test before the module exists;
  the package directory must exist.
- **A project can choose when its CI starts.** `config/project.json`
  `ci_pipeline.github_on` holds the events of `ci.yml`'s `on:`; change both. The default is
  still every push and every pull request. The settings reference shows the form that runs a
  push to a branch with an open pull request once, and its two costs.
- **"Adopting keel" is a procedure.** The generate guide lists what to move into
  keel's copy of each file both repositories have, names
  `commit_subject.adoption_boundary` for the subjects of older commits, and works
  in a second clone, so your own folder is untouched until you merge.
- **A function with a complexity over 25 fails lint.** Ruff `C901` runs with
  `max-complexity = 25`. A project whose own function is over it sees that error
  after an update: split the function, or put `# noqa: C901` on its `def` line until
  it is split. Keel's own 34 such functions carry it, and a test keeps that list
  from growing.
- **The Makefile reader of the structure check is a module of its own, `scripts/makefile_reader.py`.**
  `scripts/check_structure.py` still finds the makefiles, judges their targets and
  reports, and no finding changes. It hands on the names it uses itself,
  `make_target_rules` and `MakeRule` among them; a project script that reads another
  name of that reader imports it from `makefile_reader`, and one that replaces a
  function of it while it runs replaces it there. A project that copies
  `check_structure.py` alone to run it elsewhere copies the new file too. If you
  edited the reader that moved, the update leaves a conflict in
  `check_structure.py`: take keel's side and make your edit in
  `makefile_reader.py`. An edit to a function `check_structure.py` still defines
  stays there.
- **The late-import waiver is given once per root.** Ruff `E402` is ignored for
  `tests/`, `scripts/`, `mcp/` and `demo/` in `pyproject.toml`, with the reason, and
  1,305 `# noqa: E402` comments are gone. After an update, `make lint` calls such a
  comment in a project's own file unused (`RUF100`);
  `.venv/bin/ruff check --fix --fixable RUF100 .` removes them and
  keeps every waiver still in use.
- **The test suite uses every CPU the run may use.** config/project.json
  `tests.workers` now takes `"auto"`, which a new project ships with in place of `4`:
  one pytest-xdist worker for each CPU, counted from the affinity and a container's
  CPU quota. pytest prints the source in its `workers:` header line. A number still
  wins, and 0 still means one process. On `copier update` a project that never edited
  the line receives `"auto"`; one that set its own number keeps it in a conflict on
  that one line, and the update stops with exit 1 until you resolve it. `child_env.names`
  gains `PYTEST_XDIST_WORKER_COUNT`, so a name you added beside it in that list can
  conflict the same way. On a machine you share, set a number.
- `agents.triage.triage()` returns a frozen `Triage` with `text` and `dry_run`
  instead of a bare `str`, so a caller can tell a dry run's prompt from a model's
  answer. Code of yours that uses the returned string reads `.text`; in a dry
  run that is the prompt alone, without the `[dry-run]` line, which
  `scripts/hooks/on_stop_triage.py` still prints. The prompt moved to
  `agents/triage/prompt.md`, and the words sent to a model are the same.
- **A first commit needs one short section read, not 20,000 words.** `README.md` sends a
  person to `CONTRIBUTING.md` "Your first change": a test, a module, a commit subject and
  `make verify`, with files to copy. The root `AGENTS.md` falls from 2,314 words to about
  900: it keeps the rules only review holds, says to read no other document before a first
  change, and names the page for each later kind of work. What it dropped is on those
  pages. `tests/AGENTS.md` is shorter the same way. **If you added rules to either
  file**, `copier update` conflicts there: take the template's side, below `=======`, then
  add your own rules again under it. Keeping your side leaves the old rules beside the new
  ones. The upgrade guide gives the commands.
- **`make new-test` names the test of `_json.py` `test_json.py`,** as the shipped tests do.
  It wrote `test__json.py`.
- **Python 3.14 is the release keel's own CI runs on.** `toolchain.python` is 3.14 in
  keel, so the gates, the whole suite, the LangGraph tests, the site, the canary and
  keel's own container image use it. Each pull request also runs the whole suite on
  3.11 (`toolchain.python_second`, which an unreleased template named `python_next`),
  and the weekly run keeps the unit tests and the gates' proofs on 3.10, the oldest
  Python keel supports. Keel's `make typecheck` judges for 3.10 on every release. A
  generated project does not change: the `toolchain_python` question still offers
  3.11, and an update keeps the recorded answer. If your `config/project.json` has
  `toolchain.python_next`, delete the key, or rename it when your own workflow reads
  it.
- **The steps to add a key to `config/project.json` are in one place,** CONVENTIONS §8. The
  settings reference said a project owes no row for a setting it adds; that holds for a
  flag or a variable your own code reads. A key, or a variable with a `KEYS` row in
  `scripts/config_loader.py`, needs one, and such a variable its name in `.env.example`.
### Fixed
- **Copier refuses free-text answers that would break generated files
  (KEEL-ANSWERS-1).** `project_name` allows ASCII letters, digits, spaces,
  underscores and hyphens with a letter or digit at each end. `backend_python`
  refuses unsupported clauses and control whitespace at its question; the
  toolchain validator preserves spaces inside versions so an invalid clause
  such as `>=3 .10` is refused by name. Supported spaces around clauses and
  between an operator and version remain valid.
- **Foreign-waiter tests release make from the first poll sleep.** This
  class fix holds make's exit on a bounded `go` wait in every case that needs
  the runner's first sleep to reap it elsewhere, so a loaded host cannot
  bypass the waiter and fail a generated project's own suite
  (KEEL-REAPRACE-1).
- **Background-job tests wait for their child's startup signal.** This
  class fix holds make on a bounded `started` wait, written by each
  short-lived background job as its first statement, before make exits or
  releases the job, so a slow interpreter start cannot turn a generated
  project's own suite red (KEEL-REAPRACE-2).
- **An entry block cannot hide a dropped result behind `finish`.**
  `tests/integration/test_exit_gate.py` judges discarded module-function
  results even beside a `finish` call, including, in a module that binds the
  helper, assignment of the result of a status-returning function to a name
  `finish` is never handed (plain, annotated, unpacked or chained). The gate
  reads names without their order or scope, so a result copied to a second
  name before `finish` is a drop; the entry line is `finish(main())`.
  Binding an ordinary value counts as use.
  `scripts/exit_code_table.py` retains a status-returning function's codes
  without treating its discarded result as handed to `finish`. The drop
  finding keeps its baseline text and does not repeat the hands-nothing finding
  for `main`.
  Backlog: KEEL-EXITDROP-1 (class fix).
- **Read-only gates compare tree identity and listed state.**
  `scripts/git_tree.py` snapshots HEAD's commit and branch, the index entries
  of paths `git status` lists, their status, working content and mode, and
  nested repository identity. Its `changed_paths` helper excludes identity
  keys so clean committed trees record `dirty: false`. Its `snapshot_changes`
  helper gives the gate runner readable labels for identity changes alongside
  changed paths. A `tree_digest` recorded before this change does not match
  one computed after it. Backlog: KEEL-SNAPSHOT-ID-1 (class fix).
- **`make check` refuses a manifest the config loader refuses.**
  `scripts/check_structure.py` parsed config/project.json and
  config/practices.json with `json.loads`, so a key written twice passed with
  the last value winning, and a merge-conflict hunk at line 1 broke every check
  into dozens of findings. It now reads both through `config_loader.read`: one
  finding per loader line names the file and the fault (the key, the hunk's
  line, the bad bytes, the top level or an I/O failure), and `make check` exits
  1. Only the loader decides absence: a directory or a failed read is a
  refusal, cached separately from an absent file. Dependent checks skip
  conclusions they cannot judge; independent checks still run. `scripts/run_app.py` reads the
  manifest the same way and ends a refused or missing one with exactly one
  stderr line naming config/project.json, no traceback and empty stdout:
  exit 2 for a conflict hunk, which the user resolves, and exit 14 for any
  other refusal. `config_loader.is_conflict` is the one test of which. The two
  rows in `config_reads.allowed` that excused those reads are gone; its ten
  remaining entries agree with the gate ceiling and settings reference. Backlog:
  KEEL-JSONDUP-1.
- **CLI manifest refusals name one repair and stop consistently.** The other
  manifest readers use `config_loader.is_conflict`: a hunk exits 2 so the
  user can finish the update; other refusals exit CONFIG (14), with one
  stderr line naming config/project.json. Discovery tests cover both paths
  across the entry points, including later reads with a supplied date, copier
  entry guards, llms.txt and API/MCP startup. An unreadable manifest at a job
  guard is CONFIG too, decided without importing the loader, which may be the
  conflicted module; a hunk in the job's imports still exits 2 first. A
  declared read that is a link to nothing is absent, as it is to the loader.
  Discovery follows reads independently of handlers;
  every listed reader pins its absent-manifest exit and message to the earlier
  behavior, including the make runner's exit 2.
  The two Stop hooks keep exit 14 for a hunk unless run with `--execute`.
  Imported readers raise, launcher template errors require their own remedy,
  and an evidence schema that is not UTF-8 is CONFIG. Four retired direct-read
  exceptions leave the manifest and its template twin. Extends KEEL-JSONDUP-1.
- **A broken tool no longer reads as a clean documentation review.** The doc
  reviewer read review_docs output that did not parse as zero findings, and a
  baseline or apply report that did not parse as a red gate or a declined
  chunk. Each report now goes through one reader that raises
  `agents.doc_reviewer.ToolReportUnreadable`, naming the tool and the root;
  `scripts/doc_review.py` and an executing `scripts/hooks/on_stop_doc_review.py`
  end at exit 1 through the exit helper.
- **The MCP stdio loop answers a line that is not JSON.** It dropped the line
  and left the client waiting; it now answers JSON-RPC's parse error, -32700,
  with a null id.
- **`scripts/jobs/review_docs.py` skips a roster file with no roster heading
  by testing for it.** It caught the `ValueError` of a failed lookup and
  dropped it.
- **A fixture's copy of a script carries every module the script imports.**
  Ten integration fixtures copied a hand-kept list of scripts into a scratch
  project, so `scripts/check_structure.py` importing the new
  `scripts/corpus_level.py` stopped 96 of their tests with
  `ModuleNotFoundError`. They now copy through
  `tests/script_copy.py` `copy_with_imports`, which adds each project module a
  listed file imports, followed to its end.
- **A document's list of `make verify` goals is read in every form.** The
  drift test in `tests/integration/test_gate_evidence_record.py` read only a
  `+`-joined list after `make verify (` or `make verify #`, so a comma list in
  a table row or a sentence went stale unseen. It now reads a `+`, comma,
  `and` or `or` list of make targets in a code line, table row, list item or
  paragraph that names verify, and fails one that is not exactly the
  Makefile's goals, in order, when it follows `make verify (` or
  `make verify #` (at any length, any word an item) or names most of
  verify's goals elsewhere (a backticked word an item whether or not a target
  has its name). An accepted, superseded or deprecated ADR is not read; a
  proposed one is. docs/internals/make-next-steps.md no longer spells the goals
  its counts predate.
- **The evidence writer's roster row names every `make verify` goal.** The
  `gate_evidence.py` row of scripts/README.md and its template twin quoted
  verify's recipe line without `secret-scan` and `test-sh`. Both rows now
  quote the Makefile's line, and `tests/integration/test_gate_evidence_record.py`
  fails a row that does not carry that line word for word and any other
  quote of the recipe line that differs from it.
- **Each script that says it is 3.6-safe is held to it.** The old-interpreter
  test read only the pre-commit hooks, the bottom import layer and what they
  import, so `scripts/jobs/keep_edited_retired.py` called `str.removesuffix`,
  which needs Python 3.9, under a header that says 3.6. `copier update` runs
  that job on Python 3.10 or newer and never met it; a run by hand on an older
  `python3` did. `tests/integration/test_gate_scope.py` now also reads every
  script whose own text makes the claim.
- **The exit-code docs say what make leaves of a code.** GNU make exits 2 for
  every failing recipe, so codes 10 to 14 reach a caller by number only when it
  runs the script itself. `scripts/exit_codes.py`,
  `docs/guides/limits-and-troubleshooting.md` and
  `docs/guides/generate-and-upgrade.md` now say so and name make's error line
  for the failed recipe, `Error <N>`, as the one place the number survives:
  under `make verify` that is the goal's own make line, before the outer
  make's `Error 2`. `tests/integration/test_exit_codes_through_make.py` runs
  every member through real make and through keel's real verify driver.
- **The record of shipped make targets no longer looks like a leaked key.**
  `scripts/jobs/record_shipped_targets.py` wrote sixteen unbroken hex digits
  beside each target's name, and beside `secret-scan` the secret scanner can
  report them as an API key, which turns a generated project's CI red. A digest
  is now four groups of four. The next `copier update` rewrites the record. A
  project that has already committed a reported one excuses it once in
  `secrets.scanner.exclusions`, because `make secret-scan` reads history.
- **A bounded child ends with whatever stops its caller.**
  `scripts/run_make_target.py` now runs make on `scripts/resource_limits.py`'s
  child supervisor, the one `run_bounded` uses, so its zombie, ignored-SIGCHLD
  and held-pipe handling is written once. A SIGKILL to the caller ends the
  child's session through a watcher process; a SIGTERM to a plain CLI ends the
  child before the CLI; a REST or gRPC server stopped by one signal ends the
  bounded children still running once it returns, rather than waiting out
  their limit. `run_bounded` now ends what its child left in its session and
  names each process by pid and program in a log warning, and names, without
  signalling, a process outside the session still holding its output.
- **A model call's time limit covers name resolution.** `openai-compatible`
  resolves a host name within the time left, refusing a lookup that does not
  finish as ModelUnavailable naming the host, and gives each address of a
  name only the time left.
- **The test isolation guard lets a test open a `file:` URI database in its own
  folder.** `tests/isolation_guard.py` also judged the URI as a literal file name
  in the working directory and refused it, which is how coverage 7.18 names its
  data file. It now judges the literal name only where the folder it names exists,
  because sqlite creates no folder and could not open it otherwise.
- **The spend-cap scan sees a module loaded through importlib.**
  `tests/unit/scripts/test_agent_spend_cap.py` names a module
  `importlib.import_module`, `__import__`, `runpy` or a file-path loader
  reaches by a name or path spelled whole in literals, with every directory on
  the path, and counts a load it cannot read as reaching an agent package
  unless a reasoned row excuses the file. A literal prefix beside a name it
  cannot read, a loader renamed, assigned or passed as a value, and a loader
  fetched by getattr each count as a load it cannot read.
- **An owner outside the grammar is a finding in every document.** check_F
  refused a quoted or commented owner only on `kind: tool` and `kind: agent`
  documents, so a `README.md` or guide whose frontmatter said `owner: "alice"`
  went into the corpus as no owner and no gate said why. Any governed document
  or `README.md` whose owner is outside CONVENTIONS §12's grammar is now an
  error naming it and the grammar. A wiki node whose corpus row names no
  `owner_source` now reads as unknown, `null` in the API, "source unknown" on
  the owner chip and `None` in a wiki navigator citation, rather than `none`,
  which claimed nothing owns it, and `scripts/accountability_report.py` counts
  and lists such nodes on their own line instead of counting them as owned;
  a row that lacks a field the report shows is listed with that field
  missing, and the report still exits 0. A corpus that is not JSON or has no
  `nodes` list, a `{"nodes": null}` included, is refused with exit 2 and one
  line naming the file, rather than a traceback or a count over nothing, and
  `unowned`, `unknown` and `defaulted` raise ValueError on such a corpus when
  another module calls them, rather than return an empty list.
  A package `README.md` that cannot be read stops a module's owner walk, so
  the module and its symbols have an unknown owner (`owner` and
  `owner_source` null) rather than the owner above it or the default: the
  unreadable `README.md` may name the real one.
- **A child README can no longer hide a confidential parent.** The corpus
  ended a module's visibility walk at the nearest `README.md` with an owner or
  a visibility, so an owned child `README.md` that stated none gave its
  modules `internal` under a `confidential` parent. `scripts/jobs/build_corpus.py`
  now gives every doc, section, module and symbol the most restrictive
  visibility stated on its chain (its own and every `README.md` up to the
  root), in `scripts/check_structure.py` `VISIBILITY_ORDER`, and `internal`
  only when the chain states none; a document now takes the `README.md`s above
  it too. A file reached through a symlink also takes the chain of the file it
  really is, and a `README.md` that cannot be read, a dangling or looping link
  or a link to a directory included, passes on a value
  check_corpus refuses rather than nothing, so it blocks every node below it. check_A fails a governed document
  that states a less restrictive visibility than a `README.md` above it, naming
  that `README.md`; it judges a file reached by a link and by its target once,
  at the path build_corpus keeps for it (the first in a sorted walk,
  `scripts/check_structure.py` `kept_markdown`), against the `README.md` chain
  build_corpus ranks the node by, so neither a stricter link directory nor a
  stricter target directory can hide the contradiction or name the wrong level.
  That chain (`served_chain`) is the chain of every path the walk reaches one
  real file by, a link, several links or a chain of links, and of the file it
  really is, so a file is served at the strictest of them and renaming a
  directory can no longer publish it; a module reached by several paths is a
  node at each, every one at that level. check_A also reads the level of a
  `README.md` in a directory its walk skips, such as `build/`, when a linked
  file's chain reaches it, through the one reader build_corpus ranks a node by
  (`scripts/check_structure.py` `read_readme`), so a BOM-saved `README.md`
  there is read at its stated level, and one that cannot be read (a dangling
  or looping link, a directory, a mode-000 file) or that states a value such
  as `secret` is a check_A error naming it, where check_A said nothing before.
  This fixes the level the corpus records and changes no reader of it: the
  wiki navigator, and the MCP Q&A server through it, drop `confidential` and
  `restricted` nodes as they did before. Filtering the showcase API, its
  `/llms-full.txt` and the static site export by that level is KEEL-VIS-2's,
  a follow-up this entry does not build.
- **A nullable key with a bound puts null first in its refusal.** A refused
  `transports.serve.memory_cap_mb` or `tests.memory_scratch_root` now reads
  "accepted: null, or an integer with a value >= 1", where it read as if null
  had to be 1 or more. The settings rows for `transports.grpc.port` and
  `transports.grpc.workers` say they ship always, as the generated config does.
- **A refused model or runtime setting stops a doer as CONFIG, not a
  traceback.** A setting read once the agent starts (`models.timeout_seconds`,
  `models.max_reply_bytes`, `runtimes.max_steps`) that `scripts/config_loader.py`
  refuses now ends `scripts/doc_review.py`, `scripts/refactor_practice.py` and
  both stop hooks with exit 14 and the loader's line naming the key, in a dry
  run and with `--execute`. A live `scripts/run_evals.py` run stops at such a
  setting with exit 14 and a refused report naming the key, instead of a
  traceback or every case scored as an error.
  `tests/unit/scripts/test_agent_spend_cap.py` fails an entry point that builds
  a model or runtime and no test holds to this.
- **A written null is never an owner.** check_F read `owner: null` in a
  `kind: tool` or `agent` document as an owner called `null`, while `owner: ~`,
  the same YAML value, was an error, and the corpus took both as real owners.
  `null` in any letter case and `~` are now a check_F error naming the
  document, which the default owner does not cover; an empty `owner` still
  warns, as a missing one does. `scripts/config_loader.py` `is_null_spelling`
  is the one reading of the spellings, and `accountability.default_owner`
  refuses the word `null` too.
- **check_structure fails closed where it warned and skipped.** A `.py` file a
  check cannot parse was a WARN, and check_E, check_O, check_V and check_X
  skipped it in silence, so its imports, headers and spawns went unjudged. It
  is now one error naming the file, however many checks read it, and check_X
  reports one in a directory check_D does not read. Under an interpreter older
  than the floor of config/project.json `layers.backend.python`, as the
  pre-commit hook's host `python3` can be, a `SyntaxError` cannot be told from
  newer syntax, so the run prints one warning counting those files, and `make
  check-all` and `make verify`, which reach `check-python` first, judge them; with no floor to read, the file is the error. An absent
  `config/project.json` (check_H), and an absent `pyproject.toml` while
  `rulesets` is declared (check_M), are errors rather than warnings: copier
  never prunes either file.
- **A gate that times out or is interrupted ends every process in make's
  session.** `scripts/run_make_target.py` killed only make on a timeout,
  leaving the pytest, copier and uvicorn processes it started running. make now
  runs in a session of its own, and a timeout, Ctrl-C (exit 130), SIGTERM or
  SIGHUP sends SIGTERM to every process in that session, in make's process
  group or in one a member moved to (GNU `timeout` does), then SIGKILL after
  the grace; nothing outside the session is signalled, so a process that
  starts a session of its own (`setsid`) escapes the signals, but one that
  still holds make's output is listed by pid and program in `escaped` and
  fails the run (exit 1) with the `kill` command that ends it. A timeout sets `timed_out`
  in the JSON result. A process left in the session after make exits is ended, listed
  by pid and program in `leaked`, and fails the gate closed: a make that exited
  0 is red (exit 1), and a make that failed keeps its own status. A zombie in
  the session is not a leftover. The runner waits on make's exit rather than on
  its output, so a background job holding the output open no longer holds the
  run to the limit. A signal the caller ignored (`nohup`) stays ignored, a
  second interrupt during the grace still sends the SIGKILL, and a SIGTERM
  during the leftover cleanup still ends the leftovers. make stays unreaped
  until the runner is done signalling, and a stop signal after that sends
  nothing, so no signal goes to an id another process could hold. A Ctrl-C,
  SIGTERM or SIGHUP while make is being started is held until the runner
  has make's process id, so it no longer leaves make running. A runner
  that inherited SIGCHLD set to ignore sets it to its default for the run and
  puts it back afterwards, so make's status is kept and its id stays held;
  off the main thread, where that cannot be done, the run is refused. A make
  that another waiter in the runner's process reaps first is red at once with
  `reaped` true and its status unknown, and nothing is signalled after it;
  the window left is the moment between the runner's check and a signal.
- **A live candidate records the model's reply.** `make eval-live` wrote the
  doer's answer into a candidate's `recorded.response`, while replay hands
  that field to the doer as the model's reply; a doer that parses or strips the
  reply would have had its own output promoted in place of what the model
  said. The candidate now carries the reply the backend returned, and
  `tests/integration/test_evals_live_stub.py` expects one candidate file per
  suite.
- **The audit reports a migration that stops over an owed error.** A
  project that lists `GIT_DIR` in `child_env.names` made
  `scripts/audit_project.py` exit 2, because the update's first migration
  stops on that fault; the real update stops there too, so the audit now
  names the migration under not checked with the finish command and exits 1
  on the X error. `tests/integration/test_copier_audit.py` generates its
  project from a clean clone of the checkout, so it takes copier's 3-way path
  on every run, and its make-driving test drops make's inherited variables.
- **Four refactor tests no longer write into the checkout.** The execute-mode
  tests of `tests/integration/test_practice_refactor.py` wrote their
  checkpoints under the checkout's `wiki/.runtime`, where a later run could
  resume a crashed one's snapshot; each now checkpoints under its own
  `tmp_path`.
- **`tests/unit/scripts/test_audit_project.py` no longer flakes on a network
  scratch root.** Its no-write snapshot compared a directory's modification
  time, which moved between two snapshots with no write on a network mount; it
  now compares a file's time and the sorted listing.

- Changelog assembly refuses entries already published in the newest dated section and names the files to delete after an interrupted release.
- check_Q refuses missing changelogs and headings outside the configured title, release and category grammar.
- **A `tests.cache_dir` that names source is no longer skipped by the gates.**
  Every walk of the checkout used to leave the configured cache directory out
  on its spelling alone, so a value naming a tracked directory such as `src`,
  or a link that leads back to the checkout, made the gates judge none of its
  files. The cache now gets the judgement a `structure.excluded_trees` entry
  gets: it is left out only when it is not the checkout, git tracks nothing at
  or under it and git ignores it. The structure check (check_H) names
  `tests.cache_dir` when it is refused. A refused cache gets no configured
  walk exemption; fixed name skips still apply (`check_structure.IGNORE_DIRS`
  and `corpus_level.WALK_SKIP_DIRS`). Only confirmed absence of a git work tree,
  such as a fresh render, exempts the cache from refusal; it gets no exemption
  beyond those fixed name skips. Missing git and other git failures refuse the
  cache with a message naming `tests.cache_dir` and saying git could not be run.
  If `check_H` now refuses your cache, point it at a
  directory your `.gitignore` lists, or add the ignore line.
- `runtimes.FileCheckpointer` refuses a run key with a character outside `a-z0-9._-` (upper case included), an empty one or one over 128 characters with a `ValueError` that says what to pass. It used to rewrite each such character to `_`, so the keys `a b` and `a_b` shared one snapshot file (and `Job` and `job` are one file on a case-insensitive filesystem, and a key past the file-name limit failed later with an OS error): saving one overwrote the other and clearing one removed both. A project that passes its own `run_key` with another character renames it; the agents' own keys are inside the alphabet.
- `scripts/git_tree.py` `confined_entry` confines a path's parent and keeps its last component as spelled, for a delete, replace or write that must act on the entry itself. The release canary no longer removes the scratch root, or a sibling project, through a link where it expects a run or cleanup directory (it refuses with exit 14), the template snapshot replaces a path HEAD tracks as a link instead of overwriting the link's target, and the audit's copied answers file is removed as itself.
- `tests/source_tree.py` `env_reads`, the finder behind the config-reads gate, now finds a read of an environment variable through `getenv` imported from `os` (also `getenvb` and the `key=` keyword), `... not in os.environ`, `environ` or `environb` imported from `os` under any name, and a name assigned from `os.environ`. It found only `os.environ`, `environ`, `<anything>.getenv(...)` and `... in environ` before, so the gate passed a direct read of a declared variable in those spellings. If the gate now reports one, read the variable through `scripts/config_loader.py`; a name held in a variable and an environ handed on as an argument are still not seen.
- The assertion-quality gate finds a self-comparison inside a boolean operation: `assert x == x and y == y` and `assert (x == x) or flag` now fail as tautologies, as the bare `assert x == x` already did. A test whose only assertion has one of those forms fails the gate; the fix is to assert a value the test computed.
- check_C, check_F, check_K, check_S and the file inventories of checks Q, R, T and V now judge the parsed thing instead of a text match. A `src/` package `__init__.py` must assign `__all__` at module level, and an `__all__ +=` or `.extend(...)` is an error; a `tool_command` must run the `public_api` script (as the program, after a python interpreter, or as its `-m` module); a decorator or base class proves frozen config only through the file's own import from `dataclasses`, `typing` or `attr`/`attrs`; a README registered as a roster needs the exact `## What ships here` section; and a dangling symlink is an error and no link target. A project that wrote such a form gets an error naming the file and what to write; edit that file, there is nothing to migrate.
- A failed git call is no longer read as "no git repository". The freshness judge (`review_docs.py --strict`), the restamp job, the update finisher and the project interpreter launcher now tell a repository git cannot read (a corrupt index, a directory git refuses as unsafe, a malformed config) from a directory in no repository: the first ends exit 2 naming git's message, where the judge used to print "freshness unverified" and exit 0. A directory in no repository behaves as before.
- **The gate runner refuses a `PY` that is not a Python.** A one-word path such as
  `/usr/bin/true` passed the format rule, so every recipe run through `$(PY)`
  exited 0 without running anything and the runner reported ok. It now runs the
  value once with a fixed probe and refuses it (exit 14) unless it reports a
  version at or above the `requires-python` floor and its own executable. Name
  the interpreter itself, not a wrapper that starts another one.
- The end-to-end gate no longer exempts a route of the REST app because its path is the app's `docs_url`. A project's own route at `/docs` in an app built with `FastAPI(openapi_url=None)`, which serves no documentation route yet keeps a default `docs_url`, passed with no scenario; the gate now exempts a route only when its endpoint is one FastAPI's own `setup` made.
- `make check-openapi`, `make check-aad`, the REST server (`serve.py`) and the showcase jobs
  (`build_llms_txt.py`, `export_showcase_static.py`) no longer read every `ImportError` as
  a dependency that is not installed. A module is absent only when the import system says
  so: a `ModuleNotFoundError` that names a declared optional module (`fastapi`, `pydantic`,
  `uvicorn`, `backend.showcase`) and no spec or file for it, never the exception's text or
  name alone. A module that exists but fails to import, one that shadows its package and a
  package whose `__init__` raises the absent name are the project's own failure: the
  check exits non-zero and names the file and line. A generated project whose app did not
  import and whose `--check` was green will go red until that file is fixed.
  `scripts/optional_import.py` is the shared judge.
- Retirement migrations run `scripts/jobs/keep_edited_retired.py --prune`: a
  file under a retired path is removed only when its bytes (discounting the
  frontmatter `updated:` value) and HEAD's git mode equal what the template at
  `--from` would render. A `.jinja` twin rendered with HEAD's answers takes
  precedence over its plain sibling; a twin that cannot render keeps the file.
  Mode-only edits are kept and named, including files copier already deleted.
  Old exclusions are not evaluated: a project-made file identical in bytes and
  mode to the template's render is removed too, even under `frontend_stack: none`;
  it can be restored from the template. Other files stay and are named on stderr
  with their reason and `git rm <path>`. Empty directories are removed; listing
  errors and nonempty parents after failed child listings fail with the directory
  named. `wiki/llms.txt` and `wiki/llms-full.txt`, which the template never held,
  stay when the showcase is declined: run `git rm` on them.
- Requirement field tests assert the parsed results so generated projects pass
  the assertion-quality gate. Copier's unnamed-requirement fixture includes
  Status, EARS and Rationale lines so it tests an uncovered unit (`fail`),
  while a separate command test pins missing fields to `refused`. The audit's
  pre-field-project arrival pin includes the three field vocabulary keys.
- **The gate runner sees a mode change of a path git calls clean.** A tracked
  file going from 0644 to 0600, or an executable bit under
  `core.filemode=false`, left the tree snapshot equal, so a gate that did it
  passed the unchanged-tree check. The snapshot now records every tracked
  path's working mode, and a clean submodule's own snapshot digest (its HEAD,
  branch, listed state and modes). It costs about 20 ms more on a 1800-file
  repository.
- The checkout-config discovery helper fails with file and line on forms it used to resolve silently to "not derived": a starred or `**` call to a helper whose parameter has a default, a reader helper called from a class, lambda or nested def when no followed path reads the root, and a name that may hold the parsed root assigned a second time outside the shapes it judges. Those shapes are one assignment, `root = args.root` followed by a fallback inside `if root is None:` or `if not root:`, and `args.root or fallback`; any other second assignment, including `root = args.root` then `root = '/fixed'` and a binding by augmented assignment, loop, `with` or walrus, is refused with both lines. Two forms that were resolved silently now derive instead: the fallback shape above keeps the parsed root, and the loader imported as `from scripts import config_loader` is followed. A project script written in one of the refused forms fails the discovery test until its read is moved to a form the helper follows.
- Optional imports reject dotted children of plain modules as project failures and search
  every namespace package location without executing package code. A blocked submodule
  whose file exists is a failure, not an absent optional dependency. The showcase jobs
  therefore fail when a plain module shadows their backend package. The OpenAPI and AAD
  tests use temporary manifests with explicit Python floors, independent of Copier answers;
  the OpenAPI guide states the nonzero statuses when FastAPI is absent.
- The doc reviewer sends the model only the style guide's own corpus nodes as its rules. A node counts only when its path, as the corpus stores it, is exactly `docs/guides/doc-style.md` (a `..`, a leading `./` or a backslash in a POSIX file name is another file); before, a hit whose path merely ended in `doc-style.md` passed, and when no hit came from the guide every hit became a rule, so an unrelated or planted document was the authority the model applied. A retrieval with hits but none from the guide now raises `RulesRefused`, in a dry run and an execute run alike, before the baseline gate and any model call.
- Traceability tests share a plain requirement fixture builder, keeping the
  unit suite independent of the Copier renderer module and the configured
  ship set equal to the renderer modules.

- `scripts/jobs/finish_update.py`, the command a refused update names, takes its
  template from the `_src_path` HEAD's `.copier-answers.yml` records and runs
  that checkout's migrations; editing the answers file in the work tree no longer
  chooses what it runs. A work-tree `_src_path` that differs from HEAD's is
  refused naming both and `--template`, which is how to accept another source;
  a HEAD with no answers file is refused, and one that records no `_src_path`
  needs `--template`.
- BREAKING: `tests/source_tree.py` `env_scan` judges a closed set of literal text-key environment operations through module-top imports bound once. Assignments, constants, class attributes and parameters are not followed. Every unsupported source reference, including `getattr(os, anything)`, byte APIs, mutators, dynamic keys and environment handoffs, is reported with its line. `config_reads.generic` entries use `{"reason": "why", "sites": 1}` instead of a reason string; both the config-read and settings-reference gates require the exact unjudged-site count, so adding a reference in an excused file fails. `SOURCE_DATE_EPOCH` and `GIT_CEILING_DIRECTORIES` retain settings rows marked dynamic because the closed grammar cannot derive their readers. `tests/optional_deps.py` reads `KEEL_REQUIRED_EXTRAS` with a literal key so its settings row retains its always-shipped reader. `config_reads.allowed` still excuses direct operations on declared variables. In a generated project a new finding is red until `make gate-baseline` records it, then warns until `expiring_tier.expires`.
- A bare repository (including one nested in a checkout), an object store git cannot read and a failing git inside `make audit-project` are no longer read as "no repository" or an unborn HEAD. `git_tree.head_commit` returns None for an unborn branch, when git is not installed or when there is no repository, so strict freshness and `restamp_docs.py` no longer treat every committed document as modified over history they could not read; a bare repository is refused with a message instead of passing as "freshness unverified"; and `audit_project.py` exits 2 naming the directory when git fails in the template checkout or where the project is in a repository, instead of listing freshness as not checked and exiting 0. Template revision lookups accept only a silent exit 1 as an absent revision; other lookup, describe, change-list and commit-count failures refuse the audit.
- `scripts/check_structure.py` no longer stops at a check that raises: the crash is one error under that check's letter naming the exception and saying the check did not complete, the other checks still report, and the exit status is a failure. Two inputs that crashed a check are one error each: a non-string member of `tokens.stdlib_exception_modules` in `config/practices.json`, and a row of the checks catalogue whose Script cell is only whitespace in backticks. Write the member as a module name and the cell as the script path.
- The end-to-end gate compares the (method, path) pairs the walk saw the app serve with the operations of the OpenAPI document it reads, for the REST app and for each app in `e2e.apps`. A route the app serves that its document leaves out, because the app customises or caches the document, and an operation the document lists that no route serves, are each a finding naming the route; before, only the document was read.
- Requirement traceability credits no test disabled by source-visible unconditional skips or a first applicable unconditional `xfail` with a false literal `run`, including literal parameter cases and empty sets, augmented `pytestmark`, module-level `pytest.skip`, `unittest.skip` and earlier unrebound direct same-file bases through module import bindings; unittest class skips require TestCase. Conditional `skipif` and `xfail` alone still count; imported base skips remain a documented limit. The sample oracle records executed tests from real pytest; the live-tree oracle compares collection, including skips. Import aliases resolve through one reader; runtime mutations and unresolved bases remain explicit limits. Unreadable subtrees and unstatable or dangling candidate symlinks refuse spec and test scans. Marker discovery reads annotated module- and class-level `pytestmark` assignments with values. The traceability regression helper inserts a criterion at its owning requirement's last criterion, using the spec reader's locations. The showcase repository check fails when its known conventions node is absent.
- The gate baseline writer, the index rebuild job and the static showcase export publish each file through `scripts/atomic_write.py`, so a kill or a full disk mid-write leaves the earlier file whole instead of an empty or partial one that a rerun could not read.
- **BREAKING: checkout-config discovery uses counted excuses and a stricter callable grammar.** The helper refuses reader calls it cannot follow from a lambda, class or nested def even when another path reads the parsed root. It also refuses calls on call results, calls through lambda bindings and calls to functions returning a lambda or nested def, without requiring a known reader behind them. Rewrite these as plain calls where possible, or declare their scope in config/project.json `tests.root_config.excused` (`<file>:<function>`, or `<file>:<module>` outside every function) with an object holding exactly `reason` and `sites`. Migrate each string-only excuse to a non-blank reason explaining the root flow and a positive integer counting the scope's distinct unfollowed source calls. Counts below or above the observed count fail, and repeated discovery through several scripts counts each source call once. The config loader refuses malformed entries, and the gate fails stale excuses. Projects without excuses keep the empty default map.
- `scripts/check_structure.py` reports a directory it cannot list as one error naming it, once per run, where it used to read it as empty and pass the files under it unjudged. Restore read access, or leave the directory out of the checkout.
- The endpoint inventory enters app lifespan before walking routes or reading a declared app’s OpenAPI document, reports startup failures, refuses linked app modules and dotted parent packages outside their declared directory before importing them, and compares converter routes using the framework’s normalized paths. The development-loop guide states that paths answered by middleware are outside the inventory.
- Each writer of one named output file (the corpus build and link jobs, the index rebuild, the `llms.txt` job, the static showcase export, the AAD schema generator, the no-app manifest job, the secret scanner's record and its installer's program and archive) refuses a link as the output itself with its usual exit instead of replacing the file the link names; a link as a parent directory inside the project is still followed. The release canary does the same for every entry it owns, so a link left in an earlier run directory can no longer redirect the next run's write into a kept project.
- **`make -e` cannot empty `WRITE_GUARD`.** The Makefile assigned the guard
  with a plain `=`, so `make -e` or `MAKEFLAGS=e` let an environment
  `WRITE_GUARD` replace it and a `[write]` target ran under CI or a gate run.
  It is now defined with `override`. A project that defines its own guard
  should do the same.
- **Gate interpreter probes follow admission and snapshotting.** Refused
  targets run no caller-named interpreter. The probe shares make's session
  supervisor, with bounded output and cleanup on interruption or timeout;
  leaked descendants fail identification. The unchanged-tree check includes
  probe changes even when make never starts. Interpreter usage guidance lives
  in the development-loop guide; the accepted effect-label ADR retains its
  decision text.
- `check_V` counts calls to the public writers exported by
  `scripts/atomic_write.py` through unaliased function or module imports.
  A caller must declare `effect: writes` and `rerun:`; an honest header no
  longer warns that no write is visible. Alias and wildcard imports of that
  writer API are refused as cannot-judge.
- Project audits judge independent conflict-hunk choices across files and report
  present/absent choices for conditional findings, including mixed sides within
  one file. Distinct resolution trees are judged once within the positive
  `audit.max_judged_trees` cap (default 16); exceeding it judges no post-update
  trees and emits partial evidence with exit 13 and the manual-resolution remedy.
  Prediction failures retain earlier evidence in explicit partial text and JSON
  reports naming the failed step and known conflicts, without an owed or resolved
  verdict. Update failures and judge crashes exit 2; audit and configuration
  refusals retain their own messages and exit codes even when the update fails.
  The cap remedy starts with the real update in DEST, then manual resolution
  and a structure check (which also runs DEST's own project checks by default).
  Partial reports cannot serve as accepted completed audits.
- `scripts/check_structure.py` refuses frozen-config import proofs when a name is rebound anywhere in the module, naming the rebinding line. Package export declarations must use `__all__` exactly once in one direct top-level assignment; nested mutations and other uses now produce a cannot-judge error. Interpreter deferral warnings explicitly name check_C among the checks not run, while retaining their warning status.
- The model adapters no longer let text the far side controls carry a credential
  out. A reply from `openai-compatible` or `claude-code-headless` has the value
  of each variable `models.credential_env` declares for it replaced by
  `<hidden>` (`models.redact`, `models.declared_secrets`); an unexpected reply is
  described by its type and member count and no longer by its member names; an
  HTTP error status is a `RuntimeError` naming the endpoint and the code, no
  longer the `urllib.error.HTTPError` with the server's reason phrase, so a
  caller that caught `HTTPError` from the adapter catches `RuntimeError`
  instead; the CLI's stderr in an error is redacted and cut to 500 characters;
  and a live eval run applies the same step to the reply a scorer quotes and a
  candidate records.
- Optional imports recognize a missing parent package of a declared submodule
  when the import system proves that parent absent. `scripts/optional_import.py`
  names the absent parent in its explanation; present parents, unrelated names,
  children of declared names and bare `ImportError` still report failures.
  Tests requesting an optional submodule skip when its parent is not installed.
- Generated-project git-tree contract tests judge their own scripts roster
  without reading a consumed `.jinja` twin. Template checkouts still require
  both roster rows, including a missing twin as a failure.
- Transport entries and showcase export jobs restore scoped dependency paths; REST sibling imports and exporters use unique module names. The collision gate ignores declarations with absent paths and rejects existing noncolliding pairs as stale. Agent wiring documents use scoped qualified imports, and symlink regressions restore the actual schema cache entry.
- Upgrade-audit arrival tests include `make_targets.pattern_rule_exempt` for
  projects generated before that key was introduced. Both arrival sets remain
  exact.
- The structure gate warns that cache/excluded-tree git state and tracked Ruff
  sources are unverified when the child environment is refused. It retains
  path-shape errors, leaves unverified trees visible, and prints no credential
  values.
- **Require typed agent tool-report fields and stop on failed rollback.**
  The document reviewer and practice refactor require the consumed report
  fields with their exact JSON types. Refusals after the startup journal check that leave no edit carry `applied: false`;
  ordinary refusals skip the chunk and log its error. Lock and journal conflicts
  stop for inspection or retry. Only a rollback failure or unexplained missing `applied`
  verdict stops before another chunk or model call and names the chunk,
  warning that the tree may be unrestored and its retained journal needs inspection.
- **Keep the generic-solution advisor running on current Python releases.**
  `check_generic.py` collects supported literals through `ast.Constant` and
  skips nonliteral assertion operands without accessing removed AST node
  types. Its supported interpreter floor is Python 3.10.
- **Report unreadable retired files as update failures.**
  `keep_edited_retired.py` leaves an unreadable file in place, names it and
  counts it as failed rather than kept while continuing the prune worklist.
  The summary includes the failure and exit 2 names the command that finishes
  the update after the read problem is repaired.
- **The `dev` extra brings jinja2, so a fresh project's gate is green.** The
  README installs `.[dev]` only, and jinja2 came only with the `template` extra's
  copier, so six tests of `scripts/jobs/keep_edited_retired.py` failed in a
  project nobody had edited. `tests/integration/test_gate_scope.py` now fails
  any package a code root imports that an install of `.[dev]` does not bring.
  After an update, run `.venv/bin/pip install -e ".[dev]"` once more.
- **Keep document-job decisions consistent and restoration errors actionable.**
  Restamping shares one recorded-copy snapshot across document selection and
  twin protection, including check and pending modes. A failed retired-file
  restoration preserves its write error and names any temporary cleanup leaves
  behind. Format-stamp planning drops an unused flag and documents all four
  return values; review walks derive their skip names from the shared walker.
  Regression coverage pins internal links, template-twin refusals and the
  conflict when a format stamp lands beside an edited `updated:` line.
- **Process supervision and working-tree tooling** — preserve nested snapshot replacement shapes, staged or unstaged and refuse writes through symlinked parents; keep membership queries free of stop signals, distinguish clean exits from unlisted remaining groups without `/proc`, and preserve TERM cleanup grace; bound the final pipe drain with an EOF probe; serialize duration decisions and updates with a bounded lock in the default state directory and preserve concurrent records and distinct in-flight placeholders during restores, including farm-to-local retries; pass dash-leading relative scripts as interpreter operands; and emit JSON with `applied: false` for early refactor usage refusals, requiring exact flag names and covering `--json=VALUE`; qualify leftover-cleanup guarantees and name known leftovers accurately when the leader was reaped.
- **Classify downstream audit origins by shipped content.**
  `audit_project.py` discounts only the governed frontmatter `updated:`
  value through the retirement guard's edit rule and checks the base's
  rendered Copier exclusions before its blobs and rendered twins.
  The matcher is built once from validated answers and tests each destination
  independently, so negations can include children of excluded directories.
  Directory matcher inputs have no added slash; a shipped directory or one
  with a shipped descendant has unknown origin.
  Finding comparison discounts shifted source lines, retaining occurrence
  counts and printed locations across update and conflict resolutions.
  Exact messages match before moved occurrences, and resolution counts use
  the largest count in one resolution rather than their sum.
  A zero-file audit returns `NOTHING_JUDGED` (13) with its own remedy.
  The audit remains an operator command with no agent tool binding.
  Its internals are documented only in the template's script roster.
- **Keep wiki panes on their latest request and allow static-data retries.**
  Node navigation and the tree/search sidebar ignore superseded results and
  errors, including input received during search debounce; stale node loads
  cannot change history or scroll. Browsing and search share successful static
  node data and retry after a failed network, HTTP or JSON load instead of
  retaining its rejected promise until reload. Frontend regression tests cover
  ordering, error handling, retries and concurrent cache readers.
- **Publish gate evidence, eval reports, exit-code artifacts and trace matrices through exclusive temporary files.**
  The writers use `scripts/atomic_write.py` instead of opening a fixed
  `<path>.tmp`, leaving unrelated entries at that name untouched. Preflights
  judge only paths the writers use. Identical readable reruns leave the published file
  untouched; changed files retain permissions and publish after flush and fsync.
  A permission-denied comparison still publishes with the existing mode, so
  an unreadable earlier green output cannot block a red result. An unwritable
  eval output returns a reported usage failure naming the file.
- Keep local gates truthful: exclude declared path values from redaction while refusing short secrets, judge house credential shapes on each CLI stderr line before truncation, omit redacted and unjudged eval promotion candidates, expose passing hook skip output with verbose hooks, state frontend hook skips on stderr with verify preflight as their backstop, opt out of external drift checks loudly only when their config is absent and refuse unreadable or dangling config, missing opted-in tools and tool failures, preserve spaces in PYTHONPATH, and reject project generation inside the template checkout.
- Gate-runner admission, interpreter lookup and child startup use the requested project's environment policy while preserving inherited gate variables. POSIX live-server children watch a pipe owned only by the harness process, survive their launching thread and retain the standard uvicorn import state. Tests cover both daylight-saving transitions and check the complete hand-written script exit inventory in template checkouts.
- **A long prompt no longer reads as a missing Claude Code CLI.**
  `models/claude_code_headless.py` passed the prompt as one argument, so one
  over 128 KiB failed to start and was reported as `ModelUnavailable`, which
  callers skip with exit 0, and a NUL byte raised `ValueError`. The prompt now
  goes on stdin. Only a binary that is missing or not permitted is
  `ModelUnavailable`; any other failure to start is a `RuntimeError`.
- Documentation matches the retained generated LLMS files, exported sibling modules and packages, nonzero schema check verdicts, GitHub workflow shape checks and diagnostics, and sanitized oversized-reply errors. The shell-style sample rejects unreadable CSV inputs with USAGE, reads assignment-shaped filenames through stdin and passes through awk failures; its integration test exercises the documented body under sh.
- Test gates compare the CONVENTIONS taxonomy with the structure gate while accepting declared project directories, load copy-site namespaces by path, and refuse template clones that would omit non-ignored untracked files with the paths and both remedies. Clone replay preserves stale source indexes and the gate run's commit date. Regression coverage includes conflict-marked manifests.
- Structure gates fail when tracked Ruff sources cannot be judged, recognise the first Ruff or flake8 directive after any `#` in an own-line comment, with declared codes and trailing reasons, treating `#` immediately after `noqa` as a blanket suppression, and diagnose inline make recipes independently of shell punctuation. Effect proof bounds use configurable default seconds and per-target overrides validated against `[local]` targets.
- **Close gate-helper gaps in listing, environment, isolation and assertion checks.**
  The listing inventory pins each enclosing scope and call syntax, so a
  replacement with the same count fails. The environment reader reports
  imported module handoffs as unjudged, including dotted imports without an
  alias, while allowing literal attribute
  existence probes through the unshadowed `hasattr` builtin. The isolation guard refuses
  hard links sharing an outside inode. Store copies use distinct directories
  for equal basenames and sqlite sibling names, with repeatable destinations.
  The failed-copy fixture blocks the indexed store destination.
  The assertion scanner preserves negated self-inequality as a real NaN check,
  including boolean expressions and unittest assertions.
- **Validate checkpoint keys before execution and preserve fan-out parity.**
  Both runtimes validate a checkpointer's key before any step can run or spend.
  The compiled adapter clears its collector per fan-out visit and handles
  pauses and errors in item order without committing partial results.
  Write fan-outs run sequentially and stop before any body after a pause or
  error can run. Resume repeats the same prefix as the reference engine and
  supplies one answer to the first interrupt in item order.
  Shared contract tests cover invalid keys, repeated and empty visits, and
  step-boundary approval replay, pause/error ordering and write body calls on
  both engines. Callback tests exercise the real collector reducer.
  The compiled adapter distinguishes returned exception values from raised
  failures; callback tests also pin write item order and stopping at the first
  pause or error without requiring the optional engine dependency.
  Runtime documentation limits concurrency to fresh non-write fan-outs and
  discloses later model-call spending after a pause or error on fresh runs
  and resumes.
- Corpus readers refuse incomplete visibility walks and report missing index coverage as unknown. Corpus builds and checks name unreadable, non-UTF-8 and escaping sources; check_corpus reports unlistable directories as CONFIG. Both showcase exporters preserve existing files on an unlistable directory or malformed corpus, including malformed node fields: retrieval and both exporters share corpus_level.shape_fault, which checks every node before visibility filtering. Loaded showcase models cache a refused walk until reload; vanished or non-directory walk entries are skipped. The index enforcer refuses null or otherwise malformed node lists with coverage unknown. Retrieval checks every alias chain and documents its CONFIG refusals. An enabled transport without an extras entry declares no extra; a present malformed entry is refused. The deep-JSON fixtures in test_doc_reviewer.py, test_practice_refactor.py and test_index_enforcer_durability.py stay bounded because their old helpers looped until RecursionError, which takes very long on Python 3.14.
- **No line from a client, and no tool result, ends an MCP server.**
  `mcp/protocol.py` reads stdin as bytes: a line that is not UTF-8 is answered
  -32700, where strict decoding ended the server, and so is a line past the new
  `transports.mcp.max_request_bytes` (8 MiB), which had no bound. A result
  holding a value JSON has no form for, such as a date, is returned as its
  text in `structuredContent` too, and one that cannot be encoded at all is a
  tool error. `ping` gets the empty result MCP requires. Code that passes
  `serve_stdio` its own `stdin` must pass a binary stream.
- **Assertion quality recognises four more vacuous forms** — the bounded expression judge follows walrus values, unshadowed builtin quantifiers, bare-name identity membership in displays and stable bare-name boolean complements. The added rules preserve legacy decisions outside their budget; recursion exhaustion and implicitly async generators stay undecided. Regressions preserve real failing checks, lexical shadowing, repeated-evaluation uncertainty and NaN self-inequality; the guide states filter rules and remaining limits.
- **The shell gate's tests pass in a project that answered `shell: no`.**
  `tests/unit/scripts/test_shell_gate.py` and one case of
  `test_config_text_leaks.py` read `shell.enabled` from the project's own
  config, so turning the gate off failed 46 tests; each now turns the gate on in
  the config it plants. The canary's `skeleton` set answers `shell: false`, and
  `tests/integration/test_canary_wiring.py` fails a yes/no question no set
  answers both ways.
- Fan-out approval pauses in the items function return the same payload and step cursor on both runtimes; resume reevaluates selection with one answer before running the items, and dry runs skip gated selection. State the items function writes survives the pause on both. The in-process engine now collects every item before it runs the first body, as LangGraph does, so a body that appends to its own work list no longer gets that item processed.
- Runtime state writes agree across engines: ordinary steps preserve in-place writes and deletions before merging returned updates, including before a pause. Fan-out bodies isolate nested shared state, exclude engine controls, and copy every state/item pair before any body spends. Selection publishes its writes without changing engine controls, and conditional predicates discard copied state writes without comparing values or preserving external identity. Reserved state keys are refused at entry. Resume answers belong only to the recorded paused step and are discarded if unused; crash snapshots and older snapshots ask again. Dry-run skips save the next cursor. Private graph IDs prevent step-name collisions; plans refuse a step named `END`. Shared contract tests cover state updates, copy failures, dry-run guards, predicate copying, step names, crashes and approvals.
- Model adapters keep oversized CLI prompts and other start failures loud, refuse cut-off or filtered completions with a readable finish reason, and reject short HTTP bodies even when the received bytes form valid JSON. Eval scorers fail deeply nested JSON replies or replies containing non-JSON constants per case, dataset and schema readers refuse excessive nesting, and regex parameter checks contain compilation depth and size faults. Agent READMEs state the approved model-call count. Public `IncompleteReply` and `ModelStartError` keep these failures distinct from unavailable backends; edit agents log and decline incomplete chunks, entry points report failed calls without a traceback, and live evals preserve the failure reason without promoting the reply. Completion finish reasons use an allowlist; a program path through a file is unavailable. Eval docs distinguish configuration exit 14 from usage/refusal exit 2.
- `scripts/pytest_markers.py` follows exception and match captures, preserves test bindings across bare annotations and comprehension targets, and derives attached markers only from nonempty collected-test mappings. Endpoint coverage rejects markers in excluded files, empty scopes and scenarios disabled by source-visible skips or `xfail(run=False)`, using the same nonrunning-test reader as requirement tracing. Marker attachment and skip detection share proven collected tests, including inherited methods and known unittest TestCase bases. Unresolved bases supply no inherited tests, while a class retains its own methods. Imported/assigned test-like names supply no credit or placeholder citations. Inherited class switches and earlier MRO bindings prevent credit for uncollected methods, with the source-reading limits documented. Relative `python_files` path patterns follow pytest's suffix matching. The limits guide omits the stale bare-annotation waiver.
  Fixtures and properties supply no test credit. Module-level class switches carry into base lineages, and literal `skipif`, `unittest.skipIf` and `unittest.skipUnless` conditions decide skip credit. A table compares supported forms and documented limits with one real pytest run.
- Showcase sections follow list, fence and HTML boundaries; overloaded symbols prefer implementation documentation and fall back to documented stubs. Frontend manifest shape faults report configuration errors. Concurrent reloads publish each model with its signature. Curated accessors, llms.txt and the static export share a tree reading; a refused live chain walk logs its directory once and stays refused until model reload. Showcase scans honour excluded trees and are pruned with showcase=false. Every manifest field projected by the showcase is type-checked before export writes; layers:null is refused consistently with sibling loader rows. Section extraction preserves form feed and Unicode line separators; scanner agreement covers generated fence shapes.
- Test quality gates credit generator and coroutine helpers only when consumed, awaited or handed to calls or context managers, include package initializers in copied imports, and judge direct config reads against scope unions across branches and loops, with class bindings invisible to methods and a narrow safe-overwrite refinement. Realness follows local and conditional imports, inherited class decorators, nested helper imports and fixture overrides, and bounds diamond traversal by signal sites. Fixed-point proof coverage rejects uncollected or unconditionally skipped cases. Shared child-pipe deadlines and bounded readiness polling prevent silent or exited children from hanging the suite.
- **An index enforcer run cut short no longer damages the corpus.**
  `agents/index_enforcer/` rewrote `wiki/corpus.json` in place, so a kill or a
  full disk left a cut-off file that the resume then failed on. It is written
  through `scripts/atomic_write.py`, which joins the lowest layer of
  `import_layers.order`; a project that edited that list adds the file there.
- Corpus jobs ignore fenced section and owner examples, preserve underscores in path ids, inherit H2 owners into H3 sections, and resolve links in headings, repository-root directory links and percent-decoded fragments on directory READMEs. Section anchors avoid all previously used anchors, original titles retain owner comments, and heading markup cannot hide body references. Other path-id collisions refuse publication with both source paths. Sentence extraction stays linear without punctuation. Corpus validation reports malformed node and edge fields instead of raising TypeError. Rebuilt index links are relative to the resolved output folder and independent of symlinked root spellings; `--link-base` gives MCP previews and writes identical bytes.
- The release canary installs each rendered project in its own `.venv` from that project’s gate and enabled transport extras before running make, using the project’s Python index; missing gRPC dependencies in the template interpreter cannot stop a skeleton at `check-venv`. A nonblocking per-run-id lock refuses concurrent replacement through cleanup while permitting sequential reruns; failing-workflow artifacts exclude re-creatable virtual environments.
- **Update audits and recovery:** `scripts/audit_project.py` gives rendered twins precedence for retired files and preserves JSON type changes, including inside arrays. `scripts/jobs/finish_update.py` and `scripts/jobs/declare_no_app.py` read HEAD files relative to nested project roots. Recovery accepts linked worktrees and submodules as template sources, and app-runner discovery handles recipe separators, conditionals, inline commands and multiple targets. `scripts/jobs/restamp_docs.py` states that its promise to keep stamps from moving backwards covers one run; overlapping runs can overwrite each other.
- Gate readers recognize split-string shell shebangs, refuse shadowed exit helpers and ambiguous packaged-helper prefixes, and state unreadable-directory refusals. Changelog assembly preserves configured heading spelling and validates release headings. Export checks resolve imported system-module namespaces, baseline publication rereads under a lock, and environment checks follow transitive extras and reject invalid unbounded versions. Shell option values cannot masquerade as split options; exit helpers resolve enclosing scopes and refuse competing bindings even through passthrough. Unreadable scanner digests report an absent installation, unresolved attribute edits cannot certify exports, and invalid-version diagnostics name the comparison library.
- Launcher startup errors restore duration records. Non-text farm adapters refuse cleanly. Completed and no-capacity records discard in-flight launch identifiers; placeholder preservation uses only the record read under lock. Pipe waits and final drains accept high descriptors through poll. Git metadata preserves filesystem bytes and trailing whitespace. Failed initial gate and eval publications invalidate stale green records; an unpublished gate record exits FAILED; unreadable or malformed test reports keep a gate red beside readable reports.
- Python floor parsing selects the highest lower bound regardless of clause order
  or version suffix, without dropping below 3.10;
  commit-time contract checks use the project interpreter, and the toolchain
  question refuses releases below 3.10. A backend range that allows no release at
  or above 3.10 is refused; their template-only regression test
  is excluded from generated projects. Contract make checks require the Python
  guard first. The reference agent escapes HTML text, and the neutral reply
  contract requires callers to escape HTML text.
  Directory-label guidance names frontmatter in `AGENTS.md`, shell-helper
  guidance places sourcing after re-execution, and launcher guidance names
  `python3 scripts/launch.py`.
- **The structure gate prints no DeprecationWarning on Python 3.12 and 3.13.**
  `scripts/check_structure.py` and `scripts/jobs/build_corpus.py` touched
  `ast.Str` and its `.s` alias, so a run buried its findings in warnings and one
  test failed. `tests/integration/test_gate_scope.py` fails a code root that
  names a node Python 3.8 folded into `ast.Constant`, and runs the gate on every
  Python from 3.12 the host has.
- Index-enforcer corpus commits and AAD-schema generation publish complete JSON through the atomic writer, preserving the previous file on write failure and leaving identical content untouched. The MCP action server binds relative roots to the caller's directory at construction. Index enforcer, practice refactor and doc reviewer pass one walked alias chain per visibility filter, respecting recorded corpus exclusions; index filling and its guards stop reading gaps at the first eligible one. Regression tests cover partial writes, directory changes, alias visibility, exclusions and bounded gap reads. The atomic writer sits in the bottom import layer and shares its bare and package module identity. Index-enforcer runs reuse their alias walks across approval, guards, fills and commit, rebuilding only for a different root or exclusion set; unreadable chains and malformed exclusions raise ToolReportUnreadable.
- Policy parity reads mypy overrides and Python requirements from parsed TOML, judges undeclared override relaxations even without a declaration, and rejects strict mypy relaxations after normalizing supported canonical, inverted and redefinition-alias option names and mypy's boolean representations. Deferred Ruff families are checked across modern and legacy selection keys with linter boundaries and global ignore specificity. A shared table judges additional mypy strictness relaxations globally and per module, including `allow_empty_bodies`, while preserving shipped overrides; ambiguous waivers on inline override arrays and unsupported date/time values are refused by name. TOML waiver scanning respects escaped and closing multiline quotes; generic data-module exemptions depend only on checkout-relative paths.
- **Python source checks preserve scope and source boundaries** — `scripts/check_structure.py` resolves exception imports per function and judges every ambiguous candidate, evaluates definition headers and the first comprehension iterable in their enclosing scope, preserves comprehension environment taint, preserves function shape and waiver spans through comments before the first body statement while excluding decorator-expression practice waivers, reads multiline class markers and explicit frozen overrides, maps package commands to `__main__.py`, skips writer lookalikes only for proven local definitions or parameters, preserves uncertain and relative-import writer bindings and enclosing exception imports, constructs deeply nested scopes iteratively, computes environment taint on demand, and reports compiler RecursionError and MemoryError depth and visibility-walk refusals without losing other findings. Project checks and `scripts/traceability.py` accept UTF-8 byte-order marks.
- **Makefile and documentation readers retain their judged inputs.** Help
  parity follows assignment operators and export/override modifiers, ignores
  recipe assignments, leaves conditional and computed patterns unverified, judges every target on a rule and
  reports unsupported grep flags as unverified. Catalogue parity counts
  script invocations rather than mentions, retaining HEAD's broad path scan
  for unmodelled commands. Effect reachability refuses
  embedded variables and wrapped make calls into other directories, including
  quoted directory commands and split-string environments. A shared shell reader
  follows substitutions, shell command strings and eval, distinguishes command
  positions from literal mentions and lookup probes, and retains opaque script
  paths. Variable-named rules cause no global refusal. Effect parsing keeps every
  grouped target, skips definition bodies while refusing eval, and unfolds
  only odd trailing backslash runs. Cross-reference checks read wrapped
  links, refuse unparsed destinations, accept non-nested destination parentheses,
  empty destinations and parenthesized titles,
  decode heading fragments, preserve explicit HTML anchors inside HTML blocks,
  include ATX and setext headings in quotes and lists, preserve code-span
  separation and compute a document's anchors once per run.
- **A commit no longer needs the venv activated.** The `aad-schema` and `openapi`
  pre-commit hooks import pydantic and FastAPI and ran on the host's bare
  `python3`, so every commit from a shell without the venv was refused. They now
  start through `scripts/project_python.py`, as the Stop hook does. A checkout
  with no `.venv` is refused with the command that builds one.
  `tests/integration/test_gate_scope.py` fails a hook that needs the project's
  packages and starts on the bare interpreter.
- **Showcase request and render boundaries:** the Astro client removes trailing slashes from `PUBLIC_API_BASE` before joining live endpoint paths. Home overview and feature feeds render independently and report errors in their own sections. Architecture diagrams each catch their own render error, preserving the healthy diagram and subsequent API feeds. Vitest exercises trailing-slash bases and rejects each home feed and diagram in turn.
- **Update recovery:** `scripts/jobs/keep_edited_retired.py` publishes carried HEAD bytes directly at the new name, leaves carries retryable after interrupted writes or git failures during judging, and counts only copies on disk as kept. `scripts/jobs/declare_no_app.py` reads continued rule heads, recipe comments and nested target expansions, and declares the targets it can name, then exits 1 naming each variable runner target with file and line. `scripts/jobs/finish_update.py` preserves git's first sanitized fatal or error line and keeps the clone next step for a missing repository.
- Manifest section cases take baselines only when compared. Renderer derivation walks each function once across propagation passes. Documentation freshness lists filter drivers once per collection and preserves their safe git overrides on every log read.
- **Corpus rebuilds and section links:** retain generated summaries for unchanged node identity and excerpts only at a known, equally or more restrictive rebuilt visibility; unreadable old outputs supply no summaries. Resolve repeated heading fragments by renderer numbering across all headings before corpus-anchor fallback, preserving node ids. End H2 parent and owner scope at the next H1. Regression tests cover fill/rebuild/fill call counts and rebuild fixed points.
- **Exit gates reject statically visible bypasses and mixed wrapper statuses.**
  `tests/integration/test_exit_gate.py` refuses aborts, own-process/group
  signal targets, literal exit-name `getattr` calls and explicit parser endings;
  standard argparse usage exits must match `ExitCode.USAGE` at 2.
  `scripts/exit_code_table.py` follows every local helper return and refuses a
  wrapper that can return a script-chosen integer alongside a tool status.
  Mixed Boolean, arithmetic and builtin operands and augmented status
  assignments are refused; cycles contribute no evidence. Bitwise masking
  of a tool status remains accepted. Signal replay requires this process's
  pid and an enclosing required parameter or a loop over nonliteral signals;
  tests may also use an imported named signal other than SIGKILL.
  The app runner reports its own fallback statuses as members.
  Uncaught exceptions remain outside the static scan.
- **`scripts/check_structure.py` takes about a fifth of the time it took.** Each
  check parsed every Python file for itself, one document's anchors were computed
  once per link to it, every walk asked git again for the directories to leave
  out, and check_D resolved the scopes of any file with a `self._x`. One run now
  derives each of these once and drops them when it ends, so a file changed
  between two runs in one process is read again. The findings are the same, byte
  for byte; a warning Python itself prints about a file it parses is printed once
  instead of up to six times. The run holds every syntax tree at once, about
  365 MB on a small generated project against 70 MB before.
  `tests/unit/scripts/test_check_structure_once.py` holds it by counts, never by
  a clock.
- **Document stamp claims:** CONVENTIONS section 1 states the adjacent-`updated:` conflict exception. Copier stamp regressions compare complete conflict bytes and all three index stage records with independent merge inputs.
- Development Makefile workflows sort frontend selection, read the REST port through the config loader, and refuse project generation inside a generated project. `make new-test SOURCE=src/<pkg>/<mod>.py` creates a failing mirror test without overwriting authored tests or introducing colliding pytest prepend import names across the configured collection paths, including directory links; pytest directory exclusions also refuse uncollectable mirrors and keep ignored tests out of collision checks. Collision guidance names what to rename before retrying. Template-only targets share local-folder and clone-first guidance. The old-interpreter gate accepts the generated-project `new` refusal and still requires the Python floor in the template. Development-port documentation names the config setting and explains the standalone Astro fallback, whose port is held to the loader default. The standalone gRPC `gen` target declares its tree effect; adding it to the effect walk remains open.
- Skip dropped-result analysis for modules without an entry block; refuse fragment outputs that overlap their inputs, and a reference set that also writes CHANGELOG.md, which replaced the released sections on the second run; name unreadable packaged-helper folders with a read-access remedy. Prove baseline-lock contention with a real second process and condition-bounded waits.
- Served documentation rewrites relative Markdown links to visible corpus documents as wiki URLs, preserving fragments and block-scoped code spans. Inline code, HTML comments, autolinks and raw tags follow first-opener precedence; links stay within blocks and unmatched closing labels take linear scanning work; a destination nested past 32 parentheses is not a link, as in cmark-gfm. Reference definitions require a block start and a valid destination with only an optional title; nested links preserve literal outer text. Both llms exports apply the requested base URL. OpenAPI publication is atomic and leaves identical output untouched; the llms.txt response declares UTF-8 plain text.
- Stamp-conflict resolution binds reconstructed sides to Git’s merge outputs from stages 2/1/3, preserving clean changes from either side in merge, diff3 and zdiff3, accepts complete ASCII calendar-date lines or one leading schema insertion over the base, and preserves UTF-8 byte-order marks. One line reader refuses separators other than LF/CRLF, including bare CR. A missing stage 1 or a post-merge edit refuses resolution. Other conflicts keep their file bytes and index stages; repeat runs change nothing.
- **Finite configuration numbers** — the shared config loader refuses non-finite constants and exponent overflow throughout objects and arrays in every JSON file it reads, naming the file, the first key path and its value and counting the rest, and rejects non-finite numeric row values. Regression tests cover both config files, other JSON files, unbounded numeric rows and large finite integers. The model reply byte cap remains a positive integer; its settings entry states the memory bound.
- **Failed refactor restores are named (KEEL-ROLLBACK-1).** The doer raises
  `RollbackError` naming every unrestored file after trying the remaining files;
  the CLI reports `ExitCode.FAILURE` and a recovery step. The tool card and
  related docs state per-file restoration and its crash limits.

- Each eval report records the model adapter's declared spend basis (`billed`, `notional` or `unknown`, from config/project.json `evals.spend_basis`) beside the number of calls, and no spend or token amount, because none is measured. The report format is version 2.
  An eval run that refuses its report folder says that a report already there comes from an earlier run.
- Runtime resumes preserve gated approvals unless `execute=True`, save completed
  step results when routing fails so retries do not replay writes, and evaluate
  each reached predicate once per step visit on both engines. Final results need
  not be checkpointable. An unsaveable gated result leaves a finished-step marker
  that refuses resume until the caller inspects its effects and clears the run;
  read-only failures keep prior progress. Failed marker saves preserve both save
  errors in the routing error's cause chain, and save interrupts propagate.
  A missing finished step refuses resume.
- **Let the unit suite pass when it runs as root.** Three scanner-install
  tests and one isolation-guard test took a permission away and expected a
  refusal, which root never meets, so an agent in a container that runs as
  root saw four failures in an untouched project. The guard's test now uses a
  name no file system takes, for every user; the other three say why they are
  skipped as root.
- Record partial launcher runs with their own outcome and whole seconds unless
  the prior measured duration is over `launcher.long_after_seconds` and longer.
  Startup preserves only a duration over that threshold; a killed launcher
  otherwise leaves `incomplete` without a duration. Refuse configured farm
  statuses equal to any `ExitCode` member with a CONFIG diagnostic naming the
  key, value and member.
- **Eval help and agent declines are explicit.** `scripts/run_evals.py --help`
  describes the command without module metadata. Documentation and practice
  review reports name model-declined chunks and count them separately from
  accepted edits. The index enforcer checkpoints filtered gaps, continues
  with later gaps, and remembers visibility refusals within each invocation.
- Config-path analysis keeps complete suffix alternatives and refuses expansion or repeated self-joins beyond its work ceiling, which an expression with one alternative never counts toward. Non-assignment bindings prevent safe-path refinement, and delayed expressions retain later plain assignments in their enclosing scope; paths from for targets or walrus bindings and global or nonlocal reassignments in another function are not followed. Evaluated function annotations contribute reads. Straight safe reads before a later config-path assignment remain excluded, removing the false YAML-read finding in `scripts/audit_project.py` while retaining its JSON read. Separate safe path alternatives cannot invent a config path, and a possible config basename cannot suppress a read. Traversal depth failures across the config-path reader raise a refusal naming the source file.
- **The suite passes under a umask of 002**, the login default of several Linux
  systems. Tests of the memory scratch root made their stand-in directory with
  the session's umask, so it was open to the group and refused before the case
  under test: 15 failures in an untouched project.
- Gate refusals remain visible across namespace aliases and migration retries: `scripts/standard_checks.py` follows plain, annotated, walrus and reassigned parameter aliases of the module, accepts a named list of reads, and refuses any other use of `sys.modules`, of `sys` as a value, or of the module itself, because a later edit through it cannot be seen; `scripts/jobs/declare_no_app.py` refuses unresolved runner targets before writing, including unescaped single-character make references; `scripts/assemble_fragments.py` indexes resolved fragment paths so overlap validation uses a linear number of resolutions.
- Structure gates warn on linked taxonomy directories and retain extra_toplevel advice for other links. Child-environment helper checks reject package and module stand-ins at every dotted import prefix, across all import suffixes and search roots, and identify the search-roots key when the helper is unreachable. Missing or empty tool kinds produce one finding. Stale twin diagnostics count omitted lines. Make checks retain every pytest recipe selection, detect guard aliases and judge tracked standalone Makefiles within taxonomy directories. A nested write-shape or pattern exemption is keyed `<makefile path>:<target>`; a missing nested owner or target produces one stale finding. A project whose tracked nested Makefile has a pattern rule (Sphinx writes `%: Makefile`) adds a reviewed `make_targets.pattern_rule_exempt` entry when it upgrades. Missing git warns that standalone Makefiles were not judged. Tool and extension exclusions keep their existing scope.
- **A long question to the MCP Q&A server is answered.** The question reached
  `scripts/query_corpus.py` as a command argument, so one over 128 KiB failed on
  Linux with "Argument list too long", and any question showed in the process
  list. `agents/wiki_navigator` now passes it on stdin, which the script reads
  when its question is `-`.
- Close false assertion credit for unconsumed generators while recognizing known consuming methods, and remove requirement credit for literal-true disabled xfail tests with matching documentation. Normalize Showcase section boundaries at the first text line of top-level setext paragraphs after complete reference definitions, preserve definition paragraph boundaries, exclude nonheading blocks and nested list headings, respect escaped image markers, index comment ends and join link edits. Copy predicate state with one transactional dict memo that rolls back every mapping mutator and C-written child entries on failure. Correct the index-enforcer visibility, requested-root, status and corpus-merge description.
- **The audit's environment test passes with copier 9.19**, which sets GIT_DIR
  and GIT_WORK_TREE on some of its own git calls. The test plants a decoy in
  every repository variable and fails on the decoy, where it failed on two of
  the names whoever had set them.
- Separate manifest comments from project settings for clean updates; refuse NUL repository paths with typed loader errors; resolve traceability policy, the AAD schema owner and the doc reviewer style guide through configured keys; correct the bottom-layer import notes. The new blank lines conflict once, on this upgrade, in a project that had edited `structure.extra_toplevel` or `accountability.default_owner`: keep both the blank line and your value.
- CLI help for the documentation review, practice refactor, stop hooks and document jobs uses explicit command descriptions. A discovered argparse help check refuses module header metadata, and the interpreter-floor scope test follows nested Makefile includes.
- Share atomic publication across the five Copier document and restoration jobs through `scripts/atomic_write.py`: preserve target or saved Git modes, flush and fsync before replacement, and report a leftover temporary with an `OSError` as cause when cleanup also fails, while other exceptions propagate unchanged. Known-mode temporaries start at 0600 and receive the final mode after flushing, preserving setgid; their basename-prefixed names fit 255 bytes. Rewrite jobs refuse missing targets. Restoration still refuses occupied paths; unchanged-content publication remains a fixed point.
- Structure gates recognize make/gmake paths without treating printed arguments as calls, derive setext anchors from complete paragraphs, share one declared pyproject.toml floor reader across parse checks, optional-import checks and the interpreter guard, and read child-helper search-root defaults through the config loader. Regression tables cover block boundaries, floor-reader parity and default announcements. Missing or unreadable floors retain syntax errors; only the guard applies its 3.10 minimum. Oversized integer conversions return no readable floor. Setext scanning distinguishes complete reference definitions from prose, including wrapped definitions, and tracks tables with matching header and delimiter cell counts until a blank line or new block, including rows without pipes. Noninitial ordered markers stay in setext paragraphs. Manifest-reader coverage proves the interpreter guard reads no manifest.
- The gate runner explains why processes may remain running without `os.waitid` or `/proc`, and names the interpreter-floor reader when refusing an older Python, including its fallback floor.
- **`make gate-baseline` no longer prints a failure when it worked.** It
  showed the failing gate tests whose findings it had just recorded, then
  exited 0. It now prints one line with the number recorded, and shows
  pytest's output only when the run could not be used.
- Freshness checks HEAD and repository identity before listing documents, refuses a corrupt nested repository instead of judging its parent, and shares its read-only git runner and filter overrides through `scripts/git_tree.py`. Requirement coverage comes from `make trace` and `.evidence/traceability/matrix.json`; the freshness gate refuses the retired hand register. Read-only git preserves global ignores and filesystem path bytes; its compatibility wrapper keeps the missing-git OSError contract. A restored hand register uses the expiring tier for recorded project findings.
- `.env.example` names the variables `scripts/config_loader.py` reads, and
  `tests/integration/test_config_default_lines_docs.py` holds it to them. It
  named `LOG_LEVEL`, which nothing read, left out `OPENAI_API_KEY` and three
  others, and said "Copy to .env" where nothing in the template loads a
  `.env`; it now says how to load one. A project's file may name its own
  variables too, and fails only for one the loader reads and it leaves out.
- **A commit says what its hooks did not check.** The hooks check no types
  and run no tests, so a commit they passed could fail `make verify` with no
  warning. The new `not-checked` hook runs nothing; its line says so.
- **Run-date environment reads** — `scripts/run_date.py` reads the declared process variable through `scripts/config_loader.py` when no mapping is supplied, using the caller's checkout root. Empty supplied dates are refused on both paths through the loader's opt-in `keep_empty=True`; existing loader callers retain their empty-as-unset behaviour. Loader refusals direct the remedy to the diagnostic for the key at fault, and `for_run` refuses a missing policy with `RunDateConfigError`. Stale manifest-difference pointers for the removed auditor and canary generic entries are deleted. The gate driver, the dependency audit and the canary report that remedy as their next step, the driver with the config exit code. Explicit mappings keep precedence and each answer reads the clock at most once. Eight process-environment handoffs are removed; the generic config-read waiver ceiling falls from 13 files to 6.
- **The adoption guide says that test file names are unique across `tests/`.** Two
  test files with one base name in different directories stop the whole suite at
  collection; the guide names the error, says which file to rename, and warns
  that an update can bring such a name (KEEL-TESTNAMES-1).
- Child environment construction refuses values longer than 131072 characters before applying configured patterns; the limits guide records the remaining in-process regex runtime limit. Oversized diagnostic parts are hidden while preserving child exit failures; child environment construction applies the length cap to every final value.
- **Runtime step-cap equivalence** — Both engines share the `max_steps` configuration reader and validator. The compiled adapter counts Plan visits before effects, treats each fan-out as one visit and starts a fresh budget on resume. Its helper nodes cannot trigger the library recursion limit before the shared Plan cap; exceeding it raises the same error naming the plan, cap and `runtimes.max_steps`. Shared contract tests cover configured and explicit bounds, invalid values, dry runs, fan-out and resume.
- **Bounded-child startup ownership** — On POSIX, `scripts/resource_limits.py` holds the child behind a pipe until its watcher starts. A runner killed between the starts leaves a bootstrap that exits without executing the target. A separate error pipe preserves synchronous spawn errors, and the target retains its status, streams, signal defaults and exact allowlisted environment. Control descriptors avoid closed standard descriptors, filesystem arguments remain accepted, and synchronous spawn errors retain their types, errno and target filenames. A bootstrap that closes its channel before the exec marker raises an error instead of returning a target status. The release preserves the runner's filesystem bytes for argv and environment even when the bootstrap uses a different locale, and caught exec-time bootstrap exceptions are reported as bootstrap failures. Startup costs tens of milliseconds per child.
- **Gate test parity and scratch isolation** — A gate test holds the tool-spec and module-header effect enums equal to the runtime’s public `EFFECTS`, while each format keeps its own vocabulary. Missing, empty or divergent sources fail; in-memory counterexamples exercise independent changes to each source. Shared pytest setup fences Git discovery at the resolved basetemp parent even outside the scratch root, preserving existing ceilings for workers and allowlisted children so a stray ancestor `.git` cannot change no-repository tests.
- **Failed effectful boundary saves attempt a refusal marker.** Both runtime engines share the routing-save fallback for completed authorized writes and model calls, including fan-out and completed resumed pauses. The marker retains this run's previous state and trace (initial public state if this invocation has not saved or resumed a snapshot, empty state if that cannot be serialized), so agent approval checks reach the engine refusal. Its message names the step, plan and checkpoint, requires inspecting what was written or spent, and states that clearing restarts from the first step and repeats earlier steps. Result saves precede fallback reads; a failed context read still permits the marker attempt. The original error is raised, and its own causes are preserved. No checkpoint is saved before a body runs; incomplete steps and pauses retain their retry rules. Healthy boundaries add no read or extra write; failed effectful saves add at most one context read and one marker-save attempt. If that save fails too, the older snapshot remains and resume repeats the step. Read-only and dry-run visits add no marker write. Failed checkpoint clears and event callbacks can also repeat finished steps.
- Agent tool-report tests parametrize each harness once per test
  (`tests/unit/agents/test_tool_report_fields.py`), preserving the reviewer-only
  cases without combining fixture and indirect parametrization.
  MCP tool calls validate flat schemas before dispatch: property types,
  required keys and extra keys when `additionalProperties` is false
  (`tests/unit/mcp/test_protocol.py::test_each_json_value_against_each_declared_type`
  and `test_extra_missing_and_required_arguments`).
  Validation refusals return `isError` directly and `-32602` over stdio
  (`tests/e2e/test_mcp_stdio.py::test_invalid_action_arguments_are_refused_over_real_stdio`).
  Unsupported nested constraints refuse registration rather than being enforced
  (`tests/unit/mcp/test_protocol.py::test_nested_schema_keywords_are_a_registration_refusal_not_a_silent_pass`).
  Both MCP entries report refused tool schemas and return `ExitCode.CONFIG`
  before serving (`tests/integration/test_mcp_servers.py::test_a_refused_tool_schema_is_reported_before_the_server_serves`).
  Mixed-type schema keys are refused at registration and after registration
  (`test_a_malformed_schema_is_refused_at_registration` and
  `test_a_schema_malformed_after_registration_refuses_the_call_and_keeps_serving`
  in `tests/unit/mcp/test_protocol.py`).
- Frontmatter readers share exact three-dash delimiters; check A reports every duplicate or quoted top-level key and leading byte-order mark with its repair. Quoted keys retain colons through doubled single quotes and double-quoted backslash escapes. Stamp writers and the freshness reviewer refuse malformed updated keys by path on every stamped document, regardless of governance. Audit freshness promises a restamp only for documents the writer accepts and names its repair otherwise. Duplicate checks preserve keys across plain Markdown and raw template statements, separate only alternative Jinja if branches, and retain enclosing keys through nested branches. Make-effect diagnostics redact token-shaped recipe and policy names.
- **Retired-file summaries count each path once.** `scripts/jobs/keep_edited_retired.py` assigns each judged path one outcome: kept, left deleted or failed. A failed carry counts as failed even when its old copy remains on disk, so the three outcome counts sum to the distinct paths judged. Prune summaries also count a failed label removal or restoration once; multiple diagnostics for one path remain visible. Failure exit codes and disk operations are unchanged.
- **Child environment checks add bound receivers and parent-to-extra parameter flow.** check_X preserves every direct spawn refusal and adds two expiring-tier rules: once-bound imported module/attribute receivers and literal dynamic imports, and visible parent-environment arguments reaching build_child_env(extra=...) through local undecorated functions. Iterative cached walks bound cycles; unusable tier configuration retains each finding, and an empty flow scan fails. Methods as forwarders, factories, computed names and cross-module values remain limits. Shell-spawn coverage confirms the existing REEXEC_LINE rule.
  **Child environment flow avoids false argument links and recursive attribute keys.** Only real, unrebound parameters link caller values; positional mapping stops at unpacking. Flat receiver keys tolerate deep attribute chains, and default dependency and parent-value walks are reused across callers. The guide preserves direct-rule refusals and states that parameters copied into locals are not followed.
- **A `[local]` target can no longer reach a wider one through a make call the reader missed.**
  check_W and `scripts/run_make_target.py` now read a call to make inside
  `$(if ...)`, `$(foreach ...)`, `$(call ...)` and `$(shell ...)`, in a variable
  the makefiles assign, and behind `timeout`, `sudo` and the other wrappers, and
  follow its goals. `$(MAKE) -sC sub`, a goal the shell builds, make handed to a
  program the check does not know, and a rule named by a variable that can stand
  for the target (`$(M): fmt`) are unresolved: check_W warns and the gate runner
  refuses the target. Two shapes are new check_W errors: a line that expands to a
  rule, such as `$(NOTE)` for a `define` block holding one, and a `$(shell ...)`
  that runs make while the makefile is read.
  **Hand step for existing projects:** a recipe that passes the text of a make
  command to a program of its own, such as `log "run make x"`, is refused by the
  gate runner; print it with `echo` or `printf`.
- **The README names the Node version by `toolchain.node_major`** in
  `config/project.json`. It named `.github/workflows/ci.yml`, which a project
  that answers `ci_pipeline=gitlab` does not have.
- **The last hand-written file replacements use the one atomic writer.**
  `scripts/launch.py`, `scripts/scan_secrets.py`, `scripts/install_scanner.py`
  and the file checkpointer in `runtimes/` each held a copy of what
  `scripts/atomic_write.py` does. They call it now, with the mode each file had:
  the run record, the scanner record and a snapshot stay private to their user.
  A failed write that leaves a temporary file behind names it. The new
  `tests/integration/test_atomic_write_gate.py` fails a new hand-written copy in
  the template; it does not judge a generated project's own code.
- **`make gate-baseline` works in a checkout on NFS.** It locks the project
  folder so that two runs cannot lose each other's work, and NFS refuses that
  lock on a folder, which ended the run in a traceback. Where the file system has
  no such lock it now says so in one line on stderr and goes on, through `scripts/atomic_write.py` `lock_folder`. A lock
  another run holds is still honoured.
- **The Astro site shows the project's own name.** Its header, page titles,
  description and footer said `project_keel` in every generated project. They read
  `name` from `config/project.json` at build time, through
  `src/frontend/astro/src/lib/identity.ts`; a missing or empty name fails the
  build. An update brings this in; where you renamed the site by hand in
  `Layout.astro` or a page, resolve the conflict by taking keel's side.
- **The refactor gate runs on the gate runner's own make supervisor.**
  `scripts/apply_refactor.py` held a copy of the supervised runner in
  `scripts/run_make_target.py`, and the copy had missed a fix: it built make's
  environment from the `child_env` policy of the checkout the script is in, not
  of the project `--root` names. The runner takes a `before_exec` hook, through
  which the refactor journal still records the process group before make starts.
- **A second agent run is refused while the first one works.** Two `--execute`
  runs of the documentation reviewer, the practice refactorer or the index
  enforcer on one root shared a snapshot, so the second resumed the first one's
  work, made the same model calls and wrote beside it. A run holds its key
  (`Checkpointer.hold`), and another exits 2 naming the snapshot and saying to
  wait. The lock is the kernel's, so a crashed run never blocks the next.
- **`scripts/apply_refactor.py` refuses a spec whose edits a file already
  holds.** An insertion keeps its own anchor, so applying it twice inserted it
  twice. An empty `find` and one whose matches overlap are refused too.
- **A gap fill no longer stores a blank reply as a finished summary.**
  `agents/index_enforcer` raises `SummaryRefused`, names the gap and keeps the
  snapshot, so the next run asks for that gap again. A rebuild drops a
  blank summary an earlier version stored, so its gap is listed again.
- **`declare_no_app.py` names a smoke test it cannot parse.** A
  `tests/smoke/test_app_runs.py` with a syntax error ended `copier update` in a
  traceback; the job now exits 1, names the file and the edit to make by hand,
  and writes nothing.
- **check_Q reads an anchor on a link to a folder.** `docs/#gone` and
  `../#gone` passed whatever the anchor was; both are now read in the folder's
  `README.md`, as `docs/README.md#gone` already was, so a project with such a
  dead anchor gets a new error naming the file and line.
- **An agent runs under the step cap of the checkout it works on.** Given another
  root, the agents took `runtimes.max_steps` from the checkout their code sits
  in. A root with no `config/project.json` still takes this one's.
- Check M reads a file-level `noqa` that follows a byte-order mark, as Ruff does, and `make exit-codes`
  reads a script that opens with one.
- **`make gate-baseline` leaves no test process running.** A process a gate test
  started outlived the recording, and a run past its time limit ended pytest
  alone; the run now ends every process of its tests' session.
- **The help check says when it reads a `grep` only in part.** `check_P` passed a
  `help` recipe whose `grep` had a flag after its pattern (`grep -E 'p' -v`), or
  piped into a later `grep` with a long flag or an unquoted pattern, though such a
  recipe can hide annotated targets. It now warns that parity is unverified.
- **A GitLab-only project ships no GitHub workflow** — With `ci_pipeline: gitlab`
  the template left `scheduled.yml` and `pages.yml` under `.github/workflows/`,
  where GitLab never runs them. Generation leaves both out, and an update
  removes each one the project left as rendered and keeps and names an edited
  one. The nightly documentation review is `python3 scripts/jobs/review_docs.py
  --json` under a GitLab pipeline schedule, or `ops/scheduled/`. Nineteen cases
  of `tests/integration/test_install_sources_gate.py` that failed in every
  GitLab-only project, because they copied an absent `ci.yml`, now run there.
- **A red scheduled canary says why.** The workflow's upload found no file: the
  kept projects sit in the hidden folder `.canary`, and `upload-artifact` skips
  hidden folders unless told otherwise. It now takes them, and `make canary`
  prints the last 60 lines of a failed project's log on stderr, so the cause is
  in the job's own output too.
- **A test session short of memory says what to remove.** When the memory
  scratch root has less than `tests.memory_scratch_min_free_mb` free, the
  session runs on disk, and nothing removed what earlier failing sessions kept
  in memory. pytest's `scratch:` line now names that directory when it exists.
- **A large `models.max_reply_bytes` no longer fails the read.** The
  `openai-compatible` adapter asked for the whole cap in one read, so a server
  that sent no length ended the call in a `MemoryError`; it now reads in pieces
  of 64 KiB. A cap past `sys.maxsize` is refused when the config is read.
- Check K refuses `@frozen(**options)` as proof of a frozen config, because the options can hold
  `frozen=False`.
- **An impossible `updated:` date is refused.** `2026-02-31` and a date in
  non-ASCII digits passed `make doc-review` as fresh stamps, and
  `make restamp-docs` compared with them; both now name the document.
- **The shell gate steps over `env --argv0`.** A script that opens with
  `#!/usr/bin/env -S -a name bash` was read as a script of `name` and skipped;
  it is now judged as the shell script it is.
- Bind model timeout and reply limits to an explicitly requested checkout in the shared registry, four planning agents and the session-counted MCP Q&A, refuse `root` in eval model options, export the root scope through the models package, preserve script identity across import names, and reject blank triage replies as `IncompleteReply` without changing model prompts.
- **The corpus keeps a link that wraps over a line end.** `build_corpus.py`
  read links a line at a time, so a link whose text, address or title wrapped
  was checked by check_Q and left no edge. It now reads paragraphs, as check_Q
  does; the next `make site-data` adds the missing edges.
- A test fails an nginx edge that forwards to a port other than the one
  `config/project.json` configures.
- **The Quickstart generates a project that has the commands it lists.** The
  `copier copy` commands in the README and the generate guide rendered the
  newest release, v0.3.0, which has no `make setup`. They now carry
  `--vcs-ref HEAD`, and `tests/integration/test_canary_wiring.py` fails them
  while the newest release lacks a listed make target and the flag is missing,
  and again once a release has every target and the flag is still there.
- **`openapi.json` declares the media type of `/llms.txt` and `/llms-full.txt`**
  — Both were declared `application/json`; they answer `text/plain` and
  `text/markdown`. A project with the showcase that commits an `openapi.json`
  runs `make openapi` once after the update.
- **The LangGraph engine runs every plan the in-process engine runs.** An edge
  to or from a step that does not exist, two steps with one name and a plan
  that starts at `END` stopped it before the first step. It now runs the first
  step of a name, ignores an edge no run follows, and raises `KeyError` only in
  the run that takes an edge to no step.
- Bound bootstrap exec-error diagnostics by size and time after diagnostic bytes arrive, deliver bootstrap payloads non-blockingly under the caller's startup deadline, preserve timeout classification with child and descriptor cleanup, and reject MCP tool declarations whose required parameters are undeclared.
- The downstream audit names ignored inputs and `.jinja` sources in its not-checked report without changing its checks or exit codes.
- **A document link in the wiki keeps the site's base path in live mode** — With
  `PUBLIC_BASE_PATH` set and the live API, a link the API resolved to a wiki
  entry led to the root (`/wiki?id=…`) and answered 404. The renderer adds the
  base; a static export's links, which already carry it, are unchanged.
- A Python file nested too deeply for the parser is one error that names the file. It stopped each check
  that reads Python, which hid their findings on every other file.
- OpenAPI export reports an unusable project identity as CONFIG (14) naming `config/project.json`, not as a broken app, and leaves the published contract unchanged.
- Give make recipes one persistent, ignored npm cache and preserve the lower-case `npm_config_cache` override through Python children, including npm audit; the exported default outranks `cache=` in `~/.npmrc`.
- **The release canary can pass.** Every scheduled run failed at `verify` for
  two faults of the canary itself. The scratch root is an ignored folder of the
  checkout, so the stamping task of a fresh render asked the checkout's git
  which documents to stamp and got none; `scripts/canary.py` now stops git at the
  run directory. And its commits, `canary: fresh render`, broke the project's own
  commit-subject rule; they are `chore:` commits now.
- A generated project that writes the packaged child-environment copy (`packaged_child_env.path`) passes
  the config-reads, pattern-allowlist and settings environment-variable gates on it. A copy that verifies as current takes its source's
  allowance; an edited or stale one is judged as the project's own code.
- `scripts/jobs/stamp_docs.py` leaves a document alone when its `schema:` line names an older version `check_A` still knows. It refused every such document, so the first release to add a second document version would have failed the update of every project, against ADR-K-0028's rule that a file moves when it is next edited.
- The project audit matches findings across moved locations inside checker messages while retaining occurrence counts and nonlocation numbers, and replaces invalid bytes in child text output without changing the child's verdict.
- A generated project that adds its own `effect` or `rerun` word to `config/module_header/module-header.schema.json`, or a `tool_effect` word to `config/tool_spec/tool-spec.schema.json`, no longer fails keel's own tests. They ask a project only that keel's words are still there.
- A `config/project.json` that `check_structure.py` refuses no longer adds one error per spawn whose
  `build_child_env` could come from a packaged copy the file declares: one line counts those spawns as not
  judged. The refusal still fails the run, and a spawn with no `env=` is still reported.
- `scripts/new_test.py` passes ruff's import order in a project whose Python floor is 3.11 or later, and
  starts on 3.10: it imports `tomllib` or `tomli` where it reads `pyproject.toml`.
- A goal of `make verify` that uses the terminal no longer hangs the gate. The
  kernel stops a background process group that reads its terminal or changes
  the settings, and nothing continued it. Each goal runs in a session of its own
  and cannot open `/dev/tty`, and `PAGER` and `GIT_PAGER` are `cat` for its
  goals.
- check_M also refuses a `# ruff: disable[CODE]` comment that nothing closes, and a `# ruff: file-ignore[CODE]` comment, when a code is not declared for that path in `config/practices.json` `rulesets.ruff.per_file_ignores`. Such a comment hides a rule for the rest of the file, as `# ruff: noqa` does. A project that has one sees a new error naming the file and line: declare the code, or close the range with `# ruff: enable[CODE]`.
- The README of a project whose CI is GitLab alone no longer lists `.github/`, a folder that project does not get.
- Evidence and eval runners refuse unavailable git inside a repository before writing reports or removing stale artifacts; outside a repository their no-git behavior is preserved.
- The first `make verify` of a generated project no longer fails its secret scan on `config/shipped-targets.json`. The scanner took the digest of the `secret-scan` target for a key; digests are now written in groups of four digits. A project that already committed the old record keeps the finding in its history: excuse it under `secrets.scanner.exclusions`.
- Refuse launcher state checks, duration reads and scanner-record checks (the scanner installer's too, before any download) when git is missing inside a repository; preserve their behavior outside repositories.
- Harden gate scope against comment-shadowed frontend settings, hidden dependency skips, newer interpreter syntax and empty check-range scans; derive old-interpreter probes from the declared project minimum and select format-owner checks in the integration tier.
- `scripts/template_snapshot.py` hides only the lines of a failed git command's output that hold an `@`, where one such line hid all of them.
- Update jobs report unreadable inputs and unfinished index changes, restore retired files after judgement failures, count carries separately and supervise migration steps with existing tool limits; read-only Git rejects unrepresentable filter overrides and unreadable snapshots.
- Refactor application refuses non-string or conflicting edits, duplicate spec keys, net no-ops, unreadable spec values and unreadable spec files; anchor errors identify the edit and file, gate runner and filesystem failures report their verdict and transaction state, and the editing agents stop on a gate error.
- Audit report refusals omit untrusted values; ownership JSON includes unknown gaps and refuses an absent corpus; the update prediction reads a config key absent at the base as an update rather than a merge, records an unreadable retired file, and claims no deletion for an entry it did not copy.
- Gate helpers refuse truncated Makefile expansions, swallowed pytest statuses, unguarded full runs, inherited Git overrides, malformed GitLab dependencies, empty workflow inventories and traceback-only isolation events. The Makefile judge refuses any other command on the recipe line that runs the full pytest, and any runner around it but a plain 'sh -c'; put the other command on its own line.
- The realness gate follows called local helpers, module usefixtures marks, literal dynamic fixture requests and imported fixtures, `*` imports and `name=` fixtures included, and tiers direct pytest MonkeyPatch use as mock; fixture cycles continue lookup in outer scopes, and a `*` import it cannot read fails the gate.
- Refuse partial Markdown walks and empty checkout selectors, report malformed installed requirements and unreadable canary inputs as refusals, keep failure reports on one line, and read interpreter-floor metadata as UTF-8 regardless of locale.
- SIGQUIT (Ctrl-\) leaves no goal of `make verify` running. It ended the
  evidence writer alone; the watcher of each goal now kills it.
- Refuse empty launcher roots and invalid model names, preserve unreadable duration files, report discarded malformed entries, share production farm outcome decisions with the tested helper, and record no duration for a farm submission that ran, whose time includes allocation wait, keeping an earlier measured record.
- Refuse ambiguous gate inputs: normalize baseline paths before consulting git, reject empty eval roots and invalid preflight app directories, diagnose missing git, preserve inherited memory caps, reject malformed criteria, classify parser resource failures, and return failures when refactor execution judges no work. Align HTML block tags with CommonMark 0.31.2.
- The two jobs that write document stamps, `stamp_docs.py` and `restamp_docs.py`, now stop with exit 2 and name the folder when one cannot be listed, instead of skipping its documents. Outside a git work tree only for `restamp_docs.py`, which otherwise asks git.
- `make setup` finishes in a project whose path contains a space. It passed make the absolute path of `.venv/bin/python`, which the recipes split, so the secret scanner and the npm packages were never installed.
- Strengthen install-source, whole-value regex, committed-secret and evidence-record gates with synthetic regressions; cover banned-API policy refusals and keep inherited run dates valid across midnight.
- Strengthen comment boundaries and run detection, documentation and exit-message guard coverage, exit-helper inventories, and refusal of empty pytest parameter tables.
- The generic-solution and coding-practice advisors report scan coverage and refuse empty scans. Golden-value collection includes nested and named expectations, parametrized expected values and mock calls; uppercase lookup tables remain candidates. Practice statuses use exact validated switches, deferring every advisory practice still exits 0, an unusable practice list is refused with exit 14, and resource calls are found across binding shapes and import aliases unless a context manager closes them.
- Refuse blank checkout roots in the index enforcer and MCP root helpers; refuse undefined practice ids before executing a refactor, and warn on dry runs.
- Refuse empty corpora, negative link limits and broken linker inputs, never read a corpus behind an unsearchable folder as absent; align index traversal and root-relative titles, refuse unreadable index sources and missing export corpora before publication, and keep the jobs roster and its template twin aligned.
- check_M no longer lets a `# practice-ok` on one ruleset entry hide a setting `pyproject.toml` does not declare at all: a missing setting is waived only by a pragma on a table header or on a line of its own that is not directly above a setting.
- **A generated project with a Python floor of 3.14 or higher passes its lint
  and format checks.** Its `pyproject.toml` sets ruff's per-file target `py313` for
  `scripts/`, because ruff's py314 style drops the parentheses in `except (A, B):`
  that those files keep; other shipped files are written so that both targets
  format them alike. A script the project adds under
  `scripts/` is held to `py313` too; its code elsewhere is judged at its real
  floor. The shipped tests no longer shadow the `sentinel` builtin of 3.15.
- A commit hook run by Python 3.6 reads a config that lists `transports.rest.cors_origins` instead of ending in a traceback, and a gate fails a hook script that calls a method 3.6 lacks.
- Refuse a blank path or app-folder argument with exit 2 in the commands `tests/unit/scripts/test_blank_path_arguments.py` lists, instead of reading the current directory or ending on a traceback, and name a blank checkout folder without its host path; give the canary step and scanner download time limits an upper bound; refuse an unreadable `pyproject.toml` in the Python version guard; and print the shell helper's failure message as one line.
- Keep the live-server termination guard installed while the server group is being stopped, signal no server or MCP server that was already reaped, refuse a route walk that finds no route, and test every branch of the frontend lockfile check.
- The realness gate counts a fixture whose `autouse` is computed or unpacked as autouse, and the Makefile judge refuses a `define` of a pytest input or shell startup variable, and an `endef` that is indented or carries a comment.
- check_K warns about a frozen-config marker comment that no class carries.
- check_H warns that `layers.backend.python` was not compared when no `project.requires-python` string is read from `pyproject.toml`.
- **A stopped agent loop is reported, not a traceback.** A journal conflict, a
  busy lock, a tree that may be unrestored or a run past `runtimes.max_steps`
  ends `scripts/doc_review.py`, `scripts/refactor_practice.py` and
  `scripts/hooks/on_stop_doc_review.py` at exit 1 in three parts. Both runtimes
  raise `StepCapReached` for the cap and `ResumeRefused` for a resume with no
  checkpoint. `scripts/cdmon_sync.py` and the three commands declare
  `effect: writes` and `rerun: unsafe`.
- A project generated in a folder that a repository above it ignores is stamped with the generation day. `scripts/jobs/restamp_docs.py` asked that repository for its worklist, got an empty one and left the template's dates, so the project's first commit was stale.
- check_V sees a write through an imported or aliased `os`, `shutil` or `pathlib` name, `os.open` with a writing flag, `Path(...).open` in a writing mode, `io.open`, and `os.utime`, `os.chown`, `os.lchown` and `os.mkfifo`.
- Read the exact tool pins from the parsed `dev` extra and the ruff hook revision from its own pre-commit repository, so a comment can no longer stand in for either, and test every refusal of the full-gate option allowlist.
- Module headers that put a space before a key's colon (`visibility : restricted`) are read as that key inside the header block, up to the first blank line; below it such a line is prose, and no line below it overrides a key the block states.
- A `tokens.config_marker` that is not a string, and a `tokens.stdlib_exception_modules` or `tokens.tensor_base_types` that is not a list, are refused naming the key instead of being read as unset.
- check_W refuses a write guard that names an unattended variable only outside its test commands (`test`, `[`, `[[`, `case`), for example in the refusal message.
- Ctrl-Z pauses the goals of `make verify` together with it, and `fg` continues
  both. The goals ran on while the gate was paused.
- **The child-environment and dual-import gates judge more entry and import
  forms.** Entries are judged in the folders check_X scans, `tests/` apart, and a
  nested script imported under two names must register itself;
  `scripts/module_identity.py` shares a nested script under each of them.
- `test_script_copy.py` reads a copy list from a `conftest.py` instead of running the file a second time.
- check_D warns about a committable Python file under a code root in a directory whose name every check skips, such as `build` or `dist`.
- A project generated with `backend_python` at `>=3.11` or higher passes its first `make lint`. ruff sorts `tomllib` elsewhere from 3.11, and `scripts/new_test.py` imported it at the top, which also stopped `make new-test` on 3.10.
- Gate evidence is red, with the reason `checks-failed`, when its own `checks` block holds an error, and its goals run under the shared supervisor of `scripts/resource_limits.py`, so a stopped writer leaves no orphan process in a goal's session and a goal that leaves a process running in that session fails.
- **The realness gate stops failing ordinary code.** A `*` import of a module
  with a computed `__all__` is refused only when a test depends on a fixture it
  may bind, and one of a compiled extension is passed.
- `test_check_venv.py` passes in a project that removed or edited its `grpc` extra.
- Ctrl-C ends `make canary` at once: queued projects are not started, and the
  running ones are ended with everything they started. It ran every queued
  project first. A step past its timeout now ends its gate's goals too, each of
  which has a process group of its own (keel checkout only).
- `make secret-scan` refuses a shallow clone with exit 13 and names
  `git fetch --unshallow`. It called the history clean having seen only the
  fetched commits. The CI files keel ships already fetch the full history.
- A commit no longer prints hundreds of `MENTION` lines. The doc-review hook and `make check-docs` count the backticked names that resolve to nothing, and `make advise` lists them.
- The README's Prerequisites names the shell tools the shell gates need.
- **`check_practices` refuses a token list of the wrong shape.** `tokens.provider_constructors` or `tokens.acquire_apis` that is not a list of strings in `config/practices.json` now ends at the config exit, naming the key.
- The commit-subject refusal lists the types to choose from, and the endpoint gate prints the `@pytest.mark.endpoint(...)` line a scenario needs. Both named only the rule, so the reader had to search for the words.
- **Resuming a run whose saved practice is not a string is refused.** `practice_refactor` refuses the saved run and names the snapshot to remove.
- A file `copier update` kept because you had edited it stays removed once you
  `git rm` it, as the update's own line advises. The next update step put it
  back while the update was uncommitted.
- A file `copier update` puts back keeps the group write permission the umask
  gives every other file, so a checkout a group shares stays writable.
- A project whose path contains a space passes its own test suite. 43 tests failed there: they handed make, or a `#!` line, the unquoted path of `.venv/bin/python`.
- **A `backend_python` answer with an empty clause is refused at the question.** A leading, doubled or trailing comma, as in `>=3.14,`, or an answer of only spaces reached `requires-python`, which ruff cannot parse.
- **The test session drops more of the parent's Git settings.** Templates, the program directory, the attribute source, the external diff driver and the commit identity no longer reach the tests' own repositories.
- `copier update` resolves a conflict that is only a document's date in a
  repository with sha256 object names too. The job exited 2 there.
- The README no longer says `models/` can be deleted. Following its steps left `make typecheck` and the unit tests failing, because agents, evals, `mcp/` and `scripts/` import that package.
- The `pip install` command that `make check-venv` prints runs as pasted when the path of the project contains a space.
- The `openai-compatible` model backend accepts a complete reply whose
  `finish_reason` is `eos`, a value some servers send where others send `stop`.
- `make canary` names the configured `changelog.path` when that file cannot be read,
  and `check_corpus.py` reports a dangling link at `wiki/corpus.json` as broken
  instead of passing it as not built yet.
- Search over the project's index reads words in any script: Cyrillic and Hindi
  text was never found, and `résumé` matched a search for `sum`. Text written
  without spaces, such as Japanese, is found by its whole run only.
- **The CI adapter check reports a YAML file it cannot load.** An invalid date,
  an over-long integer, a bad `!!bool` or `!!timestamp` value and undecodable
  bytes are a fault naming the file, not an exception.
- Report a model backend that is present and fails (a CLI that exits non-zero, an HTTP
  error, an unreadable reply) with exit 1 and a next step instead of a traceback; the
  adapters raise `models.ModelError`, a `RuntimeError` subclass, and the triage hook
  also reports a model call ended at its limit.
- `make setup` refuses a blank frontend app argument before it installs anything, instead of installing and then failing in the doctor.
- `scripts/apply_refactor.py` refuses a spec whose second run would turn a file into a third text, and matches a spec written with CRLF newlines.
- **A document name the output encoding lacks is listed escaped.** Under an
  ASCII locale, `restamp_docs.py --check`, `stamp_docs.py` and `review_docs.py`
  print the name with backslash escapes instead of a `UnicodeEncodeError`
  traceback.
- `openai-compatible`: a `models.timeout_seconds` past about 2147483 seconds no longer
  ends a call at once or early on Python 3.11.
- **`check_corpus.py` sees a build that depends on hash order.** Its second
  build runs in a child process under another `PYTHONHASHSEED`.
- **The MCP action server relays a doer's error without host paths.** A
  checkout root reads as its folder name and the home folder as `~`; the rest of
  the message is unchanged.
- Two files in one folder with names outside ASCII no longer stop the corpus
  build with one id for both. The id of such a file now holds its letters; ids
  of ASCII paths are unchanged.
- Refuse a NUL byte in the path settings that already refuse a `..` part, such as
  `canary.scratch_root` and `tests.scratch_root`.
- Raise `IncompleteReply` for a blank synthesized wiki answer instead of returning it as the answer.
- The README of a generated project names the CI file that ships: a GitLab-only project lists `.gitlab-ci.yml` and no `.github/` folder.
- `make trace` and the end-to-end coverage gate read markers added to `pytestmark` by `.append`, `.extend` or `.insert`.
- `scripts/apply_refactor.py` refuses an edit whose `content`, `find` or
  `replace` is not a string, and one that gives `content` beside `find` and
  `replace`. A model reply with `"content": null` beside its find and replace
  used to replace the whole file by the text `None`.
- Refuse an ordinary step result that is neither a dict nor `None` with a `TypeError` naming the step and the type, through one validator on both engines.
- The gRPC server no longer shares its port. A second server on the same port
  used to start, exit 0 when stopped and take part of the first one's calls; it
  now ends with FAILED and names the address, as any address that cannot be
  bound does.
- Refuse a `transports.rest.cors_origins` entry that differs from the origin a browser sends: a zero-padded port, an IPv6 address not compressed, or `%`, `,` or `;` in the host.
- A `tests.cache_dir` directory that cannot be searched is refused for its permissions, not reported as not git-ignored.
- Fragment assembly refuses a reference output that resolves to the configured changelog, `config/project.json` or `config/practices.json` before publishing, also when changelog fragments are disabled.
- The project audit and the template snapshot it shares with the canary end a child they start themselves that runs past `audit.child_timeout_seconds` or writes past `agents.tool_max_output_bytes`, the update's tasks included, and fail naming the command; the git calls made through `scripts/git_tree.py` and the `git status` that lists the checkout's changes have no such limit.
- An MCP server whose client goes away before its answer is written now ends the
  session and exits 0, as it does when stdin closes, instead of failing with a
  traceback.
- The `declare_no_app.py` update migration names the line, not only the byte position, when a smoke test or a Makefile is not UTF-8.
- The project audit lists a file under a folder it cannot search, and a pipe, socket or device, as not checked instead of treating the first as deleted and dropping the second without a word.
- An MCP request that holds `NaN`, `Infinity` or a number past the largest float
  is answered with a parse error, -32700. An id of that kind used to be echoed,
  which made the answer a line other JSON parsers refuse.
- What an MCP tool handler prints goes to stderr, never into the JSON-RPC answers
  on stdout, and an MCP server refuses to start with two tools of one name: both
  were listed and only the last could be called.
- `apply_refactor.py --json` leaves out `applied` when the child environment is refused, so the doc reviewer and practice refactor stop instead of asking the model for every later chunk.
- `POST /things` answers 422 for a value no JSON answer can hold: `NaN`, a number
  past the largest float or half a surrogate pair. FastAPI repeats the refused
  value in its 422, which failed, so the client got a 500 and the log a
  traceback. `api/rest_fastapi/app.py` covers every route's validation errors.
- The practice refactor declines only the chunk whose model reply is nested too deeply, and logs why, where the whole run stopped.
- `api/rest_fastapi/serve.py` ends with FAILED and names the address when uvicorn
  cannot start, for example on a port in use; it used to end with a status the
  exit-code list does not hold. A `--port` outside 0 to 65535 is refused, where
  99999 used to serve on another port.
- The make-target runner reads the gated tree, and starts its watcher process, under that project's child-process environment policy, so a project that names a credentialed value is no longer refused by the policy of the checkout running the runner.
- The empty-selection test finds test tiers in every makefile the root Makefile includes, not only the root, and fails naming an include it cannot read.
- The on-stop hooks take any payload: bytes that are not UTF-8 and a closed stdin
  used to end a dry run with a traceback and exit 1, though a dry run never blocks
  its event. A triage reply that UTF-8 cannot hold is printed with an escape
  instead of being lost.
- The index enforcer stores a model's summary on one line. A reply of several
  lines was stored as it came, so a heading in it became a heading of
  `wiki/llms.txt`.
- The check that pre-commit's `python3` hooks run under the old interpreter fails a hook it cannot read, such as a quoted, list, block or two-line entry, instead of skipping its script.
- Concurrent requests to the showcase API no longer slow each other down: 16
  searches from four clients took 21.8 s and now take 3.2 s, as from one client
  (measured over this repository's corpus). One thread at a time reads the tree.
- A generated project's own suite passes on a machine without Node.js: the
  browser preflight test that runs the real probe now skips there, as its
  neighbours do.
- The release canary's fresh path runs the commands of the README Quickstart in the generated project, from a closed list, so a Quickstart that fails for a new user now fails the canary.
- `api/edge_nginx` says which nginx its configuration needs: `http2 on;` is
  refused by nginx 1.24, which some distributions still install, and the older
  spelling is named beside it.
- A question to git about a project never starts the file watcher that project's own git config names (`core.fsmonitor`). `scripts/git_tree.py` turned it off for some commands only.
- **A project's own GET route may ask for a token.** The showcase's contract test
  judged every route of the app and failed one that answers 401. It judges the
  showcase's routes, still at 200 alone, and `tests/e2e/test_rest_over_socket.py`
  holds every GET route to a status and media type its contract declares, whatever
  they are; it follows no redirect and reads no body, so a stream does not hold it. The
  tests that run the REST app from a scratch directory copy its whole folder, so
  a module beside `app.py` no longer breaks them, and
  `tests/unit/backend/test_showcase.py` passes when it runs alone.
- The `openai-compatible` adapter says a model is absent (`ModelUnavailable`, which the
  doc-review, refactor and on-stop tools skip with exit 0) only when no server is there:
  unknown host, no route, connection refused, or a lookup or connect that does not end in
  time. A refused certificate, a proxy that is down or refuses the tunnel (`ProxyFailed`)
  and a stalled TLS handshake fail the run and name the cause's class. A set-up that was
  skipped in silence before now fails.
- A model call that fails ends an agent's command line in one line, never a traceback: a model
  process that exits with an error, runs out of time or writes too much, and an endpoint that
  answers with an error. `models.ModelError` is the shared class; an adapter you added should
  raise it, or a subclass, instead of `RuntimeError`. An unknown `--model`, or one the settings
  do not allow, is refused with exit 2 before the run starts.
- A structure check that adds a module global which run_checks does not reset fails a test, so no answer from one run reaches the next run in the same process.
- A new project whose Python floor is 3.14 or later passes its first `make lint`.
  ruff takes its target from `requires-python` and from 3.14 on rewrites
  `except (A, B):`, so 42 files keel ships were reported as unformatted. `make fmt`,
  `make fmt-check` and the commit hook name `py310`, keel's own floor. Both
  spellings pass, so a project that already reformatted its files changes nothing.
- **A transport can import `src/app`.** `from app import X` in a transport found
  `api/rest_fastapi/app.py` when an editable install listed `src/` after the entry
  script's folder, and always under the end-to-end server. `project_imports` puts
  the checkout, `scripts/` and `src/` ahead of the checkout's other folders, and the
  tests start the app under the name and the import path `serve.py` gives it, `api.rest_fastapi.app:app`, so an import inside a
  startup or a handler finds the package too. Shipped tests put the transport's
  folder last on the import path, so a test of `src/app` run after them finds the
  package. A server started as `app:app` from the transport's folder still takes
  the name. `serve.py` no longer blames the port alone for a failed startup, `make
  help` says which frontend proxies `/api`, and the README lists each file that
  replacing the example touches.
- Keel's own checks no longer pass or flag code wrongly in several cases: a `pytestmark` change whose order cannot be read now counts as not running, gate scope follows every import form and ignores a hook's trailing comment, aliased `closing` and `dataclass` imports are recognised, only the compared fields of a dictionary case count as expected answers, a FIFO at the refactor journal lock path is refused without blocking, and the generate-and-upgrade guide in a new project states which Python `scripts/` is held to.
- `agents/triage` and `agents/wiki_navigator` refuse a blank model reply with
  `models.IncompleteReply` instead of returning it as an answer. In the evals, a recorded
  blank reply for one of them is a case error, not a low score.
- The agent surface's `/ask` answers 422, not 500, for a question that is `NaN`, past the
  largest float or half a surrogate pair, on any app it is mounted on.
- Two more readers use keel's own limit of 100 nested JSON containers, so every
  Python gives one answer: an MCP tool result nested deeper is a tool error, and
  a `_comment` in a config file nested deeper is named by its line.
- The roster and check catalogue checks read a Markdown table as GitHub renders it. A row without outer pipes, or indented by up to three spaces, is checked, so one that names a missing script is reported. A table whose delimiter row and header differ in width is not read as a table. A table inside a list item or a quote is read when its header is indented by at most three spaces after the list or quote markers on the same line. A table nested deeper in a list is not read.
- A gate goal that runs beside the others and leaves a process writing without
  end is now reported and that process ended. On a Python without `os.waitid`
  (macOS before Python 3.13), Ctrl-C now also ends what a goal started and
  that ignores the interrupt; the gate can take up to twice
  `make_targets.gate_stop_grace_seconds` to stop there.
- The canary and the project audit now say more of what their copy of the template checkout leaves out, though not an untracked pipe, socket or device, nor a rename git does not list because it changes only letter case. A tracked or changed path they cannot read, a pipe, socket or device at such a path, and a copy that fails stop the run with exit 2 and name the path. A tracked file or link that a folder replaced is copied as that folder instead of stopping the run. A path marked assume-unchanged or skip-worktree (sparse checkouts included) is not copied and does not stop the run; it, and anything new below it, is listed as not checked when it differs from the copy. So are an untracked nested repository, a submodule and a folder git lists nothing in.
- A question or prompt that holds half a surrogate pair reaches the child process as its
  backslash escape, where it ended in `UnicodeEncodeError`.
- The agent-surface guide mounts the surface with `health_path="/agent/health"`: mounted at
  the default on the shipped app, the descriptor sent consumers to the app's own `/health`,
  which answered ok for a surface that was down. A project that followed the guide passes
  the argument; `tests/unit/api/test_rest_app.py` fails until no method and path is
  registered twice.
- The roster and check catalogue checks give every table row as many cells as its header, so a short row no longer breaks a reader of a later column, and a checks-table row that is missing cells is still reported. A pipe after two backslashes splits two cells, a tab after a quote mark no longer hides a table, and a line indented as code ends the table.
- Keel's checks no longer pass or miss code in several odd cases: a `pytestmark` change with a keyword, an unpacked argument or a named list, or an odd `insert` index, reads as not running instead of counting or crashing; a test case with unpacking or a computed key is taken whole as expected values; an alias of `closing` or `dataclass` counts only when nothing else in the file binds that name; the refactor journal lock follows no symlink and never blocks on a FIFO; and gate scope reads hook comments by YAML's rule and resolves no import from above the repository.
- The slice plan check and the documentation reviewer read a Markdown table as GitHub renders it. A row without outer pipes, an indented table and a table inside a quote are read. A line that starts with a pipe outside a table declares no slice and no roster member, nor does a table whose delimiter row and header differ in width, and the reviewer still judges how each cell of such a line opens. A campaign heading that is indented or quoted scopes a plan table.
- The static showcase site's search gives the live API's hits and order. It matched parts
  of words, so `plan` found "Planning" on GitHub Pages and nothing on a served site.
  `tests/fixtures/showcase-search.json` holds both to the same cases.
- `scripts/refactor_practice.py --runtime` refuses an engine name it does not know
  with a usage error, exit 2, instead of a traceback.
- The index enforcer holds its tools to the reviewed `--root`'s `agents.tool_timeout_seconds`
  and `agents.tool_max_output_bytes`, as the other agents do, not to this checkout's.
- A saved agent run records the model name and address its adapter was built with, and a
  resume after `models.options` changed either is refused naming both. A run saved before
  this is still resumed, judged by its adapter's name alone.
- `backend.shared.project_identity` falls back to the directory's name only when there is no
  manifest, no `name` or an empty one. A manifest that cannot be read or parsed, or a `name`
  of another type (`0`, `null`, `[]`), raises `IdentityUnreadable`.
- An MCP server's refusal no longer repeats what the caller sent: an unknown tool or method
  name, a number JSON cannot hold, or the action server's `out`.
- A saved agent run and its refusal hold only the scheme, host and port of a model's
  address; the whole address is compared as a digest, a trailing slash being the same one.
- A test that skips through a local name for `pytest.skip` is no proof of a requirement.
- `make verify` passes with a new file git does not know yet: the effect test's clone carries each such file instead of refusing it after minutes. The test names them in a warning and fails a `[local]` target that writes one.
- `scripts/refresh.py` no longer takes three texts for a person's. Conflict markers in a
  generated file git lists as unmerged: resolve the source, and the file is rebuilt. A
  build an earlier run made, which a stash or a part-staged commit (`git add -p`) brings
  back: each file's newest 1,000 built lines are kept in `keel-refresh.json` in the git
  directory. A line you wrote still stops the rebuild (`docs/adr/keel/K-0035-a-changed-source-rebuilds-its-derived-files.md`).
- **A stop signal while the REST server starts now stops it.** One that arrived while
  `api/rest_fastapi/project_api.py` was imported was noted and then forgotten: the server
  started, served on, and was killed when the platform lost patience. So did one in the
  moment before uvicorn takes the signals. The import now ends at once, uvicorn is told
  before it starts, and `serve.py` exits 0.
- Markdown prose readers blank code spans within each table cell, so backticks in separate cells cannot hide plan references or links; escaped pipes stay inside their cells and source offsets are preserved.
- The example of your own routes in `api/rest_fastapi/README.md` passes the gates as pasted: it has its module header, and shows the end-to-end scenario and the test settings a new route needs.
- **`/health` answers while every worker thread is blocked.** It was a plain `def`, so it
  waited for one of the 40 threads that plain `def` routes share: a hung database failed
  the probe, and a platform that acts on it restarted a server that was alive. A
  `/health` you changed in `app.py` needs the same `async def`.
- `check_E` warns with the file and line of a module whose `__all__` it cannot read whole, such as one grown with `+=` or built from another list, where it used to pass the module in silence. Backlog: KEEL-ALLREAD-1.
- check_J treats every standard-library module as such where Python lists them (3.10
  and later), so an `ipaddress` or `binascii` error is not called third-party, and
  its `# practice-ok` waiver counts on any line of the `raise`, where `make fmt` may
  move it. check_O prints the header lines to paste, with a title made from the path,
  and refuses the placeholder summary when it is left as it was printed.
- **A Sphinx `docs/Makefile` passes.** Its catch-all `%:` rule, excused in
  `make_targets.pattern_rule_exempt` as check_W asks, was then called stale by the reader
  behind the effect tests, which walks the root Makefile alone. Both now judge an entry
  only against the makefiles they read.
- **A conflict message speaks of an update only when one left the conflict.**
  A script that meets a hunk in `config/project.json` during a merge, a rebase
  or a cherry-pick says to go on with the merge. For a document, `make check`
  names `scripts/jobs/resolve_stamp_conflicts.py`, which keeps the later
  `updated:` date and stages the file, so a plain `git commit` of the merge holds
  both sides. `copier update` ends by counting the files that still hold
  a conflict.
- **A saved run that cannot be read is refused by name.** A damaged snapshot, or
  one another user owns, ended the next agent run in a traceback that named no
  file. `FileCheckpointer.load` raises `ResumeRefused` naming the snapshot and
  its remedy, and the commands end at exit 2; the file is kept. A caller of
  `load` that catches `JSONDecodeError` or `PermissionError` must catch
  `ResumeRefused` instead.
- **`make run-api` stops at once where its packages are missing** and names
  `make setup`, instead of a traceback and a server that waits. A port in use
  names `transports.rest.port`, and `make test-ship` in a project names
  `make test`.
- **The showcase export no longer slows with the square of a file.** Every
  section scanned its whole document again and every symbol parsed its whole
  module again. Within one reading a document is scanned once and a module
  parsed once, and a node's neighbours are found without indexing the corpus
  again for every node.
- **check_J knows the whole standard library on a Python older than 3.10.** It knew
  only the modules `config/practices.json` `tokens.stdlib_exception_modules` names, so a
  commit hook run by Python 3.9 reported `raise AddressValueError` from `ipaddress` as a
  third-party exception. The setting now only adds modules: there, one whose name opens
  with an underscore, such as `_thread`, still needs it.
- **Opening the null device is not a write (`check_V`).** A script that states
  `effect: read-only` and opens `os.devnull` or `/dev/null` through `open`,
  `io.open` or `os.open`, as Python's own advice for a closed pipe does, passes
  the gate.
- **`make gate-baseline` names a process it could not end.** On a Python with no
  `os.waitid`, a process the gate tests left running outlived the command, which said
  nothing. The command now names it on stderr and says it was not ended.
- **The showcase reads a `<source>` line as the gates do.** Its copy of the
  Markdown scan still counted `source` among the tags that start an HTML block,
  which CommonMark 0.31.2 does not, so a heading below such a line inside a
  paragraph was dropped from the page. The two scans name each other and a test
  compares their tags, their lines and where an unclosed fence opens.
- **check_X follows a parameter that is copied into another name.** A function
  that put a caller's environment value in a dictionary before it called
  `build_child_env(extra=...)` passed the gate. The value is now followed through
  assignments, loops, `with` and container methods that write, such as `update`.
  `docs/guides/limits-and-troubleshooting.md` names what is still unseen.
- **A finished run's watcher ends with the process it guards.** On a Python with no
  `os.waitid`, and on a host with no `/proc`, the watcher stayed armed until the run was
  closed, and could signal a new process that had been given the finished one's id.
  Without `os.waitid` only the instant between reading the exit and ending the watcher is left.
- **The two advisory scanners walk what the gate walks.** `make advise`
  (`scripts/check_generic.py`, `scripts/check_practices.py`) kept a skip list of
  its own, shorter than `check_structure.py`'s, so it read files under build and
  cache directories the gate leaves out. Both take the gate's walk. A folder whose
  name starts with a dot is skipped only when that walk skips it.
- **A time limit the loader accepts is one its reader can wait for.** Most keys in
  seconds of `scripts/config_loader.py` `KEYS` stopped near 9.2e9 seconds, but a
  wait on a child's pipes raises `OverflowError` from 2147484, and on Python 3.10 to
  3.12 a socket limit of 4294968 ended after less than a second. Each such key, the
  `timeout` of `run_bounded` and the limits under `e2e` accept at most 2073600
  seconds (24 days), `canary.step_timeout_minutes` at most 34560 minutes.
  `layers.frontend.journey.server_timeout_ms` had no limit and ended at once from
  2147483648; each shipped `playwright.config.ts` accepts at most 2073600000. A
  project that holds a larger value is refused, and the line names the key.
  `structure.git_timeout_seconds` takes the 24 days in place of its week.
  `make_targets.gate_timeout_seconds` and `make_targets.refresh_timeout_seconds`
  keep their week, and `make_targets.gate_stop_grace_seconds` its hour.
- **The commit hook no longer rewrites agent-kit's own program.** ruff left out
  `.agents/skills/` only, so a commit that changed `.agents/agent-kit-sync` had it
  reformatted, and `make check-agent-kit` then refused it. `extend-exclude` in
  `pyproject.toml` names all of `.agents/`. In keel's own repository a `commit-hooks`
  workflow sets up a new clone and runs every hook over every file, which is how it
  was found.
- **The `dev` extra asks for pytest 7.3.2 or newer.** pytest 7.3.0 and 7.3.1, which
  `pytest>=7.3` allowed, stop at their first test module on Python 3.14. An
  environment that holds one of them fails `make check-venv` after the update: run
  its install command again.
- **A git that never answers no longer holds a hook or a `copier update` job for ever.**
  `scripts/project_python.py`, which starts the hooks, and the jobs
  `keep_edited_retired.py`, `declare_no_app.py`, `resolve_stamp_conflicts.py` and
  `finish_update.py` ran git with no limit. Each call they make may take
  `structure.git_timeout_seconds`, 300 unless the project sets it. The limit is per
  call, so a job that makes many can run longer. Past it the command exits 2 and names
  the key and the next step, except where git's answer only words a message: there the
  job does its work and leaves the words out. An edited file the update was carrying
  to a new name stays in HEAD, and a rerun carries it. Raise the key if
  `finish_update.py`'s clone of your template takes longer. On a host with `/proc` the
  programs that clone started end with it, and a terminal it was asking for a password
  gets its echo back. A stopped `git add` can leave `.git/index.lock`, and the message
  says to remove it. A git that another program starts (the secret scanner, copier, a
  make recipe) is not held to this limit. `git_tree.run_git` is the shared call, and a
  stopped git raises `GitTimedOutError`.
- **The template asks for the copier it really needs, 9.18.0.** `copier.yml`
  `_min_copier_version` said 9.3.0, and no run had ever used an old copier. Before
  9.6.0 a project got the files its answers decline, before 9.8.0 an update left
  every `updated:` conflict to you, and before 9.18.0 keel's own plans were copied
  into the project. An older copier now stops with its own message; run
  `pipx upgrade copier`. The weekly canary runs the generation and update tests on
  exactly this version.
- **`make new` hands copier only the variables the project allows.** The recipe
  started copier with your whole shell environment, and copier passes it to the
  template's tasks, so a credential in the shell reached all of them. The recipe now
  starts it through `scripts/child_exec.py --module`, which applies
  `config/project.json` `child_env`. `COPIER_SETTINGS_PATH` or an SSH agent no longer
  reaches copier there; `copier copy` run by hand is unchanged.
- **The limits guide says what does not judge Python in a directory you add.**
  `make verify` does not lint, type-check or read a header in a top-level
  directory declared in `structure.extra_toplevel`. Nothing said so.
  `docs/guides/limits-and-troubleshooting.md` now does, and names what still
  reads such a file.
### Security

- **The config loader's refusals never echo a URL's user part.** When
  `scripts/config_loader.py` refuses a string that holds an `@` anywhere
  (`https://user:token@host`, `https:/user:token@host`, a scheme-less
  `user:token@host`), its line shows `<hidden: it holds an @>` in place of the
  value, whatever the key, because the part before the `@` may be a
  credential. A URL urllib cannot split, such as `https://[::1`, is a refusal
  with exit 14, not a traceback. A list member or object entry name the line
  names is hidden the same way when it holds an `@`, and a member that is a
  list or an object is hidden when any string inside it, a key name included,
  holds one at any depth. A key written twice and an adapter name a refusal
  names are hidden the same way, and so is such text in the refusals
  `scripts/child_env.py` raises at a child's start and in the `make_targets`
  policy refusal `scripts/run_make_target.py` passes on, through the loader's
  one rule, `shown`. So does every finding checks A to Z of
  `scripts/check_structure.py` build from configured text, error or warning,
  for a value, a member, a key name or a path segment, while a harmless member
  beside it still shows, and so does the tree's own text: an ADR's file name
  and directory show beside a hidden number space or prefix, and a campaign
  or slice number beside a hidden id template. An `adr.project_dir` or
  `adr.template_dir` spelled with a `.` segment, such as `./docs/adr`, is
  refused as one with `..` is: check_Y matched a space by its spelling, so it
  judged every ADR there out of place and printed the directory raw. So does every refusal
  `scripts/launch.py` builds from the `launcher` block, a list member by member
  through the loader's `quoted` and `listed`, and every refusal the evals
  config, the live run and `scripts/run_evals.py` build from the `evals` block,
  a line of paths item by item through `joined`, and every line
  `scripts/exit_code_table.py` writes naming the `doc_drift` guide or gate
  target, and every refusal and red-record line `scripts/gate_evidence.py`
  builds from `evidence.dir` or `evidence.schema`, and every message
  `scripts/shell_gate.py`, `scripts/scan_secrets.py` and
  `scripts/install_scanner.py` build from the `shell` and `secrets.scanner`
  blocks, a run-date value `scripts/run_date.py` refuses, and the credential
  variable names `models/openai_compatible.py` refuses an `api_key_env` over,
  a scratch root `tests/isolation_guard.py` refuses or passes over, and an
  extra `scripts/check_venv.py` finds undeclared, and a protected-path rule key
  or reason `scripts/apply_refactor.py` refuses an edit over, an answer-set
  name, answer key or scratch root `scripts/canary.py` refuses, the baseline
  path `scripts/expiring_tier.py` refuses, and a variable name a
  `child_env.prefixes` entry admits from the environment in
  `scripts/child_env.py`'s credential refusal. The loader names a file it
  cannot read the same way, and none of these refusals chains an error whose
  message holds the text it hides, so a traceback of one that escapes, as from
  a gate test, hides it too. A configured name, prefix,
  label, scheme, host or answer-set name that ends in a newline is refused:
  its pattern's `$` matched before the newline, so it passed and printed as
  written.
  Before, a `secrets.scanner.release_url` given a token was refused with the
  token in the message.
- **A confidential document reaches no reader the project serves.** The
  corpus recorded each node's visibility, but nothing in `src/backend/showcase`
  read it. So a `confidential` document's text came back from
  `/api/wiki/node`, `/api/search` and `/llms-full.txt`, and went into the
  static export `make site-static` publishes. The practice refactor agent, the
  index enforcer's summary fill and the doc reviewer could each put a hidden
  document's text in a model prompt. `scripts/query_corpus.py` printed any
  node, and a served node's links still named a hidden one by id.
  One allowlist, config/project.json `corpus.served_visibilities` (`public` and
  `internal` by default), now decides for every reader: the showcase API, both
  llms files, the static export, the wiki navigator, the practice refactor
  agent, `scripts/query_corpus.py`, the index enforcer and the doc reviewer.
  `scripts/config_loader.py` `is_served` is the one copy of the decision; four
  copies of the filter are gone, a class fix. `cut_hidden` drops hidden ids
  from a served node's links, children and parent. A node at any other level
  is absent rather than redacted, and a request for it is answered as an
  unknown node. A document that states no level is built as `internal` and
  served by default; only a corpus row with no `visibility` field is treated
  as hidden. The doc reviewer reports a finding it withholds, with the reason,
  and withholds every finding when the corpus or config cannot be read. A
  level outside the vocabulary, the corpus's `unreadable-readme` marker
  included, is refused as a config fault (exit 14) naming the member, so
  nothing is served. A generated project gets the key with its config.
  `scripts/query_corpus.py` and the agents that retrieve through it (the
  wiki navigator, the MCP Q&A server, the practice refactor and the doc
  reviewer's style rules), the doc reviewer's findings, and the showcase's
  node detail and markdown body also ask the level a node's file states on
  disk now, through `scripts/corpus_level.py`, the reader
  `scripts/jobs/build_corpus.py` uses. `config_loader.is_served_now` serves
  the node only when the stricter of that level and the corpus's is served,
  so those readers neither send nor serve a document reclassified after the
  corpus was built, nor name it in a served node's links. A file whose level
  cannot be read now is not served either. The showcase's doc tree, search,
  counts and neighbour refs, the `/llms.txt` index, the headings in
  `/llms-full.txt` and the static `tree.json` still list a reclassified
  node's title and summary until the corpus is rebuilt; CONVENTIONS §1 lists
  each reader on each side. CONVENTIONS §1 also names the residual risk: a
  served document's own link text can name a hidden document's path, which a
  default id is derived from. A corpus is read only with the files of the
  checkout that keeps it at `wiki/corpus.json`: `scripts/query_corpus.py`,
  the wiki navigator, the MCP Q&A server, the doc reviewer and the practice
  refactor each take a root or a corpus and derive the other
  (`scripts/corpus_level.py` `checkout`). They refuse a root and a corpus
  given together, an empty root, which would read their own checkout, a
  corpus path that is not some directory's `wiki/corpus.json`, and a corpus
  path that does not exist, so a mistyped
  corpus is not answered from an empty context. So the MCP Q&A server answers another project's corpus
  against that project's files. `query_corpus.py` refuses a `--root` that
  does not exist, and the wiki navigator then raises before a model call.
  `query_corpus.py` writes to stderr how many nodes it withheld, and where a
  checkout with no corpus would keep one. Each of the three agents makes a
  relative path absolute from the caller's directory first. The doc
  reviewer fails its run when `query_corpus.py` refuses its style-rule
  retrieval, rather than asking a model for edits with no rules, and
  `scripts/doc_review.py` then exits 2 naming the root, not with a traceback.
  An execute run fails the same way when the retrieval finds no rule node at
  all; a dry run, which calls no model, shows the empty rules section in its
  preview.
  `query_corpus.py` refuses a corpus it cannot read with exit 2.
  (KEEL-VIS-2)
- **The astro app's audited dependencies move past their advisories.**
  `npm audit` in `src/frontend/astro` reported 28 findings (2 critical, 17
  high); each fixable package moved in its own commit within its declared
  range, never with `npm audit fix --force`. `dompurify`, which sanitises
  rendered markdown in the visitor's browser, rises to `^3.4.17` and
  `mermaid` to `^11.16.1`; devalue, http-cache-semantics, smol-toml, svgo,
  js-yaml, nanoid, source-map-js, postcss, the lint plugin's
  postcss-selector-parser 7, fast-uri, brace-expansion, both
  vite copies and `@astrojs/check` move in the lockfile only. A generated
  project ships the same two files. Left open, because each fix is a breaking
  major: `astro` itself (critical from 7.2.8, every astro advisory only from
  7.3.2) with the sharp and
  esbuild it pins, the lint plugin's `braces` chain (no fixed `braces`
  exists; the way out is eslint-plugin-astro 2 on ESLint 10), the
  postcss-selector-parser 6 that `@tailwindcss/typography` pins (moderate),
  and the katex 0.16 that mermaid 11 pins (low). `src/frontend/react-vite`
  audits clean.
- **An audit finding left open has one place to say why, and an end date.**
  `make fe-audit` (`[read]`, `scripts/audit_dependencies.py`) runs
  `npm audit --json` in each frontend app and judges it against
  config/project.json `dependency_audit.accepted`: rows of advisory id,
  package, reason and `review_by` day per app. It fails a critical or high
  finding no row covers (`dependency_audit.fail_at`), a row past its day, a
  row dated more than `dependency_audit.max_review_days` (90) days out, so an
  acceptance is renewed rather than parked, and a row whose advisory the audit
  no longer reports; a moderate or low finding
  is listed, not failed. It refuses a report it cannot trust instead of
  passing it: counts that disagree with the entries, or no audited
  dependency while `package.json` declares one (a workspaces root's
  `workspaces` included, a peer marked optional not), which is how an empty
  lockfile audits. A failed run shows npm's own cause with every URL path
  hidden, a scheme-less host's path included, and every userinfo up to its
  last `@` hidden, a bare `user@` before a host or a bracketed IPv6 host
  included. A URL keeps its scheme only when npm reaches that scheme (`http`,
  `https`, `socks`, `socks4`, `socks4a`, `socks5`, `socks5h`, `git`,
  `git+http`, `git+https`, `git+ssh`, `git+file`, `ssh` and `file`); after any
  other `://` the userinfo and path are hidden as well. A secret word's value
  is hidden after `=` or `:` whatever it is, to the end of the line, so
  cause text after it on that line goes too. `Bearer` and `Basic` are keys as a secret word is, so
  the words after the value the scheme rule hid are judged too, and a
  `realm=` right after either is kept as written, so npm's `Unable to
  authenticate, need: Basic realm="..."` keeps the registry's realm. In prose the
  clause after the secret word opens after a space or any mark (`password,`,
  `password's`, `[token]:`, `password/`) and goes on past a `<hidden>`
  another rule wrote, and each of its words is hidden
  unless the closed vocabulary `scripts/audit_dependencies_data.py` lists
  holds it, it is three marks or fewer, or it starts with a URL; the URL word
  ends where the URL does, at a comma or semicolon after its host and port
  too, so text glued before it or after that mark is a word of its own, and
  its host is kept only when it is a named host (a dotted name, an IPv4 or a
  bracketed IPv6 address) and is `<hidden>` otherwise. Each cause word cites the npm or Node.js
  message that holds it, so `password required`, `token is self-signed` and
  npm's `401 Unauthorized - POST <url>` read as written. The clause ends at
  `.`, `!` or `?` only before a capital or the line's end, and never at a
  period after a single letter (`e.g.`). The costs: a password that is a
  vocabulary word, a capitalised value after a real sentence end, a secret of
  three marks or fewer, a value written as a URL's named host after a secret
  word or as the realm after `Bearer` or `Basic`, and a value joined by `-`,
  `.`, `_` or nothing to a key word (`auth`, `token`, `password`, `passwd`,
  `secret`, `key`, `credential`, `cookie`, `Bearer`, `Basic` or
  `Authorization`), which reads as part of the key's name, are shown; a cause
  word the vocabulary lacks is
  hidden, a single-label host such as `localhost` after a secret word is
  hidden, and a secret word inside a longer word (`monkey`, `Unauthorized`)
  hides the words after it.
  The advice reads the raw text and is unchanged. The registry's host is kept when it is a DNS name,
  a single valid label such as `nexus3`, or a bracketed IPv6 address whose
  zone id, with only a leading `%25` decoded, is no longer than an interface
  name (a longer zone is hidden and the host kept); any other host that mixes
  letters and digits, such as a token passed as the registry or as one of
  its labels, is hidden whole. A label is kept unless its parts that are no
  word, taken together, form a run of 20 or more mixed characters, so a token
  behind or between word parts is hidden; a run that is one word and then a number is a
  name's shape and is kept, so both
  `my-domain-111122223333.d.codeartifact...` and
  `acme2024-111122223333.d.codeartifact...` stay readable. The line is cut to
  `dependency_audit.max_shown_chars` (500) characters so a registry's long
  body can neither flood the line nor stall the redaction, and a quoted
  value the cut splits is hidden whole. A key followed by a letter or digit
  opens no clause, so a line of `token` repeated is read once rather than
  once per key, and a clause word is read at most 300 characters at a time,
  so that pattern's runs are bounded as every other's are. The run says to
  check the registry URL when npm reports `Invalid URL`, the `.npmrc`
  credentials when the registry refused the login, and reachability when it
  could not be reached.
  It runs npm with every
  dependency type included, so an
  `.npmrc` `omit=` cannot narrow it, and writes nothing in the tree; npm
  writes its own per-user log and cache. It is not a `make verify` goal, because the
  registry's answer changes day to day. Keel's first row, also shipped to a
  generated astro project, accepts the postcss-selector-parser 6 finding
  until 2027-01-21: its only fix is a breaking downgrade of
  `@tailwindcss/typography`, and it parses the project's own stylesheets.
  `docs/guides/deterministic-checks.md` section 16 says how to accept a risk.

- BREAKING: `build_aad_router` requires `auth_dependency` with
  `auth_kind="api_key"` or `auth_kind="bearer"`; passing either kind alone
  raises `ValueError`. Supply a FastAPI dependency that enforces the declared
  authentication; Keel supplies no credential checker. The router runs it
  through `Depends` before `/ask` calls the surface. `auth_kind="none"`
  refuses a dependency, and unsupported kinds raise `ValueError`.
  The default `none` without a dependency keeps `/ask` public for development;
  the descriptor and health endpoints remain public.

- **A document reclassified after the corpus was built is named by no showcase
  route.** The node route and the markdown body already asked the level the
  file states now. Search, the wiki tree, a served node's parent, children and
  related refs, the overview counts, `/llms.txt`, the headings of
  `/llms-full.txt` and the links of the curated features and principles read
  the corpus as it was cut at load, so a file made stricter, unreadable or
  deleted since kept its title, path and summary on an unauthenticated API
  until `make site-data` rebuilt the corpus. Every accessor of `Showcase`
  (`src/backend/showcase`) now asks the same check,
  `config_loader.is_served_now`, over the `README.md` chain the corpus build
  ranks the node by (a directory a link reaches the file from counts), and a
  level that cannot be read serves nothing, a `README.md` that is a
  directory, a dangling link or unreadable included. A curated link to a node
  that is not served is dropped and its entry kept. A level is kept only
  while the SHA-256 of the file and of each `README.md` on its chain is
  unchanged, never by size or times, and the router reloads on the content of
  its config files, so narrowing `corpus.served_visibilities` takes effect
  with the file's modification time set back. The static export reads the
  same model; existing projects must run `make site-data` once to write the
  build's `leave_out` record, as the following breaking change describes.
- Durable doc reviews bind their cached rules to a SHA-256 digest of the style guide's current bytes and recheck its corpus and on-disk visibility on resume. A changed, unreadable or unserved `docs/guides/doc-style.md` raises `ResumeRefused`, naming the guide and checkpoint to remove, before cached rules reach a model. Practice refactors read their registry through `scripts/config_loader.py`: a missing, unreadable or malformed registry raises a configuration error instead of hashing as an unregistered practice, and the CLI reports CONFIG through `report` (USAGE for merge conflicts).
- **Action tool arguments require their declared types (KEEL-MCPBOOL-1).**
  `mcp/action_server.py` rejects a non-boolean `execute` or a non-string `out`
  before calling the doer. The string `"false"` returns a tool error instead of
  enabling a write. Only boolean `true` enables writes; boolean `false` or an
  omitted `execute` keeps the dry run.

- **Checkpointed refactors bind execution to the caller (KEEL-CKPT-1).**
  Practice-refactor refuses a resume when root (by resolved path), gate or
  execute differs or was not recorded, naming the checkpoint to discard.
  File checkpoints publish through exclusive, unique sibling files with
  `O_NOFOLLOW` and mode `0600`, preserving a fixed `.tmp` symlink's target.
  The in-process runtime checks its step cap before executing a step, so a
  cap of one runs exactly one step.
- **BREAKING:** `secrets.scanner.history_log_opts` accepts only the closed
  read-only Git filter and revision set documented in
  [deterministic checks](../guides/deterministic-checks.md#15-committed-secrets-the-keyed-gate-and-the-scanner--testsintegrationtest_committed_secrets_gatepy-scriptsscan_secretspy).
  Unknown options, including `--output=...`, return `CONFIG` (14) before
  any child runs; projects using other options must replace them with
  supported filters or revisions. The default `["--all"]` is supported.
  Wiki questions follow `--` in the query tool arguments, so `--help`
  and other leading-hyphen questions are retrieved as text.

- **Credential-bearing model replies are never judged after redaction.**
  HTTP transport failures expose only the endpoint, exception class and status;
  adapters refuse non-text replies by type name. Live evals mark replies with
  any credential replacement unjudged and fail the run while retaining redacted
  candidates. Redaction covers literal, percent-encoded and standard/urlsafe
  base64 forms; other re-encodings are not covered. Non-empty declared
  credentials shorter than eight characters are refused by variable name.
  Explicitly relative CLI binary paths resolve against the caller's directory
  before the CLI enters its empty working directory.

- **BREAKING: The live showcase ranks a file by the build's chain and serves the bytes it
  judged.** The live walk entered the trees the corpus build leaves out
  (`structure.excluded_trees`), so under a `corpus.served_visibilities` with a
  gap (such as `public` and `restricted`) a README.md in such a tree could
  make a file the build hides read as served. `build_corpus.py` now records
  those trees as `leave_out` in `wiki/corpus.json` and the view walks the tree
  exactly as the build did (one function, `corpus_level.chain_walk`, for
  both); a corpus with nodes and no usable record is refused, the router
  answering 500 and the export and llms jobs exiting 14, until it is rebuilt.
  A node's markdown body, `/llms-full.txt` and the static export are made of
  the bytes the level was judged from, read once, so a file replaced between
  the judgement and a second open of its path cannot be served. A search with
  no term answers empty before the tree is read. `showcase=false` now also
  prunes `tests/integration/test_showcase_live_levels.py`, and a test in the
  template holds every test that imports a pruned module to the prune.
  **Hand step for existing projects:** run the site-data build, `make site-data`,
  once after updating to write the record before serving or exporting the site.
- **Redact credential-bearing URLs in update and interpreter refusals.**
  `finish_update.py`, `template_snapshot.py` and `project_python.py` render
  source values and underlying error text through the existing configuration
  redaction helper, hiding values that contain `@`.
- **The MCP `rebuild_index` tool writes `wiki/INDEX.md` and nothing else.**
  `mcp/action_server.py` held `out` to the checkout, so a client could replace
  any file in it, and a dry run reported a path it had not judged. Any other
  `out`, and an index reached through a symlink, is now a tool error before the
  doer runs. An MCP client that passed another path must drop `out`.
- Restrict CI to contents-read permissions and cancel stale runs per workflow and ref. Scope Pages write permissions to jobs with a deployment step, regardless of workflow or job names. Gate every present workflow against implicit repository default rights, global writes and mutable third-party action or reusable workflow references; platform actions and their subpaths may use major tags and local references remain allowed. On upgrade, projects must set explicit permissions in their own workflows, move global writes to jobs, reserve Pages writes for deployment jobs, and pin third-party references with trailing version comments; ownership markers distinguish CI adapters only.
- **The `openai-compatible` adapter uses no proxy for an http endpoint.** With
  `http_proxy` set and `no_proxy` not covering the loopback address,
  `models/openai_compatible.py` sent the whole request, `Authorization` header
  included, to the proxy in clear text. An http request now goes straight to
  its loopback address. An https request still uses `https_proxy`, tunnelled.
- Config loader type refusals omit values; bound refusals hide configured credential-pattern matches and text longer than 256 characters, reporting length while retaining key and accepted-value guidance. Loader and child-environment policy diagnostics screen whitespace- and punctuation-delimited tokens and assignment suffixes; valid pattern labels always identify their entries, while values that unusable redaction patterns cannot judge stay hidden.
- Config refusals hide a credential that sits beside a dot or a slash, or inside a path segment, not only one that stands alone. The launcher and the model adapter's key-name refusal screen the values they show the same way.
- **The launcher neither prints nor records a secret an argument names.** The
  value after `--token`, in `api-key=...`, in an `Authorization:` header or in
  a URL's user part reads `<hidden>` in the launch key, and a record an earlier
  version wrote with one is dropped at the next launch. A configured launch key
  that holds such a value is refused with exit 14 (`CONFIG`): write `<hidden>`
  in its place.
- **The dependency audit's redactor hides more credential keys.** A value
  assigned by `=` or `:` to a name holding `pass`, `pwd`, `otp`, `session`,
  `sig` or another part listed in `scripts/audit_dependencies_data.py`
  `KEY_PART_WORDS` is hidden where that word is a whole part of the name
  (`db_pwd=`, `SESSION-ID:`, `passPhrase=`), while `passed:`, `bypass=` and
  a part followed by a bare space read as written. Once such a name, or one holding a
  secret word, is followed by `=` or `:`, nothing later on the line is shown.
- The launcher's printed and recorded key now also hides a password joined to its name by a colon, and the password in a user option's `name:password` value.
- **The REST API refuses a request body over 1 MiB.** Only the shipped nginx
  configuration had a limit, by nginx's own default, so a server reached
  directly read a body of any size into memory. The new config/project.json key
  `transports.rest.max_request_bytes` (1048576) holds on every route: a larger
  body is answered 413 with a JSON `detail`, on its `Content-Length` or as soon
  as the bytes that arrived pass the limit. `api/edge_nginx/nginx.conf` now
  states the same number. A project whose clients send larger bodies raises
  both, or gets 413 after the update.
- **Every action in keel's workflows is pinned to a commit.** The workflows a
  project receives (`ci.yml`, `pages.yml`, `scheduled.yml`) and keel's own
  named `actions/*` by a major tag, which can be moved to other code. Each now
  names the full commit id with its version in a comment, and no checkout
  keeps the run's token for later steps (`persist-credentials: false`).
  Dependabot raises the ids in keel, and `copier update` carries them to a
  project. **Action:** a step you added that pushes from one of these
  workflows needs a token of its own. A project's own workflows may still name
  a platform action by tag. When a project's own Dependabot raises an id in
  `ci.yml`, the pipeline gate fails until the same id is raised in the project's
  `tests/ci_adapters.py`.
## [0.3.0] — 2026-10-15

- **ADR-K-0016 and ADR-K-0017 are accepted.** A release tags locally, runs
  the full gate, and pushes only on green; `make verify` writes its evidence
  record through `scripts/gate_evidence.py`. ADR-K-0017 names the goals the
  recipe runs today, `trace` and `eval` included.

### Added
- **Imports flow up a configured layer order, and the tree is held to three
  more rules.** config/project.json `import_layers.order` lists the layers
  bottom to top, and `tests/integration/test_import_layers_gate.py` fails an
  import into a higher layer, a Python file no layer holds and a layer entry
  that places no file (ADR-K-0021, proposed). check_D also fails
  `from pkg import _sub` of a private submodule from outside `pkg/`.
  `tests/integration/test_exit_gate.py` fails a `fail` or `finish` call
  outside the entry block of a module another project module imports, unless
  `import_layers.may_end_the_process` names it with a reason.
  `tests/integration/test_swallowed_error_gate.py` fails a bare `except:` or a
  broad handler that only drops the error unless its suppression gives a
  reason, and `tests/integration/test_change_comment_gate.py` fails a comment
  that opens with a `change_comments.phrases` phrase. The four tests share one
  reader of the tree, `tests/source_tree.py`. **Action required:** each rule
  fails a project's own code from the first `make test` after
  `copier update`, with no warning period. The ruled warn-then-fail tier is not built,
  and no date for it is set: 2027-01-31 is a proposed default the maintainer
  has not ruled on, and no config key carries it until the tier reads one.
- **A shipped gate test and a shared scripts module each need a features
  row.** `tests/integration/test_reference_drift.py` derives every
  `tests/integration/test_*_gate.py` and every `scripts/` module another module
  outside `tests/` imports, from the import graph, and fails one with no row in
  `docs/reference/features.md`, which gains the `Gate tests` and `Shared script
  modules` sections. The CONVENTIONS §2 note about importable `scripts/`
  modules states no count and cites that derivation, and the same test fails
  it if it states a count again. The derivation reads your project's tree,
  not keel's file list: a project whose own code adds a
  `tests/integration/test_*_gate.py`, or a `scripts/` module another of its
  modules imports, goes red on update until the page has its row.
- **"Nothing judged" has its own exit code, 13.** `ExitCode.NOTHING_JUDGED`
  means a run found no item to judge, so it cannot answer yes; it is
  non-zero and outside the launcher's reserved and farm statuses.
  `scripts/long_scripts.py` exits 13, not 1, when no recorded run carries a
  duration, and `make exit-codes` gives the member its row.
- **`scripts/launch.py` decides where a long script runs, and says why in one
  line.** It reads three facts: the host kind, the script length and the farm.
  A host is `own` only when a pattern in the git-ignored file
  config/project.json `launcher.own_hosts_file` names matches it; with no such
  file every host is `shared` (`config/own-hosts.example.json` is the
  placeholder twin). A script is long when `launcher.long_scripts` lists it or
  its last recorded run took more than `launcher.long_after_seconds` (`600`),
  and unknown, which counts as long, until a recorded success proves it short.
  The farm is the `launcher.farm.adapters` entry `launcher.farm.adapter`
  names; it ships as `none`, with a Slurm argv adapter as one option. A farm
  job, an own host or a short script runs here; a long or unknown script on a
  shared host runs here at `os.nice(launcher.limited.niceness)` when there is
  no farm or `launcher.local_only` names it, and is submitted otherwise. The
  command starts from `build_child_env`, so a farm job receives the allowlist,
  the `models.credential_env` names of the model adapter the launch key's
  `launcher.credentials` entry names, and the adapter's rendered env, and a
  launch whose environment holds an unlisted credential name is
  refused before anything runs. The command's status passes through. A farm
  that does not start it within `launcher.farm.wait_seconds` hands it back to
  a spare host, and otherwise the launch ends with `ExitCode.NO_CAPACITY` (12)
  and runs nothing. Each run is written whole to the git-ignored
  `launcher.durations_file`: the outcome, whole seconds, the status and where
  it ran. A full farm on a busy host, and a launch killed while its command
  runs, never replace a measured run over `launcher.long_after_seconds`, so
  `make long-scripts` still proposes it. `--dry-run` prints the decision line and runs nothing.
- **`make long-scripts` proposes the scripts to list as long.**
  `scripts/long_scripts.py` reads the durations file and prints a `propose:`
  line for each launch key whose last run took longer than
  `launcher.long_after_seconds` and that `launcher.long_scripts` does not
  list. It edits nothing, and a file with no measured run fails, because
  judging nothing is not "none is long"; it is in neither `make check-all`
  nor `make verify` for that reason. `docs/adr/keel/K-0020-shared-compute-launcher.md` is the
  accepted decision; it is defence in depth for shared compute, not a
  scheduler.
- **The `openai-compatible` adapter sends its credential only to a host
  config lists.** config/project.json `models.allowed_hosts` maps an adapter
  to `host` or `host:port` entries, matched exactly on the host and port of
  `base_url` in the one form `scripts/child_env.py` `canonical_host_entry`
  defines; an entry with no port matches only the scheme's default port, and
  nothing matches by suffix, prefix or wildcard. It ships as
  `{"openai-compatible": []}`, so every host, the adapter's default one
  included, is refused until a project lists it. The check runs at
  construction, before any request is built and before the credential
  variable is read; the `ValueError` names the key and the entry to add, and
  `make eval-live` refuses with exit 2. check_X refuses an entry in any other
  form, a duplicate, and an adapter not in `models.available`. The adapter
  also refuses every redirect: urllib re-sent a POST answered 301, 302 or 303
  as a GET with the Authorization header to the host the `Location` named.
  An `http` base_url is refused unless its host is a loopback address
  literal (127.0.0.0/8 or `::1`; the name `localhost` is refused), so the
  credential never crosses a network in clear text. Defence in depth, not a
  sandbox;
  `docs/adr/keel/K-0018-model-endpoint-host-allowlist.md` is the accepted
  decision. **Action required:** a project that calls `openai-compatible`
  adds its endpoint's host to the list after `copier update`, as the upgrade
  guide says.
- **One date per gate run.** A `make verify` that crossed midnight turned red
  on every document touched that day, because
  `tests/integration/test_doc_freshness.py` and `make check-docs` each read
  the clock when they started. `scripts/gate_evidence.py` now reads the clock
  once, before the first goal, and hands that date to every goal in the
  variable config/project.json `evidence.run_date.env` names
  (`KEEL_GATE_RUN_DATE`), which `child_env.names` lists.
  `scripts/jobs/review_docs.py` `resolve_today` reads it after `--today` and
  `SOURCE_DATE_EPOCH` and before the clock, through the new
  `scripts/run_date.py`. A value found in the variable is checked on every
  read: a calendar date written `YYYY-MM-DD`, no later than the clock and at
  most `evidence.run_date.max_age_days` (`1`) days before it. Anything else is
  an exit 2 that names the variable, never a fall back to the clock. The
  variable can therefore move a check's today back by the bound and never
  forward. `docs/adr/keel/K-0019-one-date-per-gate-run.md` is the accepted
  decision. A project that keeps its own `child_env.names` must add the name;
  the upgrade guide says how. check_X reads the same block, so a variable
  `child_env.names` does not list is a `make check` error before any run, and
  `make check-docs`, `make restamp-docs` and `make audit-project` answer a
  fault in the block with the config edit that clears it, not with
  `--today`.
  The test suite's own commits are dated by the run too:
  `tests/hermetic_git.py` `git_env_vars` adds `GIT_AUTHOR_DATE` and
  `GIT_COMMITTER_DATE` from `scripts/run_date.py` `git_dates` when the
  variable is set. Without them a tree the suite committed after midnight was
  dated a day past the stamps the run wrote, and a run from 23:18 to 01:08
  failed three goals on committed-stale documents (measured).
- **One exit helper and a closed list of exit codes.** `scripts/exit_codes.py`
  holds `ExitCode` (`SUCCESS` 0, `FAILURE` 1, `USAGE` 2, `RED_RECORD` 10,
  `BACKEND_ABSENT` 11, `NO_CAPACITY` 12, `INTERRUPTED` 130) and the one
  `sys.exit` in the tree.
  One number carries one fact: `scripts/gate_evidence.py` exits `RED_RECORD`
  when every goal passed and the record is red, and `scripts/run_evals.py`
  exits `BACKEND_ABSENT` when the live backend did not answer. 10, 11 and 12
  are values no shell, argparse, make, pytest, `sysexits.h` or signal status
  uses, so `make: Error 10` cannot be read as pytest's internal error (3).
  `tests/integration/test_exit_codes_cli.py` starts each script as a child
  process and reads the status and the three message parts. A script's entry line
  is `finish(main())`; `main` returns a member, a failure through
  `report(member, what failed, on which input, what to do next)`, which writes
  one stderr line and refuses a blank part, and a wrapped tool's status
  through `passthrough(...)`. `tests/integration/test_exit_gate.py` fails an
  exit written anywhere else, an entry block that returns anything but
  members, and a missing or blank-literal message part. The exit-code table in
  `docs/guides/limits-and-troubleshooting.md` is generated by
  `scripts/exit_code_table.py` (`make exit-codes`, `[tree]`), and
  `make check-exit-codes` (`[local]`, a prerequisite of `make check-all`)
  fails a stale one. Every script a release shipped keeps its numeric codes;
  no script exits 3. The last stderr
  line of a failure changed to the three-part form, so a caller that matched
  the old text must match the new. A project script that calls `sys.exit` is
  red after an update until it ends through the helper.
- **Requirement traceability, judged in `make verify`.** A `kind: spec`
  document under config/project.json `traceability.specs_root` (`docs/specs`)
  defines a requirement with a heading that opens with an id, and a numbered
  criterion with a `- AC-<n>: <text>` line beneath it. An id is
  `<prefix><digits>` or `<prefix><digits>#AC-<n>`, under a prefix
  `traceability.id_prefixes` lists (shipped: `REQ-`, four digits); an unlisted
  prefix is refused and there is no fallback. A test names what it is evidence
  for with `@pytest.mark.req("REQ-0001#AC-1")`. `make trace` (`[local]`, a
  `make verify` goal and a CI step) runs `scripts/trace_requirements.py`,
  which gives every criterion, and every requirement that has none, one
  verdict: `covered`, `gap` (a reason under `traceability.gaps`) or
  `uncovered`. A bare requirement id never covers a requirement that has
  numbered criteria. It writes the canonical matrix to
  `.evidence/traceability/matrix.json` under
  `config/traceability/matrix.schema.json` and exits 0, 1 for a finding or 2
  when it could not judge. A marker that names no defined unit, a marker on
  nothing pytest collects, a gap for a covered unit and a project with no
  requirement and no `traceability.no_requirements` reason are findings.
  `tests/integration/test_requirement_traceability.py` judges the same tree
  in the suite, and fails when a child `pytest --collect-only` disagrees with
  the reader about which collected test carries which id. An id or a
  criterion written in a form the grammar does not read, and a document under
  the specs root that defines a requirement without `kind: spec`, are refused
  (exit 2), never skipped. It shows that a test names a requirement, not that the test
  proves it. `docs/specs/example-feature.md` and the markers in
  `tests/unit/backend/test_example_feature.py` are the worked example; a
  project that removed that test and takes this update must remove the spec
  or name its requirements.
- **Evals that judge actual responses, replayed in `make verify`.** `evals/` is
  now a harness, not a placeholder. A suite is one `evals/datasets/<suite>.jsonl`
  file, one canonical case per line, held to
  `config/evals/eval-case.schema.json`. Each case names a doer (`prompt`, or
  the `triage` agent's real `triage` function), a deterministic scorer
  (`exact`, `contains`, `regex`, `json_fields`) and a recorded response with its hash and the hash of
  the prompt it answered. `make eval` (`[local]`, a `make verify` goal and a CI
  step) runs each doer against a backend that replays the recording. It fails a
  case whose prompt has changed as `stale-recording`, and a suite below config/project.json
  `evals.threshold` (`1.0`), compared as exact fractions. It writes a canonical
  report to `.evidence/evals/replay.json` under
  `config/evals/eval-report.schema.json`. `make eval-live` (`[read,cost]`) sends
  the same cases to `evals.live.model` under `evals.live.max_calls`, which
  defaults to `0` and is checked before any backend is built. It writes
  candidates for a person to promote and never edits the dataset. Refused (exit
  2), failed (1) and absent (11, `BACKEND_ABSENT`) stay distinct, and zero
  cases is refused.
  The `triage` function in `agents/triage` now also accepts an injected
  `backend=`.
- **The `openai-compatible` adapter refuses a credential variable config does
  not declare.** Its `api_key_env` argument picks which environment variable
  is sent to `base_url` as the bearer token, and `evals.live.model_options`
  forwards config to it, so config could name any variable and any host. The
  adapter now accepts only a name listed in config/project.json
  `models.credential_env.openai-compatible` (shipped: `OPENAI_API_KEY`) and
  only an http or https `base_url` with a host and no user part, query or
  fragment, written in URL characters only (no space, control character,
  backslash or non-ASCII character), and it requests the URL rebuilt from the
  parts it checked; either refusal is a `ValueError` at construction and exit 2 from
  `make eval-live`, before any request. It describes an unexpected response
  body by its keys instead of quoting it, reports a reply that is not JSON
  without a copy of it, names an endpoint in an error by
  scheme, host and port and never by its path, and a live eval report replaces the value of each
  declared credential variable with `<hidden>` in its case details.
  `scripts/run_evals.py` refuses a report path that resolves through a
  symlink before it writes or deletes anything.
- **Upgrading: the `openai-compatible` credential is declared in config.**
  `copier update` brings `models.credential_env.openai-compatible`, listing
  `OPENAI_API_KEY`, into `config/project.json`
  (`tests/integration/test_copier_audit.py`). A project that passes another
  variable as `api_key_env` adds that name to the list; without the entry, or
  without the name, every construction of the adapter is refused.
- **End-to-end scenarios over a real socket, and a gate that every endpoint
  has one.** The REST scenarios in `tests/e2e/` now drive the real app under
  uvicorn on a loopback port the OS picks (`tests/live_server.py`, the
  `rest_server` fixture), and the MCP scenarios speak JSON-RPC to the real
  servers over their stdio (`mcp_session`); no scenario uses an in-process
  client. The new gate `tests/integration/test_e2e_coverage.py`, run by
  `make test`, derives every endpoint an enabled transport serves from the code
  (the REST app's OpenAPI document, each MCP server's `tools/list`, each
  `.proto` service method) and fails when one is named by no
  `@pytest.mark.endpoint` scenario and not exempt with a reason. A marker or
  exemption naming no endpoint, a redundant or reasonless exemption, an
  unreadable marker, a marker on no collected test, and a served route the
  OpenAPI document cannot list are each red; the last is an allowlist over a
  walk of the routes the app loads, so a route form nobody anticipated is red
  too. The server is ready within `e2e.server.ready_timeout_s`, each request
  and each child is bounded, and the server's process group is killed even
  when a scenario fails or SIGTERM or SIGHUP ends the test run. The settings live in the new config/project.json `e2e`
  block; a generated project with `grpc` ships its one method exempt, because
  no gate builds the gRPC stubs yet. The gate checks naming, not what a
  scenario asserts.
- **Frontend unit tests and a browser journey in the gate.** Each shipped
  frontend app (`astro`, `react-vite`) now carries a unit runner, the npm
  script `test:unit` (Vitest over `src/**/*.test.ts`, and `.tsx` in
  react-vite), and a browser journey, the npm script `test:e2e` (Playwright
  builds the app, serves it with its own preview server and drives it in
  headless chromium over `e2e/*.spec.ts`). `make test-fe-unit`,
  `make test-fe-e2e` and `make test-fe` run them, and `make verify` gains a
  fifth goal, `test-fe`, recorded in `.evidence/verify.json` with its result and
  `tests: null`. A suite with zero tests fails, a focused (`.only`) test fails
  in either suite, a red test fails the gate, and with `node_modules`
  installed a missing browser is red. With a frontend app, a host without
  `npm` or an app without `node_modules` exits 2 before any app runs, naming
  the app and `make fe-install`, so the gate never passes over tests that
  never ran; a project with no frontend app stays silent. `make fe-browsers`
  downloads the journey's browser through each app's npm script
  `test:e2e:browsers`, CI runs `make fe-browsers` and then `make test-fe`
  after `make eval`, and the READMEs' Quickstart runs both install targets
  before `make verify` when a frontend ships.
  The journey's server reads the new config/project.json keys
  `layers.frontend.journey.host`, `port`, `server_timeout_ms` and
  `browser_executable`, and refuses a busy port rather than reuse whatever
  answers there; an IPv6 host is written bare and bracketed in the URL.
  `PLAYWRIGHT_BROWSERS_PATH` joins config/project.json `child_env.names`, so
  a relocated browser cache reaches the journey under `make verify` as it does
  under `make test-fe`. `tests/integration/test_gate_scope.py` fails an app
  missing either script, either config, a test file, the shared runner pin, a
  journey key or the refusal of a focused test. No browser is downloaded under the gate. A generated project
  with a frontend receives both suites and the keys; a `none` project receives
  neither.
- **A typed evidence record for every gate run.** `make verify` now runs its
  goals through `scripts/gate_evidence.py` and writes `.evidence/verify.json`
  (config/project.json `evidence.dir`, an ignored directory). The record names
  the commit, whether the tree was dirty and a digest of what git lists, each
  goal's result and exit code, pytest's own junit counts and every
  `scripts/check_structure.py` finding. It follows `config/evidence/gate-record.schema.json`,
  the only owner of `schema_version`, and holds no clock, host, user or absolute
  path, so a rerun of the same tree writes the same bytes. A red goal, zero
  tests, a missing test report, a tree that changed during the run or a writer
  that crashed leaves a red record, never the previous green one; the driver
  writes a red placeholder before the first goal. The gate is stricter in
  four ways: zero tests (an all-skipped suite counts as zero), a missing junit
  report, a tree changed during the run, and a junit report counting a failed
  or errored test whose goal exited 0 anyway now fail it (under `make -i` the
  exit stays 0, as `-i` asks, and the record is red). `KEEL_REQUIRED_EXTRAS`
  joins config/project.json `child_env.names`, so a declared surface still
  fails rather than skips under the driver. The record keeps no history, is
  unsigned, and under `make -j` the goals still run in sequence.
  `docs/adr/keel/K-0017-gate-evidence-record.md` records the decision.
- **The feature catalogue and the settings reference.** `docs/reference/settings.md`
  lists every setting keel reads: each key path of `config/project.json` and
  `config/practices.json`, each copier question, make variable, environment
  variable and command-line flag, with its type, default, valid values,
  reader, effect, what it is not for, and which projects receive it. The new
  `config/project.json` key `doc_drift.settings_reference` names the page, and
  `tests/integration/test_reference_drift.py` derives every expected set from
  the code and fails on a setting with no row, a row the code no longer reads,
  or a literal default that differs from the code's. A generated project gets
  the page and the test; the copier-question checks skip there with a stated
  reason. A project whose own code adds a JSON key, an environment variable, a
  make variable or a flag goes red on update until the page has its row.
  `docs/reference/features.md` lists every feature keel ships, one row each,
  with what it does and why, how to run it, the settings it reads, its limits,
  its guide and which projects receive it. The new `config/project.json` key
  `doc_drift.features_reference` names the page, and the same test derives
  every check letter, make target and its effect label, checker script,
  copier job, agent, MCP server, model and runtime adapter, workflow and skill
  from the tree, fails on one with no row, and fails on a row with an empty
  Limits cell. `tests/unit/backend/test_showcase.py` holds the showcase's
  curated features equal to the page's pillar table. A project whose own code
  adds a make target, an agent or a checker goes red on update until the page
  has its row.

### Fixed
- **`passthrough` no longer passes a script's own status off as a wrapped
  tool's.** `tests/integration/test_exit_gate.py`, through
  `scripts/exit_code_table.py`, fails `finish(passthrough(main()))`,
  `passthrough` over `main`'s result directly or through a name, over an int
  literal or a member, and over a function of the same script whose every
  return is one of those, also under a sign (`-1`), combined with `or` or
  arithmetic, or through a builtin such as `int(...)`. A `main` that returned
  integers wrapped that way passed the gate before.
- **`make -i` no longer lets a `[write]` target past `WRITE_GUARD`.** Under
  `-i`, `--ignore-errors`, `MAKEFLAGS=i` or a bare `.IGNORE:`, make ignored the
  guard's `exit 1` and ran the write under CI or a gate run, exit 0. The guard
  now opens with a make `$(error)` that fires when the first word of
  `MAKEFLAGS` holds `i`, which stops make whatever its flags, attended runs
  included. check_W requires that clause in the guard's definition and
  refuses any `.IGNORE` rule, because `.IGNORE: <target>` ignores errors
  without touching `MAKEFLAGS`. `tests/integration/test_write_guard.py` runs
  each flag against a real make.
- **A git command that ran and failed is no longer read as "no git".**
  `scripts/git_tree.py` raised `NoGitError` for every git failure, and
  `scripts/run_evals.py` and `scripts/gate_evidence.py` then wrote without
  the ignore check, as they do where there is no repository. It now raises
  `NoGitError` only when git is not installed or no `.git` entry exists where
  git would search, and `GitFailedError`, with git's exit status and stderr,
  for anything else. `scripts/gate_evidence.py`, `scripts/run_evals.py`,
  `scripts/trace_requirements.py` and `scripts/run_make_target.py` refuse on
  it with exit 2 and write nothing. A corrupt repository, or one git refuses
  as unsafe, now stops `make verify` instead of passing unchecked.
- **The evidence writer refuses a path reached through a symlink.**
  `scripts/gate_evidence.py` checks the record, its temporary file and every
  goal's junit report with `scripts/git_tree.py` `through_symlink` before its
  first write or delete, and exits 2 naming config/project.json
  `evidence.dir`. A symlinked `.evidence`, a symlinked parent or a symlinked
  record file could carry a write, or the delete of a stale report, outside
  the project.
- **A symlinked `.venv` is ignored like a real one.** `.gitignore` named
  `.venv/`, `venv/`, `node_modules/` and the other tool directories with a
  trailing slash, which git matches only against a directory; a `.venv`
  symlink to a shared environment was committed by `git add -A`, and as an
  untracked file it blocked `copier update`. Every plain directory name now
  carries no slash, and `tests/integration/test_ignore_patterns.py` plants a
  symlink for each name in both `.gitignore` and its template twin and asks
  git whether it is ignored.

## [0.2.2] — 2026-10-09

### Added
- **`doc_drift` — a shipped document cannot silently drift into history or
  one host's facts.** The new `config/project.json` block names
  `history_paths` (the changelog, ADRs and plan docs, where a slice id or a
  dated measurement belongs) and `forbidden_phrases` (each a regular
  expression with the reason it is refused). `tests/integration/test_doc_drift.py`
  reads it and refuses, in the prose of every other `.md` (and `.md.jinja`
  twin), a concrete campaign or slice id, a forbidden phrase, a loopback port no
  non-Markdown file declares, and, in the template, a citation of a document
  `copier.yml` never ships. A missing or malformed block fails the test rather
  than skipping it. Code spans and fences are exempt, so a command or a quoted
  example still reads. A project's own shipped docs that name a slice id or a
  host phrase in prose go red on update until the text moves under
  `doc_drift.history_paths` or is reworded.
- **The newcomer documents are held to the tree.** `doc_drift` gains
  `one_hop`, `layout_heading`, `roster`, `audiences`, `limits_guide`,
  `upgrade_guide` and `gate_target`, and `tests/integration/test_doc_drift.py`
  refuses: an entry document that stops linking a document it must reach in
  one hop; a README layout tree that misses a top-level directory that ships;
  a guide roster row with no audience, or audiences out of order; a waiver the
  checkers, the child-process allowlist or the drift test grant, or an exit
  code of a script `make verify` runs, that the limits guide does not name;
  and, in the template, a copier task or migration without a row of its own in
  copier's order, an exclusion the upgrade guide does not name, or a copier
  version floor it does not state. Only a dot-directory git tracks counts as
  shipping, and the upgrade guide's prose is read for never-shipped citations
  like any other document's. Each rule has a twin test that removes one item
  and asserts the rule goes red.
- **Two guides.** `docs/guides/limits-and-troubleshooting.md` says what
  adopting costs, the risks the rails leave open, the checks that pass by
  skipping, every waiver, every exit code and the common fixes;
  `docs/guides/generate-and-upgrade.md` covers generation, what arrives,
  `make new`, adopting into an existing repository, `copier update`, and one
  checklist row per update step with its exit codes and recovery. The guide
  roster gains an `Audience` column.
- **A README for a newcomer.** It says who keel is for and what it is not,
  lists the prerequisites with the file that owns each, gives a quickstart
  from `copier copy` to `make verify`, points update details to the upgrade
  guide, and ends with where to read next. A generated project's README shows
  the `run-web` line of its own frontend stack, and none for `none`.
- **ADR-K-0016 (proposed): tag locally before the release verify, push only on
  green.** It replaces the order in decision 4 of ADR-K-0009, which cannot
  reach a green verify because the heading test fails until the tag exists.
  `CONTRIBUTING.md` gains a `Release` section with the new order.

### Fixed
- **An update that a conflicted `config/project.json` stopped now says so, and
  can be finished.** A downstream project that had edited its manifest updated
  to 0.2.1: the first migration died on `Expecting property name enclosed in
  double quotes`, and copier ran no later migration, so the update was left
  half done with nothing naming the conflict or the way out. Every copier job
  now refuses, exit 2, over a conflict hunk in a fixed project file one of its
  modules declares reading (`PROJECT_READS`, collected by
  `scripts/jobs/conflict_guard.py` along the job's imports; `child_env.py`
  declares the manifest), naming the file, the hunk's line and, under an
  update, the command that finishes it. `scripts/child_env.py` names a
  conflicted manifest as that conflict instead of a parse error. The new
  `scripts/jobs/finish_update.py` is that command: once the named files are
  resolved, it checks out the template at the commit the update reached and
  runs its after-migrations in order, as copier renders them, and never
  stages or commits; `docs/guides/generate-and-upgrade.md` gains "Finish an
  update that stopped". A project already stopped this way on 0.2.1 copies
  that script in and runs it with `--template` (see the troubleshooting
  guide). `keep_edited_retired.py`'s own rerun line also no longer names
  copier's temporary template clone, which is gone by the time anyone reads
  it. `make audit-project` predicts the refusal and names the finish command.
  `tests/integration/test_copier_finish_update.py` replays the downstream
  update end to end and checks `--dry-run` against the migrations copier
  itself runs. `restamp_docs.py` no longer imports
  `scripts/check_structure.py`, from which it took two constants: the guard
  refuses a job over every read of each module it imports, so a conflict in
  that module, or in a file only the checks read (the Makefile among them),
  stopped the last migration of an update that otherwise finished. A test now
  fails any job whose imports hold a reading module it takes only constants
  from.
- **Stale claims in the shipped docs, found by a documentation audit.**
  - *Wrong facts:* the `adr` key (not `adrs`) in `tests/README.md`; the unit
    mirror rule in `tests/unit/README.md`; `make test` is plain pytest over the
    whole suite; only `fmt` has a rerun proof target, and `fe-install`'s
    lockfile write is unproven; a profile's `tags` and `activates` gate
    nothing; `Showcase.llms_index` and `llms_full` are methods; both
    `API_PROXY_TARGET` defaults are stated; the Astro `:4321` port holds for
    the astro stack only; the `wiki/` directory is read by `mcp/` and the
    agents, so the README no longer advises deleting it; the Q&A lists
    `backend_python`; `rebuild_index.py` has no schedule adapter; check_H's
    paragraph lists everything it validates.
  - *Promises with no code behind them:* the example TOMLs, `config/README.md`
    and the §8 table say no loader ships; `config/practices.json` names its two
    keys with no reader; `runtimes.default` and `models.default` are stated as
    declarative; `evals/README_run.md` says it is a placeholder; the generated
    README no longer offers `make new`.
  - *History in a shipped doc:* landing measurements and slice ids leave
    `docs/guides/deterministic-checks.md`, and the stale ADR-K-0008 grace note
    leaves the CONVENTIONS catalogue, where the module-contract row folds into
    the module-header row.
  - *One host's facts:* a leaked dev port, "this repo's python is 3.6", and a
    vendor name in the README's opening line.
  - *Dangling or missing links:* the guides roster no longer cites a
    never-shipped design doc; `docs/architecture/README.md` links
    `transports.md`; the frontend READMEs name every page and helper and say
    copier prunes the unchosen stack; the README layout tree adds `runtimes/`,
    `.github/` and `.claude/`.
  - *Accepted ADRs* K-0004, K-0011 and K-0012 each gain a one-clause pointer
    to what narrowed them since; their decisions are unchanged.

## [0.2.1] — 2026-10-09

### Added
- **`make_targets.write_shape_exempt` — a write-shaped target that is not a
  write keeps its label under a named reason.** check_W no longer demands
  `[write]` or `$(WRITE_GUARD)` of a target the new `config/project.json` key
  names, such as bedrock-platform's `[cost]` `doc-review-apply`; an entry
  naming a target no makefile defines, no `write_shapes` suffix matches, no
  label annotates or that is already `[write]` is an error. The key is
  required, and keel ships it empty: a project's manifest gains
  `"write_shape_exempt": {}` on update
  (`docs/adr/keel/K-0015-write-shape-exemptions-and-guarded-recipe-converse.md`,
  accepted).
- **`structure.project_checks` — a project adds structure checks without
  editing `scripts/check_structure.py`.** The new `config/project.json` key is
  absent or null (off), or a directory already in `structure.extra_toplevel`.
  The template never ships the key, because one inserted beside
  `extra_toplevel` conflicted on update with every project that had declared a
  directory there; a project adds it when it adopts. The gate runs
  `check(root)` from each top-level `*.py` module there after every lettered
  check, in file-name order, and reports `project:<stem>` findings: what a
  check returns, and what it reports through the gate's `err()` and `warn()`.
  Every way a module can fail is an error naming it: a name that is not a
  regular file (a dangling symlink), a load failure, a conflict hunk, a missing
  `check`, a raise or exit, a malformed return value, or leaving the gate's
  `errors` or `warnings` as anything but a list. A declared directory with no
  module is an error too. A project check only adds
  findings, and `make audit-project` never runs one
  (`docs/adr/keel/K-0014-project-owned-structure-checks.md`, accepted). Not
  breaking: an absent key is silent. A project that edited
  `scripts/check_structure.py` moves each rule into the directory and restores the
  template's file; its next update then merges no edit there.
- **`check_Z` and `tests/integration/test_work_trailers.py` — campaigns and
  slices carry one checked name.** A campaign is `CMP-<n>` and a slice
  `CMP-<n>.S<m>`, the grammar read from the new `config/project.json`
  `work_naming` block (CONVENTIONS §20). `check_Z` holds every plan doc's
  slice table to it: each row is a slice of the one campaign its heading names,
  numbered from `S1` with no duplicate or gap, a campaign is declared once,
  campaigns run from 1, and an id-shaped prose token in any Markdown file is
  well formed and names a declared id. The trailer test holds each commit after
  `work_naming.adoption_boundary` to at most one bare, declared `Slice:`
  trailer and a well-formed `Backlog:` trailer. Another repository's slice is
  named `<project>:CMP-<n>.S<m>`, the same form project-jarvis's ledger reads.
  Not breaking for a project whose Markdown has no `kind: design` table with a
  `Slice` first column and no `CMP-` id outside code: `check_Z` is silent
  there, and a history with no `Slice:` or `Backlog:` line whose value has an
  id's shape is a stated skip (a prose line such as `slice: split the parser`
  is not judged). Registered as the gate practice `work-naming`.
- **`child_env.credential_value_patterns` and `child_env.login_name_schemes`
  — a copied value is judged by its shape as well as its user part.** The
  required pattern map names, per lower-case label, a regular expression
  `carries_credential` searches in every copied value and every gate value:
  keel ships `authorization-header`, `http-authorization`, `json-web-token`,
  `opaque-token` and `private-key`. `check_X` refuses an empty map, a bad
  label, a pattern that does not compile and a global inline flag after the
  pattern's start, naming the label and never the pattern. The optional
  scheme list (keel: `ssh`, `git+ssh`, `ssh+git`, `sftp`) makes a URL's
  user part a login name, refused only with a password, so `ssh://git@host`
  is copied and `https://token@host` is still refused. A header needs
  whitespace or a scheme word after its colon, so a `PATH` entry named
  `authorization` is not read as one, and a token padded with whitespace is
  still caught. Measured on this host: 0 of 7 allowlisted values and 0 of 84
  variables in the whole environment matched. The four keys follow
  `child_env._comment`, away from the `credentialed_values` and `prefixes`
  lines a project edits, so `copier update` does not conflict on them.
- **`make_targets.effect_proof_kept_dirs` — the XDG base dirs the effect
  sweep keeps beside its sandbox `HOME`.** The new required
  `config/project.json` key maps each kept variable to its path under `HOME`;
  keel ships `XDG_CACHE_HOME`, `XDG_CONFIG_HOME` and `XDG_DATA_HOME`. check_W
  errors on a name that is not upper case, on `HOME` itself, and on a path that
  is absolute, holds `~` or `$`, leaves `HOME` through `..`, or names `HOME`
  itself, as `.` and `a/..` do. A project's
  manifest gains the key on update, on the line after `write_shape_exempt`; a
  project that edited that line resolves one conflict there.
- **`tests/makefile_copy.py` — a test copies a Makefile with every makefile it
  includes.** `copy_makefiles` copies the include closure
  `scripts/check_structure.py` `walk_makefiles` reports, each at its own path.
  It raises, naming the include, only where a copy would differ from the
  source in a way it can see: a required include through a variable or
  wildcard, an optional wildcard that matches a file, or an include outside
  the root. An include the gate only WARNs about otherwise stays as make sees
  it.

### Changed
- **`run` and `smoke` left `make_targets.effect_proof_skip`, so
  `tests/integration/test_make_target_effects.py` now runs both.** The `run`
  reason ("serves until stopped") was false: the composition root runs once and
  exits. The `smoke` reason (an empty selection) is gone, because smoke now
  ships a test. A project that kept either entry gets it removed by
  `copier update`; one that still needs to skip `run`, because it declares
  `layers.app` null, re-adds the entry with that reason.
- **A credential refusal names the pattern it matched.** `build_child_env`
  and `scripts/run_make_target.py` add `matched: NAME=label` to the message
  and still never quote the value. A gate value such as `PY=tok_...` that only
  a pattern catches is refused before make runs.
- **The effect sweep runs each `[local]` target under a fresh empty `HOME`.**
  `tests/integration/test_make_target_effects.py` gives every target its own
  empty `HOME` in the test's scratch, keeps the
  `make_targets.effect_proof_kept_dirs` variables (the caller's absolute value,
  else that path under the caller's `HOME`, else unset), and fails a target
  that writes that `HOME`, as well as one that is red or changes what git sees.
  Before the first target it checks that `scripts/child_env.py` hands make the
  sandbox `HOME` and each kept value, and raises if it does not. Measured on
  keel: 26 targets ran and none wrote its `HOME`. A FIFO, socket or device a
  target leaves in that `HOME` is recorded by its type and never opened, so it
  fails the target instead of hanging or crashing the sweep.

### Fixed
- **A guarded recipe under a narrower label is a check_W error.** A labelled
  target whose recipe calls `$(WRITE_GUARD)` anywhere in any line, chained
  (`$(WRITE_GUARD) && cmd`) or trailed by blanks, must be `[write]`: the gate
  runner admitted a `[read]` one and the guard then killed it. A `$$`-escaped
  `$$(WRITE_GUARD)` is text make hands the shell, so it is not a call.
- **`make audit-project` under an old `python3` names the floor.** `PY` now
  defaults to `.venv/bin/python` when it exists, and every target whose recipe
  needs the project interpreter reaches `check-python` first (a prerequisite,
  or in `audit-project` the line after its usage checks), so a 3.6 host
  python3 stops on the `requires-python` message instead of a SyntaxError in
  `scripts/audit_project.py`. `tests/integration/test_gate_scope.py` derives
  the needy targets from the recipes.
- **`make audit-project` predicts a migration that refuses over the update's
  own conflicts.** It exited 2 when an `after` migration stopped on a module
  the update left conflicted (bedrock-platform's edited
  `scripts/check_structure.py` stopped the restamp). The real update stops
  there too, so the audit now judges the tree copier leaves, names the
  migration and every one after it under not checked with the rerun, and,
  when the restamp is among them, names `make restamp-docs` in the freshness
  and restamp groups. A refusal over a file the update did not conflict is
  still exit 2. `scripts/jobs/conflict_guard.py` gains `REFUSAL` and
  `read_refusals`, the parser for its own refusal line.
- **A `copier update` over a conflicted module stops with its name, not a
  traceback.** Every `after` migration (`keep_edited_retired`,
  `declare_no_app`, `resolve_stamp_conflicts`, `restamp_docs`) now follows its
  imports through the project's modules before importing them, with the new
  `scripts/jobs/conflict_guard.py`. When one holds a conflict hunk, the job
  names each file and line and the command to rerun once they are resolved,
  and exits 2. Before this, the restamp died on a `SyntaxError` at the first
  marker in `scripts/check_structure.py`. `restamp_docs` also leaves a
  document git lists as unmerged, or one that holds a hunk, together with its
  twin, and names each skip on stderr. It no longer rewrites the project's
  stamp inside a conflict nobody has resolved yet. Run by hand over a
  `config/project.json` it cannot read, it names the manifest's hunk line and
  `make restamp-docs` and exits 2, where it raised a `ChildEnvError` traceback
  before. `conflict_guard.py` is a library those jobs import, not a script.
- **`make run` runs the composition root config/project.json `layers.app`
  declares.** The recipe was `$(PY) -m app` with no `PYTHONPATH`, so it worked
  only when the caller's environment already had `src` on the path and failed
  with `No module named app` everywhere else, including every generated
  project's clean shell. It now sets `PYTHONPATH` as the test tiers do and runs
  `scripts/run_app.py`, which reads the new `layers.app`
  (`{"language", "path", "module"}`, or `null` for a project with no
  composition root). An absent or null `layers.app` exits 2 with a message
  naming which. `check_H` errors on a `layers.app` whose path is not a package
  with `__main__.py` or a `.py` file, or whose module is not that path's dotted
  form. An absent key stays silent, so a project generated earlier gets it
  through `copier update` before anything judges it. `scripts/run_app.py
  --help` (or `-h`) describes the runner and runs nothing; the app's own
  arguments go after `--` when the first of them is one of those.
- **`copier update` keeps a project that deleted `src/app` green.** Such a
  project receives `"app": {"path": "src/app", ...}` from the update, and
  `check_H` errors on the absent path. The new migration
  `scripts/jobs/declare_no_app.py` acts only when the declared path is absent
  and the pre-update manifest had no `layers.app`: it sets `layers.app` to
  null, declares the smoke test's marker in
  `make_targets.empty_test_selections` and adds the target that runs
  `scripts/run_app.py` to `make_targets.effect_proof_skip`, names the edits on
  stderr, and changes no other byte of config/project.json. A project that
  declared `layers.app` itself is left to `check_H`, whose error now names the
  null remedy. A project that deletes `src/app` after the update makes the
  same three edits by hand, as `src/app/AGENT.md` and `src/app/README.md` say.
- **`copier update` no longer stops on a document whose only conflict is its
  `updated:` stamp.** A project generated before generation stamped documents
  on arrival, or one rendered across midnight without `SOURCE_DATE_EPOCH`,
  carries stamps the template never had, so an update that moved the
  template's stamp conflicted on that one line in every such document. The new
  migration `scripts/jobs/resolve_stamp_conflicts.py` runs just before the
  restamp: a Markdown document whose markers make one hunk, each side the
  frontmatter `updated:` line and nothing else, takes the later date and is
  marked merged. Every other conflict keeps copier's markers and is named on
  stderr (`left <path>: <reason>`), as is a stamp that is not a date. A git or
  write failure exits 2.
- **A make target that runs pytest fails when zero tests ran.** pytest exits 5
  only when nothing is collected, and a selection whose every test skipped
  exited 0, so `make smoke` could pass with no assertion executed.
  `tests/conftest.py` now counts the tests that ran (passed, failed or xfail)
  and `tests/selection_guard.py` fails a run of zero, naming the selection. A
  bare `-m <marker>` selection may be declared empty in the new
  `make_targets.empty_test_selections` (`{marker: reason}`); that run exits 0
  and prints the reason, and the entry goes stale, failing the run, once a test
  of that marker runs. `check_W` also errors on an entry no `pytest -m` recipe
  selects. A run narrowed by a path or `-k` is named as given and is never
  exempt, since only a bare `-m <marker>` run can be declared; `--collect-only`,
  `--setup-plan` and `--setup-only` run no test and are left alone. Breaking
  for a project with a pytest tier that selects only skipped tests, and for a
  single test file run alone whose tests all skip: either now exits 5.
- **`make smoke` ships a real test.** `tests/smoke/test_app_runs.py` runs
  `make run` with the allowlisted environment and requires exit 0, so the
  tier proves the composition root starts instead of selecting nothing. It
  skips when `layers.app` is null; such a project declares `smoke` in
  `make_targets.empty_test_selections`, as `src/app/README.md` says.
- **keel's own tests give the same verdict in a generated project.** In a
  project that adds an area makefile, a project ADR and a credentialed proxy,
  18 keel tests were red on a correct tree. `tests/integration/test_write_guard.py`,
  `test_child_process_environment.py`, `test_gate_scope.py` and
  `test_empty_selection.py` copied the root Makefile without the makefiles it
  includes, and now copy them with `tests/makefile_copy.py`.
  `tests/unit/scripts/test_check_y.py` asserted that a project has no ADR of
  its own, and `tests/unit/scripts/test_child_env.py` asserted keel's empty
  `child_env.credentialed_values`; each now reads the project's own config and
  also runs on a fixture that adds what a project adds. The credentialed-proxy
  case of `test_child_process_environment.py` planted `HTTPS_PROXY`, which a
  project may opt in, and now plants a `*_proxy` variable its config does not,
  skipping with the reason when none is left.

### Security
- **A child process no longer inherits a parent's `git -c` settings.**
  `build_child_env` never copies `config/project.json`
  `child_env.config_injection_names` (`GIT_CONFIG`, `GIT_CONFIG_COUNT`,
  `GIT_CONFIG_PARAMETERS`) or a name under `config_injection_prefixes`
  (`GIT_CONFIG_KEY_`, `GIT_CONFIG_VALUE_`), even under `repo_context=True`;
  these override `GIT_CONFIG_GLOBAL` and reach every hook. `check_X` refuses an
  allowlist that admits one, through `names`, a prefix that covers or is
  covered by one, the `make_targets` variables, `models.credential_env` or
  `repo_context_names`. `tests/conftest.py` and `tests/hermetic_git.py` strip
  the family too, because the suite's own git and copier do not start through
  the helper. A credential that is not a URL user part (a bearer header, a JWT,
  an opaque token, a PEM private key) is now refused by
  `credential_value_patterns`; before this change 0 of 9 such forms were
  caught. Patterns do not cover every secret: a low-entropy token and a
  standard base64 secret holding `/` pass. Upgrading: an older project's
  `make check` names `child_env.config_injection_names` and
  `child_env.credential_value_patterns` as missing until `copier update` brings
  the four keys, which arrive beside `repo_context_names` without a conflict;
  a project that allowlisted a `GIT_CONFIG` name removes it.

## [0.2.0] — 2026-10-07

### Added
- **`check_Y`, `scripts/jobs/keep_edited_retired.py` and the audit's
  `retired` group — template and project ADRs keep their own numbers.**
  `check_Y` holds every ADR to its number space as `config/project.json` `adr`
  names it: a project ADR in `docs/adr/` is `NNNN-<slug>.md` and never carries
  the template prefix, a template ADR in `docs/adr/keel/` is
  `K-NNNN-<slug>.md` and is one the template ships (`adr.template_adrs`), an
  ADR anywhere else is an error, a number is unique within its space, and the
  title names the file. `keep_edited_retired.py` is copier's first `after` migration: it
  puts back each file the update deleted that the project had edited (only the
  `updated:` value is discounted) and names it on stderr, because copier
  deletes a retired file before any migration runs. `make audit-project`'s
  `retired` group reports the same files, by the same `is_edited`, as an owed
  error. Registered as the gate practice `adr-number-spaces`
  (`docs/adr/keel/K-0013-template-and-project-adr-number-spaces.md`, ADR-K-0013).
- **`check_X` and `scripts/child_env.py` — a child process gets an
  allowlisted environment.** `build_child_env` starts from an empty dict and
  copies only the names `config/project.json` declares: `child_env.names` and
  `child_env.prefixes`, the `make_targets` unattended and gate variables, and,
  for a model adapter, its `models.credential_env` names. A missing or
  malformed manifest is an error, never the parent's environment. `check_X`
  holds every `subprocess`/`asyncio` spawn under the code roots outside
  `tests/` to it, with no waiver, and errors on `os.system`, `os.popen`,
  `os.exec*`, `os.spawn*` and `pty.spawn`
  (`docs/adr/0012-child-process-environment-allowlist.md`, accepted).
  Registered as the gate practice `child-gets-an-allowlisted-environment`.
- **`make audit-project DEST=<path>` previews what another keel project owes
  before it updates.** `scripts/audit_project.py` runs this checkout's checks
  A–X in-process on the tree a real `copier update` of a scratch copy of DEST
  leaves (see Fixed, below). It adds the doc-freshness judge and the restamp
  worklist, groups every finding by check letter with the check's own message
  and an origin label, and lists what it did not run under "not checked". An
  error only before the update is reported as resolved by it and is not owed;
  it exits 1 only on an owed letter error or when it saw no file, and 2 when it
  refuses DEST, cannot render DEST's answers or the update fails. It
  never imports, executes or `make`s DEST's code, runs no command DEST's git
  config names (filter drivers, fsmonitor, signature verification), and writes
  no byte under DEST. Keel-only: copier excludes the doer, and a generated
  project's `make audit-project` prints the command to run from the template.
- **`scripts/check_structure.py --root PATH` and `run_checks(root)`.** The
  checks stay this checkout's; every file they read, the JSON configs in
  `JSON_CONFIGS` included, is read under PATH. `CHECKS` registers every check
  in run order. With no `--root` the output is byte-identical to before.

### Changed
- **BREAKING: the template's ADRs move to `docs/adr/keel/K-NNNN-<slug>.md`.**
  Keel's ADR-0001 to ADR-0012 are now ADR-K-0001 to ADR-K-0012, and
  `docs/adr/` holds only the project's own ADRs, numbered from 0001; each moved
  ADR keeps its `id:`. A generated project's update deletes the old template
  copies, keeps any it edited (named `kept <path>: ...`), and adds the `adr`
  block to `config/project.json`. A project ADR named `K-NNNN-...` in
  `docs/adr/` is now a gate error. `make audit-project` names each edited file
  the update would still delete, such as one a named `rm` migration removes.
  This is the first breaking change to the generated-project
  contract, so the next release is 0.2.0 (ADR-K-0013; ADR-K-0009).
- **`review_docs` and `restamp_docs --check` no longer rewrite `.git/index`.**
  Both read changed paths through `review_docs.modified_paths`, which runs
  `git status --porcelain --ignore-submodules=all` through
  `review_docs.git_argv`: `--no-optional-locks`, with fsmonitor, signature
  verification and every configured filter driver switched off; the
  `git diff --relative HEAD` it replaces refreshes stat data and rewrites the
  index (measured on git 2.43.5, `GIT_OPTIONAL_LOCKS=0` included).
  `restamp_docs.pending(root, today)` returns each doc `--check` would restamp
  with its current and target stamp. A governed doc that cannot be read is
  named on stderr with exit 1, as a non-date stamp is, instead of a traceback.
- **Every child process keel starts gets the allowlisted environment.** The
  11 spawn calls in `models/`, `agents/`, `mcp/` and `scripts/` pass
  `env=build_child_env(...)`. `claude_code_headless` gives the CLI
  `ANTHROPIC_API_KEY` and `CLAUDE_CONFIG_DIR` and no cloud or forge credential.
- **`scripts/run_make_target.py` forwards an environment gate variable.** A
  `make_targets.gate_vars` value (`PY`) found in its environment and not given
  as `--make-arg` goes onto make's command line under the same one-word rule; a
  value that is not one path-like word is refused before make runs.
- **Upgrading: add `child_env` and `models.credential_env`.** After
  `copier update`, `config/project.json` needs both blocks (copy keel's), or
  `make check` fails and every child refuses to start. A project whose model
  CLI authenticates through other variables adds them to
  `models.credential_env.<adapter>`; bedrock-platform, for example, adds its
  cloud provider's mode, region and profile names. A project whose tools need
  another variable adds it to `child_env.names`. A project's own `subprocess`
  call without `env=build_child_env(...)` now fails `make check`. This does not
  sandbox a child: one running as the same user can still read credential files
  and its parent's `/proc/<pid>/environ`.

### Fixed
- **A credential embedded in an allowlisted variable no longer reaches every
  child.** The proxy names are allowlisted, so `HTTPS_PROXY=http://user:pass@proxy`
  reached every child process verbatim. `build_child_env` now raises
  `ChildEnvError` for a copied value carrying user information, naming the
  variables and never the value. `carries_credential` judges a user part in
  any URL authority (`scheme://` or a leading `//`), a whole value
  `user[:password]@host:port`, and, in a variable whose name ends `_proxy`,
  any user part urllib's proxy parser reads. A locale list such as
  `LANGUAGE=sr_RS:sr@latin` is not refused. `scripts/run_make_target.py`
  refuses a gate value, explicit or forwarded, that carries a credential, and
  no longer quotes any value in a refusal, because before this fix a refused
  `PY` was echoed in its message or put on make's command line. A project whose
  children must authenticate through such a proxy names each variable in
  `config/project.json` `child_env.credentialed_values` with the reason;
  `check_X` refuses an entry the allowlist does not copy. Upgrading: the key
  arrives as `{}` through `copier update`, and an older project owes no new
  error.
- **A child process no longer inherits the git repository its parent was
  started in.** `build_child_env` drops `config/project.json`
  `child_env.repo_context_names` (git's `--local-env-vars` plus `GIT_NAMESPACE`
  and `GIT_QUARANTINE_PATH`) unless a call passes `repo_context=True`, and
  `check_X` refuses a manifest that allowlists one. Measured: under a hook's
  `GIT_DIR`, `review_docs --strict` on another repository judged 0 documents
  and exited 0. `tests/conftest.py` strips the same names at import, because
  the suite's own git (`tests/hermetic_git.py`, copier) does not start through
  the helper; under a parent `GIT_INDEX_FILE` the hermetic clone had written
  into the parent's index, leaving it pointing at a blob the parent does not
  have. An older project's `make check` now names
  `child_env.repo_context_names` as missing until it takes the update, and the
  same message says to move git's repository variables out of
  `child_env.names`, listing the `GIT_` names it holds.
- **`make audit-project` no longer reports a false owed error for an edited
  allowlist.** `scripts/audit_project.py` merged every list as one value, so a
  project that had added its own `child_env.names` entry was judged on its
  pre-update list: an owed X error and a predicted copier conflict, although
  `copier update` merged the list cleanly. The list is now judged as copier's
  own update merges it, one item per line, and reported as `merges` (since the
  next entry, the audit runs that update rather than merging itself).
- **`make audit-project` judges the tree the update leaves, so it no longer
  owes an error the update itself fixes.** It merged only the JSON configs and
  read every other file as DEST had it, so a key the update brings was judged
  against a file the update also changes: a project generated at 7f0a68b owed
  one W error (`effect_proof_skip` naming `audit-project`, whose target arrives
  in the same update), and so did bedrock-platform. The audit now runs a real
  `copier update --trust --conflict inline` on a scratch copy of DEST against a
  clone of this checkout, and runs checks A–X on the copy before and after: an
  error after the update is owed, an error only before it is resolved by the
  update, and a file copier leaves conflicted is listed under `[conflict]` with
  its findings not judged. A conflicted file is never put back to DEST's bytes
  beside the update's other files: the tree is checked with every conflict
  hunk the project's way and again the template's way, a finding both have is
  owed and one only one has is not judged (a project that names its own target
  on the Makefile's `.PHONY` line, which the update also changes, no longer
  owes the `audit-project` entry). The `[config]` group names what copier's
  merge did to each key (`arrives`, `updates`, `merges`, `removed-upstream`),
  warns (`update-refused`) when the real update would refuse DEST, outside git
  or with uncommitted changes, which it names, and the origin `template-new`
  names a file only the update brings. The update's own
  tasks and migrations run in that copy, which the "not checked" section says.
  DEST and this checkout's index are still never written; the scratch
  directory is removed on exit; a failed update is exit 2. When DEST's
  `_commit` does not resolve here, nothing is predicted and DEST is judged as
  it stands.
- **`make site-static` dirtied the tree in a project whose frontend is not
  astro.** It writes the static snapshot into the first frontend app's
  `public/`, and `.gitignore` covered only `src/frontend/astro/public/`, so in a
  react-vite project the run left `public/api/`, `llms.txt` and `llms-full.txt`
  untracked. Both `.gitignore` twins now ignore `src/frontend/*/public/api/` and
  the two `llms` files for every stack, and
  `tests/integration/test_copier_generation.py` runs `site-static` through the
  read-only gate runner in a generated react-vite and astro project.

### Changed
- **`scripts/apply_refactor.py` gates through the read-only runner.** Its gate
  now goes through `scripts/run_make_target.py`, so `--gate fmt` is refused and
  rolled back as red instead of passing, and a gate run that changed the tree
  is red with the changed paths in `gate_output`.
- **`scripts/run_make_target.py` is now a read-only gate runner.** It used to
  check only that a target was a plain token. It now runs a target only when
  its effect label, closed over its prerequisites, is inside
  `config/project.json` `make_targets.gate_effects`; refuses an extra argument
  that is not a `NAME=VALUE` variable named in `make_targets.gate_vars` with a
  one-word path-like value, and a tree without git; passes `RALPH=1` last so
  `$(WRITE_GUARD)` refuses a `[write]` recipe; and fails a green run that changed
  what git lists, content or index, naming the paths. A refusal exits 2.
- **`make help` prints each target's effect label** and a legend, and filters
  with `EFFECT=<word>` or `AREA=<area>` (`scripts/make_help.py`).
- **Upgrading: add the `make_targets` block and label your targets.** After
  `copier update`, `make check` fails until `config/project.json` carries a
  `make_targets` block (copy keel's: `unattended_vars`, `gate_runner_var`,
  `gate_effects`, `write_shapes`, `area_dir`, `effect_proof_skip`, `gate_vars`)
  and every
  `## `-annotated target in the project's own makefiles opens its help with a
  label such as `## [local] ...` or `## [tree] ...`. A target that changes
  shared remote state is `[write]` and opens its recipe with `$(WRITE_GUARD)`.
  `make help EFFECT=tree` lists what a gate will refuse.
- **Upgrading: re-audit every target you already label `[local]`.** `local` is
  narrower than bedrock-platform's: it now means the target changes nothing git
  lists. A formatter or a generator of committed files is `[tree]`, so
  bedrock-platform's `[local] fmt`, `fe-install` and `agent-surface-schema`
  become `[tree]`. check_W cannot see this, because a label is only proven by
  running the target: the gate runner now runs a `[local]` target as a gate and
  fails it only after it has rewritten the tree, and
  `tests/integration/test_make_target_effects.py` fails the label. Relabel before
  you gate.

### Added
- **Effect labels on every make target, held by `check_W`.** Every `## `
  target opens its help with one bracketed label of one or more words from
  `local`, `tree`, `read`, `cost`, `write`, comma-separated in that order
  (`local` only alone, so `doc-review-apply` is `[tree,cost]`); a target
  annotated twice carries one label; a composite's label covers what its prerequisites and `$(MAKE)` calls
  reach; a `[write]` recipe opens with `$(WRITE_GUARD)`, which refuses under any
  `make_targets.unattended_vars` name (`CI`, `RALPH`). Measured over keel: 37
  annotated targets, 32 `[local]`, 5 carrying `tree`
  (`docs/adr/0011-make-target-effect-labels.md`, accepted; adapted from
  bedrock-platform's `docs/adr/0010-areas-and-effect-labels.md`). Registered as
  the gate practice `make-target-declares-its-effect`.
- **`tests/integration/test_make_target_effects.py` — a `[local]` claim is
  measured.** It runs every `[local]` target through the gate runner in a
  hermetic clone of the working tree and fails any that is red or changed the
  tree; a skip is by name and reason in `make_targets.effect_proof_skip`, a
  stale skip fails, and a planted target proves the sweep can go red.

### Fixed
- **A generated project failed its own doc-freshness test on arrival.** Every
  `updated:` was a literal from keel's history, so committing a project on the
  day it was generated made 112 of 112 governed documents stale under
  `tests/integration/test_doc_freshness.py`. Every `copier update` that changed
  a document repeated the defect. Copier now runs the new restamp writer at
  generation and as the last update migration, so a document is stamped on the
  day it arrives. The rule itself is unchanged
  (`docs/adr/0010-generation-needs-trust-to-stamp-docs.md`). The copy task
  carries no mode flag: it stamps what git would commit, so it is also right
  when generating into a repository that already has history, and under
  `copier update --conflict rej` (an earlier `--fresh-only` design measured 105
  of 113 documents stale in the first case and one `.rej` per document in the
  second).
- **The writer and the judge could stand on different days.** `review_docs`
  ignored `SOURCE_DATE_EPOCH`, and the writer stamped only its own today while
  the judge also demands the last commit date. Under a pinned epoch behind a
  commit, `make restamp-docs` wrote nothing and `--check` passed while
  `make check-docs` stayed red. Both now resolve today through
  `review_docs.resolve_today`, the writer's target is never earlier than the
  last commit, and a `SOURCE_DATE_EPOCH` past year 9999 is a named error
  (exit 2) instead of a traceback.
- **A project below its repository's top missed its own modified documents.**
  `review_docs` read `git status --porcelain`, whose paths are relative to the
  repository top, so under `--root sub` no modified document ever matched. It
  now reads `git diff --relative`, as the writer does.
- **The doc reviewer no longer sends stale stamps to the model.** A stale stamp
  is a rule's decision and keeps `make check-docs` red, so a gated edit for it
  could never land. It is counted in `stale` and cleared by
  `make restamp-docs`.
- **`review_docs` missed two document shapes.** A document starting with a
  byte-order mark was ungoverned, because `startswith("---")` is false after
  U+FEFF. An empty `updated:` read the next line's token as its date, because
  `\s*` crosses the newline. The judge and the writer now share one grammar,
  `review_docs.updated_span`.
- **`wiki/INDEX.md` was neither tracked nor ignored.** The MCP action server's
  `rebuild_index` action writes it by default — a generated view sitting beside
  three that were already ignored — so running the action left a clean checkout
  dirty, and `make new` refuses to generate from a dirty tree. Ignored now in
  both `.gitignore` twins, and stated as the seventh rule in
  `docs/guides/idempotency.md` §3: a doer's output path goes somewhere git has an
  opinion about.
- **An unknown directory was invisible to the structure gate.** `check_B`
  labelled only the directories in its own `TAXONOMY` list, so a `parked/` at
  the root passed with zero errors. The first generated project reported it,
  and it reproduced in keel and in a project generated from it. The top level
  is now closed: an undeclared non-hidden directory at the root is an error that
  names both fixes. The new `config/project.json` `structure.extra_toplevel`
  declares a project's own top-level directories. A declaration must name a
  directory that exists, must not repeat a CONVENTIONS §2 row, and the directory
  carries `README.md` + `CLAUDE.md`. An undeclared symlinked directory warns,
  because no check reads through a link. `AGENT.md` no longer claims that every
  directory is labelled: the gate holds every top-level directory and every
  `agents/<name>/` (CONVENTIONS §2, §13), and 39 of keel's 59 nested non-hidden
  directories legitimately carry only one label or none.

### Changed
- **Upgrading: declare your own top-level directories.** After `copier update`,
  a project with a top-level directory outside the CONVENTIONS §2 taxonomy fails
  `make check` with `ERROR <dir>/: top-level directory is not in the taxonomy`.
  The fix is to add the name to `config/project.json` `structure.extra_toplevel`
  and give the directory a `README.md` and `CLAUDE.md`, or to move it under an
  existing directory. A directory directly under `agents/` (an agent, or the
  shared `agents/tools/`) without both files now fails the same way.
- **`copier copy` and `make new` now require `--trust`.** This supersedes the
  0.1.0-era note below that generation needs no flag. Generation now runs a
  copier task, and copier refuses a template with tasks unless it is trusted;
  the refusal names "tasks". Every documented copier command carries the flag,
  pinned by `tests/integration/test_copier_generator_contract.py`
  (`docs/adr/0010-generation-needs-trust-to-stamp-docs.md`).
- **A stale-document finding names its remedy.** Each `review_docs` reason now
  ends with `make restamp-docs`.
- **The corpus fixed point is now proven across PROCESSES, not just across two
  builds.** `make check-corpus` runs both of its builds in one process, so it
  shares that process's string-hash order and cannot see a set-iteration
  dependency; `PYTHONHASHSEED` is pinned nowhere in this repo, so that order
  really does vary run to run. `tests/integration/test_idempotence.py` now builds
  under two different seeds, in two subprocesses, to two different output paths,
  and requires the bytes to match.
- **`is_safe_target` says what it does not mean.** `scripts/run_make_target.py`
  validates that a target is a plain token, never that it is read-only:
  `site-data`, `fmt` and `doc-review-apply` are all plain tokens that write. An
  agent gating on a target it has not read can mutate what it believes it is only
  measuring. Stated in the docstring and in `docs/guides/idempotency.md` §6; declaring a
  target's effect is not yet possible and is named as such rather than implied.

### Added
- **`scripts/jobs/restamp_docs.py` and `make restamp-docs` — the writer that
  keeps `updated:` true.** It sets a stale stamp to today on every document that
  is new, changed against `HEAD`, or already stale against its last commit. It
  changes only the date bytes, never moves a stamp backwards, and takes today
  from `--today`, then `SOURCE_DATE_EPOCH` in UTC, then the clock. It declares
  `rerun: fixed-point`, and `tests/integration/test_idempotence.py` proves the
  claim. `--check` lists what it would change and writes nothing.
- **`check_V` — a writer declares what a second run does, and the tree is held
  to it.** Every doer here already reached a fixed point when it was measured:
  generating twice from the same answers gives byte-identical trees, re-running
  the generator over an existing project writes nothing, `copier update` against
  the recorded revision leaves the working tree clean, and the corpus, both
  schemas and the static snapshot all land identical on a second run. Nothing
  held any of it there. The property was a habit, and a habit is exactly what a
  generated project does not inherit — the tenth writer somebody adds downstream
  appends instead of rewrites, and the first anyone knows is an artifact that
  grows every CI run. So the obligation now sits where the author already is: a
  module that writes to the filesystem says `effect: writes` in its gated header
  (the CONVENTIONS §10 `tool_effect` vocabulary, reused rather than re-invented),
  says what a second run does (`rerun:` — `fixed-point`, `append-only` or
  `unsafe`), and, for the strong claim, names a `rerun_proof:` in the same closed
  grammar `check_T` holds `enforced_by` to. All ten of this repo's writers now
  declare `rerun: fixed-point`; the check found them and nothing else.
- **`tests/integration/test_idempotence.py` — the behavioural half.** `check_V`
  can only prove the claim was made, so this re-runs the doers that make it and
  asserts the second run changed nothing. It derives its worklist from the
  headers themselves: a writer naming this file as its proof with no case here
  fails the suite, and a case covering a module that stopped claiming it fails
  too. A proof that silently covers nothing is the defect the declaration exists
  to prevent, so the proof is not allowed to be one.
- **Generation and update are now pinned as fixed points.**
  `test_copier_generation.py` asserts two generations with the same answers give
  identical trees and that re-copying over an existing project writes nothing;
  `test_copier_update.py` asserts that updating a project already on the recorded
  revision leaves git clean and does not advance `_commit`. Both render from a
  CLEAN clone, which is the condition the property actually holds under and the
  one `make new` already enforces — copier renders a dirty template by committing
  it afresh each run, so two such runs differ in the `_commit` they record and in
  nothing else. Measured, not assumed.
- **`docs/guides/idempotency.md`** — the code twin of `docs/guides/doc-style.md` §6, which
  governs how an idempotency claim is written rather than how it is made true:
  the three separable properties, the declaration and its two closed
  vocabularies, the six rules for reaching a fixed point (derive rather than
  accumulate, whole files not appends, sort what reaches the output, serialize
  canonically, keep the clock out, replace atomically), the ladder of proofs, and
  the honest declarations for writers that cannot reach one. Reachable from the
  root `AGENT.md`, which `check_U` now requires. Registered as the practices
  `writer-declares-rerun` (gate), `writer-reaches-its-fixed-point` (gate) and
  `idempotent-by-construction` (doc).

### Fixed
- **The check-range pin matched only one of the two spellings people write.**
  `test_gate_scope.py` required the literal word "checks" before a range, so the
  guides roster describing what `check_structure.py` proves as a "list" ending at
  S went stale through the whole of checks T and U — in a row every generated
  project inherits. The pattern now catches the noun forms too, and the row is
  correct.

### Changed
- **`hermetic_git.clone_including_worktree`** — the clone-with-working-tree
  helper moved out of `test_copier_update.py` into the shared test module, which
  is where the two copies of the git environment helper already went after they
  drifted. `test_copier_generation.py` is its second caller.

### Added
- **`check_U` — policy documents are reachable, and `doc-style.md` now is.** A
  practice whose mechanism IS a document must name that document within one hop
  of the root `AGENT.md`: named there, or named in a document named there.
  `check_T` already proved such a path exists; existing is not being found. The
  live instance: `docs/guides/doc-style.md` shipped as the canonical statement of
  how documentation is written here, was cited by four practices, and was named
  by nothing an agent reads by default — not `AGENT.md`, not `CONVENTIONS.md`,
  not the root `README.md`, not `docs/AGENT.md`, not a gate message. The rule
  existed and could not reach the agent it governed. Closed on four paths: an
  `AGENT.md` "Always" bullet beside its Python twin, the reverse twin pointer
  from `python-style.md`, a first rule in `docs/AGENT.md`, and a line in
  `docs/README.md`, whose table had named no guide at all. Registered as the
  practice `doc-policy-reachable`.
- **`check_P` — Makefile help parity.** Every `## `-annotated target must be one
  the `help` recipe's own grep pattern lists; the pattern is read out of the
  recipe rather than restated, so the check cannot agree with a wrong one, and a
  recipe it cannot read is a WARN that says *unverified*. First slice of the
  documentation-quality work: a regression barrier that also fixed a live bug.
- **`check_Q` — cross-references resolve.** Every relative Markdown link in
  prose (file, directory, `#anchor`) must name something that exists, and every
  `§N` citation must name a numbered section — of `CONVENTIONS.md` unless a
  document is named in front of it (`docs/guides/python-style.md §3`); a bare
  `§N` never means "this document". Read from prose and from code/config.
  Green on arrival (57 links and 132 citations as the check counts them, none
  dead); what it buys is that renumbering `CONVENTIONS.md` or moving a doc now
  fails with the full list of citations to update. P, Q and R all land at the
  error tier rather than ADR-0008's release-long WARN, each for the same stated
  reason: the tree complied on arrival, or was made to in the landing commit.
- **`status: superseded` requires `superseded_by`**, as `deprecated` always
  has — one lifecycle rule, two vocabularies (check_A).
- **`check_R` — check catalogue parity.** `docs/guides/deterministic-checks.md`
  and the triggers that run the checks must agree on one membership: every
  catalogued script exists, an error-tier row is reachable from `make
  check-all`, a report row is run by some target, every script `check-all`
  reaches is catalogued, and the hooks table names exactly the hooks
  `.pre-commit-config.yaml` declares. Its first run found four lies, all fixed
  below.
- **`check_S` — roster parity, and six rosters.** A README that declares
  `## What ships here` is held to its directory: every member named exactly once
  in a `Member` column, nothing else named, and a `Not for` cell on every row
  saying what a reader must not reach for that member to do — naming the sibling
  that does. `agents/`, `agents/tools/`, `docs/guides/`, `mcp/`, `scripts/` and
  `scripts/jobs/` now carry one; before, `agents/README.md` named none of its
  four agents and `agents/tools/README.md` none of its seven specs. The two
  READMEs whose members are pruned with the showcase (`docs/guides/`,
  `scripts/jobs/`) are `.jinja` twins, so a `showcase=false` project's roster
  matches its tree.
- **`agents/doc_reviewer/` — the judgment half of the documentation system.**
  A neutral `Plan` on a `Runtime`, twin of `practice_refactor`: `review_docs`
  supplies the deterministic facts (stale stamps, unresolved mentions, every
  roster row), `query_corpus` the style guide's rules, `run_make_target` a green
  `check-docs` baseline; then, per chunk, the model proposes one bounded edit that
  `apply_refactor` applies gated on `make check-docs` and rolls back if red.
  Dry-run by default: no model call, nothing written. Three thin adapters:
  `make doc-review` / `make doc-review-apply` over `scripts/doc_review.py`, a
  `Stop` hook in `.claude/settings.json` over `scripts/hooks/on_stop_doc_review.py`
  (the first hook that file has ever declared), and the `doc-review` skill. A
  `doc-review` pre-commit hook runs the strict deterministic review.
- **The nightly schedule reviews the docs** (`.github/workflows/scheduled.yml`,
  `ops/scheduled/crontab.example`) instead of rebuilding `wiki/INDEX.md`, which
  nothing reads; `rebuild_index.py` stays as the MCP action server's worked
  example. `review_docs.py` moved to `scripts/jobs/`, where time-triggered doers
  live.
- **Documentation practices are registered, and every practice names a
  mechanism that exists.** `config/practices.json` entries carry `subject`
  (`code` | `docs`) and `enforced_by`, a list in a closed grammar
  (`check:<LETTER>`, `script:`, `test:`, `make:`, `doc:<path> §N`, `ruff:`,
  `mypy:`); twelve documentation practices join the twenty-two code ones at
  honest tiers (eight gates, one advisory, three doc). **`check_T`** resolves
  every `enforced_by` reference — the cdmon lesson applied to the registry.
  `scripts/check_practices.py` reads only code-subject entries.
- **`docs/guides/doc-style.md`** — the documentation twin of `python-style.md`:
  what a document is for, one claim per sentence, the discriminator between
  siblings, the citation grammar, freshness as a fact, the plain imperative over
  BCP 14, idempotency stated and proven, and the table of what is enforced,
  advised and judged.
- **`make advise` lists unresolved mentions** — backticked repository paths that
  resolve to nothing (`scripts/jobs/review_docs.py`; advisory, because most are bare
  basenames used as nouns). **`make check` ends with a nudge** naming what its
  gate does not fail on and the one command that reports it.
- **`ModelUnavailable` — absent versus broken, for models.** A `claude` binary
  not on PATH, or an OpenAI-compatible endpoint that cannot be reached, now
  raises the owned `models.ModelUnavailable` instead of a raw `FileNotFoundError`
  or `URLError`; a run that happens and fails still raises `RuntimeError` (or
  the HTTP error it got). The two doers that call a model —
  `scripts/hooks/on_stop_triage.py` and `scripts/refactor_practice.py` — catch
  it, say `model unavailable (...); skipping`, and exit 0: a hook that fires on a
  machine without a model must not fail the event it was attached to. This is
  the prerequisite for anything that runs an agent automatically.
  `models/README.md` is now a roster.
- **The knowledge graph has authored edges.** `build_corpus` now turns every
  relative link, `§N` citation and backticked repository path a document writes
  into an edge (`kind` link / citation / mention, `source` deterministic) from
  the section that wrote it to the node it names — computed with the very
  grammar `check_Q` gates, imported, so the graph and the gate cannot disagree.
  `link_corpus` recomputes only its own `keyword` edges and keeps these;
  `check_corpus` validates the edge kind against the closed set. Before this
  the corpus had 2,790 edges and not one was something an author wrote:
  CONVENTIONS.md, cited 132 times, was an island.
- **`query_corpus` stems and reads excerpts.** `idempotency` found nothing while
  `idempotent` found eight nodes, because tokens were compared verbatim and only
  tags, title and summary were read. Tokens are lightly stemmed on both sides and
  the body excerpt counts, below the title and summary.
- **Doc freshness is gated.** `scripts/jobs/review_docs.py` (new; rides `make advise`
  as a report) states the rule — a governed document's `updated:` is never
  earlier than its last commit, and a document modified in the working tree
  carries today's date — and `tests/integration/test_doc_freshness.py` gates it.
  `updated:` now has one meaning: *touched*. 91 of 117 governed documents were
  stamped earlier than their last commit (AGENT.md and CONVENTIONS.md among
  them); every stamp is normalised in this change.
- **The tool-spec body is gated (check_F):** the seven CONVENTIONS §10 sections
  in order, `## Side effects` opening with the word for the declared
  `tool_effect`, and at least one `- NOT ...` bullet under `## When to use`.
  `accountability_report.tool.md` was the one spec without that line.
- **`make check-cdmon`**, reached from `check-all`: the cdmon adapter now runs
  where the catalogue always claimed it did — a stated skip (exit 0) until
  `cdmon` is on PATH and `config/cdmon/cdmon.yaml` exists.
- **`make advise` runs `scripts/accountability_report.py`** — the unowned-node
  report was catalogued and invoked by nothing.

### Fixed
- **`make help` hid `e2e`.** The recipe's character class `[a-zA-Z_-]` had no
  digits, so the one digit-named target was annotated and never listed, for as
  long as it existed. Widened to `[a-zA-Z0-9_-]`; the name column widened from
  14 to 22 so `agent-surface-schema` no longer overruns it.
- **ADR-0009 hyperlinked keel's hardening plan**, which copier prunes from every
  generated project, so the link dangled downstream on arrival. Now a plain
  citation that says why. **`python-style.md` cited its own sections as bare
  `§1`/`§3`**, the form that means `CONVENTIONS.md` everywhere else; now named.
- **The check catalogue told four lies** (found by `check_R`): the cdmon row
  claimed the error tier while `check-all` never ran it; the accountability
  report was listed and run by nothing; `check_python_version.py` ran under
  `check-all` with no row; the hooks table omitted `ruff-format`. Each is now
  either true or gone.
- **`scripts/README_check_structure.md` was a stale duplicate** of the catalogue
  (checks A–D of what is now A–S; nothing referenced it; it was a corpus node).
  Removed. **`structure_check.tool.md`'s Purpose** listed the same A–F-era set;
  now the full range. **`scripts/jobs/README.md`** claimed LLM-backed jobs call
  agents; none does, and it now says so.
- **The showcase's Checks page mirrored six of the catalogue's nine rows.** Now
  nine, and pinned to the catalogue's Script column by a test that uses the
  gate's own table reader, so the two cannot drift again.
- **An adversarial review of `check_P`/`Q`/`R` found what they could not model
  and were not saying.** `check_P` now treats a grep without `-E` (basic-regex
  semantics Python cannot run), `-F`, a second selecting grep, an include named
  by a variable or wildcard, and a pattern variable it cannot expand as WARNs
  that say *unverified*; it honours `-i`, `grep -v` stages and plain pattern
  variables, follows nested includes, and names the line. `check_Q` now reads
  the house spelling `` `doc.md` §N `` (and a comma or line break between them),
  closes a fence only on an equal-or-longer one, skips HTML comments, decodes
  percent-encoded targets, slugs headings as rendered, sees setext and
  `<a id>` anchors, and checks a link to a symlinked twin against the twin's
  text. `check_R` now reads a Makefile as make does (continuations,
  conditionals, `$(MAKE)` recursion, shell comments), errors on a short row
  instead of skipping it, and errors when hooks are declared but uncatalogued.
  Every error now ends with its remedy.

## [0.1.0] — 2026-09-02

First named version. Everything below shipped in it — the `[Unreleased]` and the
former `[0.1.0] — 2026-08-04` sections are folded together here because **nothing
was ever released before this tag**: that August heading was written in
anticipation, in `d0a25c4`, and the tag was never cut.

The tag names this commit rather than the August one deliberately, and the
reasoning is durable enough to have its own record —
[ADR-K-0009](../adr/keel/K-0009-release-identity-and-the-tag-ordering-rule.md). Briefly:
a project generated from `main` records that commit, `git describe` renders it
`0.1.0.postN.devM`, PEP 440 orders that **above** `0.1.0`, and copier refuses to
update downwards — so a tag placed behind live descendants converts a working
upgrade channel into a hard error.

### Added
- **`docs/guides/python-style.md`** — the canonical "how Python is written
  here": readability and loud failure modes outrank speed; docstrings say what,
  comments say why (a reason or a measurement, never a restatement); the
  absent-vs-broken split; how a code agent works in this repo; and the same
  contract scaled from a one-off EDA script to a full product. Linked from
  `AGENT.md`'s Always rules and registered doc-tier in `config/practices.json`
  (`readability-over-speed`, `absent-vs-broken`). Ships verbatim, so every
  generated project inherits it.
- **The machine-readable module contract is gated** (ADR-0008). Every code-root
  module must carry explicit `title:`/`summary:` docstring lines — the corpus's
  input grammar, pinned to `build_corpus` by a parity test (new `check_O`);
  `check_E` (exported symbols have docstrings) is promoted WARN → ERROR at zero
  findings. `build_corpus` now imports its walk scope from `check_structure`
  instead of re-typing it — the private copy had omitted `runtimes/`, leaving
  six modules invisible to every corpus query. And `make check-corpus` now gates
  the **local** `wiki/corpus.json` agents actually query: absent is a loud pass,
  stale is an error naming `make site-data`, with staleness judged on the
  deterministic projection so `index_enforcer`'s `"generated"` enrichment never
  reads as rot (measured before the fix: 33 nodes behind the tree at a green
  gate). Five modules gained explicit headers, including `check_structure.py`
  itself.
- **Formatting is now gated.** `make lint` runs a new `make fmt-check`
  (`ruff format --check`) over the same `CODE_ROOTS` the linter and `make fmt`
  use, so CI reports layout drift instead of leaving it to review. Declared as
  the `consistent-formatting` practice in `config/practices.json`; the scope is
  imported from `check_structure.CODE_ROOTS` by
  `tests/integration/test_gate_scope.py` rather than re-typed, and a companion
  test proves the corpus is clean, not merely that the recipe exists.

### Changed
- The whole Python corpus is `ruff format`-clean (109 files reformatted in one
  behaviour-neutral commit). `make fmt` had shipped from the start but nothing
  required it to have been run, so the tree had drifted while the gate stayed
  green. The formatter keeps its **defaults**: the point of this tier is that
  layout stops being a judgment call. It reflows code only, so the deliberate
  `E501` deferral for long docstring summaries is untouched.

### Fixed
- **A generated project was red on arrival — with the DEFAULT answers.** Nine of
  its own tests failed (`9 failed, 341 passed`): the showcase read model needs
  `wiki/corpus.json`, a *generated view* a new project does not have, and the
  generated `Makefile`'s `verify` had no `site-data` prerequisite — while the
  generated README told the newcomer to run exactly that. CI was green only
  because `ci.yml` happens to build the corpus first. The suite is now
  self-sufficient however it is invoked: a `real_corpus` fixture builds the view
  **only if absent**, deliberately never rebuilding it, because a stale corpus
  must stay stale or the fixture would repair the drift `make check-corpus`
  exists to report. Guarded by an **answer matrix** — the generated project's own
  suite is now run for defaults, profiles-enabled and no-frontend, alongside the
  existing `showcase=false` case — so this is closed as a class, not an instance.
- **Answering the `profiles` question at all shipped a permanently red suite.**
  Two tests asserted keel's own answer literally (`profiles_on() == set()`, and
  every profile `enabled is False`), so a project that enabled a profile — the
  question the template itself asks — served a correct payload and failed anyway.
  CONVENTIONS §18 inverted, shipped downstream. Both now assert that the advisor
  and `/api/profiles` **agree with `config/project.json`**, which is the property
  that holds for every answer.
- **Every generated project inherited keel's `template.twins` block.**
  `config/project.json.jinja` rendered it untemplated, and because `_migrations`
  can only `rm` files, a descendant that received it could never be repaired by a
  later `copier update`. check_N is silent until a project has a `.jinja` of its
  own, which is why it hid; the first one would have produced seven errors, six
  about keel's files. A generated project is not a template, so it now inherits
  no declarations — and its own first twin still gets the actionable
  `undeclared template twin`.
- **`export_openapi.py --check` laundered any failure into exit 0.** A blanket
  `except` around `from app import app` + `app.openapi()` meant a duplicate
  operation id, a bad `response_model` or a `NameError` anywhere in the import
  graph printed "check skipped" and passed — inside `make verify`, and inherited
  by every generated project. It now carries the same
  `_ENVIRONMENT_CANNOT_RUN = (ImportError, SyntaxError)` split as its AAD twin,
  which it had claimed to mirror since before that twin was fixed.
- **One malformed JSON-RPC line killed the MCP server.** `handle_message` took
  `msg.get(...)` and `params.get("name")` on faith: a non-object line raised
  `AttributeError`, a `name` that was a JSON array raised `TypeError:
  unhashable type`, and `serve_stdio` wraps only `json.loads` — so either ended
  the session for every later request from that client. The transport now
  answers `-32600` and `-32602` and keeps serving. Note what was *not* done: no
  blanket `except` was added around the loop. The fix is validation at the
  boundary, because a catch-all there would launder the next real bug.
- **Three shipped documents misdescribed the gate they explain**, and the range
  is now gated. `scripts/README.md` and the showcase catalogue named check ranges
  ending at M and I after check_N and check_O had landed — and the catalogue's
  copy is served live at `/api/checks`. The real range is derived from
  `check_structure.py` and compared against every shipped file
  (`CHANGELOG.md` and `docs/design/` are excluded: a changelog and a design
  narrative record what was true then). `CONVENTIONS.md` gained the check_N,
  module-contract and `template.twins` entries its own text requires.
- **The live showcase told newcomers to delete `models/`**, which `README.md`
  explains will red their gate — `config/project.json` declares three adapters
  that would no longer exist. Two shipped surfaces gave opposite advice and the
  product page's version broke the newcomer's first `make check`.
- **The mypy ratchet declared numbers that had gone up.** Re-measured: `tests`
  958 against 622 declared and `scripts` 528 against 464, while `runtimes` (87)
  and `api` (43) reproduce exactly — which is what validates the method. The
  `_comment` claimed "a number that may only go down"; nothing enforced that, so
  it now carries the command that reproduces the measurement and says plainly
  that the direction is an intent, not a gate.
- **Nothing told a newcomer how to install the tools the gate needs.** Both
  README twins gained the venv + `pip install -e ".[dev]"` block, the
  `.[template]` note for `make new`, and the `PY=` hint for a system interpreter
  older than the project floor.
- **The gate's own toolchain was unpinned, so CI and the venv disagreed about what
  "clean" means.** `dev` listed bare `"ruff"` and `"mypy"`, so CI resolved ruff
  **0.16.4** against the venv's **0.15.18**; because `extend-select` *adds* to
  ruff's defaults, 0.16's wider default set reported **464 findings** from families
  this repo deliberately defers (UP031 ×290, E402 ×237, RUF100 ×66). Same tree,
  green locally and red in CI, with no commit in between — and it could as easily
  have gone the other way, turning a red branch green. A linter is not a dependency
  like any other: its output *is* the gate's verdict, so `ruff` and `mypy` are now
  pinned exactly, and bumping them is a deliberate commit with the corpus re-linted
  at the new version. `.pre-commit-config.yaml` was a **third** opinion at `v0.8.4`
  — which reformats two files 0.15.18 considers correct, so the hook and the gate
  would have reported each other's output as a defect — and now tracks the same
  pin, asserted by `tests/integration/test_gate_scope.py`. `template` likewise
  moves to `copier>=9.3` so the extra and `_min_copier_version` agree.
- **Declining the showcase shipped a test that asserted on the routes it had just
  deleted.** `tests/e2e/test_showcase_journey.py` was in neither prune list, so a
  project generated with `showcase=false` carried it and failed its own CI on day
  one (measured: 2 failed — the walk hits `/api/overview`, `/api/features`, …,
  which no longer exist). It survived because the guard test —
  `test_declining_the_showcase_prunes_the_whole_surface_and_leaves_a_green_gate` —
  asserted "green gate" through `check_structure` alone, which reads layout and
  never executes anything. It now runs the generated project's **whole suite**
  (~4s, measured), so a prune list is only as honest as the run that follows it.
  The retirement-pairing test was tightened in the same pass: it checked that some
  migration names the pruned path, not that it does so under the *same condition* —
  a path retired on the wrong answer reads as a pairing and behaves as none.
- **`_min_copier_version` is `9.3.0`, not `9.1.0`.** The `command:`/`when:`
  `_migrations` form this release adds landed in copier 9.3.0 ("add simpler
  migrations configuration syntax", #1510). Measured in 9.2.0's own source rather
  than assumed: its `migration_tasks` does `parse(migration["version"])` with no
  guard, so an entry carrying `command:` instead of `version:` is a bare
  `KeyError` mid-update — exactly the unhandled traceback this floor exists to
  turn into copier's own clear message. Second time this line has been wrong for
  the same reason, so `_FEATURE_FLOORS` now carries both features and the floor
  each one needs.
- Keel's own hardening plan (`docs/internals/keel-hardening-plan.md`) no longer ships
  into generated projects. It is this repo's in-flight worklist — passes,
  measurements, deferrals, `status: draft` — and verbatim it arrived as a new
  project's design document describing work its authors never did. Pruned as a
  single file, with a mirroring migration; `docs/design/README.md` stays, because
  it is the labeled placeholder a project writes its own design notes into.
- Reformatting orphaned three suppression pragmas — one `# noqa: PERF401` in
  `scripts/check_practices.py` and two `# type: ignore[arg-type]` in
  `scripts/apply_refactor.py` — by moving them off the lines whose diagnostics
  they silenced. All re-anchored (the `apply_refactor` pair by joining once into
  a named local, so the pragma cannot drift off its expression again). Worth
  knowing generally: `RUF100` is deferred here and `scripts/` is outside
  `[tool.mypy] files`, so an orphaned pragma is not flagged by itself — the
  ignores were dead and the real errors unsuppressed, waiting for the day the
  declared mypy ratchet pulls `scripts` in.
- A `wiki/corpus.json` that exists but **cannot be read** — bad permissions, a
  directory, a dangling symlink — escaped `make check-corpus` as a raw
  `OSError` traceback, because only `ValueError` was caught. That is the
  absent-vs-broken split this check exists to hold, so both reads now go
  through one `_load_corpus` helper that reports present-but-broken on the
  designed ERROR path. Its twin: `--corpus` mode ran the staleness projection
  without the shape guard the gate branch got, so a `null`, a list, or
  `{"nodes": 5}` printed the correct error and *then* died with an
  `AttributeError`.
- A UTF-8-BOM markdown file was silently dropped from the corpus: read as plain
  utf-8 the BOM survives into the string, `_parse_frontmatter` never sees a
  leading `---`, and the doc simply is not there. The `.py` readers moved to
  `utf-8-sig` in the ADR-0008 pass; the markdown ones had not, re-opening the
  drop class for the node kind that dominates the graph. (`utf-8-sig` is
  byte-identical for BOM-less files; the corpus **writer** stays `utf-8`.)
- `test_lint_gates_formatting_over_every_code_root` was the one `make`-invoking
  test in `tests/integration/test_gate_scope.py` without the
  `skipif(shutil.which("make") is None)` guard its siblings carry, so on a host
  without `make` it raised `FileNotFoundError` instead of skipping.
- `docs/guides/deterministic-checks.md` still described check E as "warn until
  ADR-0008", which reads as *currently* warn. It is an error.
- `_min_copier_version` is `9.1.0`, not `9`. `multiselect:` questions landed in
  copier 9.1.0, so 9.0.1 passed the declared gate and *then* died on
  `Could not convert [] to string` — the mystery error the gate exists to
  pre-empt. A floor that admits a copier which crashes is worse than no floor,
  because the user is told the version was checked. Pinned to the features
  `copier.yml` actually uses by a contract test.
- A generated project starts **its own** `CHANGELOG.md` (new `.jinja` divergence
  twin) instead of inheriting keel's release history — previously a new project
  shipped with a dated `[0.1.0]` it never released, describing keel's internals
  as if they were its changes. The twin keeps the attribution and the
  `.copier-answers.yml` provenance note.
- `test_generated_project_commits_its_copier_answers` is hermetic against the
  developer's machine. `git add -A` honours global excludes, and git reads
  `~/.config/git/ignore` with no config entry at all — so a single `*.yml` line
  there failed the tracked-answers assertion on someone else's laptop.
- `copier.yml`'s note on how twins render was wrong (and predates these passes):
  the plain file is *not* copied-then-overwritten. For any path with a
  `<name>.jinja` sibling copier's `_render_path` returns early, so the plain twin
  is never copied and walk order is irrelevant.
- `make new` now hands copier an **absolute** template path. Copier records that
  argument verbatim as `_src_path`, so the old literal `.` was re-resolved against
  the *generated project* on `copier update` — copier cloned the project as if it
  were the template and git died with `pathspec '<keel sha>' did not match any
  file(s) known to git`, a raw traceback with no diagnostic.
- `make new` also refuses a **dirty** keel tree (`ALLOW_DIRTY=1` overrides): from a
  dirty template copier records a WIP commit that exists only in its throwaway
  clone, so the generated project could never resolve `_commit` either.
- CI installs the optional `template` extra (`.[dev,template]`) and declares it
  required via `KEEL_REQUIRE_TEMPLATE=1`. The copier tests `importorskip`ped, so
  keel's own generation gates had **never run in CI**; a missing copier is now a
  hard collection error there, while a bare local clone still skips gracefully.
  CI also checks out full history (`fetch-depth: 0`) so a `--vcs-ref v0.1.0` pin
  can resolve — a depth-1 checkout carries no tags.
- Generated projects no longer ship keel's template **meta-tests**
  (`tests/integration/test_copier_*.py`). They assert on `copier.yml` and the
  `.jinja` twins, which a generated project does not have, and `ci.yml` ships
  verbatim — so with the extra now installed they would have turned every
  descendant's CI red.
- **`make verify` gated 2 of the repo's 9 Python roots.** `Makefile:72` linted
  `src tests` and `pyproject.toml:79` typed `files = ["src"]`, while
  `scripts/check_structure.py:74` already declared all nine in `CODE_ROOTS` —
  three unreconciled scope lists. Outside the gated two sat 6,571 Python lines
  (58% of the repo's Python) and **101 ruff errors**, among them a `B904` at
  `runtimes/langgraph_adapter.py:158` that breaks keel's own *gate-tier*
  `exception-chaining` practice: `ruff check --select B904 runtimes` reports it
  while `ruff check src tests` said *All checks passed!*. An agent told "let the
  gate decide done" was being lied to across most of the repo. `lint-py`/`fmt`
  now use `$(wildcard $(CODE_ROOTS))` — the wildcard because ruff exits 1 with
  `E902 No such file or directory` on a root copier pruned downstream — and
  `typecheck-py` passes mypy **no paths at all**, since an explicit path argument
  overrides `[tool.mypy] files` and would have made widening the config inert.
  Ruff is now clean over all nine roots: of the 101, 41 T201 entrypoint prints
  became declared per-file ignores, 55 were fixed in code, 5 carry a reasoned
  inline `# noqa`.
- mypy checked 19 files and now checks 36: `files = ["src"]` →
  `["src", "models", "demo", "agents"]`, with `explicit_package_bases` and
  `mypy_path` (without the first mypy does not start at all) and per-module
  overrides that relax only measured flags — never `strict = false`. Full strict
  over all nine roots is 1,411 errors, so the remaining roots are declared, with
  a measured cost and a removal condition each, in `config/practices.json`
  `rulesets.mypy.ratchet`; a test fails if a code root is in neither place, so a
  root can no longer be silently unmentioned.
- `make lint-fe` / `make typecheck-fe` printed *"npm not found; skipping"* and
  then hard-failed anyway: each recipe **line** is its own shell, so the guard's
  `|| exit 0` ended only the guard, and make ran the loop on the next line into
  `npm: command not found` (measured on the old Makefile with an empty PATH:
  exit 2 at `Makefile:75`). The Makefile ships verbatim, so every generated
  project's `make lint` broke on any host without node. Guard and loop are one
  logical line now, and `FE_APPS` is tested first so a `frontend_stack: none`
  project is silent rather than told about npm.
- `scripts/cdmon_sync.py` could not be **parsed** by the interpreter its own
  pre-commit hook runs it with. `language: system` hooks exec the committing
  shell's ambient `python3` (3.6.8 here), where line 8's
  `from __future__ import annotations` is `SyntaxError: future feature
  annotations is not defined` — the flagship external-tool adapter aborted the
  commit instead of skipping gracefully. Deleting that line alone is not enough:
  the evaluated `list[str] | None` annotation then raises `TypeError` at def
  time. Both are gone; `/usr/bin/python3 scripts/cdmon_sync.py --check` exits 0.
- The gate's config readers could not tell **absent** from **unreadable**. A
  present-but-malformed `config/practices.json` turned check_K, check_L and
  check_M — the meta-gate whose whole job is proving `pyproject.toml` cannot
  silently loosen the declared lint/type policy — into no-ops while
  `check_structure.py` still printed `0 error(s)` and exited 0 (reproduced at
  `fca1ae5`). One shared reader pair makes the split once: absent stays silent
  (copier legitimately prunes files), unreadable is reported once and exits 1.
  All 16 blind `except Exception:` clauses in `check_structure.py` are gone — 8
  deleted with the readers they guarded, 8 narrowed to two named exception
  tuples.
- `scripts/agent_surface/generate_aad_schema.py --check` reported success on a
  broken model: `except Exception: return 0` was meant as a graceful skip for an
  old interpreter or absent pydantic, but it also swallowed every real failure,
  so the AAD drift guard was green while verifying nothing. Only `ImportError`
  and `SyntaxError` — the two ways the *environment* cannot run the check — still
  skip; anything else means the check ran and the model is broken, and now fails
  in both modes.
- `pyproject.toml.jinja` had drifted from `pyproject.toml`, and a generated
  project's pyproject comes **entirely** from the twin (`_render_path` returns
  early for any path with a `.jinja` sibling). Since `Makefile` ships verbatim,
  widening one side and not the other handed every descendant a gate red on
  arrival — measured in a freshly generated project: **40 T201 errors, exit 1** —
  plus a mypy scope narrower than keel's own (19 files against 36) and therefore
  silently green, re-opening downstream the exact blind spot this pass closes.
  The twin was regenerated from `pyproject.toml` and is now text-pinned to it.
- `api/rest_fastapi/showcase_api.py`'s `/api/wiki/node` handler bound its query
  parameter to the builtin name `id` (ruff `A002`). Renamed to `node_id` with
  `alias="id"`, so the published wire name is unchanged: `export_openapi.py
  --check` still says *openapi.json up to date* and the committed contract is
  byte-identical.

- **`copier update` can never retire a file, so `_exclude` is a generation-time
  filter only.** copier renders the old template copy with the UNION of the old and
  new excludes, deliberately, "to prevent deletion" (`copier/_main.py`). Two
  consequences were measured. A project generated before the meta-test prune keeps
  those tests forever, while `copier update` *does* deliver the newer `ci.yml` that
  installs the `template` extra and sets `KEEL_REQUIRE_TEMPLATE=1` — so the update
  meant to fix CI is what turns an older descendant red (6 of 8 failed). And changing
  an answer (`--data frontend_stack=astro` on a react-vite project) leaves the old
  stack on disk while the answers file says otherwise: that project's own gate then
  reports 13 errors. The meta-tests now neutralise themselves wherever no `copier.yml`
  exists, pinned end to end by generating a project, copying them back in, and running
  them the way CI does. The answer-change half needs `_migrations` and is the
  redesign of pass 4 (see the plan); `_exclude` cannot fix it.
- `.github/workflows/pages.yml` shipped verbatim while hardcoding
  `src/frontend/astro` — the stack `_exclude` prunes under the **default** answer. The
  first push to `main` of a default-generated project failed its `pages` build on
  `npm ci` (`EUSAGE ... can only install with an existing package-lock.json`). Exactly
  the class pass 2 fixed for `ci.yml`, left standing in the sibling workflow; it is now
  answer-pruned too. Two more shipped surfaces named the same directory: `make run-web`
  (advertised in the generated README's quickstart) died with ENOENT, and
  `scripts/jobs/export_showcase_static.py` defaulted its output there — **creating** it,
  so `make site-static` silently resurrected a stack the user had declined. Both now
  discover the frontend instead of naming it. A new test scans every shipped
  Makefile/workflow/script of a generated project for a pruned frontend path, so the
  next hardcode fails at the source rather than in someone's CI.
- `make new` passed copier no `--vcs-ref`, and copier resolves `self.ref or
  get_latest_tag(...)` — the newest **tag**, not HEAD. Harmless only while keel has no
  tags: the moment `v0.1.0` is cut, `make new` silently generates from the tag, so a
  maintainer smoke-testing a template change gets a project without it (reproduced on a
  minimal tagged template: the generated file held the tag's content, and the post-tag
  commit was absent). `VCS_REF ?= HEAD` is now explicit and overridable. This also makes
  the dirty-tree refusal's stated reason true again rather than merely reworded —
  copier's dirty-include branch is gated on `ref == "HEAD"` (verified both ways).
- `make new` read a **non-git** template as clean: `git status --porcelain 2>/dev/null`
  prints nothing and discards rc=128 outside a repository, so a ZIP download or an
  `rsync --exclude=.git` copy generated happily and copier recorded no `_commit` at
  all — a project that looks fine and can never update. Now refused by its own check;
  `ALLOW_DIRTY` deliberately does not override it, because no amount of it makes a
  non-repo resolvable.
- `test_copier_update.py`'s hermetic git config omitted `core.excludesFile`, which git
  reads from `$XDG_CONFIG_HOME/git/ignore` as that key's DEFAULT — so the three
  `GIT_CONFIG_*` vars never reached it. A single `*.yml` line in a developer's global
  ignore produced a **false red** on a correct tree (measured: 1 failed, 6 passed, with
  the assertions about the feature under test all passing). Fixing it exposed a larger
  half: copier drives git through `plumbum`, which snapshots `os.environ` at import, so
  `monkeypatch.setenv` is inert for every git subprocess copier spawns. When keel's own
  tree is dirty copier stages the working tree with `git add -A`, and under that same
  ignore line the throwaway clone lost `copier.yml` itself — every `_exclude` and every
  answer silently stopped applying, and the generated project shipped keel's meta-tests
  (measured: control 0 shipped, hostile 3 shipped). Both modules now share one
  `tests/hermetic_git.py`, applied session-wide from `tests/conftest.py` before plumbum
  is imported. Verified under two hostile ignore patterns: 19 passed each.
- `test_copier_test_modules_hard_fail_when_the_extra_is_required` matched **itself** —
  it scanned for the literal `importorskip("copier")`, which is its own filter string —
  so its "did the guard move?" backstop could never fire. Deleting both real copier test
  modules left it green (`1 passed`); it now skips its own file and names the modules it
  requires (same mutation: `1 failed`).

- **check_M could be switched off through exactly the two mechanisms pass 3's
  carve-outs and ratchet use.** It read `tool.ruff.lint.extend-select` and
  `tool.mypy.<flag>` and nothing else, so (a) `config/practices.json`
  `rulesets.ruff.per_file_ignores` had **no consumer at all** — a single
  `"**/*.py" = ["B904", "BLE001"]` line silenced a family corpus-wide and the
  parity gate reported success — and (b) `[[tool.mypy.overrides]]` was invisible,
  because `_toml_targets` normalises every block to the one dotted key
  `tool.mypy.overrides.<flag>`, so the blocks aliased onto each other and only the
  last would have been read anyway. Both measured at zero findings, exit 0, before
  the fix; both now error. Per-module relaxations are legitimate — the type ratchet
  is built on them — so the rule is that they must be *declared*, per module, in
  `rulesets.mypy.overrides`. Relaxing a **component** of `strict`
  (`disallow_untyped_defs`, `warn_return_any`, …) rather than `strict` itself
  counts: mypy's `--strict` is exactly that set, and switching the pieces off is
  the same loosening spelled differently. What check_M reads is bounded, and the
  bound is stated where it is declared: the flags this ruleset declares, plus
  `strict`'s components, plus `ignore_errors`. `ignore_missing_imports`,
  `disable_error_code` and `follow_imports` are outside it — import and diagnostic
  scoping rather than strictness — and stay a review matter.
- **`copier update` could never retire what an answer declined, so re-answering a
  question broke the project's own gate.** `_exclude` is a *generation-time* filter:
  on update copier renders the old template copy with the **union** of the old and
  new excludes, on purpose ("to prevent deletion", `copier/_main.py`), so an excluded
  path is never removed — only never created. A project generated with `react-vite`
  that re-answered `astro` therefore kept the react-vite tree while
  `.copier-answers.yml` said otherwise, and its own `check_structure` reported
  **13 errors** (dangling `CLAUDE.md -> AGENT.md` symlinks plus an undeclared stack) —
  red through no act of its own, caused by the update we advertise. Every
  answer-driven prune now has a mirroring `_migrations` entry, and the *pairing* is
  asserted for the whole class, so a prune added later without its retirement fails
  here rather than downstream. See ADR-0006.
- **The template meta-tests are now retired on update, not just pruned at
  generation.** Pruning never helped a project generated *before* the prune existed;
  `copier update` was precisely what handed it the newer `ci.yml` that runs them. The
  self-neutralising skip stays as the belt to this braces, for a project that never
  updates.
- **`tests/integration/test_copier_update.py` tested a different tree than the one
  being edited.** Its fixtures cloned keel with `git clone`, which carries only HEAD,
  so an uncommitted `copier.yml` change was invisible to the template under test — a
  new `_migrations` block appeared to "silently do nothing" when it simply was not
  there. The clone now replays the working-tree diff as a real commit, so what you
  edit is what gets tested; on a clean tree it is exactly a plain clone.

- **The AAD schema-validation assertion had never executed anywhere.**
  `jsonschema` was in no extra and in no requirements file, so
  `test_descriptor_validates_against_committed_schema` `importorskip`ped on every
  machine and in CI — for its whole life — while the suite reported success. Its
  only visible trace was a `1 skipped` that read like the deliberate langgraph
  skip. `jsonschema` is now in the `dev` extra, and the assertion passes (checked
  by mutation that it also *bites*: a dropped `aad_version`, a non-string slug and
  a bogus transport protocol are each caught).
- **The same silent-skip hole, closed for the whole class.** `fastapi`, `httpx`
  and `copier` were all `importorskip`ped too — CI installs them, but nothing
  made a broken install *fail* rather than skip. The skip-or-fail decision now
  lives in one place (`tests/optional_deps.py`): CI declares the surfaces it
  installed via `KEEL_REQUIRED_EXTRAS`, a declared surface is a real import whose
  `ImportError` fails collection, and an undeclared one still skips so a bare
  local clone works. A `test_gate_scope.py` scan fails any test module that
  reaches for a raw `pytest.importorskip` outside the declared opt-in set
  (langgraph, which stays deliberately optional). Verified both directions with
  `jsonschema` blocked at import: undeclared → skip, declared → hard failure. A
  typo in the CI declaration (`tempalte`) is an error, not a silent no-op —
  otherwise the guard could be switched off by a slip in the one file that arms
  it. This replaces the per-extra `KEEL_REQUIRE_TEMPLATE` flag.
- **The README's own "delete what you don't need" advice reddened the gate.** It
  listed `models/` among the optional dirs, but `config/project.json` declares
  the adapters that live there, so following the instruction produced 3 errors
  and exit 1 on a project whose owner had done nothing wrong — the first thing a
  new user does is exactly what the README told them to. The advice now excludes
  `models/` and documents the manifest change that makes dropping it clean. Both
  halves are pinned by tests that read the sentence out of the *generated*
  project's README, so adding a directory to it is covered rather than trusted.

### Added
- **A `showcase` question.** The bundled demo — `src/backend/showcase`, its
  `/api/*` router, the static exporter, the `llms.txt` renderer, its tests and its
  guide — is **1,205 of a generated project's 1,433 Python lines (84%)** against a
  30-line `example_feature`, and until now there was no way to decline it.
  `showcase: false` prunes the whole surface at generation and retires it on
  `copier update --trust` (the pairing gate added with ADR-0006 forced the
  migration to exist). ADR-0007.
- What it does **not** take with it, measured rather than assumed: nothing under
  `api/rest_fastapi/aad/`, `mcp/`, `agents/` or `scripts/query_corpus.py` imports
  `backend.showcase` — they read `wiki/corpus.json`, which the showcase reads too
  but does not own, and which `mcp/qa_server.py` and three of the four bundled
  agents need. ADR-0004's claim that they were inseparable is superseded. A new
  gate fails any migration naming a path every project needs, so the tidy-looking
  over-reach cannot land later.
- `showcase: false` with `frontend_stack: astro` is **refused** with a message
  naming the working answers, not silently coerced. The astro app *is* the
  showcase UI (all seven pages fetch `/api/*`, `pages.yml` builds it, and
  `make site-static` snapshots it through the exporter that answer prunes).
  react-vite is unaffected — it makes no API call at all.
- ADR-0007 (accepted): an optional showcase, and project identity from the
  manifest. Supersedes ADR-0004's "no-showcase mode is out of scope".

### Fixed
- **A generated project no longer serves the template's name.**
  `api/rest_fastapi/app.py` was `FastAPI(title="Project Keel API")` and the
  showcase overview hardcoded `title="project_keel"` — one line below a `name`
  field that was correctly tailored, which is why neither was noticed, and
  `make check-openapi` kept the wrong title *green* downstream. Both now derive
  from `config/project.json` via `backend.shared.display_title`, so a rename stays
  correct where a copier answer would have frozen at generation. Scanned as a
  class, not as the two known lines: the scan found six more (the showcase
  summary and setup steps, the exporter's `--base-url` example,
  `config/default.example.toml`, `config/practices.json`).
- **`api/rest_fastapi/openapi.json` no longer ships verbatim.** It names keel and
  lists the showcase routes, so `make check-all` was **red on arrival** in any
  project with a different name or without the showcase — through no act of the
  user's. It is now treated as the generated view it is (the rule
  `wiki/corpus.json` already followed), and `export_openapi.py --check`
  distinguishes *no contract published yet* (exit 0, printing how to publish one)
  from *the committed contract has drifted* (exit 1). Both branches are tested;
  keel's own title is unchanged, so self-parity holds.
- `make site-data` / `site-static` test for the showcase scripts before calling
  them. They ship verbatim and cannot be answer-aware any other way — the same
  shipped-verbatim class as the `pages.yml` hardcode fixed in pass 3.5.

### Changed
- `backend.showcase.SUMMARY` is now `SUMMARY_TEMPLATE` and carries a
  `{title}` placeholder the read model fills from the manifest. A deliberate
  public-API break: a constant that must be formatted should not be named as
  if it were finished text, and the old one hardcoded keel's name into every
  generated project's own overview page.
- **`copier update` now requires `--trust`** (`copier update --trust`). Retirement
  needs `_migrations`, migrations run commands, and copier refuses an unattended
  unsafe template rather than skipping them silently. Generation is unaffected —
  copier only counts migrations on update — so `make new` and `copier copy` still
  need no flag. Pinned by a test, not by prose. Note that changing an answer now
  **deletes** the directory it declined: commit first, and `git checkout -- <path>`
  recovers it (copier already refuses to update a dirty project, so the history
  always exists).

### Added
- ADR-0006 (accepted): retire declined answers with `_migrations`, amending
  ADR-0004's update consequences — including the `--trust` requirement and the
  rule that a migration must never name a path a project could have authored
  from scratch.
- **`check_N` — template twin parity**, the general gate that passes 1–3 kept
  adding one-off pytest pins in place of. `grep -rn 'jinja\|copier' scripts/*.py`
  used to return nothing: no structural check knew the six `.jinja` twins existed.
  Each is now declared in `config/project.json` `template.twins` with its kind —
  `parity`, `divergence` (`.gitignore.jinja` deliberately does NOT reproduce
  keel's file; it drops the `.copier-answers.yml` ignore so a descendant keeps its
  upgrade channel) or `generated`.
  **Render-free by necessity, which bounds the claim honestly:**
  `check_structure.py` is stdlib-only and 3.6-safe because it runs in pre-commit
  on old hosts, so it cannot import jinja2 and cannot byte-compare a rendered
  twin. What it does prove: no twin is undeclared (a seventh cannot appear
  unnoticed — the precondition ADR-0005 was told to wait for), no `parity` twin
  carries a non-templated line the plain file has lost, no `divergence` twin has
  quietly stopped diverging, and no `generated` twin has a committed plain file.
  The byte-exact rendered comparison stays in `tests/integration`, where jinja2
  exists. Verified by mutation: re-narrowing the twin's mypy scope (the exact
  pass-3 regression), copying `.gitignore` over its twin, and adding a seventh
  twin each produce an error, and all three were silent before.

- `tests/integration/test_copier_update.py` — the upgrade channel ADR-0004 chose
  copier for, tested for the first time: generate → commit downstream work →
  evolve the template → `copier update`, asserting new files arrive, edits land,
  downstream work survives, the `.gitignore` divergence twin holds, `_commit`
  advances, no conflicts are left, and the upgraded tree still passes its own gate.
- `tests/integration/test_copier_generator_contract.py` — pins the `make new`
  recipe and the CI wiring above so neither can silently regress.
- `tests/integration/test_gate_scope.py` (16 tests) — the gate's scope read off
  the real `make -n` expansions, the real `pyproject.toml` and the real
  `.pre-commit-config.yaml`: `lint-py`/`fmt` must cover every `CODE_ROOTS` entry
  (*imported* from `check_structure.py`, never re-typed, so the lists cannot
  drift), `typecheck-py` must pass no paths, mypy's scope and the declared
  ratchet must partition `CODE_ROOTS`, ruff must be clean over it, the FE gates
  must skip-not-fail without npm *and* still fail on a real frontend failure, and
  every bare-`python3` pre-commit entry must be legal at the documented 3.6
  floor. Verified to bite: narrowing the Makefile's `CODE_ROOTS` back to
  `src tests` turns two of them red.
- `tests/unit/scripts/test_config_loaders.py`, `tests/unit/scripts/test_generate_aad_schema.py`
  and `tests/unit/runtimes/test_langgraph_adapter.py` — the absent-vs-unreadable
  split (including that a JSON `null` manifest stays a *shape* error), the AAD
  drift guard failing on a broken model while still skipping on a broken
  environment, and the pause signal keeping its `__cause__` (removing the
  `raise ... from p` turns that one red again).
- Two tests in `tests/integration/test_copier_generation.py`: a freshly generated
  project must be lint-clean over the roots **its own** shipped `Makefile`
  declares, and `pyproject.toml.jinja` is pinned as text to `pyproject.toml`
  except the three per-answer fields. (General twin parity for all five twins is
  still pass 5 of the hardening plan.)

**Known limitation.**
- A project made with `make new` records the template's machine-local absolute
  path, so `copier update` works on that machine only. Generate from
  `gh:JuanSync7/project-keel` for a project you intend to share.

**Earlier in this release — the upgrade channel (pass 1, `d0a25c4`).**

This work carried the `[0.1.0] — 2026-08-04` heading while it waited for a tag
that was never cut. It ships here, in the one release it was ever part of.

**Fixed.**
- Generated projects now **track** their own `.copier-answers.yml`. Keel's
  `.gitignore` shipped verbatim and ignored it, so while `copier update` worked
  in the directory copier created, any `git clone`, teammate checkout or CI run
  had no answers file and update failed with "Cannot update because cannot
  obtain old template references". A `.gitignore.jinja` divergence twin drops
  that line downstream; keel keeps ignoring its own copy.
- `_min_copier_version` — an old copier now fails with copier's own message
  instead of a mystery render error. Declared `"9"` in this pass; raised to
  `"9.1.0"` for `multiselect:` and to `"9.3.0"` for the new-format `_migrations`
  later in the same release, so `9.3.0` is what actually ships.

**Added.**
- ADR-0005 (proposed): declare the external environment in
  `config/environment.json` — the parts a container cannot reach.
- `docs/internals/keel-hardening-plan.md` — the bounded convergence plan.

**Template foundations (pre-0.1.0).**
- Initial template.
- Deterministic-check suite: `jobs/check_corpus.py` (corpus integrity + build
  reproducibility), `check_structure.py` checks A–M (incl. CLAUDE.md↔AGENT.md
  symlinks and the coding-practice gates), and OpenAPI / AAD drift `--check`s.
  Unified via `make check-all`; catalogued in `docs/guides/deterministic-checks.md`;
  wired into pre-commit + CI.
- Project generation: a `copier` template (the repo root is the template) —
  one command runs an interactive Q&A into a tailored skeleton, and `copier
  update` pulls later template improvements. Replaced the hand-authored
  `scaffold.py` generator + its byte-synced embeds + `check_scaffold_sync`
  (parity-proven first; ADR 0004). The Q&A tailors the project name (→ manifest,
  `pyproject` slug, README title), minimum Python, frontend stack (un-chosen stacks
  pruned), add-on transports (`grpc`/`edge_nginx` pruned unless selected; REST+MCP
  are the always-shipped foundation), and domain practice profiles.
- Showcase demo: `backend.showcase` read model + thin REST router
  (`api/rest_fastapi/showcase_api.py`) + a minimalist Astro docs/wiki site
  (`src/frontend/astro`) that renders the template live from the backend.
  See `docs/guides/showcase-site.md`; run with `make run-api` + `make run-web`.
