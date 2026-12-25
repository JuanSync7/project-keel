"""
title: Integration — copier generates a structurally valid, tailored project
kind: tests
layer: n/a
summary: A committed generated project refuses a bad message through its own subject matcher and passes its own subject history gate. `copier` renders keel's root template into a new project — the manifest is tailored to the answers and declares `structure.excluded_trees` as an empty mapping, the un-chosen frontend stack is pruned, CLAUDE.md->AGENTS.md symlinks are preserved, keel's own template meta-tests are pruned, and check_structure passes; an undeclared top-level directory reds the project until it is declared and labelled. A bare `subprocess.run` reds a generated project through check_X until it passes `env=build_child_env()`, and the project's helper passes an adapter's declared credential and no planted secret. A credentialed proxy (a `#` in the password included) fails the project's doc judge by name and never by value, while a `LANGUAGE=sr_RS:sr@latin` locale list does not, until `child_env.credentialed_values` names it, and a stale entry there reds the gate. A generated project carries keel's `work_naming` block and no plan doc, so check_Z is silent until the project writes one; a slice row that is not a slice id then reds the gate and a well-formed one does not. A generated project runs its own doc-drift tests green, every skip there a template-only test naming why, and a prose slice id planted in its CONTRIBUTING.md reds them, and so does a row dropped from its settings reference or from its feature catalogue; its README names no `make new`, and its `run-web` line names Astro and its port only for the astro stack and is absent with no frontend. A REST-only project collects and passes the gRPC judge test in its own check_venv tests, and its README's `.[dev]` comment names the gRPC packages only for a gRPC answer. Under every transport answer, and without the showcase, a generated project's e2e coverage gate and its scenarios pass with nothing skipped, and a grpc project whose exemption is dropped is red naming the method. A project with a frontend carries keel's `layers.frontend.journey` keys and passes its own frontend-suite contract tests statically; its fresh tree's `make test-fe` refuses with exit 2 naming the app and `make fe-install`, and its README Quickstart runs `make fe-install` and `make fe-browsers` before `make verify`; one without has no frontend keys, its wiring test skips with a reason, `make test-fe` exits 0 silently, and its Quickstart names neither target. Under every answer set, `make eval` in a committed generated project replays its shipped eval dataset, which uses every scorer, green twice with the same report bytes and leaves what git lists alone, and the README's delete advice no longer offers evals/. Under every answer set, `make trace` in a committed generated project writes the same passing matrix twice and leaves what git lists alone, and a requirement added to its spec with no test turns `make trace` and the project's own traceability gate test red naming it. Skipped on a bare local clone without the optional `template` extra; CI installs `.[dev,template]` and declares the surface required (KEEL_REQUIRED_EXTRAS), so there a missing copier is a hard failure instead of a silent skip. A generated project passes its exit gate file with nothing skipped and holds a current exit-code table; a script ending on `sys.exit(main())` fails the gate test naming its line, an enum member added without regenerating fails `make check-exit-codes`, and `make exit-codes` run twice writes the same guide. A default project ships scripts/launch.py and scripts/long_scripts.py with keel's `launcher` block, the `none` farm, the placeholder own-hosts twin and no local file; committed, its `make long-scripts` finds no recorded runs and exits 13, its launcher says its own `make verify` runs here limited on a shared host, a real launch runs here limited and records the run in an ignored file with one entry per key, a failing command is recorded as failed, and its own launcher tests pass with nothing skipped. A generated project's config-reads gate passes with nothing skipped, keel's rendered files reading config only through the loader or an allowlist entry; a direct read the project adds is red naming `make gate-baseline`, the real scripts/record_gate_baseline.py records it (a second run writes the same bytes, and a second rogue reader at the same `_commit` is refused, the file left), the gate then passes warning of it, and once `expiring_tier.expires` has passed it is red. A default project sets every config/project.json key scripts/config_loader.py declares, so resolving them writes no `[using default]` or `[not set]` line, and deleting each defaulted key writes exactly one `[using default]` line per key, sorted. A generated project's `make canary` is a stub, exit 2, that names the template checkout, and the canary's doer, its snapshot module and its workflow do not ship. Under both frontend answers a generated project carries a null `install_sources` block and its own install-source unit and wiring tests pass with nothing skipped. Committed, a default project's lockfile gate and toolchain gate pass with nothing skipped, and a `frontend_stack: none` project's lockfile gate skips saying it has no frontend app while its toolchain gate passes; both ship scripts/check_toolchain.py. Committed, a default project's committed-secrets gate passes with nothing skipped, and an untracked `.env.production` that gives a credential variable a value turns its first test red naming the file and the key, never the value; its `make secret-scan`, with no scanner recorded, is red with exit 11 naming `make secrets-install`. Its README Quickstart commits the project before `pre-commit install` and runs `make secrets-install` before `make verify`, under every frontend answer. A suite run inside a project generated a moment ago drops `secrets` from the caller's KEEL_REQUIRED_EXTRAS, because that project has run no `make secrets-install`, so its scanner cases skip there rather than fail. A default project ships keel's `agents` block, and its own apply_refactor refuses an edit to scripts/check_structure.py and to AGENTS.md with exit 2 naming the rule and leaving the file's bytes and time alone, refuses the same way a spec that names its own gate, while an edit to a tracked .py under src/ applies. The copier answer `shell` sets `shell.enabled`: a fresh project's shell targets pass saying the switch is off, or kept, the shipped `shell.no_scripts` reason; declined, they say so and pass over a shell script, and kept, a shell script beside that reason is exit 14 naming the key, and with it null `make lint-sh` judges the script with the configured linter and is red naming the linter when none is installed. Under every `ci_pipeline` answer exactly the chosen CI adapters survive `_exclude`, at least one, and the update migration retires exactly the others; the one migration that retires an adapter, keep_edited_retired, is given config/project.json's adapter paths and marker, and the answer key with the one choice that names every adapter; and a generated project ships the chosen adapters, each running config/project.json ci_pipeline.steps in order.
"""

import ast
import fnmatch
import json
import os
import random
import re
import shutil
import string
import subprocess
import sys
from pathlib import Path

import pytest

import ci_adapters
import doc_stamps
import hermetic_git
import optional_deps
from requirement_fixture import unnamed_requirement

# The optional 'template' extra. CI installs it and declares it required, so a missing
# copier is a HARD collection error there — these tests silently skipping in CI is the
# hole pass 2 closes. A bare local clone leaves the declaration unset and still skips
# gracefully. `yaml` is copier's own dependency, never a new one, so it belongs to the
# same surface. (The skip/fail decision itself lives in tests/optional_deps.py, which
# is also what stops a fourth copy of this guard from drifting.)
copier = optional_deps.importorskip("copier", extra="template")
yaml = optional_deps.importorskip("yaml", extra="template")
# copier runs `_tasks` through plumbum, whose `local.env` is a snapshot taken at
# import: `monkeypatch.setenv` never reaches a task, so a test that pins the
# generation date does it with `plumbum.local.env`.
plumbum = optional_deps.importorskip("plumbum", extra="template")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "jobs"))

import review_docs  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import check_structure  # noqa: E402
import check_venv  # noqa: E402
import child_exec  # noqa: E402
from child_env import build_child_env  # noqa: E402

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_reference_drift as reference_drift  # noqa: E402
from test_doc_drift import REPORT_FORMS  # noqa: E402
from test_scratch_root_gate import child_timeout  # noqa: E402
from test_work_trailers import _run as toy_git  # noqa: E402

pytest_plugins = ("test_work_trailers",)

# Self-neutralising downstream. `_exclude` prunes these modules at GENERATION, but
# copier's `_exclude` can never retire a file on `copier update` — it renders the old
# template copy with the UNION of the old and new excludes precisely so nothing is
# deleted (copier/_main.py). So a project generated BEFORE the prune landed still ships
# them, and `copier update` hands it the newer ci.yml that installs the `template`
# extra and declares it required — turning its CI red via the very update meant
# to fix CI (measured: 6 of 8 failed). A meta-test only means anything where a
# `copier.yml` exists, so say so here rather than relying on pruning alone.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (_ROOT / "copier.yml").is_file(),
        reason="not a copier template — this is a generated project",
    ),
]

# The one licensed difference between .gitignore and its .jinja twin. Kept as
# literals so a drift on EITHER side fails loudly instead of silently widening.
_KEEL_ANSWERS_BLOCK = (
    "# copier writes this into GENERATED projects (records answers for `copier update`);\n"
    "# keel is the template, not a generated project, so it never commits one of its own.\n"
    ".copier-answers.yml\n"
)
_TWIN_ANSWERS_BLOCK = (
    "# NOTE: `.copier-answers.yml` is deliberately NOT ignored — it records the template\n"
    "# answers and `copier update` needs it. A clone or CI checkout without it cannot\n"
    "# update at all. (Keel's own .gitignore ignores its copy: keel is the template.)\n"
)

# The ONLY licensed differences between pyproject.toml and its .jinja twin: the three
# fields that are answers rather than policy, and the `dev` extra's reference to
# the project's own `transport` extra, which names the project and, when the project
# answers gRPC, its `grpc` extra too: every install command a project ships names
# `dev`, so the `dev` closure is how those commands reach the extras the gate judges
# (test_shipped_install_command_reaches_every_extra_check_venv_judges). Everything else in that file shapes the
# gate and must be identical, so it is pinned as text below. A Jinja string
# literal inside a TOML string is single-quoted: a double quote ends the TOML
# string, and the unrendered template must still parse as TOML
# (test_requirement_traceability reads its pytest ini from it).
_PYPROJECT_ANSWER_FIELDS = (
    (
        "# Python src-layout. Distribution metadata for Project Keel.",
        "# Python src-layout. Distribution metadata for {{ project_title }}.",
    ),
    ('name = "project_keel"', 'name = "{{ project_slug }}"'),
    ('requires-python = ">=3.10"', 'requires-python = "{{ backend_python }}"'),
    (
        '"project_keel[transport]",',
        "\"{{ project_slug }}[transport{% if 'grpc' in transports %},grpc{% endif %}]\",",
    ),
)


@pytest.fixture(scope="module")
def renders(clean_template, tmp_path_factory):
    """One render of the keel template (the clean clone's HEAD, which carries
    this checkout's tracked edits) per distinct answer set and day, made the
    first time a test asks for it and removed when the module ends.

    A non-ignored untracked file refuses the clone before these tests render;
    `git add -N` makes it part of the working-tree patch
    (hermetic_git.clone_including_worktree says why the clone wins).

    `unsafe=True` is `copier copy --trust`: copier.yml's `_tasks` stamp the new
    project's documents, and copier refuses a template that runs tasks without
    trust (pinned by test_copy_without_trust_is_refused_naming_tasks).

    Measured: one render takes about 10 s and copying it 0.04 s, and this
    module asked for one per test, about 70 times over a dozen answer sets."""

    def render(dest, data):
        copier.run_copy(
            str(clean_template),
            str(dest),
            data=data,
            defaults=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )

    # Imported here, not at the top: copier.yml prunes tests/render_cache.py
    # from a generated project, and a project that still carries this module
    # must collect it and skip (test_meta_tests_neutralise_themselves_...).
    import render_cache

    cache = render_cache.RenderCache(tmp_path_factory.mktemp("renders"), render)
    yield cache
    cache.close()


@pytest.fixture
def generate(renders):
    """`generate(dest, **answers)`: this test's own copy, at *dest*, of the
    render those answers give today. The shared render is read-only, so a test
    that changes its project changes only its copy.

    Today is the day copier's `_tasks` stamp documents with, resolved as the
    task resolves it from the environment copier hands it (plumbum's), so a
    module that runs past midnight renders again rather than handing out
    yesterday's stamps."""

    def copy(dest, **answers):
        day = review_docs.resolve_today(None, plumbum.local.env.getdict())
        return renders.copy_into(dest, answers, day)

    return copy


def _gitignore_lines(path):
    """Ignore-pattern lines only — comments and blanks stripped."""
    return [
        ln.strip()
        for ln in Path(path).read_text().split("\n")
        if ln.strip() and not ln.strip().startswith("#")
    ]


def _hermetic_git_env(tmp_path):
    """A git environment that ignores the DEVELOPER's machine — see hermetic_git.

    Delegates rather than restating the config: this module and
    test_copier_update.py each used to carry their own copy, and the copies
    drifted (the sibling's omitted `core.excludesFile`), which is exactly the
    failure the shared module documents.
    """
    return hermetic_git.git_env(tmp_path)


@pytest.mark.parametrize("stack", ["react-vite", "astro", "none"])
def test_generated_project_is_tailored_and_valid(stack, tmp_path, generate):
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack=stack)

    # 1. the manifest is tailored to the answers (and valid JSON)
    manifest = json.loads((dest / "config" / "project.json").read_text())
    assert manifest["name"] == "demo_proj"
    # A generated project declares no git-ignored tree its gates leave out.
    assert manifest["structure"]["excluded_trees"] == {}
    frontend = manifest["layers"].get("frontend")
    if stack == "none":
        assert frontend is None
        assert not (dest / "src" / "frontend").exists()  # pruned entirely
    else:
        assert frontend["stack"] == stack
        assert frontend["available"] == [stack]  # only the chosen one
        assert (dest / "src" / "frontend" / stack).is_dir()
        other = "astro" if stack == "react-vite" else "react-vite"
        assert not (dest / "src" / "frontend" / other).exists()  # un-chosen pruned

    # 2. CLAUDE.md is a regular file holding the one import line (check_I
    # judges its bytes) and no link is generated
    claude = dest / "tests" / "CLAUDE.md"
    assert not claude.is_symlink() and claude.read_bytes() == b"@AGENTS.md\n"

    # 3. copier recorded the answers so `copier update` works later
    assert (dest / ".copier-answers.yml").exists()

    # 4. the structural gate passes on the generated tree (the real judge of "valid")
    r = subprocess.run(
        [sys.executable, "scripts/check_structure.py"],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_default_transports_prune_the_addon_dirs(tmp_path, generate):
    """No add-ons selected: REST+MCP are the always-shipped foundation, and the
    self-contained add-on dirs (api/grpc, api/edge_nginx) are pruned — so `available`
    lists only what actually ships and check_H sees no undeclared api/ dir."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")  # default transports = [] (no add-ons)
    manifest = json.loads((dest / "config" / "project.json").read_text())
    assert manifest["transports"]["enabled"] == ["rest", "mcp"]
    assert set(manifest["transports"]["available"]) == {"rest", "mcp"}  # add-ons pruned
    assert (dest / "api" / "rest_fastapi").is_dir()  # foundation ships
    assert (dest / "mcp").is_dir()
    assert not (dest / "api" / "grpc").exists()  # add-on pruned
    assert not (dest / "api" / "edge_nginx").exists()


# Answer sets other tests in this module render anyway, so the render cache
# serves them: the default, the plainest skeleton, and one add-on transport.
_SHIPPING_ANSWERS = [
    {"project_name": "demo_proj"},
    {"project_name": "demo_proj", "optional_surfaces": []},
    {"project_name": "demo_proj", "frontend_stack": "none", "showcase": False},
    {"project_name": "demo_proj", "transports": ["grpc"]},
]


def _rendered_paths(dest):
    """Every file and symlink under *dest*, relative: what a project holds."""
    found = set()
    for dirpath, dirnames, filenames in os.walk(dest):
        for name in filenames + [
            d for d in dirnames if (Path(dirpath) / d).is_symlink()
        ]:
            found.add((Path(dirpath) / name).relative_to(dest).as_posix())
    return found


@pytest.mark.parametrize(
    "answers", _SHIPPING_ANSWERS, ids=lambda a: ",".join(sorted(a))
)
def test_the_shipping_model_is_what_copier_renders(
    answers, clean_template, tmp_path, generate
):
    """tests/integration/test_copier_shipping.py judges what ships with copier's
    matcher and the `.jinja` twin rule instead of a render per answer set; this
    holds that model to a real render. The render holds exactly the paths the
    model ships; the answers file is set aside on both sides, because copier
    writes it from the answers whether or not its twin would render."""
    # Imported here, not at the top: a fault that stops the shipping gate from
    # importing fails this test alone and leaves the rest of the module collected.
    import test_copier_shipping as shipping

    dest = tmp_path / "proj"
    generate(dest, **answers)
    rules = shipping.copier_rules(clean_template)
    full = reference_drift.complete_answers(
        reference_drift.copier_questions(clean_template), answers
    )
    expected = shipping.shipped_paths(
        shipping.visible_files(clean_template), rules, full
    ) - {rules["answers_file"]}
    assert expected, "the model ships nothing -- zero items"
    got = _rendered_paths(dest) - {rules["answers_file"]}
    assert got == expected, (
        "rendered but not modelled: %s\nmodelled but not rendered: %s"
        % (sorted(got - expected), sorted(expected - got))
    )


def test_selected_addon_transport_ships_and_is_declared(tmp_path, generate):
    """Selecting an add-on keeps its dir and declares it; the un-selected one is still
    pruned. This is the gap that used to leak every transport regardless of the answer."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", transports=["grpc"])
    manifest = json.loads((dest / "config" / "project.json").read_text())
    assert manifest["transports"]["enabled"] == ["rest", "mcp", "grpc"]
    assert set(manifest["transports"]["available"]) == {"rest", "mcp", "grpc"}
    assert (dest / "api" / "grpc").is_dir()  # selected -> ships
    # the extra check-venv judges is both declared and named, so removing either
    # half of the pair (pyproject.toml.jinja or project.json.jinja) fails here
    assert manifest["transports"]["extras"] == {"rest": "transport", "grpc": "grpc"}
    declared = check_venv.read_project(str(dest))["optional-dependencies"]
    assert set(declared["grpc"]) == {
        "grpcio>=1.68",
        "grpcio-tools>=1.68",
        "protobuf>=5.28",
    }
    assert not (dest / "api" / "edge_nginx").exists()  # un-selected -> pruned
    # the tailored tree still passes its own structural gate
    r = subprocess.run(
        [sys.executable, "scripts/check_structure.py"],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr


_INSTALL_EXTRAS = re.compile(r'pip install -e "\.\[([^\]]*)\]"')


@pytest.mark.parametrize("transports", [[], ["grpc"]], ids=["rest", "grpc"])
def test_shipped_install_command_reaches_every_extra_check_venv_judges(
    tmp_path, generate, transports
):
    """The install step a generated project's CI runs (config/project.json
    ci_pipeline.steps, which every CI adapter is held to) installs every extra
    that `make check-venv` then demands for the enabled transports. REST
    reaches its extra through `dev`; a gRPC project once demanded `grpc` that
    `.[dev,template]` never installed, so its CI failed at check-all."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", transports=transports)
    manifest = json.loads((dest / "config" / "project.json").read_text())
    installs = [
        m.group(1).split(",")
        for step in manifest["ci_pipeline"]["steps"]
        for m in [_INSTALL_EXTRAS.search(step["run"])]
        if m
    ]
    assert len(installs) == 1, "expected one install step, got %r" % installs
    project = check_venv.read_project(str(dest))
    installed = check_venv.reachable(project, installs[0])
    demanded = set(check_venv.wanted_extras(manifest))
    assert ("grpc" in demanded) == bool(transports), demanded
    assert demanded, "check-venv demands no extra -- zero items"
    assert demanded <= installed, (
        "check-venv demands %s but the shipped install reaches %s"
        % (sorted(demanded), sorted(installed))
    )


def test_nondefault_name_and_python_propagate_and_stay_valid(tmp_path, generate):
    """A free-text name + a non-default requires-python must reach *every* file that
    declares them — else check_H fails (layers.backend.python != requires-python) or
    the 'tailored' name is a lie. This is the case defaults masked: with backend_python
    left at '>=3.10' the pyproject already matched by luck, so the twin was never
    exercised. Guards the project_slug/project_title derivation and the pyproject twin."""
    dest = tmp_path / "proj"
    generate(
        dest,
        project_name="Acme Widgets",
        frontend_stack="astro",
        backend_python=">=3.11",
        transports=["grpc"],
        profiles=["ai"],
    )

    manifest = json.loads((dest / "config" / "project.json").read_text())
    pyproject = (dest / "pyproject.toml").read_text()
    readme = (dest / "README.md").read_text()

    # identifier form (PEP 508-valid slug) reaches both manifest and package metadata
    assert manifest["name"] == "acme_widgets"
    assert 'name = "acme_widgets"' in pyproject
    # the non-default python reaches both, so check_H's equality holds (the gating bug)
    assert manifest["layers"]["backend"]["python"] == ">=3.11"
    assert 'requires-python = ">=3.11"' in pyproject
    # display form (title-cased) reaches the README heading + frontmatter title
    assert "\n# Acme Widgets\n" in readme
    assert '\ntitle: "Acme Widgets"\n' in readme

    # the real judge: the generated tree passes its own structural gate
    r = subprocess.run(
        [sys.executable, "scripts/check_structure.py"],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr


# --- the upgrade channel (ADR-K-0004's whole justification) ------------------
#
# copier reads .copier-answers.yml from the WORKING TREE, so an ignored-but-
# present file still updates in the directory copier created. The break happens
# one step later: a teammate's `git clone`, a CI checkout or a fresh machine has
# no answers file at all, and `copier update` fails outright with "Cannot update
# because cannot obtain old template references from `.copier-answers.yml`".
# So the assertion that matters is TRACKED-BY-GIT, not merely exists-on-disk.


def test_generated_project_commits_its_copier_answers(tmp_path, generate):
    """A generated project must TRACK .copier-answers.yml, or every clone of it
    loses the ability to `copier update` — the one capability ADR-K-0004 chose
    copier for. Keel's own .gitignore ignores the file (keel is the template,
    never a generated project); the .gitignore.jinja twin drops that line."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")

    assert (dest / ".copier-answers.yml").exists()
    assert ".copier-answers.yml" not in _gitignore_lines(dest / ".gitignore")

    # the real judge: git itself, in a fresh repo made from the generated tree
    env = _hermetic_git_env(tmp_path)
    for argv in (["git", "init", "-q"], ["git", "add", "-A"]):
        r = subprocess.run(argv, cwd=str(dest), capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=str(dest), capture_output=True, text=True, env=env
    ).stdout.split("\n")
    assert ".copier-answers.yml" in tracked


def test_generated_project_starts_its_own_changelog(tmp_path, generate):
    """CHANGELOG.md ships verbatim unless twinned, which hands the new project
    KEEL's release history — a dated `[0.1.0]` it never released, describing keel's
    `.gitignore.jinja` twin and `_min_copier_version` bump as if they were its own
    changes. A descendant starts empty, and records where it came from instead."""
    dest = tmp_path / "proj"
    generate(dest, project_name="Acme Widgets", frontend_stack="none")
    text = (dest / "CHANGELOG.md").read_text()

    # Naming keel as the ORIGIN is wanted (that is the provenance story). What must
    # not leak is keel's release HISTORY and its internals-as-your-changes.
    for leaked in ("project_keel", ".gitignore.jinja", "_min_copier_version"):
        assert leaked not in text, (
            "keel's own changelog content leaked into the generated project: %r"
            % leaked
        )
    releases = [ln for ln in text.splitlines() if ln.startswith("## [")]
    assert releases == ["## [Unreleased]"], (
        "a generated project must start with no releases of its own, got: %r" % releases
    )
    assert "# Acme Widgets" in text  # it is the PROJECT's changelog
    assert "project-keel" in text  # ...that records where it came from


def test_generated_project_ships_the_playbooks_directory_and_its_config(
    tmp_path, generate
):
    """A project carries `playbooks/` with its labels and the `playbook_copies`
    block that `make check-playbook-copies` reads, and no lock: the lock is the
    sync's output, so a project that never synced has none."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")

    folder = dest / "playbooks"
    assert (folder / "README.md").is_file()
    assert (folder / "AGENTS.md").is_file()
    assert not (folder / "CLAUDE.md").is_symlink()
    assert (folder / "CLAUDE.md").read_bytes() == b"@AGENTS.md\n"
    assert not (folder / "playbooks.lock.json").exists()
    block = json.loads((dest / "config" / "project.json").read_text())[
        "playbook_copies"
    ]
    assert block["copies_dir"] == "playbooks"
    assert block["lock"] == "playbooks/playbooks.lock.json"
    assert block["pins"] == {}


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_generated_project_syncs_pinned_playbooks_and_passes_check_all(
    tmp_path, generate
):
    """The shipped sync, lock and deterministic gates agree on invented vault bytes."""
    from test_playbook_copies_rung import _FILES, _invented_vault

    dest, vault = tmp_path / "proj", tmp_path / "vault"
    generate(dest, project_name="demo_proj", frontend_stack="none")
    digest = _invented_vault(vault)
    manifest_path = dest / "config" / "project.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    block = manifest["playbook_copies"]
    block["pins"] = {"alpha": {"digest": digest, "files": sorted(_FILES)}}
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    sync = subprocess.run(
        [
            sys.executable,
            "scripts/playbook_copies.py",
            "sync",
            "--root",
            ".",
            "--config",
            "--vault",
            str(vault),
            "--id",
            "alpha",
        ],
        cwd=str(dest),
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=child_timeout(),
    )
    assert sync.returncode == 0, sync.stdout + sync.stderr
    assert (dest / block["lock"]).is_file()
    for name, data in _FILES.items():
        assert (dest / block["copies_dir"] / "alpha" / name).read_bytes() == data
    # playbooks/README.md hands this step to the project: it lists what the first
    # sync wrote, and check_S refuses a member the roster leaves out.
    roster = dest / block["copies_dir"] / "README.md"
    header = "| Member | Purpose | Not for |\n|--------|---------|---------|\n"
    text = roster.read_text(encoding="utf-8")
    assert text.count(header) == 1, text
    rows = "| `alpha/` | The copied playbook | An edit by hand |\n"
    rows += "| `playbooks.lock.json` | The digest of each copy | An edit by hand |\n"
    roster.write_text(text.replace(header, header + rows), encoding="utf-8")
    for target in ("check-playbook-copies", "check-all"):
        checked = _make_in(dest, target)
        assert checked.returncode == 0, checked.stdout + checked.stderr


def test_generated_project_does_not_ship_keels_template_meta_tests(tmp_path, generate):
    """These copier tests are META-tests: they generate FROM this repo and assert on
    `copier.yml` and the `.jinja` twins, neither of which exists in a project
    generated BY it. `.github/workflows/ci.yml` ships verbatim and now installs the
    `template` extra, so an un-pruned meta-test would RUN downstream and fail on
    keel-only files — turning every descendant's CI red. Prune them at generation."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")

    leaked = sorted(
        p.name for p in (dest / "tests" / "integration").glob("test_copier_*.py")
    )
    assert leaked == [], (
        "keel's own template meta-tests shipped into the generated project: %s — they "
        "assert on copier.yml/.jinja twins that a generated project does not have"
        % leaked
    )
    # ...and the rest of the suite is still there (the prune is surgical, not a
    # `tests/integration` wipe).
    assert (dest / "tests" / "integration" / "test_showcase_api.py").is_file()
    assert (dest / "tests" / "integration" / "README.md").is_file()
    # The render cache serves only this module, which is pruned above.
    assert not (dest / "tests" / "render_cache.py").exists()
    assert not (dest / "tests" / "unit" / "test_render_cache.py").exists()


def test_generated_project_does_not_inherit_keels_template_twins(tmp_path, generate):
    """`template.twins` is keel-as-a-template metadata. A generated project is not
    a template, and inheriting the block is not merely untidy — it is unrepairable:
    `_migrations` can only `rm` files, so a descendant that received keel's
    declarations cannot be fixed by any later `copier update`.

    check_N is silent while the project has no `.jinja` of its own, which is why
    this hid. The moment it adds one, `_twin_parity_findings`' final loop reports
    one error per inherited declaration whose file does not exist — every one of them,
    about keel's files, in the user's project. Asserted here through the gate the
    user would actually run."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")

    manifest = json.loads((dest / "config" / "project.json").read_text())
    inherited = (manifest.get("template") or {}).get("twins") or {}
    assert not inherited, (
        "the generated project inherited keel's twin declarations: %s"
        % sorted(inherited)
    )

    # ...and the gate stays USEFUL: the project's own first twin is still caught.
    (dest / "config" / "example.toml").write_text("x = 1\n", encoding="utf-8")
    (dest / "config" / "example.toml.jinja").write_text(
        "x = {{ 1 }}\n", encoding="utf-8"
    )
    r = _structure_gate(dest)
    output = r.stdout + r.stderr
    assert "undeclared template twin" in output, (
        "the project's own .jinja twin is not reported, so check_N is inert "
        "downstream rather than merely quiet:\n%s" % output
    )
    for keel_only in ("pyproject.toml.jinja", "README.md.jinja", ".gitignore.jinja"):
        assert keel_only not in output, (
            "the project is being told about keel's twin %s, which it does not have"
            % keel_only
        )


def test_cabinet_exclusion_omits_planted_descendants(clean_template, tmp_path):
    """A real render omits cabinet descendants and keeps public prefix siblings."""
    template = tmp_path / "template"
    shutil.copytree(clean_template, template, ignore=shutil.ignore_patterns(".git"))
    private = (
        Path("docs/internals/planted.md"),
        Path("docs/internals/one/two/planted.md"),
    )
    sibling = Path("docs/internals-public.md")
    planted = (*private, sibling)
    for relative in planted:
        source = template / relative
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("A planted document.\n", encoding="utf-8")
    assert len(planted) == 3
    assert sum((template / relative).is_file() for relative in planted) == len(planted)
    public = (sibling, Path("docs/design/README.md"))
    assert sum((template / relative).is_file() for relative in public) == 2

    dest = tmp_path / "project"
    copier.run_copy(
        str(template),
        str(dest),
        data={"project_name": "demo_proj", "frontend_stack": "none"},
        defaults=True,
        unsafe=True,
        quiet=True,
    )
    omitted = [relative for relative in private if not (dest / relative).exists()]
    kept = [relative for relative in public if (dest / relative).is_file()]
    assert len(omitted) == len(private) == 2, omitted
    assert len(kept) == len(public) == 2, kept


def test_generated_project_does_not_ship_keels_own_hardening_plan(tmp_path, generate):
    """Same rule as the meta-tests, for prose: `docs/internals/keel-hardening-plan.md`
    is keel's in-flight worklist — passes, measurements and deferrals about THIS
    repo, `status: draft`, `owner: TBD`. Shipped verbatim it arrives as a new
    project's design document, describing work its authors never did and citing
    files that exist only here.

    The cabinet exclusion keeps `docs/design` — the directory's labeled
    `README.md` is the placeholder a project writes its own design notes into, and
    removing it would red the project's own check_B."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")

    for keel_only in ("keel-hardening-plan.md", "documentation-quality.md"):
        assert not (dest / "docs" / "internals" / keel_only).exists(), (
            "keel's own design record %s shipped into the generated project" % keel_only
        )
    assert (dest / "docs" / "design" / "README.md").is_file(), (
        "the design directory's labeled placeholder was pruned with it — a project "
        "still needs somewhere to put its own design notes"
    )


_PLAN_FRONTMATTER = (
    "---\nschema: keel-doc/1\ntitle: Roadmap\nkind: design\nlayer: n/a\nstatus: draft\nowner: TBD\n"
    "summary: The project's own campaigns.\nid: docs-design-roadmap\n"
    "created: 2026-01-01\nupdated: 2026-01-01\nvisibility: internal\n"
    "canonical: true\n---\n\n# Roadmap\n\n"
)


@pytest.mark.parametrize("case", ["preservation", "merge"])
def test_split_campaign_plans_preserve_ids_and_never_ship(
    case, tmp_path, generate, toy, monkeypatch
):
    """Campaign moves preserve declarations and queue rows; separate files merge cleanly."""
    campaigns = _ROOT / "docs" / "internals" / "campaigns"
    assert campaigns.is_dir(), "each campaign needs its own plan document"
    if case == "preservation":
        baseline = json.loads(
            (_ROOT / "tests/fixtures/campaign-plans.json").read_text(encoding="utf-8")
        )
        manifest = check_structure.config_loader.read(str(_ROOT))
        policy, errors = check_structure.work_naming_policy(manifest)
        assert not errors, errors
        inventory = check_structure.plan_inventory(
            str(_ROOT), policy, check_structure.work_owner(manifest)
        )
        assert set(baseline["slices"]) <= inventory["slices"].keys()
        for heading in baseline["headings"]:
            number = re.match(r"## CMP-([0-9]+)", heading).group(1)
            text = (campaigns / f"cmp-{number}.md").read_text(encoding="utf-8")
            assert heading in text.splitlines(), heading
        plan = (_ROOT / "docs/internals/downstream-feedback.md").read_text(
            encoding="utf-8"
        )
        queue = [
            row.split("|")[1:3]
            for row in re.findall(r"^\| \d+ \| KEEL-.*$", plan, re.MULTILINE)
        ]
        assert all(row in queue for row in baseline["queue"])
        dest = tmp_path / "proj"
        generate(dest, project_name="demo_proj", frontend_stack="none")
        assert not (dest / "docs/internals/campaigns").exists()
        assert not (dest / "tests/fixtures/campaign-plans.json").exists()
        shipped = list(dest.rglob("*.md"))
        for campaign in campaigns.glob("cmp-*.md"):
            assert not any(path.name == campaign.name for path in shipped), campaign
        return

    root, env, commit = toy
    (root / "docs/design/plan.md").unlink()
    folder = root / "docs/internals/campaigns"
    folder.mkdir(parents=True)
    for number in (1, 2):
        path = folder / f"cmp-{number}.md"
        path.write_text(
            _PLAN_FRONTMATTER.replace("docs-design-roadmap", f"campaign-{number}")
            + f"## CMP-{number} — independent campaign\n\n"
            + "| Slice | Subject |\n|---|---|\n"
            + f"| CMP-{number}.S1 | baseline |\n",
            encoding="utf-8",
        )
    toy_git(root, env, "add", "-A")
    baseline_commit = commit("open both campaigns before branching")
    for number in (1, 2):
        toy_git(root, env, "checkout", "-q", "-b", f"lane-{number}", baseline_commit)
        path = folder / f"cmp-{number}.md"
        path.write_text(
            path.read_text(encoding="utf-8") + f"| CMP-{number}.S2 | lane addition |\n",
            encoding="utf-8",
        )
        toy_git(root, env, "add", "-A")
        commit(f"extend campaign {number}")
        assert toy_git(root, env, "diff", "--name-only", baseline_commit) == (
            f"docs/internals/campaigns/cmp-{number}.md"
        )
    toy_git(root, env, "merge", "--no-edit", "lane-1")
    assert toy_git(root, env, "ls-files", "--unmerged") == ""
    monkeypatch.setattr(check_structure, "ROOT", str(root))
    monkeypatch.setattr(check_structure, "errors", [])
    monkeypatch.setattr(check_structure, "warnings", [])
    monkeypatch.setattr(check_structure, "_CONFIG_READ", {})
    check_structure.check_Z()
    assert check_structure.errors == []
    assert check_structure.warnings == []
    manifest = check_structure.config_loader.read(str(root))
    policy, errors = check_structure.work_naming_policy(manifest)
    assert not errors, errors
    inventory = check_structure.plan_inventory(str(root), policy, "demo")
    assert set(inventory["slices"]) == {"CMP-1.S1", "CMP-1.S2", "CMP-2.S1", "CMP-2.S2"}


def test_generated_project_judges_work_naming(tmp_path, generate):
    """The work-naming block arrives as config, a fresh project owes check_Z
    nothing (keel's own plan doc is not shipped), and the project's own first
    plan doc is judged by its own gate: a retired `2` row reds it, naming the
    line, and the CMP-<n>.S<m> form lands green (CONVENTIONS §20)."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")
    data = json.loads((dest / "config" / "project.json").read_text())
    keel = json.loads((_ROOT / "config" / "project.json").read_text())
    assert data["work_naming"] == keel["work_naming"]
    assert not (dest / "docs" / "internals" / "downstream-feedback.md").exists()
    # The shipped real-tree test in tests/unit/scripts/test_check_z.py skips
    # where no plan doc declares a slice, as here; keel's own plan doc is what
    # keeps that test from being a skip in keel.
    policy, errors = check_structure.work_naming_policy(keel)
    assert not errors, errors
    keel_rows = check_structure.plan_inventory(
        str(_ROOT), policy, check_structure.work_owner(keel)
    )["slices"]
    assert "CMP-2.S4" in keel_rows, keel_rows
    r = _structure_gate(dest)
    assert r.returncode == 0, "a fresh project is not green:\n" + r.stdout + r.stderr
    assert "work_naming" not in r.stdout, r.stdout

    plan = dest / "docs" / "design" / "roadmap.md"
    table = "## CMP-1 — first\n\n| Slice | Subject |\n|---|---|\n| CMP-1.S1 | a |\n"
    plan.write_text(_PLAN_FRONTMATTER + table + "| 2 | b |\n", encoding="utf-8")
    r = _structure_gate(dest)
    lineno = plan.read_text(encoding="utf-8").split("\n").index("| 2 | b |") + 1
    assert r.returncode != 0, "a retired slice number left the gate green:\n" + r.stdout
    assert "ERROR docs/design/roadmap.md:%d:" % lineno in r.stdout, r.stdout

    plan.write_text(_PLAN_FRONTMATTER + table + "| CMP-1.S2 | b |\n", encoding="utf-8")
    r = _structure_gate(dest)
    assert r.returncode == 0, (
        "the documented id form is not green:\n" + r.stdout + r.stderr
    )


def test_gitignore_twin_stays_pinned_to_keels_own(tmp_path, generate):
    """`.gitignore.jinja` is a DIVERGENCE twin: it must not reproduce keel's file,
    because keel is the template
    and a generated project is not. Its one licensed difference is the
    copier-answers block. Nothing else may drift — and no gate knows the twins
    exist yet (see docs/internals/keel-hardening-plan.md, pass 5), so pin it here."""
    keel_text = (_ROOT / ".gitignore").read_text()
    twin_text = (_ROOT / ".gitignore.jinja").read_text()

    assert ".copier-answers.yml" in _gitignore_lines(_ROOT / ".gitignore")
    assert twin_text == keel_text.replace(_KEEL_ANSWERS_BLOCK, _TWIN_ANSWERS_BLOCK), (
        "the twin drifted from .gitignore beyond the copier-answers block; "
        "re-derive it rather than hand-patching one side"
    )

    # and the twin is what a generated project actually gets
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")
    assert (dest / ".gitignore").read_text() == twin_text
    assert not (dest / ".gitignore.jinja").exists()  # the suffix is consumed


# --- the gate a DESCENDANT gets -------------------------------------------------
# `Makefile` has no `.jinja` twin, so it ships VERBATIM: pass 3's widened
# `CODE_ROOTS` lint scope lands in every generated project. `pyproject.toml` does
# NOT ship verbatim — copier's `_render_path` returns early for any path with a
# `.jinja` sibling, so a descendant's pyproject comes ENTIRELY from
# `pyproject.toml.jinja`. Widening one side and not the other hands every
# descendant a gate that is red on arrival. The tests below judge the generated
# project by ITS OWN shipped config, so they fail whichever side drifts.


def _code_roots_from_makefile(makefile_text):
    """The lint scope the generated Makefile actually ships, derived not re-typed.

    Mirrors `PY_ROOTS := $(wildcard $(CODE_ROOTS))`: the declared roots filtered to
    the ones copier left in place.
    """
    for line in makefile_text.splitlines():
        if line.startswith("CODE_ROOTS"):
            _, _, rhs = line.partition(":=")
            return rhs.split()
    raise AssertionError("the generated Makefile declares no CODE_ROOTS")


def test_a_generated_project_is_lint_clean_on_arrival(tmp_path, generate):
    """`make lint` must be GREEN in a freshly generated project.

    A descendant's first act is to run the gate; if it is red on arrival the user
    cannot tell keel's debt from their own, and pass 3's whole point — that a green
    gate means something — is inverted downstream.
    """
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")

    roots = [
        r
        for r in _code_roots_from_makefile((dest / "Makefile").read_text())
        if (dest / r).exists()
    ]
    assert "scripts" in roots and "src" in roots, roots  # not a vacuous empty scope

    # run from the generated tree so ruff reads the GENERATED pyproject.toml
    r = subprocess.run(
        [sys.executable, "-m", "ruff", "check", *roots],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, (
        "a freshly generated project fails its own `make lint-py` over the roots its "
        "own Makefile ships (%s) — pyproject.toml.jinja has drifted from the Makefile:\n%s"
        % (" ".join(roots), r.stdout + r.stderr)
    )


def test_pyproject_twin_stays_pinned_to_keels_own():
    """`pyproject.toml.jinja` is a PARITY twin: it must reproduce keel's own
    `pyproject.toml` except for the per-answer fields.

    Unlike `.gitignore.jinja` (a DIVERGENCE twin) there is nothing a descendant
    should have differently here — every gate-shaping key (ruff carve-outs, mypy
    `files`, the mypy ratchet) is exactly what keel gates itself with. Left to
    drift, the twin re-opens in every descendant the blind spot pass 3 closed
    here, and silently: a narrower mypy still exits 0.

    Asserted as text, not key-by-key, so a drift in ANY key fails — a key-by-key
    check only ever pins the keys someone already thought of. (General twin
    parity for all five twins is check_N, pass 5 of the hardening plan; this
    pins the one twin whose drift is load-bearing today.)
    """
    keel_text = (_ROOT / "pyproject.toml").read_text()
    twin_text = (_ROOT / "pyproject.toml.jinja").read_text()

    expected = keel_text
    for keel_literal, rendered in _PYPROJECT_ANSWER_FIELDS:
        assert keel_text.count(keel_literal) == 1, (
            "%r is no longer a unique line in pyproject.toml — re-derive the "
            "substitution list rather than letting the twin check go vacuous"
            % keel_literal
        )
        expected = expected.replace(keel_literal, rendered)

    assert twin_text == expected, (
        "pyproject.toml.jinja drifted from pyproject.toml beyond the per-answer "
        "fields; re-derive it from pyproject.toml rather than hand-patching one side"
    )


def _remove_document_index_rows(project, deleted):
    """Apply the advised index edit for a directory and all its descendants."""
    path = project / "docs" / "README.md"
    kept = []
    removed = []
    for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
        row = re.match(r"^\| `([^`]+)` \|", line)
        directory = row.group(1).rstrip("/") if row else None
        if directory == deleted or (
            directory is not None and directory.startswith(deleted + "/")
        ):
            removed.append(directory)
        else:
            kept.append(line)
    assert deleted in removed, (deleted, removed)
    path.write_text("".join(kept), encoding="utf-8")


def test_deleting_a_manifest_declared_dir_is_caught_and_the_documented_fix_works(
    tmp_path,
    generate,
):
    """The other half: `models/` is NOT free to delete, and the README says so.

    Three claims, all load-bearing. (1) The caveat is real — deleting `models/`
    alone must fail, or the README would be warning about nothing. (2) The remedy
    the README gives is complete: after the manifest is cleared, the ONLY thing
    left standing between the user and green is what the README says it is — the
    gate naming, by file and line, each doc that still links into the deleted
    directory (check_Q). (3) Doing what those lines say lands green, so a user who
    follows the README is never stuck.
    """
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")
    assert "Delete any optional dirs" not in (dest / "README.md").read_text()

    shutil.rmtree(str(dest / "models"))
    r = subprocess.run(
        [sys.executable, "scripts/check_structure.py"],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert r.returncode != 0, (
        "deleting `models/` no longer fails the gate, so the README's caveat about "
        "clearing the manifest is now warning about nothing — re-derive it"
    )

    manifest = dest / "config" / "project.json"
    data = json.loads(manifest.read_text())
    data["models"]["available"] = {}
    data["models"]["credential_env"] = {}
    data["models"]["allowed_hosts"] = {}
    data["models"]["default"] = None
    # A roster README under a deleted directory leaves rosters.readmes naming a
    # file that is gone, which check_S errors on; the README's remedy must say
    # so, and the entries dropped here are the manifest's own, not a literal.
    under_models = [
        entry for entry in data["rosters"]["readmes"] if entry.startswith("models/")
    ]
    assert "`rosters.readmes`" in (dest / "README.md").read_text(), (
        "deleting a directory whose README rosters.readmes lists (here %r) needs "
        "that entry dropped, but the README's remedy never says so" % under_models
    )
    data["rosters"]["readmes"] = [
        entry for entry in data["rosters"]["readmes"] if entry not in under_models
    ]
    manifest.write_text(json.dumps(data, indent=2) + "\n")

    r = _structure_gate(dest)
    dangling = _dangling_links_into(r.stdout, "models/")
    others = [
        ln
        for ln in r.stdout.splitlines()
        if ln.startswith("ERROR ") and ln not in dangling
    ]
    assert not others, (
        "after the manifest fix the README documents, the gate still reports "
        "errors that are NOT the links-into-`models/` it says remain:\n"
        + "\n".join(others)
    )
    assert dangling, (
        "the README tells the user a second `make check` will list the docs still "
        "linking into `models/`, but the gate lists none — re-derive the advice"
    )

    for relpath, lineno in dangling.values():
        _unlink_line(dest / relpath, lineno)
    r = _structure_gate(dest)
    assert r.returncode == 0, (
        "unlinking every line the gate named does not produce a green gate:\n"
        + r.stdout
        + r.stderr
    )


# `ERROR <file>:<line>: link target '...' does not exist (resolves to '<target>') -- <remedy>`
_DANGLING_LINK = re.compile(
    r"^ERROR (?P<file>[^:]+):(?P<line>\d+): link target '[^']*' does not exist "
    r"\(resolves to '(?P<target>[^']*)'\)(?: -- .*)?$"
)


def _dangling_links_into(gate_stdout, prefix):
    """{error line: (file, lineno)} for each check_Q dead-link error whose
    resolved target lies under `prefix` — the shape the README promises."""
    found = {}
    for line in gate_stdout.splitlines():
        m = _DANGLING_LINK.match(line)
        if m and m.group("target").startswith(prefix):
            found[line] = (m.group("file"), int(m.group("line")))
    return found


def _unlink_line(path, lineno):
    """Turn every `[text](target)` on one line into plain `text` — the smallest
    edit the README's "unlink or reword" allows, applied mechanically."""
    lines = path.read_text(encoding="utf-8").split("\n")
    lines[lineno - 1] = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", lines[lineno - 1])
    path.write_text("\n".join(lines), encoding="utf-8")


# An `_exclude` entry is ANSWER-DRIVEN when it is wrapped in a jinja condition;
# stripping the tags leaves the path it prunes. Derived from copier.yml rather than
# listed here, so a prune added later is covered without anyone remembering to.
_JINJA_TAG = re.compile(r"\{%.*?%\}")


def _answer_driven_prunes():
    """(copier.yml config, [(entry, path)] for each conditional `_exclude` entry)."""
    cfg = yaml.safe_load((_ROOT / "copier.yml").read_text())
    prunes = [
        (entry, _JINJA_TAG.sub("", entry).strip())
        for entry in cfg.get("_exclude", [])
        if "{%" in entry
    ]
    return cfg, [(entry, path) for entry, path in prunes if path]


# `{% if not showcase %}path{% endif %}` -> the condition, for the pairing test below.
def _command_text(command):
    """A copier task or migration command as one string. copier accepts a string
    (run through a shell) or a list (argv, no shell); the restamp migration is a
    list, and a `" ".join` over a list of lists would raise rather than read it."""
    if isinstance(command, (list, tuple)):
        return " ".join(str(part) for part in command)
    return str(command)


def _command_parts(command):
    """A copier task or migration command as the strings copier renders one by
    one: each argument of a list command, or a string command whole."""
    if isinstance(command, (list, tuple)):
        return [str(part) for part in command]
    return [str(command)]


_EXCLUDE_CONDITION = re.compile(r"\{%\s*if\s+(.+?)\s*%\}")


def test_every_answer_driven_prune_has_a_retirement_migration():
    """`_exclude` prunes at GENERATION; only `_migrations` RETIRES on update.

    A project that answered `react-vite` and later re-answers `astro` does not get
    the react-vite tree removed by the exclude — copier renders the old template
    copy with the UNION of old and new excludes, on purpose, so update never
    deletes. Without a mirroring migration the declined stack stays on disk, the
    answers file disagrees with the tree, and the project's own gate goes red.

    So the two halves are a contract, and this asserts the contract for the whole
    CLASS: every conditional exclude, including ones added after this was written,
    must name its path in some migration command. Adding a prune without its
    retirement fails here rather than surfacing later as a mystery in someone
    else's project. (That the retirement actually WORKS is
    tests/integration/test_copier_update.py's restack tests; this only pins that
    it exists.)
    """
    cfg, prunes = _answer_driven_prunes()
    assert prunes, (
        "no conditional _exclude entries found — either copier.yml stopped pruning "
        "by answer or the syntax moved; re-derive this check rather than leaving it "
        "vacuously green"
    )

    migrations = [
        (
            _command_parts(m["command"] if isinstance(m, dict) else m),
            str(m.get("when", "")) if isinstance(m, dict) else "",
        )
        for m in cfg.get("_migrations", [])
    ]

    def retired_by(path, cond):
        """A migration retires this prune only if it removes the SAME path under the
        SAME condition. Word-boundary, not substring, or the
        `src/frontend/react-vite` migration would vouch for the separate
        `src/frontend` prune and pass vacuously. The condition half matters too: a
        path retired under a DIFFERENT answer is retired at the wrong time, which
        reads as a pairing while behaving as none. The condition is the entry's
        `when`, or, for one argument of a list command (keep_edited_retired's
        `--retire`), that argument's own `{% if %}`."""
        pattern = r"(?<![\w./-])%s(?![\w./-])" % re.escape(path)

        def guarded(part, when):
            own = _EXCLUDE_CONDITION.search(part)
            return cond in when or (own is not None and own.group(1).strip() == cond)

        return any(
            re.search(pattern, part) and guarded(part, when)
            for parts, when in migrations
            for part in parts
        )

    missing = [
        (entry, path)
        for entry, path in prunes
        if not retired_by(path, _EXCLUDE_CONDITION.search(entry).group(1).strip())
    ]
    assert not missing, (
        "these _exclude entries prune a path at generation but no _migrations entry "
        "retires it on update under the same condition, so a project that re-answers "
        "keeps it forever:\n"
        + "\n".join("  %s   (path: %s)" % (entry, path) for entry, path in missing)
    )


def _removed_module_names(prunes, condition):
    """{import name: repo path} of every Python module or package an `_exclude`
    entry under *condition* prunes: a file under src/ is imported by its dotted
    path below src/, any other file by its stem (every other directory that
    holds Python is a search root of config/project.json import_layers)."""
    names = {}
    for entry, path in prunes:
        if _EXCLUDE_CONDITION.search(entry).group(1).strip() != condition:
            continue
        if path.startswith("src/"):
            names[path[len("src/") :].replace("/", ".")] = path
        elif path.endswith(".py"):
            names[os.path.basename(path)[: -len(".py")]] = path
    return names


def _pruned_imports_are_guarded(text, modules):
    """Accept only function-local imports immediately after a same-file skip.

    The closed shape is `if not (_ROOT / <file>).is_file(): pytest.skip(reason)`.
    A presence expression elsewhere cannot prevent an import from executing.
    """
    tree = ast.parse(text)
    imports = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        paths = {
            path
            for name in names
            for module, path in modules.items()
            if name == module or name.startswith(module + ".")
        }
        if paths:
            imports[node] = paths
    guarded = set()
    for function in ast.walk(tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for before, statement in zip(function.body, function.body[1:], strict=False):
            paths = imports.get(statement, set())
            if not paths or not isinstance(before, ast.If) or before.orelse:
                continue
            if len(before.body) != 1 or not isinstance(before.body[0], ast.Expr):
                continue
            skip = before.body[0].value
            if (
                not isinstance(skip, ast.Call)
                or ast.unparse(skip.func) != "pytest.skip"
                or skip.keywords
                or len(skip.args) != 1
                or not isinstance(skip.args[0], ast.Constant)
                or not isinstance(skip.args[0].value, str)
                or not skip.args[0].value.strip()
            ):
                continue
            if all(
                ast.dump(before.test)
                == ast.dump(
                    ast.parse("not (_ROOT / %r).is_file()" % path, mode="eval").body
                )
                for path in paths
            ):
                guarded.add(statement)
    return bool(imports) and imports.keys() <= guarded


def test_a_test_that_imports_a_module_the_showcase_answer_prunes_is_pruned_with_it():
    """`showcase=false` removes the read model, its router and its two jobs, and
    every test file that imports one of them must go with them, in both halves
    of the contract: `_exclude` at generation and a `_migrations` command on
    update. A test file left behind fails to collect in the generated project,
    and that is seen only when somebody renders with the answer and runs the
    suite. So this reads the class from the files, not from a list: each file
    under tests/ with an import of a pruned module is named in both halves, or
    is a template meta-test (`tests/integration/test_copier_*.py`, pruned by
    one glob), or each pruned import is function-local, immediately after an
    `if not (_ROOT / <same module file>).is_file(): pytest.skip(reason)`.
    Other shapes are refused rather than guessed safe."""
    cfg, prunes = _answer_driven_prunes()
    modules = _removed_module_names(prunes, "not showcase")
    assert {"backend.showcase", "showcase_api"} <= set(modules), (
        "the showcase answer no longer prunes the read model or its router "
        "(%s); re-derive this check rather than leaving it vacuous" % sorted(modules)
    )
    pruned = {path for entry, path in prunes if "not showcase" in entry}
    retired = [
        _command_text(m["command"] if isinstance(m, dict) else m)
        for m in cfg.get("_migrations", [])
        if "not showcase" in str(m.get("when", "") if isinstance(m, dict) else "")
    ]
    importer = re.compile(
        r"^[ \t]*(?:from|import)[ \t]+(?:%s)\b"
        % "|".join(re.escape(name) for name in sorted(modules)),
        re.MULTILINE,
    )
    unpruned = []
    seen = 0
    for dirpath, _dirs, files in check_structure.walk(str(_ROOT / "tests")):
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, str(_ROOT)).replace(os.sep, "/")
            text = Path(path).read_text(encoding="utf-8", errors="replace")
            if not importer.search(text):
                continue
            seen += 1
            if fnmatch.fnmatch(rel, "tests/integration/test_copier_*.py"):
                continue
            if _pruned_imports_are_guarded(text, modules):
                continue
            in_migration = any(
                re.search(r"(?<![\w./-])%s(?![\w./-])" % re.escape(rel), command)
                for command in retired
            )
            if rel not in pruned or not in_migration:
                unpruned.append((rel, rel in pruned, in_migration))
    assert seen, "no test imports a pruned module: the scan reads nothing"
    assert not unpruned, (
        "these tests import a module `showcase=false` removes but are not "
        "pruned with it in copier.yml (file, in _exclude, in _migrations); "
        "add each to both lists:\n" + "\n".join("  %s %s %s" % u for u in unpruned)
    )


@pytest.mark.parametrize(
    "source, guarded",
    [
        (
            "from showcase_api import build_showcase_router\n"
            'Path("scripts/jobs/build_llms_txt.py").is_file()\n',
            False,
        ),
        (
            "from export_showcase_static import main\n"
            'Path("scripts/jobs/export_showcase_static.py").is_file()\n',
            False,
        ),
        (
            "def test_export():\n"
            '    if not (_ROOT / "scripts/jobs/build_llms_txt.py").is_file():\n'
            '        pytest.skip("not shipped")\n'
            "    import export_showcase_static\n",
            False,
        ),
        (
            "def test_export():\n"
            "    import export_showcase_static\n"
            '    if not (_ROOT / "scripts/jobs/export_showcase_static.py").is_file():\n'
            '        pytest.skip("not shipped")\n',
            False,
        ),
        (
            "def test_export():\n"
            '    if not (_ROOT / "scripts/jobs/export_showcase_static.py").is_file():\n'
            '        pytest.skip("not shipped")\n'
            "    import export_showcase_static\n",
            True,
        ),
    ],
    ids=["unrelated-file", "presence-only", "wrong-module", "too-late", "guarded"],
)
def test_static_showcase_prune_guard_belongs_to_the_import(
    tmp_path, monkeypatch, source, guarded
):
    cfg, prunes = _answer_driven_prunes()
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_unpruned.py").write_text(source, encoding="utf-8")
    monkeypatch.setitem(globals(), "_ROOT", tmp_path)
    monkeypatch.setitem(globals(), "_answer_driven_prunes", lambda: (cfg, prunes))
    gate = (
        test_a_test_that_imports_a_module_the_showcase_answer_prunes_is_pruned_with_it
    )
    if guarded:
        gate()
    else:
        with pytest.raises(AssertionError, match="test_unpruned.py"):
            gate()


# Shipped-verbatim surfaces that name paths. Each ships into every generated
# project unrendered, so any directory they hardcode must survive the answers.
_VERBATIM_PATH_SURFACES = ("Makefile", ".github/workflows", "scripts")
_FRONTEND_REF = re.compile(r"src/frontend/([A-Za-z0-9][A-Za-z0-9._-]*)")


@pytest.mark.parametrize("stack", ["react-vite", "astro", "none"])
def test_no_shipped_file_points_at_a_frontend_the_answers_pruned(
    stack, tmp_path, generate
):
    """The generalisation of the meta-test prune, and of pass 2's `ci.yml` fix.

    `copier.yml` prunes the un-chosen `src/frontend/<stack>` directories, but the
    files that USE them ship verbatim and are not answer-aware. Measured before
    this pin, on a project generated with the DEFAULT answers:
    `.github/workflows/pages.yml` ran `npm ci` in `src/frontend/astro` (red on the
    first push to main), `make run-web` died with ENOENT, and
    `scripts/jobs/export_showcase_static.py` wrote its default output INTO the
    pruned directory — resurrecting a stack the user declined.

    Scans the generated tree rather than keel's, and derives the referenced
    directories from the text, so a new hardcode in any shipped recipe is caught
    without anyone remembering to extend a list.

    Comment-only lines are dropped first: this rule governs what the file DOES,
    not what it explains, and the fixes here are documented by comments that name
    the very path they removed. The deliberate consequence is leniency toward a
    path buried in a Python string literal — a false negative, never a false
    positive, which is the right way round for a rule that fails a build.
    """
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack=stack)

    offenders = []
    for surface in _VERBATIM_PATH_SURFACES:
        root = dest / surface
        paths = (
            [root]
            if root.is_file()
            else sorted(
                p
                for p in root.rglob("*")
                if p.is_file() and p.suffix in (".yml", ".yaml", ".py")
            )
        )
        for path in paths:
            code = "\n".join(
                ln
                for ln in path.read_text().splitlines()
                if not ln.lstrip().startswith("#")
            )
            offenders.extend(
                "%s -> src/frontend/%s" % (path.relative_to(dest), referenced)
                for referenced in sorted(set(_FRONTEND_REF.findall(code)))
                if not (dest / "src" / "frontend" / referenced).is_dir()
            )

    assert offenders == [], (
        "with frontend_stack=%r these shipped-verbatim files still point at a "
        "frontend directory copier pruned, so the generated project fails the "
        "moment that recipe runs:\n  %s" % (stack, "\n  ".join(sorted(offenders)))
    )


def test_meta_tests_neutralise_themselves_in_a_project_that_still_has_them(
    tmp_path, generate
):
    """The stopgap for the defect `_exclude` structurally cannot fix.

    Pruning at generation does not help a project generated BEFORE the prune
    existed: copier renders the old template copy with the UNION of old and new
    excludes precisely so update never deletes anything, so those projects keep
    keel's meta-tests forever — and `copier update` hands them the newer `ci.yml`
    that installs the `template` extra and declares it required. Their CI
    then goes red because of the update meant to fix CI.

    Simulates exactly that: a real generated project, with the meta-tests copied
    back in, run the way CI runs them. They must SKIP, not fail — and not by
    accident of a missing copier, so the required-extra flag is set.
    """
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")

    metas = sorted((_ROOT / "tests" / "integration").glob("test_copier_*.py"))
    assert metas, "no meta-test modules found — has the naming convention moved?"
    for meta in metas:
        assert not (dest / "tests" / "integration" / meta.name).exists(), (
            "%s was not pruned at generation" % meta.name
        )
        shutil.copy2(str(meta), str(dest / "tests" / "integration" / meta.name))

    env = dict(os.environ)
    env[optional_deps.ENV_VAR] = "template,dev,transport"  # as CI declares it
    env["PYTHONPATH"] = "src:."
    # Only the meta-modules. The generated project's OTHER integration tests read a
    # corpus that `make site-data` builds, so collecting the whole directory here
    # would fail for a reason that has nothing to do with what this test asserts.
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        + ["tests/integration/%s" % m.name for m in metas],
        cwd=str(dest),
        capture_output=True,
        text=True,
        env=env,
    )

    # Every meta-test skips, so this run of those modules alone executes zero
    # tests, and tests/selection_guard.py turns that into exit 5 by design. CI
    # runs them inside the whole suite, where the project's own tests run too;
    # what this asserts is that none of them FAILS or errors.
    summary = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    assert r.returncode == 5 and "zero tests ran" in r.stdout, (
        "keel's template meta-tests FAIL inside a generated project that still "
        "carries them, so any descendant predating the prune goes red on its next "
        "`copier update`:\n" + r.stdout[-4000:] + r.stderr[-2000:]
    )
    assert re.fullmatch(r"\d+ skipped in [0-9.]+s(?: \([0-9:]+\))?", summary), (
        "expected the meta-tests to skip themselves in a non-template tree, "
        "and nothing else:\n" + r.stdout[-2000:]
    )


# ---- the `showcase` question -------------------------------------------------
# The bundled showcase is 1,205 of a generated project's 1,433 Python lines, so it
# is the highest-value thing to be able to decline. Declining it must take the whole
# surface with it — the read model, its REST router, its static exporter, its tests
# and its Astro UI — and must leave a project whose own gate is green.
_SHOWCASE_PATHS = (
    "src/backend/showcase",
    "api/rest_fastapi/showcase_api.py",
    "scripts/jobs/export_showcase_static.py",
    "tests/unit/backend/test_showcase.py",
    "tests/integration/test_showcase_content_scan.py",
    "tests/integration/test_showcase_repo.py",
    "tests/integration/test_showcase_api.py",
    "tests/integration/test_showcase_live_levels.py",
    "tests/unit/scripts/test_export_showcase_static.py",
    "tests/unit/scripts/test_build_llms_txt.py",
    "tests/e2e/test_showcase_journey.py",
    "docs/guides/showcase-site.md",
    "src/frontend/astro",
)

# An UNCONDITIONAL reach into the pruned package: column 0, so it runs at import.
# Indentation is the discriminator on purpose — `app.py` mounts the showcase router
# from inside a presence check, which is exactly the shape that must stay legal,
# while a module-level import of a pruned package is an ImportError at startup.
_SHOWCASE_IMPORT = re.compile(
    r"^(?:from\s+backend\.showcase\b|import\s+backend\.showcase\b"
    r"|from\s+showcase_api\b|import\s+showcase_api\b)",
    re.MULTILINE,
)


def _structure_gate(project):
    """Run the generated project's OWN deterministic gate; return the CompletedProcess."""
    return subprocess.run(
        [sys.executable, "scripts/check_structure.py"],
        cwd=str(project),
        capture_output=True,
        text=True,
    )


# The surface tests/integration/test_secret_scan.py requires through
# optional_deps: the scanner record `make secrets-install` writes into a
# checkout. A caller that declares it (CI does) installed it in its own
# checkout, and a project generated a moment ago has run no install, so its
# scanner cases must skip, as its README Quickstart says, not fail.
_SCANNER_SURFACE = "secrets"


def _on_arrival(env):
    """*env* with the scanner surface taken out of the declared extras, for a
    process run inside a freshly generated project."""
    declared = env.get(optional_deps.ENV_VAR)
    if declared is None:
        return dict(env)
    kept = [e for e in declared.split(",") if e.strip() != _SCANNER_SURFACE]
    return dict(env, **{optional_deps.ENV_VAR: ",".join(kept)})


# What an outer make hands its recipe's children: its flags (an outer -i would
# turn a red nested suite into exit 0), its level, its command-line variables
# and the junit path its own test recipe writes.
_OUTER_MAKE = (
    "MAKEFLAGS",
    "MFLAGS",
    "MAKELEVEL",
    "MAKEOVERRIDES",
    "MAKEFILES",
    "JUNIT_XML",
)


def _test_gate(project):
    """Run the generated project's own `make test` with this interpreter,
    PYTHONPATH=src:. and no outer make's variables; return the CompletedProcess.

    check_structure is only the structural half of a project's gate: it never
    executes a test, so "the generated project is green" asserted through it
    alone is a claim about layout, not behaviour."""
    env = _on_arrival(dict(os.environ, PYTHONPATH="src:."))
    for key in _OUTER_MAKE:
        env.pop(key, None)
    return subprocess.run(
        ["make", "test", "PY=" + sys.executable],
        cwd=str(project),
        env=env,
        capture_output=True,
        text=True,
    )


def _label_dir(path, slug):
    """Label a directory the way check_A and check_I hold it: README.md and AGENTS.md
    with full frontmatter (unique ids), and CLAUDE.md as the one-line import."""
    path.mkdir(parents=True, exist_ok=True)
    for name, kind in (("README.md", "readme"), ("AGENTS.md", "rules")):
        (path / name).write_text(
            "---\n"
            "schema: keel-doc/1\n"
            "title: %s %s\n"
            "kind: %s\n"
            "layer: n/a\n"
            "status: draft\n"
            "owner: someone\n"
            "summary: Work parked outside the taxonomy, declared by the project.\n"
            "id: %s-%s\n"
            "created: 2026-01-01\n"
            "updated: 2026-01-01\n"
            "visibility: internal\n"
            "canonical: true\n"
            "---\n"
            "# %s\n" % (slug, kind, kind, slug, kind, slug),
            encoding="utf-8",
        )
    (path / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")


def test_an_undeclared_top_level_directory_reds_a_generated_project_until_declared_and_labelled(
    tmp_path,
    generate,
):
    """The closed taxonomy holds DOWNSTREAM, through the project's own gate.

    A fresh project ships the declaration key empty and is green; an extra
    top-level directory reds it; declaring it is not enough without labels; the
    documented fix (declare + README.md + CLAUDE.md) lands green. Warnings are not
    asserted: a generation from a dirty template tree carries any untracked
    symlink at keel's root, which the gate reports as a WARN by design."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")
    manifest = dest / "config" / "project.json"
    data = json.loads(manifest.read_text())
    assert data["structure"]["extra_toplevel"] == []
    r = _structure_gate(dest)
    assert r.returncode == 0, "a fresh project is not green:\n" + r.stdout + r.stderr

    (dest / "parked").mkdir()
    (dest / "parked" / "notes.txt").write_text("x\n", encoding="utf-8")
    r = _structure_gate(dest)
    assert r.returncode != 0, "an undeclared parked/ left the gate green:\n" + r.stdout
    assert any(
        ln.startswith("ERROR parked/: top-level directory is not in the taxonomy")
        for ln in r.stdout.splitlines()
    ), r.stdout

    data["structure"]["extra_toplevel"] = ["parked"]
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    r = _structure_gate(dest)
    lines = r.stdout.splitlines()
    assert r.returncode != 0, "a declared but unlabelled parked/ is green:\n" + r.stdout
    assert "ERROR parked/: missing README.md" in lines, r.stdout
    assert "ERROR parked/: missing CLAUDE.md" in lines, r.stdout

    _label_dir(dest / "parked", "parked")
    r = _structure_gate(dest)
    assert r.returncode == 0, (
        "declaring and labelling parked/ does not land green:\n" + r.stdout + r.stderr
    )


def test_the_showcase_ships_when_it_is_kept(tmp_path, generate):
    """The default answer is unchanged: keeping the showcase keeps every part of it.

    Paired with the decline test below so a prune that fires unconditionally — the
    easy way to make the decline test pass — is caught here instead of shipping a
    template that can no longer deliver its own demo."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="astro", showcase=True)
    missing = [p for p in _SHOWCASE_PATHS if not (dest / p).exists()]
    assert not missing, "kept the showcase but these are absent: %s" % missing


def test_declining_the_showcase_prunes_the_whole_surface_and_leaves_a_green_gate(
    tmp_path,
    generate,
):
    """`showcase=false` must remove the read model AND everything that only exists
    to serve it, then still pass the project's own structural gate.

    A half-prune is the failure that matters: leaving `showcase_api.py` behind gives
    a project whose REST app raises ImportError at startup, and leaving the Astro UI
    behind gives one whose `pages.yml` builds a site fetching endpoints that no
    longer exist. Both are green at generation and red the first time anyone runs
    the thing, which is why the gate is asserted here rather than trusted."""
    dest = tmp_path / "proj"
    generate(
        dest, project_name="demo_proj", frontend_stack="react-vite", showcase=False
    )

    survivors = [p for p in _SHOWCASE_PATHS if (dest / p).exists()]
    assert not survivors, "declined the showcase but these survived: %s" % survivors

    # The surfaces that do NOT depend on it must be untouched — measured, not assumed:
    # nothing under aad/, mcp/, agents/ or the corpus scripts imports backend.showcase.
    # They read wiki/corpus.json, which the showcase reads too but does not own.
    for kept in (
        "api/rest_fastapi/aad",
        "mcp",
        "agents",
        "scripts/query_corpus.py",
        "scripts/jobs/build_corpus.py",
        "src/backend/example_feature",
        "src/frontend/react-vite",
    ):
        assert (dest / kept).exists(), (
            "%s does not depend on the showcase but was pruned with it" % kept
        )

    r = _structure_gate(dest)
    assert r.returncode == 0, r.stdout + r.stderr

    # "...AND LEAVES A GREEN GATE" — asserted by running the gate, not by proxy.
    # This test used to stop at check_structure, which reads layout and never
    # executes anything, so tests/e2e/test_showcase_journey.py could survive the
    # prune and walk the /api/* surface the same answer had just deleted: green
    # here, two hard failures on the user's first CI run. A prune list is only as
    # honest as the suite that runs after it.
    r = _test_gate(dest)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]


# Every answer the template ASKS FOR is an answer it must stay green under. Two
# defects proved that is not automatic: the DEFAULT answers shipped a project whose
# own suite failed 9 times (the showcase tests read wiki/corpus.json, a generated
# view a new project does not have), and answering `profiles` at all failed 2 more
# (two tests asserted keel's own answer literally instead of agreeing with the
# manifest). Both were invisible to check_structure, which reads layout and never
# runs anything. One case per axis, not one test per bug found.
_ANSWER_MATRIX = [
    pytest.param({}, id="defaults"),
    pytest.param({"optional_surfaces": []}, id="no-optional-surfaces"),
    pytest.param({"profiles": ["ai", "cuda"]}, id="profiles-enabled"),
    pytest.param({"frontend_stack": "none"}, id="no-frontend"),
]


@pytest.mark.parametrize("answers", _ANSWER_MATRIX)
def test_a_generated_project_passes_its_own_suite(tmp_path, answers, generate):
    """A project must be green on arrival for every answer the template offers.

    Its README tells the newcomer to run `make verify`; if that is red on a
    freshly generated tree, the template shipped the user a defect they did not
    write and cannot diagnose. `showcase=false` has its own case above, which is
    where this class was first found."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", **answers)

    assert not (dest / "tests/unit/scripts/jobs").exists()
    assert (dest / "tests/unit/scripts/test_build_corpus.py").is_file()
    assert (dest / "tests/integration/test_test_package_imports.py").is_file()

    structure = _structure_gate(dest)
    assert structure.returncode == 0, structure.stdout + structure.stderr

    suite = _test_gate(dest)
    assert suite.returncode == 0, (
        "a project generated with %s fails its OWN test suite on arrival:\n%s"
        % (
            answers or "the default answers",
            suite.stdout[-4000:] + suite.stderr[-2000:],
        )
    )


def _make_in(project, target):
    """`make <target>` in a generated project, as a newcomer's clean shell runs it.

    Plain make, not the gate runner: a freshly generated tree has no git, and the
    runner refuses a tree it cannot snapshot. The allowlisted environment drops
    PYTHONPATH and the outer make's flags, which is the condition `make run`
    failed under."""
    return subprocess.run(
        ["make", "--no-print-directory", "PY=" + sys.executable, target],
        cwd=str(project),
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=600,
    )


_PASSED = re.compile(r"\b(\d+) passed\b")


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize(
    "answers",
    _ANSWER_MATRIX
    + [
        pytest.param(
            {"frontend_stack": "none", "showcase": False}, id="showcase-declined"
        )
    ],
)
def test_a_generated_project_runs_and_smokes(tmp_path, answers, generate):
    """Slice CMP-3.S1 held downstream: `make run` reached a module the recipe
    named literally and failed `No module named app` under every answer set, and
    `make smoke` selected no test. Both must be green on arrival, and the smoke
    run must have run something."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", **answers)
    ran = _make_in(dest, "run")
    assert ran.returncode == 0, ran.stdout[-2000:] + ran.stderr[-2000:]
    smoke = _make_in(dest, "smoke")
    assert smoke.returncode == 0, smoke.stdout[-3000:] + smoke.stderr[-2000:]
    passed = _PASSED.search(smoke.stdout)
    assert passed and int(passed.group(1)) >= 1, smoke.stdout[-3000:]


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize(
    "answers",
    _ANSWER_MATRIX
    + [
        pytest.param(
            {"frontend_stack": "none", "showcase": False}, id="showcase-declined"
        )
    ],
)
def test_a_generated_project_replays_its_evals(tmp_path, answers, generate):
    """Slice CMP-4.S7 held downstream: every answer set ships keel's `evals`
    block, the harness, the agent doers it drives and the datasets that use every
    shipped scorer, and `make eval` run twice in the committed project exits 0,
    writes the same passing report both times and leaves what git lists alone.
    No agent under agents/ is pruned, so no answer set may skip this."""
    sys.path.insert(0, str(_ROOT))
    from evals import SCORERS

    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", **answers)
    keel = json.loads((_ROOT / "config" / "project.json").read_text())
    shipped = json.loads((dest / "config" / "project.json").read_text())
    assert shipped["evals"] == keel["evals"], shipped.get("evals")
    block = shipped["evals"]
    assert (dest / "agents" / "triage" / "__init__.py").is_file()
    cases = [
        json.loads(line)
        for path in sorted((dest / block["dataset_dir"]).iterdir())
        for line in path.read_text().splitlines()
    ]
    assert {c["scorer"]["name"] for c in cases} == set(SCORERS)

    env = _hermetic_git_env(tmp_path)
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        g = subprocess.run(
            ["git"] + argv, cwd=str(dest), env=env, capture_output=True, text=True
        )
        assert g.returncode == 0, g.stderr
    report = dest / block["report_dir"] / "replay.json"
    seen = []
    for _ in range(2):
        ran = _make_in(dest, "eval")
        assert ran.returncode == 0, ran.stdout[-3000:] + ran.stderr[-3000:]
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(dest),
            env=env,
            capture_output=True,
            text=True,
        )
        assert status.stdout == "", status.stdout
        seen.append(report.read_bytes())
    assert seen[0] and seen[0] == seen[1]
    rec = json.loads(seen[0].decode("utf-8"))
    assert (rec["result"], rec["mode"]) == ("pass", "replay"), rec
    assert sum(s["total"] for s in rec["suites"]) == len(cases), rec


_TRACE_GATE = "tests/integration/test_requirement_traceability.py"
_TRACE_GATE_TEST = "test_every_requirement_is_covered_or_a_documented_gap"


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize(
    "answers",
    _ANSWER_MATRIX
    + [
        pytest.param(
            {"frontend_stack": "none", "showcase": False}, id="showcase-declined"
        )
    ],
)
def test_a_generated_project_traces_its_requirements(tmp_path, answers, generate):
    """Requirement traceability held downstream: every answer set ships keel's
    `traceability` block, the matrix schema, a spec and the tests that name its
    requirements, and `make trace` run twice in the committed project exits 0,
    writes the same passing matrix both times and leaves what git lists alone.
    A requirement then added to the spec with no test turns `make trace` red
    naming it, and the matrix says fail."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", **answers)
    keel = json.loads((_ROOT / "config" / "project.json").read_text())
    shipped = json.loads((dest / "config" / "project.json").read_text())
    assert shipped["traceability"] == keel["traceability"], shipped.get("traceability")
    block = shipped["traceability"]
    assert (dest / block["matrix_schema"]).is_file()

    env = _hermetic_git_env(tmp_path)
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        g = subprocess.run(
            ["git"] + argv, cwd=str(dest), env=env, capture_output=True, text=True
        )
        assert g.returncode == 0, g.stderr
    matrix = dest / block["matrix_path"]
    seen = []
    for _ in range(2):
        ran = _make_in(dest, "trace")
        assert ran.returncode == 0, ran.stdout[-3000:] + ran.stderr[-3000:]
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(dest),
            env=env,
            capture_output=True,
            text=True,
        )
        assert status.stdout == "", status.stdout
        seen.append(matrix.read_bytes())
    assert seen[0] and seen[0] == seen[1]
    rec = json.loads(seen[0].decode("utf-8"))
    assert (rec["result"], rec["state"]) == ("pass", "traced"), rec
    units = [u for r in rec["requirements"] for u in r["units"]]
    assert units, "the matrix judges no requirement -- zero items"
    assert {u["verdict"] for u in units} == {"covered"}, units

    planted = unnamed_requirement(dest, block)
    red = _make_in(dest, "trace")
    assert red.returncode != 0, red.stdout[-3000:]
    assert planted in red.stderr, red.stderr[-3000:]
    after = json.loads(matrix.read_text(encoding="utf-8"))
    assert after["result"] == "fail", after
    assert [
        u["id"]
        for r in after["requirements"]
        for u in r["units"]
        if u["verdict"] == "uncovered"
    ] == [planted], after["requirements"]


def _trace_gate(project):
    """The generated project's traceability gate file, run as its `make test`
    recipe runs pytest (PYTHONPATH=src:.)."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-rs", "-p", "no:cacheprovider"]
        + [_TRACE_GATE],
        cwd=str(project),
        env=build_child_env(root=str(project), extra={"PYTHONPATH": "src:."}),
        capture_output=True,
        text=True,
        timeout=900,
    )


def test_the_traceability_gate_test_runs_and_judges_a_generated_project(
    tmp_path, generate
):
    """The gate test ships and runs in a generated project: every test in its
    file passes there with nothing skipped, so its planted faults and symlink
    refusals hold on a project's tree and not only keel's. A requirement added
    to the project's spec with no test then fails the gate test naming it."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    block = json.loads((dest / "config" / "project.json").read_text())["traceability"]
    ran = _trace_gate(dest)
    assert ran.returncode == 0, ran.stdout[-6000:] + ran.stderr[-2000:]
    assert "SKIPPED" not in ran.stdout, ran.stdout[-6000:]
    assert "%s PASSED" % _TRACE_GATE_TEST in ran.stdout, ran.stdout[-6000:]

    planted = unnamed_requirement(dest, block)
    red = _trace_gate(dest)
    assert red.returncode == 1, red.stdout[-6000:] + red.stderr[-2000:]
    assert "%s FAILED" % _TRACE_GATE_TEST in red.stdout, red.stdout[-6000:]
    assert planted in red.stdout, red.stdout[-6000:]


_QUALITY_GATE = "tests/integration/test_assertion_quality_gate.py"
_QUALITY_GATE_TEST = "test_every_test_function_shows_it_can_fail"
_PLANTED_TEST = "tests/unit/test_planted_quality.py"


def _quality_gate(project, gate=_QUALITY_GATE):
    """The generated project's test-quality gate file *gate*, run as its
    `make test` recipe runs pytest (PYTHONPATH=src:.)."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-rs", "-p", "no:cacheprovider"]
        + [gate],
        cwd=str(project),
        env=build_child_env(root=str(project), extra={"PYTHONPATH": "src:."}),
        capture_output=True,
        text=True,
        timeout=child_timeout(),
    )


def test_a_generated_project_passes_the_assertion_quality_gate(tmp_path, generate):
    """The gate, its module and its config defaults ship, and the generated
    suite passes it with nothing skipped; a test with no assertion planted in
    the project then fails the gate naming its file, line and function."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    ran = _quality_gate(dest)
    assert ran.returncode == 0, ran.stdout[-6000:] + ran.stderr[-2000:]
    assert "SKIPPED" not in ran.stdout, ran.stdout[-6000:]
    assert "%s PASSED" % _QUALITY_GATE_TEST in ran.stdout, ran.stdout[-6000:]

    (dest / _PLANTED_TEST).write_text(
        "def test_planted():\n    value = 1\n", encoding="utf-8"
    )
    red = _quality_gate(dest)
    assert red.returncode == 1, red.stdout[-6000:] + red.stderr[-2000:]
    assert "%s:1: test_planted: no assertion" % _PLANTED_TEST in red.stdout, red.stdout[
        -6000:
    ]


_REALNESS_GATE = "tests/integration/test_realness_gate.py"
_REALNESS_GATE_TEST = "test_no_e2e_test_replaces_its_dependency_with_a_mock"
_PLANTED_E2E = "tests/e2e/test_planted_mock.py"


def test_a_generated_project_passes_the_realness_gate(tmp_path, generate):
    """The gate, its module, its data and its config defaults ship, and the
    generated e2e tests pass it with nothing skipped; an e2e test planted with
    a `mocker` fixture then fails the gate naming it and the signal."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    ran = _quality_gate(dest, _REALNESS_GATE)
    assert ran.returncode == 0, ran.stdout[-6000:] + ran.stderr[-2000:]
    assert "SKIPPED" not in ran.stdout, ran.stdout[-6000:]
    assert "%s PASSED" % _REALNESS_GATE_TEST in ran.stdout, ran.stdout[-6000:]

    (dest / _PLANTED_E2E).write_text(
        "def test_planted(mocker):\n    assert mocker\n", encoding="utf-8"
    )
    red = _quality_gate(dest, _REALNESS_GATE)
    assert red.returncode == 1, red.stdout[-6000:] + red.stderr[-2000:]
    assert "%s:1: test_planted: mock: fixture:mocker" % _PLANTED_E2E in red.stdout, (
        red.stdout[-6000:]
    )


_DRIFT_GATE = "tests/integration/test_doc_drift.py"
_DRIFT_GATE_TEST = "test_no_shipped_doc_cites_a_work_id_or_a_host_specific_string"
_DRIFT_NODE = "%s::%s" % (_DRIFT_GATE, _DRIFT_GATE_TEST)
_DRIFT_GUIDE = "docs/guides/dev-loops.md"
_DRIFT_HISTORY_DOC = "docs/design/planted-history.md"
# The report forms keel's own gate refuses, each with the fragment of the
# manifest reason that must reach the output; read, not copied, so a form keel
# adds is one the generated gate must refuse too.
_DRIFT_REPORTS = tuple(REPORT_FORMS)
# Present claims the corpus makes (settings.md, limits-and-troubleshooting.md).
_DRIFT_PRESENT = (
    "The loader no longer reads the file twice.",
    "On a refusal nothing was changed.",
)


def _drift_project(tmp_path, generate):
    """A generated project whose shipped prose the gate has judged non-empty:
    returns it with the generated manifest's phrase map."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    block = json.loads((dest / "config" / "project.json").read_text("utf-8"))[
        "doc_drift"
    ]
    assert block["forbidden_phrases"], "a gate with no phrase judges nothing"
    history = tuple(block["history_paths"])
    shipped = [
        p
        for p in dest.rglob("*.md")
        if not p.relative_to(dest).as_posix().startswith(history)
        and ".git" not in p.relative_to(dest).parts
    ]
    assert shipped, "a pass over zero generated documents is a failure"
    return dest, block["forbidden_phrases"]


def _plant(dest, lines):
    """Append *lines* to the generated guide; return their 1-based numbers."""
    guide = dest / _DRIFT_GUIDE
    text = guide.read_text(encoding="utf-8").rstrip("\n") + "\n"
    first = text.count("\n") + 1
    guide.write_text(text + "\n".join(lines) + "\n", encoding="utf-8")
    return list(range(first, first + len(lines)))


def test_a_generated_project_refuses_a_planted_report_of_a_change(tmp_path, generate):
    """The generated project's own prose gate refuses each compound report form
    keel's gate refuses, naming the planted guide and line; the unplanted render
    is green with one collected, passing gate test."""
    dest, _phrases = _drift_project(tmp_path, generate)
    clean = _quality_gate(dest, _DRIFT_NODE)
    assert clean.returncode == 0, clean.stdout[-6000:] + clean.stderr[-2000:]
    assert "SKIPPED" not in clean.stdout, clean.stdout[-6000:]
    assert "%s PASSED" % _DRIFT_GATE_TEST in clean.stdout, clean.stdout[-6000:]
    assert [int(n) for n in _PASSED.findall(clean.stdout)] == [1], clean.stdout[-6000:]

    numbers = _plant(dest, [form for form, _reason in _DRIFT_REPORTS])
    red = _quality_gate(dest, _DRIFT_NODE)
    assert red.returncode == 1, red.stdout[-6000:] + red.stderr[-2000:]
    for number, (form, reason) in zip(numbers, _DRIFT_REPORTS, strict=True):
        where = "%s:%d:" % (_DRIFT_GUIDE, number)
        hit = [line for line in red.stdout.splitlines() if where in line]
        assert hit and reason in hit[0], (form, red.stdout[-6000:])


def test_a_generated_project_accepts_what_keel_accepts_beside_a_report(
    tmp_path, generate
):
    """A present claim, a report inside a code span or a fence, and a report in
    a history document stay green in a generated project, so the refusal above
    is the phrase map's verdict and not a blanket one."""
    dest, _phrases = _drift_project(tmp_path, generate)
    report = _DRIFT_REPORTS[0][0]
    _plant(
        dest,
        list(_DRIFT_PRESENT)
        + ["`%s`" % report, "```", report, "```", "~~~", report, "~~~"],
    )
    history = dest / _DRIFT_HISTORY_DOC
    history.parent.mkdir(parents=True, exist_ok=True)
    history.write_text("# Plan\n\n%s\n" % report, encoding="utf-8")
    ran = _quality_gate(dest, _DRIFT_NODE)
    assert ran.returncode == 0, ran.stdout[-6000:] + ran.stderr[-2000:]
    assert "%s PASSED" % _DRIFT_GATE_TEST in ran.stdout, ran.stdout[-6000:]


_EXIT_GATE = "tests/integration/test_exit_gate.py"
_EXIT_GATE_TEST = "test_no_process_in_the_tree_ends_outside_the_helper"
_EXIT_HELPER = "scripts/exit_codes.py"
# The guide's Script/When table lists keel's own entry scripts, so a generated
# project, which prunes some and adds its own, skips the one test that reads it.
_EXIT_TEMPLATE_ONLY_TEST = (
    "test_the_script_when_table_names_every_script_entry_and_only_those"
)
_EXIT_ENUM = "ExitCode"


def _exit_gate(project):
    """The generated project's exit gate file, run as its `make test` recipe
    runs pytest (PYTHONPATH=src:.)."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-rs", "-p", "no:cacheprovider"]
        + [_EXIT_GATE],
        cwd=str(project),
        env=build_child_env(root=str(project), extra={"PYTHONPATH": "src:."}),
        capture_output=True,
        text=True,
        timeout=900,
    )


def _plant_exit_member(project):
    """Append a member to the project's exit-code enum, one past its highest
    value, and return its name."""
    path = project / _EXIT_HELPER
    text = path.read_text(encoding="utf-8")
    enum = next(
        node
        for node in ast.parse(text).body
        if isinstance(node, ast.ClassDef) and node.name == _EXIT_ENUM
    )
    values = [
        node.value.elts[0].value
        for node in enum.body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Tuple)
    ]
    assert values, "the generated project's enum has no member -- zero items"
    lines = text.splitlines(keepends=True)
    lines.insert(
        enum.end_lineno,
        "    PLANTED = (%d, 'it was planted', 'nothing')\n" % (max(values) + 1),
    )
    path.write_text("".join(lines), encoding="utf-8")
    return "PLANTED"


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize(
    "answers",
    _ANSWER_MATRIX
    + [
        pytest.param(
            {"frontend_stack": "none", "showcase": False}, id="showcase-declined"
        )
    ],
)
def test_a_generated_project_ends_every_process_through_the_exit_helper(
    tmp_path, answers, generate
):
    """The exit helper held downstream: every answer set ships the helper, the
    generator and the gate test; the gate file passes there, skipping only
    the template's own Script/When table, and `make check-exit-codes` finds the
    shipped table current. A
    project script that ends on `sys.exit(main())` then fails the gate test
    naming its line. A member added to the enum fails `make check-exit-codes`
    naming it, `make exit-codes` writes its row, and a second run leaves the
    guide byte-identical."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", **answers)
    guide = (
        dest
        / json.loads((dest / "config" / "project.json").read_text())["doc_drift"][
            "limits_guide"
        ]
    )
    ran = _exit_gate(dest)
    assert ran.returncode == 0, ran.stdout[-6000:] + ran.stderr[-2000:]
    outcomes = _TEST_OUTCOME.findall(ran.stdout)
    assert {test for _file, test, outcome in outcomes if outcome != "PASSED"} == {
        _EXIT_TEMPLATE_ONLY_TEST
    }, ran.stdout[-6000:]
    assert "%s PASSED" % _EXIT_GATE_TEST in ran.stdout, ran.stdout[-6000:]
    current = _make_in(dest, "check-exit-codes")
    assert current.returncode == 0, current.stdout[-3000:] + current.stderr[-3000:]

    rogue = dest / "scripts" / "rogue_exit.py"
    rogue.write_text(
        "import sys\n\n\ndef main():\n    return 1\n\n\n"
        'if __name__ == "__main__":\n    sys.exit(main())\n',
        encoding="utf-8",
    )
    red = _exit_gate(dest)
    assert red.returncode == 1, red.stdout[-6000:] + red.stderr[-2000:]
    assert "%s FAILED" % _EXIT_GATE_TEST in red.stdout, red.stdout[-6000:]
    assert "scripts/rogue_exit.py:9" in red.stdout, red.stdout[-6000:]
    rogue.unlink()

    shipped = guide.read_bytes()
    planted = _plant_exit_member(dest)
    stale = _make_in(dest, "check-exit-codes")
    assert stale.returncode != 0, stale.stdout[-3000:]
    assert "names no member `%s`" % planted in stale.stderr, stale.stderr[-3000:]
    assert guide.read_bytes() == shipped, "the check wrote the guide"
    seen = []
    for _ in range(2):
        wrote = _make_in(dest, "exit-codes")
        assert wrote.returncode == 0, wrote.stdout[-3000:] + wrote.stderr[-3000:]
        seen.append(guide.read_bytes())
    assert seen[0] != shipped and seen[0] == seen[1]
    assert ("`%s`" % planted).encode("utf-8") in seen[0]
    again = _make_in(dest, "check-exit-codes")
    assert again.returncode == 0, again.stdout[-3000:] + again.stderr[-3000:]
    green = _exit_gate(dest)
    assert green.returncode == 0, green.stdout[-6000:] + green.stderr[-2000:]


# The tests that drive a script to each of its exit codes through its command
# line, and the gate that holds every exit to the helper: what a generated
# project runs to know a status still means one fact.
_EXIT_CODE_TESTS = ("tests/integration/test_exit_codes_cli.py", _EXIT_GATE)
_EXIT_CLI_CASE = "test_each_script_reaches_each_code_as_a_child_process"
_RED_FACT_MEMBERS = ("RED_RECORD", "BACKEND_ABSENT")
# The gate residuals a generated project holds: its own date module and git
# reader, and one real-process scenario for each rule the gate gained (one date
# for a run that crosses midnight, a symlinked evidence path, a git command
# that ran and failed).
_GATE_RESIDUAL_TESTS = (
    "tests/unit/scripts/test_run_date.py",
    "tests/unit/scripts/test_git_tree.py",
    "tests/integration/test_gate_evidence_record.py"
    "::test_every_goal_of_a_run_is_handed_the_date_the_driver_read",
    "tests/integration/test_gate_evidence_record.py"
    "::test_a_real_gate_refuses_an_evidence_dir_that_is_a_symlink",
    "tests/integration/test_doc_freshness.py"
    "::test_a_doc_stamped_on_the_run_date_stays_fresh_after_the_clock_passes_midnight",
    "tests/integration/test_evals_gate.py"
    "::test_a_git_that_ran_and_failed_is_refused_and_names_its_status",
    # The model adapter's host allowlist, read from the project's own config.
    "tests/unit/models/test_openai_compatible.py",
)
# The file part is lazy: a file path holds no `::`, and a parametrize id may
# (an IPv6 literal such as `[::1]`).
_TEST_OUTCOME = re.compile(
    r"^(\S+?)::(\S+) (PASSED|FAILED|ERROR|SKIPPED)", re.MULTILINE
)


def _project_tests(project, paths):
    """The generated project's own copies of *paths*, run by its interpreter as
    its `make test` recipe runs pytest (PYTHONPATH=src:.)."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-rs", "-p", "no:cacheprovider"]
        + list(paths),
        cwd=str(project),
        env=build_child_env(root=str(project), extra={"PYTHONPATH": "src:."}),
        capture_output=True,
        text=True,
        timeout=900,
    )


def _project_members(project):
    """{name: value} of the generated project's own exit-code enum, read by a
    child of its interpreter from its own helper."""
    code = (
        "import json, sys; sys.path.insert(0, 'scripts'); import exit_codes; "
        "print(json.dumps({m.name: int(m) for m in exit_codes.%s}))" % _EXIT_ENUM
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(project),
        env=build_child_env(root=str(project)),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout)


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_a_default_project_ships_the_slice_and_stays_green(tmp_path, generate):
    """A project generated with default answers holds one member for a red
    evidence record and one for an absent backend, with different values; its
    own command-line test drives its own copies of both scripts to every code
    and skips only the template's own Script/When table, its exit gate passes,
    and its generated exit-code
    table names both members and is current. Its config carries the run-date
    channel and the model adapter's host allowlist as the template states
    them, and its own tests of the one-date rule, the symlink refusal, the
    three-way git answer and the host allowlist pass."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    members = _project_members(dest)
    assert set(_RED_FACT_MEMBERS) <= set(members), sorted(members)
    values = [members[name] for name in _RED_FACT_MEMBERS]
    assert len(set(values)) == len(values), members
    assert len(set(members.values())) == len(members), members

    for path in _EXIT_CODE_TESTS:
        assert (dest / path).is_file(), path
    ran = _project_tests(dest, _EXIT_CODE_TESTS)
    assert ran.returncode == 0, ran.stdout[-8000:] + ran.stderr[-2000:]
    outcomes = _TEST_OUTCOME.findall(ran.stdout)
    assert outcomes, "the project's exit-code tests ran no test -- zero items"
    assert {test for _file, test, outcome in outcomes if outcome != "PASSED"} == {
        _EXIT_TEMPLATE_ONLY_TEST
    }, outcomes
    assert {path for path, _test, _outcome in outcomes} == set(_EXIT_CODE_TESTS)
    cases = [test for _file, test, _outcome in outcomes if _EXIT_CLI_CASE in test]
    # Each of the two scripts at success, a usage refusal and its own red fact.
    assert len(cases) == len(_RED_FACT_MEMBERS) * 3, cases

    current = _make_in(dest, "check-exit-codes")
    assert current.returncode == 0, current.stdout[-3000:] + current.stderr[-3000:]
    manifest = json.loads((dest / "config" / "project.json").read_text("utf-8"))
    guide = (dest / manifest["doc_drift"]["limits_guide"]).read_text("utf-8")
    for name in _RED_FACT_MEMBERS:
        assert "| %d | `%s` |" % (members[name], name) in guide, name

    # The run-date channel arrives as the template states it, on the allowlist
    # that carries it below the driver, and the project's own copies of the
    # residual tests pass with nothing skipped.
    template = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    channel = manifest["evidence"]["run_date"]
    assert channel == template["evidence"]["run_date"], channel
    assert channel["env"] in manifest["child_env"]["names"], channel
    hosts = manifest["models"]["allowed_hosts"]
    assert hosts == template["models"]["allowed_hosts"], hosts
    residual_files = {node.split("::")[0] for node in _GATE_RESIDUAL_TESTS}
    for path in sorted(residual_files):
        assert (dest / path).is_file(), path
    ran = _project_tests(dest, _GATE_RESIDUAL_TESTS)
    assert ran.returncode == 0, ran.stdout[-8000:] + ran.stderr[-2000:]
    outcomes = _TEST_OUTCOME.findall(ran.stdout)
    assert outcomes, "the project's gate-residual tests ran no test -- zero items"
    assert {outcome for _file, _test, outcome in outcomes} == {"PASSED"}, outcomes
    assert {path for path, _test, _outcome in outcomes} == residual_files
    named = {node.split("::")[1] for node in _GATE_RESIDUAL_TESTS if "::" in node}
    assert named <= {test.split("[")[0] for _file, test, _outcome in outcomes}, outcomes


_LAUNCHER_TESTS = (
    "tests/unit/scripts/test_launch.py",
    "tests/unit/scripts/test_long_scripts.py",
    "tests/integration/test_launcher.py",
)


_ISOLATION_FILES = (
    "tests/isolation_guard.py",
    "tests/fixtures/isolation/case_reach.py",
    "tests/fixtures/isolation/case_store.py",
    "tests/fixtures/isolation/case_tiers.py",
)
_ISOLATION_TESTS = (
    "tests/unit/test_isolation_guard.py",
    "tests/integration/test_isolation_gate.py",
    "tests/integration/test_scratch_root_gate.py",
)


def test_a_generated_project_ships_the_isolation_guard(tmp_path, generate):
    """A project generated with default answers carries the isolation guard,
    its fixture cases, the `tests` block as the template states it with the
    scratch roots named after the project, and its own copies of the guard's
    unit tests and gate tests pass with nothing skipped."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    for path in _ISOLATION_FILES + _ISOLATION_TESTS:
        assert (dest / path).is_file(), path
    manifest = json.loads((dest / "config" / "project.json").read_text("utf-8"))
    template = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    # The two scratch roots are the values that follow the project's own name,
    # so two projects on one host never share test scratch.
    own = dict(manifest["tests"])
    theirs = dict(template["tests"])
    for key in ("scratch_root", "memory_scratch_root"):
        assert own.pop(key) == theirs.pop(key).replace(
            template["name"], manifest["name"]
        ), manifest["tests"]
    # The ship set names the template's renderer modules the project still
    # carries; copier.yml prunes them, so a generated project selects none.
    assert own.pop("ship_set") == [
        path for path in theirs.pop("ship_set") if (dest / path).is_file()
    ], manifest["tests"]
    assert own == theirs, manifest.get("tests")
    ran = _project_tests(dest, _ISOLATION_TESTS)
    assert ran.returncode == 0, ran.stdout[-8000:] + ran.stderr[-2000:]
    outcomes = _TEST_OUTCOME.findall(ran.stdout)
    assert outcomes, "the project's isolation tests ran no test -- zero items"
    assert {outcome for _file, _test, outcome in outcomes} == {"PASSED"}, outcomes
    assert {path for path, _test, _outcome in outcomes} == set(_ISOLATION_TESTS)


_CHECK_VENV_TESTS = "tests/unit/scripts/test_check_venv.py"
_GRPC_JUDGE_TEST = "test_an_enabled_grpc_transport_judges_its_packages"


def test_a_rest_only_project_judges_the_grpc_extra_it_carries(tmp_path, generate):
    """Every project ships the `grpc` extra, so the gate test for an enabled
    gRPC transport runs in one that answered REST only: no api/grpc, and the
    test still collected and passed, never skipped."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    assert not (dest / "api" / "grpc").exists(), "a default project ships api/grpc"
    ran = _project_tests(dest, ["%s::%s" % (_CHECK_VENV_TESTS, _GRPC_JUDGE_TEST)])
    assert ran.returncode == 0, ran.stdout[-8000:] + ran.stderr[-2000:]
    outcomes = _TEST_OUTCOME.findall(ran.stdout)
    assert outcomes, "the gRPC judge test was not collected -- zero items"
    assert outcomes == [(_CHECK_VENV_TESTS, _GRPC_JUDGE_TEST, "PASSED")], outcomes


def test_the_setup_guide_dev_comment_names_the_grpc_packages_only_for_grpc(
    tmp_path, generate
):
    """The `.[dev]` line of a generated project's setup guide names the packages
    `dev` reaches: the gRPC ones appear for a project that answers gRPC and not otherwise."""
    line = re.compile(r'^.*pip install -e "\.\[dev\]" +#.*$', re.MULTILINE)
    texts = {}
    for name, answers in (("rest", {}), ("grpc", {"transports": ["grpc"]})):
        dest = tmp_path / name
        generate(dest, project_name="demo_proj", **answers)
        guide = dest / "docs/guides/generate-and-upgrade.md"
        hit = line.search(guide.read_text(encoding="utf-8"))
        assert hit, "the %s guide has no commented .[dev] install line" % name
        texts[name] = hit.group(0)
    assert "REST transport's packages" in texts["rest"], texts
    assert "gRPC" not in texts["rest"], texts["rest"]
    assert "gRPC transport's (grpcio, grpcio-tools, protobuf)" in texts["grpc"], texts


_SECRETS_GATE = "tests/integration/test_committed_secrets_gate.py"
_SECRETS_GATE_TEST = "test_no_file_a_commit_could_carry_holds_a_value_for_a_secret_name"


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_a_generated_project_judges_committed_secrets(tmp_path, generate):
    """The committed-secrets gate ships and runs in a generated project: every
    test in its file passes there with nothing skipped once the project is
    committed. A dotenv file git would add, holding a value for one of the
    project's own credential variables, then fails the gate test naming the
    file and the key, and the value appears nowhere in its output."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    env = _hermetic_git_env(tmp_path)
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        g = subprocess.run(
            ["git"] + argv, cwd=str(dest), env=env, capture_output=True, text=True
        )
        assert g.returncode == 0, g.stderr

    ran = _project_tests(dest, [_SECRETS_GATE])
    assert ran.returncode == 0, ran.stdout[-8000:] + ran.stderr[-2000:]
    outcomes = _TEST_OUTCOME.findall(ran.stdout)
    assert outcomes, "the project's secrets gate ran no test -- zero items"
    assert {outcome for _file, _test, outcome in outcomes} == {"PASSED"}, outcomes

    manifest = json.loads((dest / "config" / "project.json").read_text("utf-8"))
    name = sorted(
        n for names in manifest["models"]["credential_env"].values() for n in names
    )[0]
    # Built here, never committed: a literal would itself be a committed secret.
    value = "".join(random.Random(11).choice(string.ascii_letters) for _ in range(32))
    (dest / ".env.production").write_text("%s=%s\n" % (name, value), encoding="utf-8")
    red = _project_tests(dest, ["%s::%s" % (_SECRETS_GATE, _SECRETS_GATE_TEST)])
    assert red.returncode == 1, red.stdout[-8000:] + red.stderr[-2000:]
    assert "%s::%s FAILED" % (_SECRETS_GATE, _SECRETS_GATE_TEST) in red.stdout
    assert ".env.production:1: %s" % name in red.stdout, red.stdout[-8000:]
    assert value not in red.stdout + red.stderr

    # The project's own history scan needs the scanner `make secrets-install`
    # records, which a fresh project has not run: red with exit 11, never a skip.
    scan = _make_in(dest, "secret-scan")
    assert scan.returncode == 2 and "Error 11" in scan.stderr, scan.stdout + scan.stderr
    assert "make secrets-install" in scan.stderr, scan.stderr


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_a_default_project_launches_here_limited_and_records_the_run(
    tmp_path, generate
):
    """A project generated with default answers ships scripts/launch.py and
    scripts/long_scripts.py, the placeholder own-hosts twin and no local
    own-hosts file, carries the `launcher` block as the template states it, with
    the `none` farm, and ignores the launcher's state directory. Committed, its
    `make long-scripts` finds no recorded runs, its script exits 13
    (ExitCode.NOTHING_JUDGED) and make fails the goal; its launcher, asked where its own `make verify` runs, says
    here limited on a shared host with no farm; a first real launch runs an
    unrecorded command here limited, records it in an ignored file that leaves
    `git status` clean, and a second launch, deciding from that record, runs it
    here unlimited as short and keeps one entry; `make long-scripts` then exits 0; a failing command is recorded as failed;
    and its own launcher tests pass with nothing skipped."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    template = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    manifest = json.loads((dest / "config" / "project.json").read_text("utf-8"))
    launcher = manifest["launcher"]
    assert launcher == template["launcher"], launcher
    adapter = launcher["farm"]["adapters"][launcher["farm"]["adapter"]]
    assert adapter["kind"] == "none", adapter
    assert (dest / "scripts" / "launch.py").is_file()
    assert (dest / "scripts" / "long_scripts.py").is_file()
    assert (dest / "config" / "own-hosts.example.json").is_file()
    assert not (dest / launcher["own_hosts_file"]).exists()
    state_dir = launcher["durations_file"].split("/")[0]
    assert state_dir in _gitignore_lines(dest / ".gitignore"), state_dir

    env = _hermetic_git_env(tmp_path)
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        g = subprocess.run(
            ["git"] + argv, cwd=str(dest), env=env, capture_output=True, text=True
        )
        assert g.returncode == 0, g.stderr

    def status():
        return subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(dest),
            env=env,
            capture_output=True,
            text=True,
        ).stdout

    def launch(*argv):
        return subprocess.run(
            [sys.executable, "scripts/launch.py"] + list(argv),
            cwd=str(dest),
            env=build_child_env(root=str(dest)),
            capture_output=True,
            text=True,
            timeout=120,
        )

    long = _make_in(dest, "long-scripts")
    # make exits 2 for any failed recipe, so the script's own status is read
    # from the line make prints, which names the recipe's exit status.
    assert long.returncode == 2, long.stdout + long.stderr
    assert "long-scripts] Error 13\n" in long.stderr, long.stderr
    assert "no recorded runs" in long.stderr, long.stderr

    ran = launch("--dry-run", "--", "make", "verify")
    assert ran.returncode == 0, ran.stderr
    assert ran.stderr == (
        "launch: run here limited (nice %d): host shared (no own-hosts file); "
        'script "make verify" long-listed (listed in launcher.long_scripts); '
        "farm none (no farm configured)\n" % launcher["limited"]["niceness"]
    ), ran.stderr
    assert not (dest / state_dir).exists(), "a dry run wrote state"

    durations = dest / launcher["durations_file"]
    # The first launch has no record, so the length is unknown and it runs
    # limited; the second reads the first's record and runs here as short.
    expected = (
        "launch: run here limited (nice %d): " % launcher["limited"]["niceness"],
        "launch: run here: ",
    )
    for opening in expected:
        ran = launch("--", "python3", "-c", "pass")
        assert ran.returncode == 0, ran.stderr
        lines = ran.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith(opening), ran.stderr
        records = json.loads(durations.read_text("utf-8"))
        assert sorted(records) == ["python3 -c pass"], records
        assert records["python3 -c pass"]["outcome"] == "succeeded", records
        assert status() == "", status()
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", launcher["durations_file"]],
        cwd=str(dest),
        env=env,
    )
    assert ignored.returncode == 0, "the durations file is not ignored"

    long = _make_in(dest, "long-scripts")
    assert long.returncode == 0, long.stdout + long.stderr
    assert "judged 1 recorded run(s)" in long.stdout, long.stdout

    ran = launch("--", "python3", "-c", "import sys; sys.exit(3)")
    assert ran.returncode == 3, ran.stderr
    record = json.loads(durations.read_text("utf-8"))[
        "python3 -c import sys; sys.exit(3)"
    ]
    assert (record["outcome"], record["status"]) == ("failed", 3), record
    assert status() == "", status()

    for path in _LAUNCHER_TESTS:
        assert (dest / path).is_file(), path
    ran = _project_tests(dest, _LAUNCHER_TESTS)
    assert ran.returncode == 0, ran.stdout[-8000:] + ran.stderr[-2000:]
    outcomes = _TEST_OUTCOME.findall(ran.stdout)
    assert outcomes, "the project's launcher tests ran no test -- zero items"
    assert {outcome for _file, _test, outcome in outcomes} == {"PASSED"}, outcomes
    assert {path for path, _test, _outcome in outcomes} == set(_LAUNCHER_TESTS)


_APP_DELETE_ADVICE = re.compile(r"\*\*Delete this dir\*\*(.*?)(?:\n\n|\Z)", re.DOTALL)


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_following_src_apps_delete_advice_leaves_a_green_gate(tmp_path, generate):
    """src/app/README.md tells a client-server project to delete the composition
    root. Doing exactly that must leave the structure gate and `make smoke` green:
    the README names the manifest edits (layers.app null, smoke declared empty,
    run kept out of the effect sweep) that go with the deletion, src/app/AGENTS.md
    names the same three. Both name docs/README.md's directory rows to remove,
    and this test applies those edits from the README's own words."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")
    advice = _APP_DELETE_ADVICE.search((dest / "src" / "app" / "README.md").read_text())
    assert advice, (
        "src/app/README.md no longer carries the 'Delete this dir' advice this "
        "test follows; re-derive it rather than deleting the pin"
    )
    # The agent rules give the same advice, and an agent reads those first: a
    # bare "delete this dir" there turns the gate red when followed.
    rules = (dest / "src" / "app" / "AGENTS.md").read_text(encoding="utf-8")
    for named in (
        "layers.app",
        "empty_test_selections",
        "effect_proof_skip",
        "docs/README.md",
    ):
        assert named in advice.group(1), (named, advice.group(1))
        assert named in rules, ("src/app/AGENTS.md", named)

    shutil.rmtree(str(dest / "src" / "app"))
    _remove_document_index_rows(dest, "src/app")
    path = dest / "config" / "project.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["layers"]["app"] = None
    targets = manifest["make_targets"]
    targets["empty_test_selections"]["smoke"] = "no composition root to smoke"
    targets["effect_proof_skip"]["run"] = "no composition root (layers.app is null)"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    r = _structure_gate(dest)
    assert r.returncode == 0, r.stdout + r.stderr
    smoke = _make_in(dest, "smoke")
    assert smoke.returncode == 0, smoke.stdout[-3000:] + smoke.stderr[-2000:]
    assert "no composition root to smoke" in smoke.stdout, smoke.stdout[-3000:]
    ran = _make_in(dest, "run")
    # Loud, not silent: run names why it has nothing to start.
    assert ran.returncode != 0 and "no composition root" in ran.stderr, (
        ran.stdout + ran.stderr
    )


def test_declining_the_showcase_leaves_nothing_importing_it(tmp_path, generate):
    """The dangling-import half, asserted over the whole shipped tree.

    `api/rest_fastapi/app.py` mounts the showcase router at import time, and the two
    corpus jobs import the read model. Pruning the package without making every one
    of those conditional yields a project whose API will not start — the exact
    silent-at-generation, loud-at-runtime shape this pass exists to remove. Scanning
    for the import rather than checking the three known files means a fourth one
    added later fails here."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none", showcase=False)

    offenders = []
    for path in sorted(dest.rglob("*.py")):
        if "node_modules" in path.parts or "__pycache__" in path.parts:
            continue
        if _SHOWCASE_IMPORT.search(path.read_text(encoding="utf-8", errors="replace")):
            offenders.append(str(path.relative_to(dest)))
    assert not offenders, (
        "the showcase was declined but these still import it, so they raise "
        "ImportError in the generated project: %s" % offenders
    )


def test_declining_the_showcase_while_keeping_its_own_ui_is_refused(tmp_path, generate):
    """`astro` IS the showcase UI — seven pages, every one fetching `/api/*`, built
    by `pages.yml` and snapshotted by the exporter this answer prunes. So the pair
    (`showcase=false`, `frontend_stack=astro`) has no coherent meaning.

    It is REFUSED with a message naming the fix, not silently coerced to `react-vite`
    or quietly left broken. Silent coercion is the class of defect the preceding
    passes have been closing; an answer the template cannot honour should say so."""
    dest = tmp_path / "proj"
    with pytest.raises(ValueError) as refusal:
        generate(dest, project_name="demo_proj", frontend_stack="astro", showcase=False)
    message = str(refusal.value)
    assert "showcase" in message and "astro" in message, message
    assert "react-vite" in message or "none" in message, (
        "the refusal should name a frontend answer that works: %s" % message
    )


# ---- keel's own name must not reach the user's project -----------------------
# The template's name is legitimate in prose that talks ABOUT the template (the
# generated CHANGELOG says where the project came from, and `.copier-answers.yml`
# records `_src_path`). It is never legitimate in code the project RUNS, which is
# where it was being served from: `FastAPI(title="Project Keel API")` and the
# showcase overview's hardcoded `title="project_keel"`.
_KEEL_NAME = re.compile(r"project[ _-]keel", re.IGNORECASE)
_CODE_ROOTS_FOR_BRANDING = (
    "src",
    "api",
    "mcp",
    "scripts",
    "agents",
    "config",
    "models",
    "runtimes",
    "evals",
)


def _utf8_text(path):
    """*path*'s text, or None for a file that is not UTF-8 or cannot be read."""
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):  # noqa: DROP001 -- a binary or unreadable file holds no template name to find
        return None


@pytest.mark.parametrize("stack", ["react-vite", "astro"])
def test_no_code_the_generated_project_runs_carries_the_templates_name(
    stack, tmp_path, generate
):
    """Scanned as a class, not as the two known lines.

    Two hardcodes were found by reading; a scan is what stops the third. Restricted
    to the roots holding code the project executes — prose that cites the template
    it came from is honest, a running service that answers to the template's name
    is not."""
    dest = tmp_path / "proj"
    generate(dest, project_name="Acme Widgets", frontend_stack=stack)

    offenders = []
    for root in _CODE_ROOTS_FOR_BRANDING:
        base = dest / root
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            if {"node_modules", "__pycache__", "dist", ".astro"} & set(path.parts):
                continue
            if path.suffix in (".md", ".png", ".svg", ".ico", ".lock"):
                continue  # docs/READMEs may name the template they describe
            text = _utf8_text(path)
            if text is None:
                continue
            for lineno, line in enumerate(text.split("\n"), 1):
                if _KEEL_NAME.search(line):
                    offenders.append(
                        "%s:%d: %s" % (path.relative_to(dest), lineno, line.strip())
                    )
    assert not offenders, (
        "a project generated as 'Acme Widgets' still carries the template's own "
        "name in code it runs:\n" + "\n".join(offenders)
    )


def _names_keel(line):
    """Whether *line* holds the template's name however its words are separated,
    the footer's `project · keel` included."""
    return "projectkeel" in "".join(c for c in line.lower() if c.isalnum())


@pytest.mark.parametrize("stack", ["react-vite", "astro"])
def test_no_file_of_the_generated_frontend_carries_the_templates_name(
    stack, tmp_path, generate
):
    """The site is the generated project's own, so its header, titles and
    footer, its README included, never answer to the template's name."""
    dest = tmp_path / "proj"
    generate(dest, project_name="Acme Widgets", frontend_stack=stack)

    texts = {
        path.relative_to(dest): _utf8_text(path)
        for path in sorted((dest / "src" / "frontend").rglob("*"))
        if path.is_file()
    }
    assert any(stack in path.parts for path in texts), sorted(texts)
    offenders = [
        "%s:%d: %s" % (path, lineno, line.strip())
        for path, text in texts.items()
        for lineno, line in enumerate((text or "").split("\n"), 1)
        if _names_keel(line)
    ]
    assert not offenders, "\n".join(offenders)


def test_the_rest_api_is_titled_after_the_project_not_the_template(tmp_path, generate):
    """The observable end of the branding fix: the served OpenAPI document.

    Asserted by BUILDING the generated app and reading `info.title`, not by grepping
    app.py — the point is what a caller receives. The title comes from
    `config/project.json`, the manifest the project already keeps true, so it stays
    correct after a rename instead of being frozen at generation time."""
    optional_deps.importorskip("fastapi", extra="transport")
    dest = tmp_path / "proj"
    generate(dest, project_name="Acme Widgets", frontend_stack="react-vite")

    out = tmp_path / "spec.json"
    r = subprocess.run(
        [sys.executable, "api/rest_fastapi/export_openapi.py", "--out", str(out)],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    spec = json.loads(out.read_text())
    assert spec["info"]["title"] == "Acme Widgets API", spec["info"]


def test_the_generated_project_has_a_green_openapi_check_on_arrival(tmp_path, generate):
    """`make check-all` runs `check-openapi`, so whatever ships must already agree
    with the app the project actually has.

    Keel's committed `openapi.json` cannot: it names keel's title and lists the
    showcase routes, so it is stale in any project with a different name or without
    the showcase — a red gate on a freshly generated tree, through no act of the
    user's. It is therefore a GENERATED VIEW that does not ship (the rule
    `wiki/corpus.json` already follows), and the check must distinguish 'no contract
    committed yet' from 'the committed contract has drifted'."""
    optional_deps.importorskip("fastapi", extra="transport")
    dest = tmp_path / "proj"
    generate(dest, project_name="Acme Widgets", frontend_stack="react-vite")

    assert not (dest / "api" / "rest_fastapi" / "openapi.json").exists(), (
        "keel's own openapi.json shipped verbatim; it names keel and cannot match "
        "the generated app"
    )
    r = subprocess.run(
        [sys.executable, "api/rest_fastapi/export_openapi.py", "--check"],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, (
        "check-openapi is red on a freshly generated project:\n" + r.stdout + r.stderr
    )

    # ...and once the project exports one, drift is caught again — the check must not
    # have been made green by giving up.
    export = subprocess.run(
        [sys.executable, "api/rest_fastapi/export_openapi.py"],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert export.returncode == 0, export.stdout + export.stderr
    spec_path = dest / "api" / "rest_fastapi" / "openapi.json"
    spec = json.loads(spec_path.read_text())
    spec["info"]["title"] = "drifted"
    spec_path.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n")
    stale = subprocess.run(
        [sys.executable, "api/rest_fastapi/export_openapi.py", "--check"],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert stale.returncode == 1, (
        "a drifted openapi.json passed --check:\n" + stale.stdout + stale.stderr
    )


def test_the_rest_app_still_starts_and_drops_its_routes_when_the_showcase_is_declined(
    tmp_path,
    generate,
):
    """The behavioural half of the dangling-import check, and the stronger one.

    A scan proves no module-level import survives; this proves the app the project
    actually runs still builds, and that what it stopped serving is exactly the
    showcase. Asserting the skeleton routes remain is what stops 'it imports' being
    satisfied by an app that mounts nothing at all."""
    optional_deps.importorskip("fastapi", extra="transport")
    dest = tmp_path / "proj"
    generate(
        dest, project_name="demo_proj", frontend_stack="react-vite", showcase=False
    )

    out = tmp_path / "spec.json"
    r = subprocess.run(
        [sys.executable, "api/rest_fastapi/export_openapi.py", "--out", str(out)],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, (
        "the REST app does not build without the showcase:\n" + r.stdout + r.stderr
    )

    paths = set(json.loads(out.read_text())["paths"])
    assert {"/health", "/things"} <= paths, paths  # the skeleton is intact
    showcase_routes = sorted(p for p in paths if p.startswith("/api/"))
    assert not showcase_routes, (
        "declined the showcase but its routes are still served: %s" % showcase_routes
    )


# Paths every project needs regardless of any answer. A migration that names one of
# these is over-reach: `_migrations` run `rm` in a real project's working tree, so a
# careless entry deletes something the project still depends on. Kept as a static
# assertion because the alternative — generating a project, building the corpus, and
# updating it — costs minutes to prove a property that is decidable from the config.
# The CI adapters are not listed: a ci_pipeline answer retires the one it does not
# choose, and test_each_ci_pipeline_answer_keeps_exactly_its_adapters holds that
# at least one, and exactly the chosen set, survives every answer.
_MUST_SURVIVE_ANY_ANSWER = (
    "wiki/corpus.json",  # read by mcp/, 3 of 4 agents, scripts/query_corpus.py
    "config/project.json",  # the manifest every check reads
    "scripts/check_structure.py",
    "src/backend/example_feature",
    "Makefile",
)


def test_no_retirement_migration_deletes_something_every_project_needs():
    """The over-reach half of the retirement contract.

    `test_every_answer_driven_prune_has_a_retirement_migration` asks whether enough
    is deleted; this asks whether too much is. The showcase migrations were the case
    that made it worth pinning: the showcase READS `wiki/corpus.json`, so sweeping it
    up with the demo looks tidy and silently breaks `mcp/`, three of the four agents
    and `scripts/query_corpus.py`, none of which depend on the showcase at all."""
    cfg, _ = _answer_driven_prunes()
    commands = " ".join(
        _command_text(m["command"] if isinstance(m, dict) else m)
        for m in cfg.get("_migrations", [])
    )
    assert commands, (
        "no _migrations found — re-derive this check rather than passing vacuously"
    )
    doomed = [
        p
        for p in _MUST_SURVIVE_ANY_ANSWER
        if re.search(r"(?<![\w./-])%s(?![\w./-])" % re.escape(p), commands)
    ]
    assert not doomed, (
        "these paths are needed whatever the answers, but a _migrations command "
        "deletes them from a real project's working tree: %s" % doomed
    )


# --- the CI adapters a ci_pipeline answer keeps ----------------------------------


def _ci_adapter_paths():
    """{adapter name: path} from config/project.json ci_pipeline.adapters."""
    return ci_adapters.pipeline(_ROOT)["adapters"]


def _question_defaults(cfg):
    """{question: default} for every copier.yml question, the context an answer
    is judged in when the other answers are left at their defaults."""
    return {
        key: value["default"]
        for key, value in cfg.items()
        if not key.startswith("_") and isinstance(value, dict) and "default" in value
    }


def _names_path(command, path):
    return re.search(r"(?<![\w./-])%s(?![\w./-])" % re.escape(path), command)


def _ci_adapters_kept(cfg, answer):
    """(adapter names `_exclude` lets through under *answer*, adapter names a
    migration whose `when` holds under *answer* names), both rendered with
    jinja2 and the other answers at their defaults, and matched the way copier
    matches `_exclude` (a gitwildmatch PathSpec)."""
    import jinja2
    import pathspec

    context = dict(_question_defaults(cfg), ci_pipeline=answer, _stage="after")
    env = jinja2.Environment()
    excludes = [env.from_string(entry).render(context) for entry in cfg["_exclude"]]
    # The pattern kind copier 9 picks by pathspec version (copier/_main.py).
    major = int(pathspec.__version__.split(".")[0])
    kind = "gitignore" if major >= 1 else "gitwildmatch"
    spec = pathspec.PathSpec.from_lines(kind, [e for e in excludes if e.strip()])
    kept = {
        name for name, path in _ci_adapter_paths().items() if not spec.match_file(path)
    }
    retired = set()
    for m in cfg.get("_migrations", []):
        if not isinstance(m, dict):
            continue
        # Only an argument with a jinja condition is rendered: the others name
        # copier's own variables, which this context does not hold.
        command = " ".join(
            env.from_string(part).render(context) if "{%" in part else part
            for part in _command_parts(m["command"])
        )
        named = {
            n for n, path in _ci_adapter_paths().items() if _names_path(command, path)
        }
        if (
            named
            and env.from_string(str(m.get("when", "True"))).render(context) == "True"
        ):
            retired |= named
    return kept, retired


def test_each_ci_pipeline_answer_keeps_exactly_its_adapters():
    """The invariant that replaced `.github/workflows/ci.yml` in
    _MUST_SURVIVE_ANY_ANSWER: whatever ci_pipeline says, the project keeps at
    least one CI adapter and exactly the chosen set (github: ci.yml; gitlab:
    .gitlab-ci.yml; both: both), and no migration that runs under that answer
    names an adapter it keeps."""
    cfg = yaml.safe_load((_ROOT / "copier.yml").read_text())
    adapters = sorted(_ci_adapter_paths())
    choices = cfg["ci_pipeline"]["choices"]
    assert choices == adapters + ["both"], (
        "copier.yml ci_pipeline choices %s are not config/project.json "
        "ci_pipeline.adapters %s plus 'both'" % (choices, adapters)
    )
    assert cfg["ci_pipeline"]["default"] == "github"
    for answer in choices:
        chosen = set(adapters) if answer == "both" else {answer}
        kept, retired = _ci_adapters_kept(cfg, answer)
        assert kept, "ci_pipeline=%s keeps no CI adapter" % answer
        assert kept == chosen, "ci_pipeline=%s keeps %s, not %s" % (
            answer,
            sorted(kept),
            sorted(chosen),
        )
        assert not retired & chosen, (
            "ci_pipeline=%s runs a migration that removes the chosen adapter %s"
            % (answer, sorted(retired & chosen))
        )
        assert retired == set(adapters) - chosen, (
            "ci_pipeline=%s retires %s on update, not the unchosen %s"
            % (answer, sorted(retired), sorted(set(adapters) - chosen))
        )


def test_the_ci_retirement_names_the_configured_adapters_and_marker():
    """The one migration that retires a CI adapter is keep_edited_retired, and
    its `--retire NAME:PATH` arguments and `--marker` are config/project.json
    `ci_pipeline.adapters` and `ci_pipeline.marker`, so the job judges the file
    the gate judges; its `--answer-key` is the question and its `--answer-all`
    the one choice that is no adapter's name, so it reads the old answer as
    copier asked it. What the job does with them is
    tests/integration/test_edited_retired_files.py and test_copier_update.py."""
    cfg = yaml.safe_load((_ROOT / "copier.yml").read_text())
    config = ci_adapters.pipeline(_ROOT)
    (every,) = set(cfg["ci_pipeline"]["choices"]) - set(config["adapters"])
    found = []
    for m in cfg.get("_migrations", []):
        parts = _command_parts(m["command"] if isinstance(m, dict) else m)
        retire = [
            _JINJA_TAG_ANY.sub("", p)[len("--retire=") :]
            for p in parts
            if p.startswith("--retire=")
        ]
        if retire:
            assert "scripts/jobs/keep_edited_retired.py" in parts, parts
            assert parts[parts.index("--marker") + 1] == config["marker"], parts
            assert parts[parts.index("--answer-key") + 1] == "ci_pipeline", parts
            assert parts[parts.index("--answer-all") + 1] == every, parts
            found.append(dict(r.split(":", 1) for r in retire))
    assert found == [config["adapters"]], found


_JINJA_TAG_ANY = re.compile(r"\{%.*?%\}")
_SHIPPED_WORKFLOWS = ("ci.yml", "pages.yml", "scheduled.yml")
_WORKFLOW_GATES = (
    "tests/integration/test_install_sources_gate.py",
    "tests/integration/test_pip_cache_gate.py",
    "tests/integration/test_toolchain_gate.py",
)


@pytest.mark.parametrize("answer", ["github", "gitlab", "both"])
def test_a_generated_project_ships_the_adapters_its_answer_chose(
    answer, tmp_path, generate
):
    """Generation keeps exactly the chosen adapters, each carrying its marker
    line and running config/project.json ci_pipeline.steps in order."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", ci_pipeline=answer)
    adapters = sorted(_ci_adapter_paths())
    chosen = adapters if answer == "both" else [answer]
    assert sorted(ci_adapters.present(dest)) == chosen
    faults = ci_adapters.parity_faults(dest)
    assert faults == [], "\n".join(faults)
    assert not (dest / ".gitlab-ci.yml.jinja").exists(), (
        "the twin was copied unrendered"
    )


@pytest.mark.parametrize("answer", ["github", "gitlab", "both"])
def test_a_project_ships_github_workflows_only_when_github_runs_them(
    answer, tmp_path, generate
):
    """GitLab reads nothing under .github/, so a GitLab-only project ships no
    workflow at all, and the gates that judge workflows pass there with
    nothing skipped."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="astro", ci_pipeline=answer)
    shipped = {rel for rel in _tree_bytes(dest) if rel.startswith(".github/")}
    if answer != "gitlab":
        assert shipped == {".github/workflows/" + n for n in _SHIPPED_WORKFLOWS}
        return
    assert shipped == set()
    ran = _project_tests(dest, _WORKFLOW_GATES)
    assert ran.returncode == 0, ran.stdout[-4000:] + ran.stderr[-2000:]
    outcomes = _TEST_OUTCOME.findall(ran.stdout)
    assert {f for f, _t, _o in outcomes} == set(_WORKFLOW_GATES), outcomes
    assert {o for _f, _t, o in outcomes} == {"PASSED"}, outcomes


@pytest.mark.parametrize("answer", ["github", "gitlab", "both"])
def test_the_generated_readme_names_no_ci_file_the_answer_pruned(
    answer, tmp_path, generate
):
    """The README sends a reader to the Node version by a source every
    `ci_pipeline` answer ships, and every CI file it names is there."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", ci_pipeline=answer)
    readme = (dest / "README.md").read_text(encoding="utf-8")
    named = [
        span
        for line in readme.splitlines()
        for span in line.split("`")[1::2]
        if span.startswith((".github/", ".gitlab-ci"))
    ]
    missing = [path for path in named if not (dest / path).exists()]
    assert missing == [], missing

    line = [ln for ln in readme.splitlines() if ln.startswith("- Node, at the ")]
    assert len(line) == 1 and "`toolchain.node_major`" in line[0], line
    manifest = json.loads((dest / "config" / "project.json").read_text())
    assert isinstance(manifest["toolchain"]["node_major"], int), manifest["toolchain"]


# --- generation reaches a fixed point (docs/guides/idempotency.md §6) ------------


def _tree_bytes(root):
    """Every path under *root*, relative -> bytes (or the symlink's target).

    Symlinks are read as links, never followed: comparing their TARGETS would
    call two trees identical even if one had turned a link into a regular file.
    """
    out = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in sorted(dirnames + filenames):
            full = Path(dirpath) / name
            rel = full.relative_to(root).as_posix()
            if full.is_symlink():
                out[rel] = b"-> " + os.readlink(full).encode()
            elif full.is_file():
                out[rel] = full.read_bytes()
    return out


def _assert_same_tree(a, b, what):
    left, right = _tree_bytes(a), _tree_bytes(b)
    assert set(left) == set(right), "%s: differing paths %s" % (
        what,
        sorted(set(left) ^ set(right)),
    )
    differing = sorted(k for k in left if left[k] != right[k])
    assert not differing, "%s: differing content in %s" % (what, differing)


@pytest.fixture(scope="module")
def clean_template(tmp_path_factory):
    """Keel as a CLEAN git checkout, which is the condition generation
    determinism is stated under and the one `make new` already enforces
    (`test_make_new_refuses_a_dirty_template`).

    Measured, and the reason this is not just `_ROOT`: copier renders a DIRTY
    template by committing the working tree afresh on each run, so two runs
    record two different `_commit` shas in `.copier-answers.yml` and nothing else
    differs at all. Generating from a clean ref removes the one varying input
    rather than excusing it."""
    work = tmp_path_factory.mktemp("clean_template")
    mp = pytest.MonkeyPatch()
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    try:
        yield hermetic_git.clone_including_worktree(_ROOT, work / "template", work)
    finally:
        mp.undo()


@pytest.mark.parametrize("ci", ["github", "gitlab", "both"])
def test_generating_twice_produces_identical_trees(clean_template, tmp_path, ci):
    """The first guarantee a template owes a project: the same answers give the
    same project, on any day and on any machine. Nothing may reach the output
    that varies between two runs — a timestamp, a uuid, an unsorted iteration.
    Held under each ci_pipeline answer, since each ships a different adapter set.
    """
    first, second = tmp_path / "a", tmp_path / "b"
    epoch, _ = doc_stamps.epoch_after_newest_stamp(clean_template)
    for dest in (first, second):
        # The one input that legitimately varies by day is pinned, as a
        # reproducible build pins it: the stamp `_tasks` writes.
        with plumbum.local.env(SOURCE_DATE_EPOCH=str(epoch)):
            copier.run_copy(
                str(clean_template),
                str(dest),
                data={
                    "project_name": "demo_proj",
                    "frontend_stack": "none",
                    "ci_pipeline": ci,
                },
                defaults=True,
                vcs_ref="HEAD",
                unsafe=True,
                quiet=True,
            )
    _assert_same_tree(first, second, "two generations with the same answers")


@pytest.mark.parametrize("ci", ["github", "gitlab", "both"])
def test_regenerating_over_an_existing_project_writes_nothing(
    clean_template, tmp_path, ci
):
    """`copier copy` run again over a project it already produced is a no-op, so
    re-running the generator is never a way to lose work. Asserted on the bytes
    rather than on copier's own `identical` report, which is a claim about what it
    decided to do and not about what is on disk."""
    dest = tmp_path / "proj"
    epoch, _ = doc_stamps.epoch_after_newest_stamp(clean_template)

    def copy(**extra):
        with plumbum.local.env(SOURCE_DATE_EPOCH=str(epoch)):
            copier.run_copy(
                str(clean_template),
                str(dest),
                data={
                    "project_name": "demo_proj",
                    "frontend_stack": "none",
                    "ci_pipeline": ci,
                },
                defaults=True,
                vcs_ref="HEAD",
                unsafe=True,
                quiet=True,
                **extra,
            )

    copy()
    before = _tree_bytes(dest)
    copy(overwrite=True)
    assert _tree_bytes(dest) == before, "a second copy over the same project wrote"


# --- freshness: a generated project's documents are true on arrival -------------


def test_a_generated_project_has_no_stale_docs_after_its_first_commit(
    clean_template, tmp_path
):
    """The defect, as a project meets it: generate, `git init`, commit, and the
    project's own freshness gate (tests/integration/test_doc_freshness.py) must
    already be green. Before copier.yml's `_tasks` it was red on every governed
    document, because each carried the day keel last touched it while its first
    commit was the day of generation. The date is pinned past every stamp the
    template carries, and the commit is made on that same day, so the assertion
    is exact: every governed document carries the generation day."""
    epoch, day = doc_stamps.epoch_after_newest_stamp(clean_template)
    project = tmp_path / "proj"
    with plumbum.local.env(SOURCE_DATE_EPOCH=str(epoch)):
        copier.run_copy(
            str(clean_template),
            str(project),
            data={"project_name": "demo_proj", "frontend_stack": "none"},
            defaults=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
    env = _hermetic_git_env(tmp_path)
    env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = "@%d +0000" % epoch
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        r = subprocess.run(
            ["git"] + argv, cwd=str(project), env=env, capture_output=True, text=True
        )
        assert r.returncode == 0, r.stderr
    records = review_docs.collect(str(project))
    assert records, "no governed documents were collected -- this proves nothing"
    assert review_docs.stale_findings(records, day.isoformat()) == []
    assert sorted({updated for _, updated, _, _ in records}) == [day.isoformat()]


def test_generating_into_a_repository_with_history_is_fresh_after_its_commit(
    clean_template, tmp_path
):
    """`copier copy` into a directory that is already a git repository with
    commits (`git init && git commit` first, or a monorepo subdirectory) — the
    shape keel's own README does not forbid. The copy task used to be a no-op
    there, so the project's first commit had 105 of 113 governed documents
    stale (measured). Every arriving document is untracked, so the task stamps
    it; the repository's own file is left alone."""
    epoch, day = doc_stamps.epoch_after_newest_stamp(clean_template)
    project = tmp_path / "proj"
    project.mkdir()
    env = _hermetic_git_env(tmp_path)
    env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = "@%d +0000" % epoch

    def git(*argv):
        r = subprocess.run(
            ["git"] + list(argv),
            cwd=str(project),
            env=env,
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, r.stderr

    (project / "NOTES.txt").write_text("history before keel\n", encoding="utf-8")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "chore: create history")
    with plumbum.local.env(SOURCE_DATE_EPOCH=str(epoch)):
        copier.run_copy(
            str(clean_template),
            str(project),
            data={"project_name": "demo_proj", "frontend_stack": "none"},
            defaults=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
    git("add", "-A")
    git("commit", "-qm", "chore: generate project")
    records = review_docs.collect(str(project))
    assert records, "no governed documents were collected -- this proves nothing"
    assert review_docs.stale_findings(records, day.isoformat()) == []
    assert (project / "NOTES.txt").read_text(encoding="utf-8") == (
        "history before keel\n"
    )


def test_copy_without_trust_is_refused_naming_tasks(tmp_path):
    """The cost of the stamp, pinned so the docs cannot drift from it: copier
    classes a template with `_tasks` as unsafe and refuses `copy` without trust,
    naming the feature. Every documented copy command carries `--trust`
    (test_copier_generator_contract.py holds them to it)."""
    with pytest.raises(copier.errors.UnsafeTemplateError) as refusal:
        copier.run_copy(
            str(_ROOT),
            str(tmp_path / "proj"),
            data={"project_name": "demo_proj", "frontend_stack": "none"},
            defaults=True,
            vcs_ref="HEAD",
            unsafe=False,
            quiet=True,
        )
    assert "tasks" in str(refusal.value)
    assert not (tmp_path / "proj").exists(), "the refused copy still wrote"


# --- make targets declare their effect, downstream -------------------------------


def _gate_runner(project, *args):
    """The generated project's OWN gate runner, as an agent invokes it."""
    return subprocess.run(
        [sys.executable, "scripts/run_make_target.py", "--json"]
        + ["--make-arg", "PY=" + sys.executable]
        + list(args),
        cwd=str(project),
        capture_output=True,
        text=True,
    )


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize("stack", ["react-vite", "astro"])
def test_a_generated_project_gates_only_on_targets_that_leave_its_tree_alone(
    stack, tmp_path, generate
):
    """Slice CMP-1.S3 held downstream: the project ships keel's policy, its own gate
    reads its labels, its runner refuses a [tree] target and proves a [local] one
    read-only. `site-static` writes the showcase snapshot into the shipped
    frontend's `public/`; before .gitignore covered every stack, it dirtied a
    react-vite project's tree while labelled [local]."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack=stack)
    keel = json.loads((_ROOT / "config" / "project.json").read_text())
    shipped = json.loads((dest / "config" / "project.json").read_text())
    assert shipped["make_targets"] == keel["make_targets"]
    r = _structure_gate(dest)
    assert r.returncode == 0, r.stdout + r.stderr

    env = _hermetic_git_env(tmp_path)
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        g = subprocess.run(
            ["git"] + argv, cwd=str(dest), env=env, capture_output=True, text=True
        )
        assert g.returncode == 0, g.stderr

    refused = _gate_runner(dest, "fmt")
    assert refused.returncode == 2, refused.stdout + refused.stderr
    assert "[tree]" in json.loads(refused.stdout)["refused"]

    for target in ("check", "site-static"):
        ran = _gate_runner(dest, target)
        res = json.loads(ran.stdout)
        assert ran.returncode == 0, (target, res)
        assert res["changed"] == [] and res["effects"] == ["local"], (target, res)

    listed = subprocess.run(
        ["make", "-s", "help", "EFFECT=tree", "PY=" + sys.executable],
        cwd=str(dest),
        capture_output=True,
        text=True,
    )
    assert listed.returncode == 0, listed.stderr
    # The target column, not the whole text: a [tree] target's help may name a
    # [local] one ("the fix check-docs names").
    listed_targets = {
        line.split()[0] for line in listed.stdout.splitlines() if line.startswith("  ")
    }
    assert "fmt" in listed_targets and "check-docs" not in listed_targets, listed.stdout


# --- the frontend suites, downstream -------------------------------------------

# The project's own contract tests for the frontend suites (tests/integration/
# test_gate_scope.py): run in the generated tree, so the project judges itself.
_FE_SUITE_CONTRACT = (
    "tests/integration/test_gate_scope.py::test_every_frontend_app_wires_both_suites",
    "tests/integration/test_gate_scope.py::test_verify_reaches_the_frontend_suites",
)


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize("stack", ["astro", "react-vite", "none"])
def test_generated_frontend_carries_its_suites(stack, tmp_path, generate):
    """CMP-4.S5 held downstream, statically (npm never runs here). A project
    with a frontend gets keel's `layers.frontend.journey` keys, and its own
    contract tests pass over its one app: both npm scripts, both runner configs,
    a unit file and a journey, the journey reading every key, the browser runner
    pinned, and `make verify` reaching the suites. Its fresh tree has no
    node_modules, so `make test-fe` refuses with make's exit 2, naming the app
    and `make fe-install`, its README Quickstart runs `make setup` before
    `make verify`, and that setup is handed the one app. A project without one gets no
    frontend keys, its wiring test skips with a reason rather than passing over
    zero apps, `make test-fe` exits 0 and says nothing, and its Quickstart names
    neither target."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack=stack)
    keel = json.loads((_ROOT / "config" / "project.json").read_text())
    shipped = json.loads((dest / "config" / "project.json").read_text())
    ran = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider"]
        + list(_FE_SUITE_CONTRACT),
        cwd=str(dest),
        env=dict(os.environ, PYTHONPATH="src:tests:."),
        capture_output=True,
        text=True,
    )
    assert ran.returncode == 0, ran.stdout[-3000:] + ran.stderr[-2000:]
    suites = _make_in(dest, "test-fe")
    quickstart = _readme_quickstart(dest)
    if stack == "none":
        assert suites.returncode == 0, suites.stdout + suites.stderr
        assert "frontend" not in shipped["layers"], shipped["layers"]
        assert not (dest / "src" / "frontend").exists()
        assert "1 passed, 1 skipped" in ran.stdout, ran.stdout
        assert "backend-only project" in ran.stdout, ran.stdout
        assert suites.stdout.strip() == "", suites.stdout
        assert "fe-install" not in quickstart and "fe-browsers" not in quickstart
        _assert_in_order(quickstart, _QUICKSTART)
        assert _setup_command(dest).endswith("scripts/setup_machine.py")
        return
    assert (
        shipped["layers"]["frontend"]["journey"]
        == keel["layers"]["frontend"]["journey"]
    ), shipped["layers"]["frontend"]
    assert "2 passed" in ran.stdout, ran.stdout
    # No node_modules in a fresh project (nor npm, on some hosts): the first
    # suite refuses before any runs, naming the one app and the fix.
    app = "src/frontend/%s/" % stack
    assert suites.returncode == 2 and "Error 2" in suites.stderr, (
        suites.stdout + suites.stderr
    )
    assert "test-fe-unit: " in suites.stderr and app in suites.stderr, suites.stderr
    assert "make fe-install" in suites.stderr, suites.stderr
    _assert_in_order(quickstart, _QUICKSTART)
    assert _setup_command(dest).endswith("scripts/setup_machine.py " + app)
    # The steps by hand stay findable, in the order setup takes them.
    guide = (dest / "docs/guides/generate-and-upgrade.md").read_text("utf-8")
    _assert_in_order(
        guide[guide.index("\n## Set up a machine by hand\n") :],
        (
            "-m venv .venv",
            "pip install -e",
            "pre-commit install",
            "make secrets-install",
            "make fe-install",
            "make fe-browsers",
        ),
    )


# The project is committed before setup, because the hooks and the history scan
# need a repository and a commit, and setup never commits for the user.
_QUICKSTART = ("git commit", "make setup", "make verify")


def _setup_command(project):
    """The command `make setup` would run in *project*."""
    planned = subprocess.run(
        ["make", "--no-print-directory", "-n", "PY=python3", "setup"],
        cwd=str(project),
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert planned.returncode == 0, planned.stderr
    return planned.stdout.strip()


# What npm 11 writes for a clean audit of a non-empty tree: the script refuses
# counts that disagree with the entries and a report that audited no dependency
# while package.json declares some.
_CLEAN_AUDIT = json.dumps(
    {
        "auditReportVersion": 2,
        "vulnerabilities": {},
        "metadata": {
            "vulnerabilities": {
                "info": 0,
                "low": 0,
                "moderate": 0,
                "high": 0,
                "critical": 0,
                "total": 0,
            },
            "dependencies": {
                "prod": 40,
                "dev": 60,
                "optional": 0,
                "peer": 0,
                "peerOptional": 0,
                "total": 100,
            },
        },
    }
)


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize("stack", ["astro", "react-vite", "none"])
def test_generated_project_judges_its_accepted_risks(stack, tmp_path, generate):
    """KEEL-RISK-1 held downstream, with no npm and no network. `make fe-audit`
    hands the script every app the Makefile's FE_APPS finds. An astro project
    ships keel's accepted postcss-selector-parser row, so a clean saved report
    fails it as stale, naming the advisory, whatever the date; a react-vite
    project ships no row and passes a clean report; a project with no frontend
    audits nothing and says so."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack=stack)
    shipped = json.loads((dest / "config" / "project.json").read_text())
    accepted = shipped["dependency_audit"]["accepted"]
    planned = subprocess.run(
        ["make", "--no-print-directory", "-n", "PY=python3", "fe-audit"],
        cwd=str(dest),
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert planned.returncode == 0, planned.stderr
    apps = planned.stdout.strip().splitlines()[-1].split()[2:]
    assert planned.stdout.strip().splitlines()[-1].split()[:2] == [
        "python3",
        "scripts/audit_dependencies.py",
    ]
    argv = [sys.executable, "scripts/audit_dependencies.py", *apps]
    for app in apps:
        saved = tmp_path / ("%s.json" % Path(app).name)
        saved.write_text(_CLEAN_AUDIT)
        argv += ["--report", "%s=%s" % (Path(app).name, saved)]
    ran = subprocess.run(
        argv,
        cwd=str(dest),
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if stack == "none":
        assert apps == [] and accepted == {}, (apps, accepted)
        assert ran.returncode == 0, ran.stderr
        assert "no frontend app to audit and no accepted row" in ran.stdout
    elif stack == "react-vite":
        assert apps == ["src/frontend/react-vite/"] and accepted == {}, (apps, accepted)
        assert ran.returncode == 0, ran.stderr
        assert "1 app(s) judged" in ran.stdout
    else:
        assert apps == ["src/frontend/astro/"], apps
        assert sorted(accepted) == ["astro"], accepted
        assert ran.returncode == 1, ran.stdout + ran.stderr
        for advisory, row in accepted["astro"].items():
            assert "%s %s is stale" % (advisory, row["package"]) in ran.stderr


def _assert_in_order(text, steps):
    order = [text.find(step) for step in steps]
    assert -1 not in order and order == sorted(order), (steps, order, text)


def _readme_quickstart(project):
    """The first fenced block under the README's `## Quickstart` heading."""
    text = (project / "README.md").read_text("utf-8")
    at = text.index("\n## Quickstart\n")
    opened = text.index("```", at)
    return text[opened : text.index("```", opened + 3)]


# --- the gate's evidence record, downstream ------------------------------------


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_a_generated_project_ships_the_gate_evidence_writer(tmp_path, generate):
    """Slice CMP-4.S4 held downstream: a generated project gets the writer, the
    stdlib siblings it imports, its schema, the `evidence` block and the ignore
    line, and its own `verify` recipe runs the driver. The project's own `unit`
    goal runs one canonical-render test twice through the driver, exits 0,
    writes byte-identical records naming HEAD, and leaves what git lists alone.
    One real pytest case supplies the JUnit counts the writer requires; the
    full suite adds minutes and nothing the record's derivation depends on."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    keel = json.loads((_ROOT / "config" / "project.json").read_text())
    shipped = json.loads((dest / "config" / "project.json").read_text())
    assert shipped["evidence"] == keel["evidence"], shipped.get("evidence")
    evidence = shipped["evidence"]
    for rel in ("scripts/gate_evidence.py", "scripts/git_tree.py", evidence["schema"]):
        assert (dest / rel).is_file(), rel
    makefile = (dest / "Makefile").read_text()
    assert "scripts/gate_evidence.py --gate $@ -- $(MAKE)" in makefile

    env = _hermetic_git_env(tmp_path)
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        g = subprocess.run(
            ["git"] + argv, cwd=str(dest), env=env, capture_output=True, text=True
        )
        assert g.returncode == 0, g.stderr
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(dest),
        env=env,
        capture_output=True,
        text=True,
    ).stdout.strip()
    # PY reaches each goal as a gate variable (config/project.json
    # make_targets.gate_vars), the way a caller's environment sets it.
    run_env = _on_arrival(dict(env, PY=sys.executable))
    for key in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES"):
        run_env.pop(key, None)
    # Forward pytest's selection as a make variable: the child allowlist does
    # not copy PYTEST_ADDOPTS from the driver's environment. Make splits words
    # on spaces, so the backslash keeps the selector and --junitxml in one value.
    # This shipped case must stay in the unit goal's selection; renaming it
    # makes pytest select nothing and exit loudly.
    # The JUnit path mirrors the writer's layout so a layout change fails
    # loudly with a missing report rather than silently losing the counts.
    run_env["MAKEFLAGS"] = (
        " -- PYTEST_ADDOPTS="
        r"tests/unit/scripts/test_gate_evidence.py::test_render_is_canonical\ "
        "--junitxml=" + evidence["dir"] + "/junit/unit.xml"
    )
    record = dest / evidence["dir"] / "verify.json"
    seen = []
    for _ in range(2):
        ran = subprocess.run(
            [sys.executable, "scripts/gate_evidence.py", "--gate", "verify", "--"]
            + ["make", "unit"],
            cwd=str(dest),
            env=run_env,
            capture_output=True,
            text=True,
            timeout=900,
        )
        assert ran.returncode == 0, ran.stdout[-3000:] + ran.stderr[-3000:]
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(dest),
            env=env,
            capture_output=True,
            text=True,
        )
        assert status.stdout == "", status.stdout
        seen.append(record.read_bytes())
    assert seen[0] and seen[0] == seen[1]
    rec = json.loads(seen[0].decode("utf-8"))
    assert rec["result"] == "pass" and rec["source"]["commit"] == head, rec
    assert rec["source"]["dirty"] is False, rec
    assert rec["tests"]["passed"] == 1, rec
    assert rec["tests"]["failed"] == 0 and rec["tests"]["errors"] == 0, rec
    jsonschema = optional_deps.importorskip("jsonschema", extra="dev")
    schema = json.loads((dest / evidence["schema"]).read_text())
    jsonschema.Draft202012Validator(schema).validate(rec)


_ROGUE_HEADER = (
    '"""\ntitle: Rogue spawn probe\nkind: demo\nlayer: n/a\n'
    'summary: Starts a child process, the way a project module would.\n"""\n\n'
)


def test_a_generated_project_starts_children_only_through_the_allowlist(
    tmp_path, generate
):
    """check_X and the allowlist hold DOWNSTREAM, through the project's own gate
    and its own helper.

    The project ships keel's `child_env` and `models.credential_env`, is green
    on arrival, goes red on a bare `subprocess.run` and green again once the
    spawn passes `env=build_child_env()`. Its helper leaves a planted secret out
    and passes the adapter's declared credential, and a name added to the
    project's `models.credential_env` reaches the child with no code change.
    The probe lives in `demo/`, a code root with no roster, so check_S cannot
    be what reds it."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")
    keel = json.loads((_ROOT / "config" / "project.json").read_text())
    manifest = dest / "config" / "project.json"
    shipped = json.loads(manifest.read_text())
    assert shipped["child_env"] == keel["child_env"]
    assert shipped["models"]["credential_env"] == keel["models"]["credential_env"]
    r = _structure_gate(dest)
    assert r.returncode == 0, "a fresh project is not green:\n" + r.stdout + r.stderr

    rogue = dest / "demo" / "rogue_spawn.py"
    rogue.write_text(
        _ROGUE_HEADER + "import subprocess\n\n\n"
        "def main():\n    return subprocess.run(['true']).returncode\n",
        encoding="utf-8",
    )
    r = _structure_gate(dest)
    assert r.returncode != 0, "a bare subprocess.run left the gate green:\n" + r.stdout
    hits = [
        ln
        for ln in r.stdout.splitlines()
        if ln.startswith("ERROR demo/rogue_spawn.py:")
    ]
    assert hits and all("env=" in ln for ln in hits), r.stdout

    rogue.write_text(
        _ROGUE_HEADER + "import subprocess\n\n"
        "from scripts.child_env import build_child_env\n\n\n"
        "def main():\n"
        "    return subprocess.run(['true'], env=build_child_env()).returncode\n",
        encoding="utf-8",
    )
    r = _structure_gate(dest)
    assert r.returncode == 0, "the allowlisted spawn is not green:\n" + r.stdout

    probe = [
        sys.executable,
        "-c",
        "import json,sys; sys.path.insert(0, 'scripts'); import child_env; "
        "print(json.dumps(child_env.build_child_env("
        "credentials_for='claude-code-headless')))",
    ]
    env = dict(
        os.environ,
        KEEL_PLANTED_SECRET="planted",
        ANTHROPIC_API_KEY="key",
        CLOUD_PROVIDER_REGION="region",
    )
    got = subprocess.run(
        probe, cwd=str(dest), env=env, capture_output=True, text=True, check=True
    )
    child = json.loads(got.stdout)
    assert child.get("ANTHROPIC_API_KEY") == "key", child
    assert "KEEL_PLANTED_SECRET" not in child and "CLOUD_PROVIDER_REGION" not in child

    shipped["models"]["credential_env"]["claude-code-headless"].append(
        "CLOUD_PROVIDER_REGION"
    )
    manifest.write_text(json.dumps(shipped, indent=2) + "\n")
    got = subprocess.run(
        probe, cwd=str(dest), env=env, capture_output=True, text=True, check=True
    )
    child = json.loads(got.stdout)
    assert child.get("CLOUD_PROVIDER_REGION") == "region", child
    assert "KEEL_PLANTED_SECRET" not in child, child
    r = _structure_gate(dest)
    assert r.returncode == 0, "a declared credential name reds the gate:\n" + r.stdout


def test_a_generated_projects_children_never_follow_the_hooks_repository(
    tmp_path, generate
):
    """The repository-context rule holds DOWNSTREAM, through the project's own
    doers and its own gate.

    A hook git starts in the project gets GIT_DIR/GIT_INDEX_FILE (and GIT_PREFIX)
    naming the project's repository; this is the linked-worktree / `commit -a`
    shape measured on git 2.43.5. The project's freshness judge, asked about
    ANOTHER repository from inside that hook, judges the other repository and
    leaves the project's index alone. Before slice CMP-2.S1 it judged 0 documents
    and exited 0 (measured). The project's helper returns its own repository
    only on `repo_context=True`, and its structure gate refuses GIT_DIR in
    child_env.names with the fix, then passes once it is removed."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")
    env = _hermetic_git_env(tmp_path)
    for argv in (
        ["init", "-q", "-b", "main"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        r = subprocess.run(["git"] + argv, cwd=str(dest), env=env, capture_output=True)
        assert r.returncode == 0, r.stderr

    other = tmp_path / "other"
    (other / "docs").mkdir(parents=True)
    (other / "docs" / "x.md").write_text(
        "---\ntitle: x\nupdated: 2020-01-01\n---\n\n# x\n", encoding="utf-8"
    )
    dated = dict(env, GIT_COMMITTER_DATE="@1790000000", GIT_AUTHOR_DATE="@1790000000")
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: create other project"],
    ):
        r = subprocess.run(
            ["git"] + argv, cwd=str(other), env=dated, capture_output=True
        )
        assert r.returncode == 0, r.stderr

    hook_env = dict(
        env,
        GIT_DIR=str(dest / ".git"),
        GIT_INDEX_FILE=str(dest / ".git" / "index"),
        GIT_PREFIX="",
    )
    index = dest / ".git" / "index"
    before = index.read_bytes(), index.stat().st_mtime_ns

    judged = subprocess.run(
        [sys.executable, "scripts/jobs/review_docs.py", "--root", str(other)]
        + ["--strict", "--today", "2026-10-06"],
        cwd=str(dest),
        env=hook_env,
        capture_output=True,
        text=True,
    )
    assert judged.returncode == 1, judged.stdout + judged.stderr
    assert "STALE docs/x.md" in judged.stdout, judged.stdout

    seen = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, 'scripts'); "
            "sys.path.insert(0, 'scripts/jobs'); import review_docs; "
            "print(review_docs.git_output(sys.argv[1], 'rev-parse', '--absolute-git-dir'))",
            str(other),
        ],
        cwd=str(dest),
        env=hook_env,
        capture_output=True,
        text=True,
    )
    assert seen.returncode == 0, seen.stderr
    assert Path(seen.stdout.strip()).resolve() == (other / ".git").resolve(), (
        seen.stdout
    )
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before

    helper = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, sys; sys.path.insert(0, 'scripts'); import child_env; "
            "print(json.dumps([child_env.build_child_env().get('GIT_DIR'), "
            "child_env.build_child_env(repo_context=True).get('GIT_DIR')]))",
        ],
        cwd=str(dest),
        env=hook_env,
        capture_output=True,
        text=True,
    )
    assert helper.returncode == 0, helper.stderr
    assert json.loads(helper.stdout) == [None, str(dest / ".git")], helper.stdout

    manifest = dest / "config" / "project.json"
    shipped = manifest.read_text(encoding="utf-8")
    edited = json.loads(shipped)
    edited["child_env"]["names"].append("GIT_DIR")
    manifest.write_text(json.dumps(edited, indent=2) + "\n", encoding="utf-8")
    r = _structure_gate(dest)
    assert r.returncode != 0, "GIT_DIR in child_env.names left the gate green"
    assert 'child_env.names lists "GIT_DIR"' in r.stdout, r.stdout
    assert "build_child_env(repo_context=True)" in r.stdout, r.stdout
    manifest.write_text(shipped, encoding="utf-8")
    r = _structure_gate(dest)
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_generated_projects_children_never_receive_a_credentialed_proxy(
    tmp_path, generate
):
    """The value rule holds DOWNSTREAM, through the project's own doer, gate and
    helper.

    With a proxy URL carrying a password in HTTPS_PROXY, the project's freshness
    judge (which starts git through build_child_env) refuses by name and prints
    the password nowhere. Its structure gate starts git too, so it refuses the
    tracked Ruff sources it could not list, as one error naming the variable. Once the project's own config opts
    HTTPS_PROXY in with a reason, the judge behaves as without a proxy and the
    helper hands a child the value; a stale opt-in reds the gate."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none")
    env = _hermetic_git_env(tmp_path)
    for argv in (
        ["init", "-q", "-b", "main"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        r = subprocess.run(["git"] + argv, cwd=str(dest), env=env, capture_output=True)
        assert r.returncode == 0, r.stderr

    other = tmp_path / "other"
    (other / "docs").mkdir(parents=True)
    (other / "docs" / "x.md").write_text(
        "---\ntitle: x\nupdated: 2020-01-01\n---\n\n# x\n", encoding="utf-8"
    )
    dated = dict(env, GIT_COMMITTER_DATE="@1790000000", GIT_AUTHOR_DATE="@1790000000")
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: create other project"],
    ):
        r = subprocess.run(
            ["git"] + argv, cwd=str(other), env=dated, capture_output=True
        )
        assert r.returncode == 0, r.stderr

    manifest = dest / "config" / "project.json"
    shipped = manifest.read_text(encoding="utf-8")
    assert json.loads(shipped)["child_env"]["credentialed_values"] == {}
    proxy = "http://u:secret@127.0.0.1:9"
    proxied = dict(env, HTTPS_PROXY=proxy)
    judge = [sys.executable, "scripts/jobs/review_docs.py", "--root", str(other)]
    judge += ["--strict", "--today", "2026-10-06"]

    def judged(environ):
        return subprocess.run(
            judge, cwd=str(dest), env=environ, capture_output=True, text=True
        )

    plain = judged(env)
    assert plain.returncode == 1 and "STALE docs/x.md" in plain.stdout, (
        plain.stdout + plain.stderr
    )
    refused = judged(proxied)
    out = refused.stdout + refused.stderr
    assert refused.returncode != 0, out
    assert "HTTPS_PROXY" in out and "child_env.credentialed_values" in out, out
    assert "secret" not in out, "the refusal printed the proxy's password"
    # A password urllib's proxy parser reads past a `#` is refused the same way,
    # and a glibc locale list with an @modifier is no credential at all.
    hashed = judged(dict(env, HTTPS_PROXY="http://u:pw#QZ7x@127.0.0.1:9"))
    out = hashed.stdout + hashed.stderr
    assert hashed.returncode != 0 and "HTTPS_PROXY" in out, out
    assert "QZ7x" not in out, "the refusal printed the proxy's password"
    localed = judged(dict(env, LANGUAGE="sr_RS:sr@latin"))
    assert (localed.returncode, localed.stdout) == (plain.returncode, plain.stdout), (
        localed.stdout + localed.stderr
    )
    r = subprocess.run(
        [sys.executable, "scripts/check_structure.py"],
        cwd=str(dest),
        env=proxied,
        capture_output=True,
        text=True,
    )
    out = r.stdout + r.stderr
    assert r.returncode == 1, "the gate judged sources it could not list:\n" + out
    assert [line for line in r.stdout.splitlines() if line.startswith("ERROR")] == [
        line for line in out.splitlines() if "check_M:" in line
    ], out
    for level, check, label in (
        ("WARN", "check_H", "tests.cache_dir"),
        ("ERROR", "check_M", "Ruff"),
    ):
        lines = [line for line in out.splitlines() if check + ":" in line]
        assert len(lines) == 1, out
        assert lines[0].startswith(level), lines
        assert label in lines[0] and "unverified" in lines[0], lines
        assert "HTTPS_PROXY" in lines[0], lines
    assert "secret@" not in out, "the gate printed the proxy's credential"

    edited = json.loads(shipped)
    edited["child_env"]["credentialed_values"] = {
        "HTTPS_PROXY": "the site proxy authenticates every request"
    }
    manifest.write_text(json.dumps(edited, indent=2) + "\n", encoding="utf-8")
    for environ in (env, proxied):
        r = subprocess.run(
            [sys.executable, "scripts/check_structure.py"],
            cwd=str(dest),
            env=environ,
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, "a reasoned opt-in reds the gate:\n" + r.stdout
    opted = judged(proxied)
    assert (opted.returncode, opted.stdout) == (plain.returncode, plain.stdout), (
        opted.stdout + opted.stderr
    )
    helper = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, 'scripts'); import child_env; "
            "print(child_env.build_child_env().get('HTTPS_PROXY'))",
        ],
        cwd=str(dest),
        env=proxied,
        capture_output=True,
        text=True,
    )
    assert helper.returncode == 0, helper.stderr
    assert helper.stdout.strip() == proxy

    edited["child_env"]["credentialed_values"] = {"NOT_COPIED": "r"}
    manifest.write_text(json.dumps(edited, indent=2) + "\n", encoding="utf-8")
    r = _structure_gate(dest)
    assert r.returncode != 0, "a stale opt-in left the gate green"
    assert "drop the stale entry" in r.stdout, r.stdout
    manifest.write_text(shipped, encoding="utf-8")
    r = _structure_gate(dest)
    assert r.returncode == 0, r.stdout + r.stderr


_DOC_DRIFT = (
    "tests/integration/test_doc_drift.py",
    "tests/integration/test_reference_drift.py",
)
# The same reason every template-only test states, the drift files' included.
_TEMPLATE_ONLY_REASON = pytestmark[1].kwargs["reason"]
_SKIPPED = re.compile(r"\b(\d+) skipped\b")
_COLLECTED = re.compile(r"\b(\d+) tests? collected\b")


def _doc_drift_in(project, *flags):
    """Run the generated project's own doc-drift tests, from its root, in an
    allowlisted environment; return the CompletedProcess."""
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            *flags,
            *_DOC_DRIFT,
        ],
        cwd=str(project),
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=600,
    )


@pytest.mark.parametrize(
    "answers",
    [
        pytest.param({}, id="defaults"),
        pytest.param(
            {"frontend_stack": "none", "showcase": False}, id="no-frontend-no-showcase"
        ),
        pytest.param(
            {
                "frontend_stack": "astro",
                "transports": ["grpc", "edge_nginx"],
                "profiles": ["ai", "cuda", "langgraph"],
            },
            id="every-add-on",
        ),
    ],
)
def test_the_doc_drift_tests_run_and_judge_a_generated_project(
    tmp_path, answers, generate
):
    """The doc-drift gate ships, runs, and still bites in a generated project.

    Every collected test either passes or skips, and every skip is a
    template-only test naming why; a project's own drift then reds the run,
    in its prose, its settings reference and its feature catalogue alike. The
    expected counts come from the project's own collection, not from here."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", **answers)

    collected = _doc_drift_in(dest, "--collect-only")
    assert collected.returncode == 0, collected.stdout + collected.stderr
    hit = _COLLECTED.search(collected.stdout)
    assert hit, collected.stdout
    total = int(hit.group(1))

    run = _doc_drift_in(dest, "-rs")
    out = run.stdout + run.stderr
    assert run.returncode == 0, out[-4000:]
    passed = (
        int(_PASSED.search(run.stdout).group(1)) if _PASSED.search(run.stdout) else 0
    )
    skipped = (
        int(_SKIPPED.search(run.stdout).group(1)) if _SKIPPED.search(run.stdout) else 0
    )
    assert passed >= 1, (
        "the doc-drift run passed zero tests in a generated project:\n" + out
    )
    assert skipped >= 1, (
        "no template-only test skipped in a generated project, so the copier.yml "
        "tests no longer tell a project from the template:\n" + out
    )
    assert passed + skipped == total, (passed, skipped, total, out)
    skip_lines = [ln for ln in run.stdout.splitlines() if ln.startswith("SKIPPED")]
    assert skip_lines, out
    assert all(_TEMPLATE_ONLY_REASON in ln for ln in skip_lines), skip_lines

    contributing = dest / "CONTRIBUTING.md"
    contributing.write_text(
        contributing.read_text(encoding="utf-8") + "\nThis change finishes CMP-1.S1.\n",
        encoding="utf-8",
    )
    red = _doc_drift_in(dest)
    assert red.returncode == 1, red.stdout[-4000:] + red.stderr
    assert "CONTRIBUTING.md" in red.stdout, red.stdout[-4000:]

    contributing.write_text(
        contributing.read_text(encoding="utf-8").replace(
            "\nThis change finishes CMP-1.S1.\n", ""
        ),
        encoding="utf-8",
    )
    settings = dest / "docs" / "reference" / "settings.md"
    text = settings.read_text(encoding="utf-8")
    kept = [
        ln for ln in text.splitlines(keepends=True) if not ln.startswith("| `PY` |")
    ]
    assert len(kept) == len(text.splitlines(keepends=True)) - 1, "no `PY` row to drop"
    settings.write_text("".join(kept), encoding="utf-8")
    drifted = _doc_drift_in(dest)
    assert drifted.returncode == 1, drifted.stdout[-4000:] + drifted.stderr
    assert "settings.md" in drifted.stdout, drifted.stdout[-4000:]
    assert "CONTRIBUTING.md" not in drifted.stdout, drifted.stdout[-4000:]

    settings.write_text(text, encoding="utf-8")
    policy = json.loads((dest / "config" / "project.json").read_text(encoding="utf-8"))
    features = dest / policy["doc_drift"]["features_reference"]
    rows = features.read_text(encoding="utf-8")
    gate_row = "| `make %s` " % policy["doc_drift"]["gate_target"]
    kept = [ln for ln in rows.splitlines(keepends=True) if not ln.startswith(gate_row)]
    assert len(kept) == len(rows.splitlines(keepends=True)) - 1, (
        "no %r row to drop" % gate_row
    )
    features.write_text("".join(kept), encoding="utf-8")
    unlisted = _doc_drift_in(dest)
    assert unlisted.returncode == 1, unlisted.stdout[-4000:] + unlisted.stderr
    assert features.name in unlisted.stdout, unlisted.stdout[-4000:]
    # A finding line opens with its document's path and a colon; the bare name
    # also appears in pytest's printout of any row that links the reference.
    settings_finding = policy["doc_drift"]["settings_reference"] + ":"
    assert settings_finding not in unlisted.stdout, unlisted.stdout[-4000:]


@pytest.mark.parametrize("stack", ["react-vite", "astro", "none"])
def test_the_generated_readme_names_no_keel_only_command_and_the_chosen_dev_server(
    tmp_path, stack, generate
):
    """A generated README offers only what the project can run.

    `make new` needs a template checkout, so the project's README never names
    it; the showcase's `run-web` line describes the stack that shipped, names
    Astro and its port only for astro, and is absent with no frontend."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack=stack, showcase=True)
    readme = (dest / "README.md").read_text(encoding="utf-8")

    assert "make new" not in readme, "the generated README offers keel's `make new`"
    run_web = [ln for ln in readme.splitlines() if ln.startswith("make run-web")]
    is_astro = stack == "astro"
    assert ("Astro" in readme) is is_astro, readme
    assert (":4321" in readme) is is_astro, readme
    # Its PUBLIC_API_BASE flow calls the API from that dev server's origin.
    config = json.loads((dest / "config" / "project.json").read_text("utf-8"))
    origins = config["transports"]["rest"]["cors_origins"]
    assert ("http://localhost:4321" in origins) is is_astro, origins
    assert bool(origins) is is_astro, origins
    if stack == "none":
        assert not run_web, run_web
    else:
        assert len(run_web) == 1, run_web


_E2E_GATE = ("tests/integration/test_e2e_coverage.py", "tests/e2e")
# The transport answer whose one method ships exempt; the method itself is read
# from the generated manifest, never typed here.
_GRPC_TRANSPORT = "grpc"


def _e2e_gate(project, *paths):
    """The generated project's e2e coverage gate and its scenarios, run as its
    `make test` recipe runs pytest (PYTHONPATH=src:.), with the `transport`
    extra declared required as CI declares it, so a missing uvicorn is a
    failure and not a quiet skip."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-rs", "-p", "no:cacheprovider"]
        + list(paths or _E2E_GATE),
        cwd=str(project),
        env=build_child_env(
            root=str(project),
            extra={"PYTHONPATH": "src:.", optional_deps.ENV_VAR: "transport"},
        ),
        capture_output=True,
        text=True,
        timeout=900,
    )


@pytest.mark.parametrize(
    "answers",
    [
        {"transports": ["grpc"]},
        {"transports": ["edge_nginx"]},
        {"showcase": False},
    ],
    ids=["grpc", "edge_nginx", "no-showcase"],
)
def test_each_transport_choice_passes_the_e2e_coverage_gate(
    answers, tmp_path, generate
):
    """CMP-4.S6 held downstream. Whatever the answers ship, every endpoint
    the project serves is named by a scenario or exempt with a reason, the
    REST scenarios pass over a real socket, and nothing skips: a `grpc` project
    judges its one method through the exemption the twin renders, an
    `edge_nginx` project's `none` source derives nothing, and a project without
    the showcase serves none of its routes and keeps none of its scenarios."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", **answers)
    shipped = json.loads((dest / "config" / "project.json").read_text())
    ran = _e2e_gate(dest)
    assert ran.returncode == 0, ran.stdout[-6000:] + ran.stderr[-2000:]
    assert "SKIPPED" not in ran.stdout, ran.stdout[-6000:]
    for transport in shipped["transports"]["enabled"]:
        assert shipped["e2e"]["sources"].get(transport), (transport, shipped["e2e"])
        assert "is_named_or_exempt[%s] PASSED" % transport in ran.stdout, ran.stdout[
            -6000:
        ]
    exempt = shipped["e2e"]["exempt"]
    if _GRPC_TRANSPORT in answers.get("transports", []):
        assert [k.split(" ", 1)[0] for k in exempt] == [_GRPC_TRANSPORT], exempt
    else:
        assert exempt == {}, exempt
    if answers.get("showcase") is False:
        assert not (dest / "tests" / "e2e" / "test_showcase_journey.py").exists()


def test_a_generated_grpc_project_without_its_exemption_is_red(tmp_path, generate):
    """The other half: the grpc exemption is load-bearing. Dropped, the
    project's gate names the method no scenario calls."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", transports=[_GRPC_TRANSPORT])
    manifest_path = dest / "config" / "project.json"
    manifest = json.loads(manifest_path.read_text())
    (method,) = manifest["e2e"]["exempt"]
    manifest["e2e"]["exempt"] = {}
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    ran = _e2e_gate(dest, _E2E_GATE[0])
    assert ran.returncode == 1, ran.stdout[-6000:] + ran.stderr[-2000:]
    assert "is_named_or_exempt[%s] FAILED" % _GRPC_TRANSPORT in ran.stdout, ran.stdout
    assert method in ran.stdout, ran.stdout[-6000:]


# The child that resolves a generated project's config/project.json rows through
# its own loader, under its own interpreter, and prints what it resolved and which
# rows carry a default; the lines the loader writes are its stderr.
_RESOLVE_PROJECT_ROWS = (
    "import json, sys; sys.path.insert(0, 'scripts'); import config_loader as c; "
    "rows = [k for k in c.KEYS if k.file == c.CONFIG_FILE]; "
    "got = c.resolve(c.read('.'), rows, c.CONFIG_FILE); "
    "need = [k.path for k in rows if k.required]; "
    "print(json.dumps({'resolved': len(got), 'defaulted': [k.path for k in rows "
    "if not k.required and k.path not in [p[:len(k.path)] for p in need]]}))"
)
# The optional rows left out above, each a parent of a required key, resolved
# alone over a config that holds none of them.
_RESOLVE_HOLDER_ROWS = (
    "import json, sys; sys.path.insert(0, 'scripts'); import config_loader as c; "
    "every = [k for k in c.KEYS if k.file == c.CONFIG_FILE]; "
    "need = [k.path for k in every if k.required]; "
    "rows = [k for k in every if not k.required "
    "and k.path in [p[:len(k.path)] for p in need]]; "
    "c.resolve({}, rows, c.CONFIG_FILE); "
    "print(json.dumps([k.path for k in rows]))"
)


def _resolve_project_rows(project, code=_RESOLVE_PROJECT_ROWS):
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(project),
        env=build_child_env(root=str(project)),
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_a_default_project_prints_no_default_lines(tmp_path, generate):
    """A project generated with default answers sets every key its loader
    declares for config/project.json, so resolving them all writes no
    `[using default]` and no `[not set]` line. Deleting each key that has a
    default writes exactly one `[using default]` line per deleted key, sorted,
    naming the project's config file, so the silence above is not a loader that
    never writes. A key that holds a required one stays, because the loader
    refuses a project without it; its own line is checked by resolving it alone."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    ran = _resolve_project_rows(dest)
    assert ran.returncode == 0, ran.stderr[-4000:]
    assert ran.stderr == "", ran.stderr[-4000:]
    out = json.loads(ran.stdout)
    assert out["resolved"] > 0, "the loader resolved no row -- zero items"
    defaulted = [tuple(path) for path in out["defaulted"]]
    assert defaulted, "no config/project.json row has a default -- zero items"

    manifest_path = dest / "config" / "project.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    # Longest path first: a row may sit under another row's key, and deleting the
    # outer key first would leave nothing to delete the inner one from.
    for path in sorted(defaulted, key=len, reverse=True):
        parent = manifest
        for part in path[:-1]:
            parent = parent[part]
        del parent[path[-1]]
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", "utf-8")
    ran = _resolve_project_rows(dest)
    assert ran.returncode == 0, ran.stderr[-4000:]
    lines = ran.stderr.splitlines()
    assert [line.split(" = ", 1)[0] for line in lines] == [
        "[using default] " + ".".join(path) for path in sorted(defaulted)
    ], lines
    for line in lines:
        assert line.endswith(" in config/project.json)"), line

    ran = _resolve_project_rows(dest, _RESOLVE_HOLDER_ROWS)
    assert ran.returncode == 0, ran.stderr[-4000:]
    holders = sorted(tuple(path) for path in json.loads(ran.stdout))
    assert holders, "no optional row holds a required key -- zero items"
    assert [line.split(" = ", 1)[0] for line in ran.stderr.splitlines()] == [
        "[using default] " + ".".join(path) for path in holders
    ], ran.stderr


_READS_GATE = "tests/integration/test_config_reads_gate.py"
_READS_BLOCK = "config_reads"
_TIER_BLOCK = "expiring_tier"


def _reads_ceiling(gate_path):
    """The `_CEILING` integer the config-reads gate test at *gate_path* sets at
    module level."""
    tree = ast.parse(gate_path.read_text(encoding="utf-8"))
    found = [
        node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and [getattr(t, "id", None) for t in node.targets] == ["_CEILING"]
        and isinstance(node.value, ast.Constant)
    ]
    assert len(found) == 1, "%s sets no single integer _CEILING" % gate_path
    return found[0]


def test_keels_config_reads_allowlist_is_exactly_the_gate_tests_ceiling():
    """In keel the ceiling is the count itself, so a migrated reader that
    leaves `config_reads.allowed` cannot leave the ceiling behind for a new one
    to fill. Keel-only: a generated project renders out the entries for files
    it does not ship, so there the ceiling only bounds the count."""
    allowed = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))[
        _READS_BLOCK
    ]["allowed"]
    assert allowed, "keel's config_reads.allowed is empty -- zero items"
    assert len(allowed) == _reads_ceiling(_ROOT / _READS_GATE), (
        "config/project.json config_reads.allowed holds %d entries; set %s "
        "_CEILING to that count" % (len(allowed), _READS_GATE)
    )


def test_settings_allowlist_count_agrees_with_the_ceiling_contract():
    allowed = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))[
        _READS_BLOCK
    ]["allowed"]
    rows = (_ROOT / "docs" / "reference" / "settings.md").read_text("utf-8")
    row = next(
        line
        for line in rows.splitlines()
        if line.startswith("| `config_reads.allowed.<name>` |")
    )
    assert "%d in keel" % len(allowed) in row, row


def _reads_gate(project):
    """The generated project's config-reads gate file, run as its `make test`
    recipe runs pytest (PYTHONPATH=src:.)."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-rs", "-p", "no:cacheprovider"]
        + [_READS_GATE],
        cwd=str(project),
        env=build_child_env(root=str(project), extra={"PYTHONPATH": "src:."}),
        capture_output=True,
        text=True,
        timeout=900,
    )


@pytest.mark.parametrize(
    "answers",
    [
        pytest.param({}, id="defaults"),
        pytest.param(
            {"frontend_stack": "none", "showcase": False}, id="showcase-declined"
        ),
    ],
)
def test_a_generated_project_reads_config_only_through_the_loader(
    tmp_path, answers, generate
):
    """The config-reads gate held downstream: the project's allowlist is keel's
    with exactly the entries for files the project does not ship rendered out,
    within the ceiling, and keel's own rendered files read config only through
    the loader or an entry there, so a fresh project's gate is green with no
    skip. A script the project adds that opens its manifest directly is red and
    names `make gate-baseline`; the real writer then records it, a second run
    writes the same bytes, and the gate passes with the finding as a warning; a
    second rogue reader at the same `_commit` is refused and the file is left;
    and once `expiring_tier.expires` has passed the recorded finding is red."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", **answers)
    keel = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    manifest = json.loads((dest / "config" / "project.json").read_text("utf-8"))
    allowed = manifest[_READS_BLOCK]["allowed"]
    shipped = {
        k: v for k, v in keel[_READS_BLOCK]["allowed"].items() if (dest / k).is_file()
    }
    assert allowed == shipped, sorted(set(allowed) ^ set(shipped))
    assert len(allowed) < len(keel[_READS_BLOCK]["allowed"]), (
        "the project ships every allowlisted file, keel's audit doer included"
    )
    assert len(allowed) <= _reads_ceiling(dest / _READS_GATE)
    assert not (dest / "copier.yml").exists()
    assert manifest[_TIER_BLOCK] == keel[_TIER_BLOCK]
    baseline = dest / manifest[_TIER_BLOCK]["baseline"]
    assert not baseline.exists()

    ran = _reads_gate(dest)
    assert ran.returncode == 0, ran.stdout[-6000:] + ran.stderr[-2000:]
    assert " FAILED" not in ran.stdout and " SKIPPED" not in ran.stdout, ran.stdout[
        -6000:
    ]

    def rogue(name):
        (dest / "scripts" / name).write_text(
            "import json\n\n\ndef manifest():\n"
            "    with open('config/project.json', encoding='utf-8') as fh:\n"
            "        return json.load(fh)\n",
            encoding="utf-8",
        )
        return "scripts/%s:5: opens config/project.json" % name

    line = rogue("rogue_reader.py")
    red = _reads_gate(dest)
    assert red.returncode == 1, red.stdout[-6000:] + red.stderr[-2000:]
    assert line in red.stdout and "make gate-baseline" in red.stdout, red.stdout[-6000:]

    # The writer asks git whether a missing baseline was deleted, and with no
    # repository it refuses, so the project is committed as copier update needs.
    env = _hermetic_git_env(tmp_path)
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        g = subprocess.run(
            ["git"] + argv, cwd=str(dest), env=env, capture_output=True, text=True
        )
        assert g.returncode == 0, g.stderr
    wrote = _record_baseline(dest)
    assert wrote.returncode == 0, wrote.stdout[-4000:] + wrote.stderr[-4000:]
    recorded = json.loads(baseline.read_text("utf-8"))
    entries = recorded["checks"].pop("config-reads-file")
    assert len(entries) == 1, recorded
    assert entries[0].startswith(line.replace(":5:", ":", 1)), entries
    assert all(found == [] for found in recorded["checks"].values()), recorded
    assert "_commit: %s" % recorded["commit"] in (
        dest / ".copier-answers.yml"
    ).read_text("utf-8")
    first = baseline.read_bytes()
    again = _record_baseline(dest)
    assert again.returncode == 0, again.stdout[-4000:] + again.stderr[-4000:]
    assert baseline.read_bytes() == first

    warned = _reads_gate(dest)
    assert warned.returncode == 0, warned.stdout[-6000:] + warned.stderr[-2000:]
    assert "ExpiringTierWarning" in warned.stdout and line in warned.stdout, (
        warned.stdout[-6000:]
    )

    rogue("second_reader.py")
    refused = _record_baseline(dest)
    assert refused.returncode == 1, refused.stdout[-4000:] + refused.stderr[-4000:]
    assert "second_reader.py" in refused.stderr, refused.stderr[-4000:]
    assert baseline.read_bytes() == first
    (dest / "scripts" / "second_reader.py").unlink()

    # A day every run date is on or after, so the grace has ended whatever
    # day the suite runs on.
    manifest[_TIER_BLOCK]["expires"] = "2000-01-01"
    (dest / "config" / "project.json").write_text(json.dumps(manifest), "utf-8")
    ended = _reads_gate(dest)
    assert ended.returncode == 1, ended.stdout[-6000:] + ended.stderr[-2000:]
    assert "ended on 2000-01-01" in ended.stdout, ended.stdout[-6000:]


def _record_baseline(project):
    """`make gate-baseline`'s recipe, run in the generated project."""
    return subprocess.run(
        [sys.executable, "scripts/record_gate_baseline.py"],
        cwd=str(project),
        env=build_child_env(root=str(project), extra={"PYTHONPATH": "src:."}),
        capture_output=True,
        text=True,
        timeout=900,
    )


# The keel-only files of the canary: its doer, the snapshot module it shares
# with the audit, and the workflow that runs it. The test holds copier.yml's
# `_exclude` to them; tests/integration/test_canary_wiring.py derives the same
# set from the modules and the workflow that runs `make canary`.
_CANARY_ONLY = (
    "scripts/canary.py",
    "scripts/template_snapshot.py",
    ".github/workflows/canary.yml",
)


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_a_generated_project_canary_target_names_the_template_checkout(
    tmp_path, generate
):
    """A generated project has no template to render, so it ships the target
    and not the doer: `make canary` says where to run it, exit 2, rather than
    failing on a missing file."""
    excluded = set(
        yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))["_exclude"]
    )
    assert set(_CANARY_ONLY) <= excluded, sorted(set(_CANARY_ONLY) - excluded)
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    for rel in _CANARY_ONLY:
        assert not (dest / rel).exists(), rel
    ran = _make_in(dest, "canary")
    assert ran.returncode == 2, ran.stdout + ran.stderr
    assert "canary runs from the template checkout" in ran.stderr, ran.stderr
    assert "_src_path" in ran.stderr, ran.stderr


# The two static toolchain gates CMP-6.S1 added, and the checker they hold the
# workflows and fe-install to, which a project needs because both call it.
_TOOLCHAIN_GATES = (
    "tests/integration/test_frontend_lockfile_gate.py",
    "tests/integration/test_toolchain_gate.py",
)
_TOOLCHAIN_CHECKER = "scripts/check_toolchain.py"


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize("stack", ["react-vite", "none"])
def test_a_committed_generated_project_passes_its_toolchain_gates(
    stack, tmp_path, generate
):
    """The lockfile gate judges what git tracks, so it is run in a project that
    is committed, as a project's CI judges it: with a frontend app its lockfile
    is tracked and matches, and nothing skips; with none, the lockfile gate skips
    saying the project has no frontend app, and the toolchain gate still judges
    its workflows, its fe-install recipe and its Python floor."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack=stack)
    assert (dest / _TOOLCHAIN_CHECKER).is_file()
    home = tmp_path / "git-home"
    home.mkdir()
    env = _hermetic_git_env(home)
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        r = subprocess.run(
            ["git"] + argv, cwd=str(dest), env=env, capture_output=True, text=True
        )
        assert r.returncode == 0, r.stderr
    message = tmp_path / "commit-message"
    for subject, expected in (("wip", 1), ("chore: x", 0)):
        message.write_text(subject, encoding="utf-8")
        judged = subprocess.run(
            [
                sys.executable,
                "-B",
                "scripts/commit_subject.py",
                "--message-file",
                str(message),
            ],
            cwd=dest,
            env=build_child_env(root=str(dest)),
            capture_output=True,
            text=True,
            timeout=child_timeout(),
        )
        assert judged.returncode == expected, judged.stdout + judged.stderr
        if expected:
            assert "does not match <type>" in judged.stderr
    subjects = _project_tests(
        dest,
        [
            "tests/integration/test_work_trailers.py::test_every_commit_subject_matches_policy"
        ],
    )
    assert subjects.returncode == 0, subjects.stdout + subjects.stderr
    assert "1 passed" in subjects.stdout and "skipped" not in subjects.stdout
    ran = _project_tests(dest, _TOOLCHAIN_GATES)
    assert ran.returncode == 0, ran.stdout[-4000:] + ran.stderr[-2000:]
    outcomes = _TEST_OUTCOME.findall(ran.stdout)
    assert outcomes, "no gate test ran in the project:\n" + ran.stdout[-2000:]
    assert {o for _f, _t, o in outcomes} <= {"PASSED", "SKIPPED"}, outcomes
    skipped = sorted((f, t) for f, t, o in outcomes if o == "SKIPPED")
    if stack == "none":
        assert skipped == [
            (
                _TOOLCHAIN_GATES[0],
                "test_every_frontend_app_tracks_a_lockfile_that_matches_its_manifest",
            )
        ], skipped
        assert "has no frontend app" in ran.stdout, ran.stdout[-2000:]
    else:
        assert skipped == [], skipped


# The install-source tests KEEL-DIST-1 added: the URL bound and the wiring of
# each source into the Makefile recipes and the workflows a project ships.
_INSTALL_SOURCE_TESTS = (
    "tests/integration/test_install_sources_gate.py",
    "tests/unit/scripts/test_install_sources.py",
)


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize("stack", ["react-vite", "none"])
def test_a_generated_project_passes_its_own_install_source_tests(
    stack, tmp_path, generate
):
    """A generated project carries keel's null `install_sources` block, the
    printer and both tests, and its own copy of each passes with nothing
    skipped: null passes no flag, a set mirror reaches npm, pip and the browser
    runner, and a URL user part is refused unseen, in its own Makefile and
    workflows. It answers `ci_pipeline: both`, so the project's own GitLab file
    is judged too rather than skipped."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack=stack, ci_pipeline="both")
    config = json.loads((dest / "config" / "project.json").read_text("utf-8"))
    assert set(config["install_sources"]) - {"_comment"} == {
        "browser_download_host",
        "npm_registry",
        "python_index",
    }, config["install_sources"]
    assert all(
        v is None for k, v in config["install_sources"].items() if k != "_comment"
    )
    ran = _project_tests(dest, _INSTALL_SOURCE_TESTS)
    assert ran.returncode == 0, ran.stdout[-4000:] + ran.stderr[-2000:]
    outcomes = _TEST_OUTCOME.findall(ran.stdout)
    assert {f for f, _t, _o in outcomes} == set(_INSTALL_SOURCE_TESTS), outcomes
    assert {o for _f, _t, o in outcomes} == {"PASSED"}, outcomes


_TITLE_LINE = re.compile(r"^title: .*$", re.MULTILINE)


def _apply_in(project, spec):
    """Run the project's OWN apply_refactor on *spec*, with no gate."""
    return subprocess.run(
        [
            sys.executable,
            "scripts/apply_refactor.py",
            "--spec",
            "-",
            "--root",
            str(project),
            "--gate",
            "none",
            "--json",
        ],
        cwd=str(project),
        input=json.dumps(spec),
        env=build_child_env(root=str(project)),
        capture_output=True,
        text=True,
    )


def _title_edit(project, rel):
    """A spec replacing *rel*'s one `title:` line, and the file's bytes and mtime."""
    path = project / rel
    text = path.read_text(encoding="utf-8")
    titles = _TITLE_LINE.findall(text)
    assert len(titles) == 1, "%s has %d title lines" % (rel, len(titles))
    spec = {
        "edits": [
            {"file": rel, "find": titles[0], "replace": titles[0] + " (agent edit)"}
        ]
    }
    return spec, path.read_bytes(), path.stat().st_mtime_ns


def _append_edit(project, rel):
    """A whole-file spec appending a line to *rel*, and the file's bytes and
    mtime: it fits a file with no `title:` line or no unique anchor."""
    path = project / rel
    before = path.read_bytes()
    text = before.decode("utf-8") + "\n"
    return {"edits": [{"file": rel, "content": text}]}, before, path.stat().st_mtime_ns


def test_a_generated_project_refuses_an_agent_edit_to_its_judge_on_arrival(
    tmp_path, monkeypatch, generate
):
    """KEEL-AGT-1 arrives through copier: the project's own apply_refactor reads
    the project's own `agents` block and refuses, before writing, an edit to its
    structure gate, its agent rules, the frontend unit test and TypeScript
    config the default stack ships, its .gitignore and git's own config, and an
    edit to a file git does not track; it refuses a spec that names its own
    gate, while an edit under src/ applies. Every git call, the doer's own
    included, runs under the hermetic git config."""
    from exit_codes import ExitCode

    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj")
    keel = json.loads((_ROOT / "config" / "project.json").read_text())
    shipped = json.loads((dest / "config" / "project.json").read_text())
    assert shipped["agents"] == keel["agents"]

    home = tmp_path / "git-home"
    home.mkdir()
    env = _hermetic_git_env(home)
    for key, value in hermetic_git.git_env_vars(home).items():
        monkeypatch.setenv(key, value)
    for argv in (
        ["init", "-q"],
        ["add", "-A"],
        ["commit", "-qm", "chore: generate project"],
    ):
        r = subprocess.run(
            ["git"] + argv, cwd=str(dest), env=env, capture_output=True, text=True
        )
        assert r.returncode == 0, r.stderr
    untracked = "src/backend/untracked_by_git.py"
    (dest / untracked).write_text("x = 1\n", encoding="utf-8")

    ran = []
    for rel, rule, edit in (
        ("scripts/check_structure.py", "agents.protected_paths.scripts", _title_edit),
        ("AGENTS.md", "agents.protected_names.AGENTS.md", _title_edit),
        (
            "src/frontend/react-vite/src/App.test.tsx",
            "agents.protected_names.*.test.*",
            _append_edit,
        ),
        (
            "src/frontend/react-vite/tsconfig.app.json",
            "agents.protected_names.tsconfig*.json",
            _append_edit,
        ),
        (".gitignore", "agents.protected_names..gitignore", _append_edit),
        (".git/config", "agents.protected_paths..git", _append_edit),
        (untracked, "is not a file git tracks", _append_edit),
    ):
        spec, before, mtime = edit(dest, rel)
        r = _apply_in(dest, spec)
        assert r.returncode == int(ExitCode.USAGE), (rel, r.stdout, r.stderr)
        assert rule in r.stderr, (rel, r.stderr)
        assert (dest / rel).read_bytes() == before, rel
        assert (dest / rel).stat().st_mtime_ns == mtime, rel
        ran.append(("refused", rel))

    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "src"],
        cwd=str(dest),
        env=env,
        capture_output=True,
        text=True,
    )
    assert listed.returncode == 0, listed.stderr
    tracked = sorted(p for p in listed.stdout.split("\0") if p.endswith(".py"))
    assert tracked, "the project tracks no .py under src/"
    rel = tracked[0]
    # A whole-file replacement, so the control holds for an empty __init__.py.
    before = (dest / rel).read_bytes()
    marker = "# an agent edit under src/\n"
    spec = {"edits": [{"file": rel, "content": before.decode("utf-8") + marker}]}
    # The same edit, naming its own gate, is refused: an editable file, so the
    # gate field is the only reason. The gate is the caller's --gate.
    mtime = (dest / rel).stat().st_mtime_ns
    r = _apply_in(dest, dict(spec, gate="none"))
    assert r.returncode == int(ExitCode.USAGE), (r.stdout, r.stderr)
    assert "names a gate" in r.stderr, r.stderr
    assert (dest / rel).read_bytes() == before, rel
    assert (dest / rel).stat().st_mtime_ns == mtime, rel
    ran.append(("refused", "a spec naming a gate"))

    r = _apply_in(dest, spec)
    assert r.returncode == 0, (rel, r.stdout, r.stderr)
    assert json.loads(r.stdout)["applied"] is True, r.stdout
    assert (dest / rel).read_bytes() == before + marker.encode("utf-8"), rel
    ran.append(("applied", rel))

    assert [kind for kind, _rel in ran] == ["refused"] * 8 + ["applied"], ran


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
# Kept is copier's default: passing no answer shares the render of every other
# test with these answers, where an explicit `shell=True` keys a render of its own.
@pytest.mark.parametrize(
    ("shell", "answer"),
    [(True, {}), (False, {"shell": False})],
    ids=["shell-kept", "shell-declined"],
)
def test_the_shell_answer_switches_the_shell_targets(tmp_path, generate, shell, answer):
    """KEEL-SHELL-1: the copier answer `shell` lands in config/project.json
    `shell.enabled`, and every project carries the four shell targets and their
    adapter either way. A fresh project has no shell file: declined, each target
    says the switch is off; kept, each says the shipped `shell.no_scripts`
    reason, which names the project; both exit 0 with no tool installed. Kept,
    a shell script added beside that reason is exit 14 naming the key, and with
    the reason set to null `make lint-sh` judges the script with the configured
    linter, red, exit 11 naming the tool when none is installed, never a stated
    skip. Declined, the targets still say the switch is off over the script."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none", **answer)
    manifest_path = dest / "config" / "project.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    assert manifest["shell"]["enabled"] is shell
    assert (dest / "scripts" / "shell_gate.py").is_file()
    reason = manifest["shell"]["no_scripts"]
    assert reason and "demo_proj" in reason, reason
    env = _hermetic_git_env(tmp_path)

    def add_all():
        for argv in (["git", "init", "-q"], ["git", "add", "-A"]):
            r = subprocess.run(
                argv, cwd=str(dest), capture_output=True, text=True, env=env
            )
            assert r.returncode == 0, r.stdout + r.stderr

    add_all()
    said = "shell.enabled is false" if not shell else "shell.no_scripts says why"
    for target in ("lint-sh", "fmt-check-sh", "test-sh"):
        ran = _make_in(dest, target)
        assert ran.returncode == 0, (target, ran.stdout, ran.stderr)
        assert said in ran.stdout and (not shell or reason in ran.stdout), (
            target,
            ran.stdout,
        )

    (dest / "scripts" / "hello.sh").write_text("echo hello\n", encoding="utf-8")
    add_all()
    if not shell:
        for target in ("lint-sh", "fmt-check-sh", "test-sh"):
            ran = _make_in(dest, target)
            assert ran.returncode == 0, (target, ran.stdout, ran.stderr)
            assert "shell.enabled is false" in ran.stdout, (target, ran.stdout)
        return

    ran = _make_in(dest, "lint-sh")
    out = ran.stdout + ran.stderr
    assert ran.returncode != 0 and "Error 14" in out, out
    assert "shell.no_scripts" in out and "scripts/hello.sh" in out, out
    manifest["shell"]["no_scripts"] = None
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    linter = manifest["shell"]["linter"]
    ran = _make_in(dest, "lint-sh")
    out = ran.stdout + ran.stderr
    assert "shell.enabled is false" not in out, out
    assert "%s (shell.linter)" % linter in out, out
    here = os.path.dirname(sys.executable)
    if shutil.which(linter) is None and shutil.which(linter, path=here) is None:
        assert ran.returncode != 0, out
        assert "%s (shell.linter) is not installed" % linter in out, out


_EXIT_GATE = "tests/integration/test_exit_gate.py"
_EXIT_GATE_TREE = _EXIT_GATE + "::test_no_process_in_the_tree_ends_outside_the_helper"


def _exit_gate_tree(project):
    """The generated project's tree-wide exit gate, run as its `make test`
    recipe runs pytest (PYTHONPATH=src:.)."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider"]
        + [_EXIT_GATE_TREE],
        cwd=str(project),
        env=build_child_env(root=str(project), extra={"PYTHONPATH": "src:."}),
        capture_output=True,
        text=True,
        timeout=900,
    )


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize(
    ("shell", "answer"),
    [(True, {}), (False, {"shell": False})],
    ids=["shell-kept", "shell-declined"],
)
def test_the_shell_answer_ships_the_helper_the_exit_gate_holds_a_script_to(
    tmp_path, generate, shell, answer
):
    """KEEL-SHELL-1: the answer switches the shell tools only. Kept or
    declined, the project ships scripts/exit_codes.sh, current for its enum
    with no `shell.excluded_paths` entry; `make check` and
    `make check-exit-codes` pass and the tree exit gate passes with no shell
    script of the project's own. Either way a bare `exit 3` in
    scripts/ops/deploy.sh turns the exit gate red at its file and line, and a
    script that opens with the re-exec line and sources the helper runs its
    body under the project's child environment allowlist (scripts/child_exec.py)
    and ends with the three-part line and its member's code. Declined, turning shell on later is the one
    key `shell.enabled`: `make lint-sh` and `make test-sh` then give the
    `shell.no_scripts` answer, having run no tool."""
    dest = tmp_path / "proj"
    generate(dest, project_name="demo_proj", frontend_stack="none", **answer)
    manifest = json.loads((dest / "config" / "project.json").read_text("utf-8"))
    helper = dest / "scripts" / "exit_codes.sh"
    assert helper.is_file()
    assert manifest["shell"]["excluded_paths"] == {}
    env = _hermetic_git_env(tmp_path)

    def add_all():
        for argv in (["git", "init", "-q"], ["git", "add", "-A"]):
            r = subprocess.run(
                argv, cwd=str(dest), capture_output=True, text=True, env=env
            )
            assert r.returncode == 0, r.stdout + r.stderr

    add_all()
    for target in ("check", "check-exit-codes"):
        ran = _make_in(dest, target)
        assert ran.returncode == 0, (target, ran.stdout[-3000:], ran.stderr[-3000:])
    ran = _exit_gate_tree(dest)
    assert ran.returncode == 0, ran.stdout[-4000:] + ran.stderr[-2000:]
    assert "1 passed" in ran.stdout, ran.stdout[-2000:]

    deploy = dest / "scripts" / "ops" / "deploy.sh"
    deploy.parent.mkdir()
    deploy.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    add_all()
    ran = _exit_gate_tree(dest)
    assert ran.returncode != 0, ran.stdout[-4000:]
    assert "scripts/ops/deploy.sh:2: `exit 3` writes a number" in ran.stdout, (
        ran.stdout[-4000:]
    )

    # The project's own child_exec.py re-runs the script under its allowlist,
    # so a variable outside it never reaches the body.
    good = dest / "scripts" / "good.sh"
    good.write_text(
        "#!/bin/sh\n%s\n"
        % child_exec.REEXEC_LINE
        + '. "$(dirname "$0")/exit_codes.sh"\n'
        'echo "outside=${KEEL_TEST_NOT_ALLOWLISTED-unset}"\n'
        'exit_fail "$EXIT_USAGE" "good: no input" "none given" "pass one"\n',
        encoding="utf-8",
    )
    good.chmod(0o755)
    ran = subprocess.run(
        [str(good)],
        cwd=str(dest),
        env=build_child_env(extra={"KEEL_TEST_NOT_ALLOWLISTED": "leaked"}),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert ran.returncode == 2, (ran.stdout, ran.stderr)
    assert ran.stdout.splitlines() == ["outside=unset"], ran.stdout
    assert ran.stderr.strip().endswith("good: no input: none given; pass one"), (
        ran.stderr
    )
    deploy.unlink()
    good.unlink()
    add_all()
    ran = _exit_gate_tree(dest)
    assert ran.returncode == 0, ran.stdout[-4000:] + ran.stderr[-2000:]
    if shell:
        return
    manifest["shell"]["enabled"] = True
    (dest / "config" / "project.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    for target in ("lint-sh", "test-sh"):
        ran = _make_in(dest, target)
        assert ran.returncode == 0, (target, ran.stdout[-3000:], ran.stderr[-3000:])
        assert "shell.no_scripts says why" in ran.stdout, (target, ran.stdout)


# --- optional surfaces: recorded answers survive real template updates --------


def _surface_git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=child_timeout(),
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def _surface_commit(repo: Path, message: str) -> None:
    if not _surface_git(repo, "status", "--porcelain"):
        return
    _surface_git(repo, "add", "-A")
    _surface_git(repo, "commit", "--quiet", "-m", message)


def _surface_structure(project: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-B", "scripts/check_structure.py"],
        cwd=project,
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=child_timeout(),
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _surface_tree(project: Path) -> dict[str, bytes]:
    return {
        name: (project / name).read_bytes()
        for name in _surface_git(project, "ls-files", "-z").split("\0")
        if name
    }


@pytest.mark.parametrize(
    "scenario",
    [
        "declined-copy",
        "legacy-decline",
        "legacy-default",
        "legacy-dockerfile",
        "legacy-readme",
    ],
)
def test_real_copy_update_preserves_the_recorded_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str
) -> None:
    """Real repository retirement; restricted hosts must run this in a container."""
    git_vars = hermetic_git.git_env_vars(tmp_path)
    for key, value in git_vars.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("COPIER_CACHE_DIR", str(tmp_path / "copier-cache"))
    with plumbum.local.env(**git_vars, COPIER_CACHE_DIR=str(tmp_path / "copier-cache")):
        template = hermetic_git.clone_including_worktree(
            _ROOT, tmp_path / "template", tmp_path
        )
        project = tmp_path / "project"
        legacy = scenario.startswith("legacy")
        kept = scenario == "legacy-default"
        staying = scenario in ("legacy-dockerfile", "legacy-readme")
        data: dict[str, object] = {"project_name": "surface_project"}
        if not legacy:
            data["optional_surfaces"] = []
        copier.run_copy(
            str(template),
            str(project),
            data=data,
            vcs_ref="HEAD",
            defaults=True,
            unsafe=True,
            quiet=True,
        )
        assert (project / "containers").exists() == legacy
        recorded = yaml.safe_load((project / ".copier-answers.yml").read_text())
        if legacy:
            # Saved answers from before this question have no selection. Build
            # that contract locally so the proof needs no historical commit.
            recorded.pop("optional_surfaces")
            (project / ".copier-answers.yml").write_text(yaml.safe_dump(recorded))
        else:
            assert recorded["optional_surfaces"] == []
        if scenario == "legacy-dockerfile":
            (project / "containers/Dockerfile").write_text("FROM scratch\n")
        elif scenario == "legacy-readme":
            readme = project / "containers/README.md"
            readme.write_text(readme.read_text() + "\nProject container notes.\n")
        labels = ("README.md", "AGENTS.md", "CLAUDE.md")
        saved_labels = (
            {
                name: (
                    (project / "containers" / name).read_bytes(),
                    (project / "containers" / name).stat().st_mode,
                )
                for name in labels
            }
            if staying
            else {}
        )
        _surface_git(project, "init", "--quiet", "-b", "main")
        _surface_commit(project, "generated project")

        copier.run_update(
            str(project),
            data={"optional_surfaces": []}
            if scenario == "legacy-decline" or staying
            else {},
            vcs_ref="HEAD",
            defaults=True,
            overwrite=True,
            unsafe=True,
            quiet=True,
        )
        assert (project / "containers").exists() == (kept or staying)
        for name, (data_bytes, mode) in saved_labels.items():
            path = project / "containers" / name
            assert path.read_bytes() == data_bytes
            assert path.stat().st_mode == mode
        if staying:
            assert set(_tree_bytes(project / "containers")) == set(labels) | (
                {"Dockerfile"} if scenario == "legacy-dockerfile" else set()
            )
        _surface_structure(project)
        _surface_commit(project, "first template update")

        # A newer template adds content under the declined surface. An exclusion
        # driven only by the initial CLI data would bring that content back.
        (template / "containers/upstream.txt").write_text("New container context.\n")
        _surface_commit(template, "extend container context")
        copier.run_update(
            str(project),
            vcs_ref="HEAD",
            defaults=True,
            overwrite=True,
            unsafe=True,
            quiet=True,
        )
        assert (project / "containers").exists() == (kept or staying)
        assert (project / "containers/upstream.txt").exists() == kept
        recorded = yaml.safe_load((project / ".copier-answers.yml").read_text())
        assert recorded["optional_surfaces"] == (["containers"] if kept else [])
        _surface_structure(project)
        _surface_commit(project, "second template update")
        before = _surface_tree(project)
        copier.run_update(
            str(project),
            vcs_ref="HEAD",
            defaults=True,
            overwrite=True,
            unsafe=True,
            quiet=True,
        )
        assert _surface_tree(project) == before
        assert not _surface_git(project, "status", "--porcelain")
