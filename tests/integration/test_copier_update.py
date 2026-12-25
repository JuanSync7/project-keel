"""
title: Integration — `copier update` carries template improvements downstream
kind: tests
layer: n/a
summary: The upgrade channel ADR-K-0004 chose copier for, exercised end to end against the REAL template — clone keel into a scratch dir, generate a project, commit it, evolve the clone, then `copier update`. Proves new template files arrive, a re-answered `ci_pipeline` retires the keel adapter it declines and delivers the one it chooses, a repeated answer changes nothing, and a CI file the project wrote without keel's marker survives a declining answer byte-identical, and when no answer ever chose it the update names it nowhere, a declined adapter (github or gitlab) is removed when unedited and kept with one stderr line naming `git rm` when edited, and a ci.yml from before the marker line is kept when edited, its line saying it predates the marker, and silently removed when not, while a no-op update leaves the tree clean under every `ci_pipeline` answer; a file the project wrote at a path a retirement migration names (a pages workflow under `frontend_stack: none`, a file under `src/frontend`, its own hardening plan or copier test) survives an update with the same answer byte for byte; template edits land, the project's own edits survive, the `.gitignore` divergence twin holds, `_commit` advances and `_src_path` stays resolvable. A project generated while every rules file was AGENT.md behind a CLAUDE.md link keeps its edits to the root and a nested AGENT.md in the AGENTS.md beside it, merged with what the newer template changed there, gets an ordinary conflict where both changed a line, has each carried file named on stderr, again at the end of the update, ends with regular one-line CLAUDE.md files and passes its own structure gate. Skipped on a bare local clone without the optional `template` extra; CI installs `.[dev,template]` and declares the surface required (KEEL_REQUIRED_EXTRAS), so there a missing copier is a hard failure instead of a silent skip.
"""

import datetime
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import ci_adapters
import doc_stamps
import exit_line
import hermetic_git
import optional_deps
import script_copy

# The optional 'template' extra. CI installs it and declares it required, so a missing
# copier is a HARD collection error there — these tests silently skipping in CI is the
# hole pass 2 closes. A bare local clone leaves the declaration unset and still skips
# gracefully. `yaml` is copier's own dependency, never a new one, so it belongs to the
# same surface. (The skip/fail decision itself lives in tests/optional_deps.py, which
# is also what stops a fourth copy of this guard from drifting.)
copier = optional_deps.importorskip("copier", extra="template")
optional_deps.importorskip("copier.errors", extra="template")
yaml = optional_deps.importorskip("yaml", extra="template")
# copier runs `_tasks` and `_migrations` through plumbum, whose `local.env` is a
# snapshot taken at import: `monkeypatch.setenv` never reaches a task, so the
# generation date is pinned through `doc_stamps.pinned_day`, which sets both.
plumbum = optional_deps.importorskip("plumbum", extra="template")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "jobs"))

import conflict_guard  # noqa: E402
import review_docs  # noqa: E402

_ROOT = Path(__file__).resolve().parents[2]
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("git") is None, reason="copier update needs git"),
    pytest.mark.skipif(
        not (_ROOT / ".git").exists(),
        reason="update needs a git checkout of the template, not a tarball",
    ),
    pytest.mark.skipif(
        not (_ROOT / "copier.yml").is_file(),
        reason="not a copier template — this is a generated project",
    ),
]

# The template's own git config must not be the developer's, and copier shells out to
# git itself — so the neutralisation has to be environment, not `git -c`. The config
# text and the vars that select it live in ONE place (hermetic_git) because this module
# and test_copier_generation.py each grew their own copy and they drifted: this one
# omitted `core.excludesFile`, so a `*.yml` line in the developer's
# ~/.config/git/ignore failed a CORRECT tree here while the sibling passed.

# What "upstream" gains after the project was generated (the update must deliver it).
_NEW_FILE = "docs/upstream-only.txt"
_NEW_FILE_TEXT = "This file only ever existed in the newer template.\n"
_UPSTREAM_EDIT = "\n# upstream marker added after the project was generated\n"
_UPSTREAM_IGNORE = "*.upstream-junk"
# A governed document the template edits after generation, far from its
# frontmatter, so the edit and the stamp are separate hunks.
_UPSTREAM_DOC = "docs/guides/idempotency.md"
_UPSTREAM_DOC_EDIT = "\nA paragraph the newer template added.\n"

# What the project itself changes afterwards (the update must NOT clobber it). These
# must be files the template's own step-3 edits do not touch: appending to the same
# file from both sides conflicts even when the two edits are on different lines.
_LOCAL_FILE = "local-only.txt"
_LOCAL_EDIT = "\nA paragraph the downstream project wrote itself.\n"


def _git(*argv, cwd):
    r = subprocess.run(("git",) + argv, cwd=str(cwd), capture_output=True, text=True)
    assert r.returncode == 0, "git %s failed:\n%s%s" % (
        " ".join(argv),
        r.stdout,
        r.stderr,
    )
    return r.stdout


def _answers(project):
    return yaml.safe_load((project / ".copier-answers.yml").read_text())


def _clone_template(dest, work):
    """Keel cloned into `dest`, working tree and all — see
    `hermetic_git.clone_including_worktree`, which owns the reasoning and is
    shared with test_copier_generation.py so the two cannot drift."""
    return hermetic_git.clone_including_worktree(_ROOT, dest, work)


@pytest.fixture(scope="module")
def upgraded(tmp_path_factory):
    """generate -> commit -> evolve the template -> `copier update`.

    Module-scoped because the whole cycle costs ~15s and every assertion below reads
    the same resulting tree. Yields (template, project, commit_before, update_day).

    Generated on one pinned day and updated on a later one, both after every
    stamp the template carries, so the update's restamping is visible: a
    document the update changed carries `update_day`, and every other document
    keeps the generation day it already had.

    The template is a clone of keel, so keel itself is never written to. The clone
    carries the uncommitted working tree too (see `_clone_template`), so an edit you
    are still working on is the edit under test.
    """
    mp = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("copier_update")
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    mp.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    try:
        # A throwaway clone is the template: real history, real copier.yml, and a repo
        # we may commit to.
        template = _clone_template(work / "template", work)
        generated_epoch, _ = doc_stamps.epoch_after_newest_stamp(template, days=1)
        update_epoch, update_day = doc_stamps.epoch_after_newest_stamp(template, days=2)

        # 1. a project generated from it, exactly as `make new` does
        project = work / "proj"
        with doc_stamps.pinned_day(generated_epoch):
            copier.run_copy(
                str(template),
                str(project),
                data={"project_name": "demo_proj", "frontend_stack": "none"},
                defaults=True,
                vcs_ref="HEAD",
                unsafe=True,
                quiet=True,
            )
            _git("init", "--quiet", "-b", "main", cwd=project)
            _git("add", "-A", cwd=project)
            _git("commit", "--quiet", "-m", "generated from keel", cwd=project)
        commit_before = _answers(project)["_commit"]

        with doc_stamps.pinned_day(generated_epoch):
            # 2. the project evolves on its own (files the template never touches)
            (project / _LOCAL_FILE).write_text("mine\n")
            readme = project / "README.md"
            readme.write_text(readme.read_text() + _LOCAL_EDIT)
            _git("add", "-A", cwd=project)
            _git("commit", "--quiet", "-m", "downstream work", cwd=project)

        with doc_stamps.pinned_day(update_epoch):
            # 3. the template evolves: a new file, an edit to a verbatim-copied file, and a
            #    new ignore rule in BOTH .gitignore twins (as a real keel change would make
            #    it — the twins diverge only over .copier-answers.yml).
            (template / _NEW_FILE).write_text(_NEW_FILE_TEXT)
            for name in (".editorconfig", ".gitignore", ".gitignore.jinja"):
                p = template / name
                extra = (
                    _UPSTREAM_EDIT
                    if name == ".editorconfig"
                    else ("\n# upstream new ignore rule\n%s\n" % _UPSTREAM_IGNORE)
                )
                p.write_text(p.read_text() + extra)
            doc = template / _UPSTREAM_DOC
            doc.write_text(
                doc.read_text(encoding="utf-8") + _UPSTREAM_DOC_EDIT, encoding="utf-8"
            )
            _git("add", "-A", cwd=template)
            _git("commit", "--quiet", "-m", "template improves", cwd=template)

        # 4. the upgrade. vcs_ref="HEAD" is LOAD-BEARING: with no argument copier
        #    updates to the newest *tag*, so the moment keel carries one this whole
        #    cycle silently no-ops (measured: rc=0, `_commit` frozen, nothing
        #    delivered, 4 of 7 assertions below then fail). defaults=True is mandatory
        #    — copier refuses a non-interactive update without it ("Interactive session
        #    required"). overwrite=True is what the `copier update` CLI itself passes.
        #    unsafe=True is what `copier update --trust` passes, and keel's `_migrations`
        #    make it mandatory: copier classes a template carrying them as unsafe and
        #    refuses to update without trust (pinned by the restack tests below).
        with doc_stamps.pinned_day(update_epoch):
            copier.run_update(
                str(project),
                defaults=True,
                overwrite=True,
                vcs_ref="HEAD",
                unsafe=True,
                quiet=True,
            )
        yield template, project, commit_before, update_day.isoformat()
    finally:
        mp.undo()


def test_update_delivers_new_template_files(upgraded):
    """A file added to the template after generation reaches the project."""
    _, project, _, _ = upgraded
    assert (project / _NEW_FILE).read_text() == _NEW_FILE_TEXT


def test_update_delivers_edits_to_existing_files(upgraded):
    """An edit to an already-copied file is merged in, not skipped."""
    _, project, _, _ = upgraded
    assert _UPSTREAM_EDIT.strip() in (project / ".editorconfig").read_text()


def test_update_advances_the_recorded_commit(upgraded):
    """`_commit` moves to the new template revision — otherwise the next update would
    replay this one — while `_src_path` still names a RESOLVABLE origin. (The literal
    `.` that `copier copy .` used to record resolves to the generated project itself
    and kills every update; see test_copier_generator_contract.py.)"""
    template, project, commit_before, _ = upgraded
    answers = _answers(project)
    # `git describe --tags --always` is exactly what copier records, so this holds
    # whether or not the template carries release tags.
    described = _git("describe", "--tags", "--always", cwd=template).strip()
    assert str(answers["_commit"]) != str(commit_before)
    assert str(answers["_commit"]) == described
    assert Path(answers["_src_path"]).is_absolute()
    assert (Path(answers["_src_path"]) / "copier.yml").is_file()


def test_update_preserves_downstream_work(upgraded):
    """The whole point of `update` over `recopy`: the project's own commits stay."""
    _, project, _, _ = upgraded
    assert (project / _LOCAL_FILE).exists()
    assert _LOCAL_EDIT.strip() in (project / "README.md").read_text()


def test_update_keeps_the_gitignore_divergence_twin(upgraded):
    """`.gitignore.jinja` is the one twin that deliberately differs from keel's own
    file (it drops the `.copier-answers.yml` ignore so the answers file is TRACKED
    downstream). An update must carry the twin's new rules WITHOUT re-introducing that
    line from keel's plain `.gitignore`, or every future update of every clone dies."""
    _, project, _, _ = upgraded
    lines = [ln.strip() for ln in (project / ".gitignore").read_text().splitlines()]
    assert _UPSTREAM_IGNORE in lines  # the upstream's new rule arrived
    assert ".copier-answers.yml" not in lines  # ...and the twin still diverges
    assert ".copier-answers.yml" in _git("ls-files", cwd=project).split()


def test_update_leaves_no_conflicts(upgraded):
    """A clean update must leave no `.rej` files, no inline conflict markers and no
    unmerged paths — otherwise "it worked" is hiding a broken tree. (copier 9 defaults
    to conflict="inline", so a real collision shows up as markers + `UU`, not `.rej`.)"""
    _, project, _, _ = upgraded
    assert not list(project.rglob("*.rej"))
    assert not _git("diff", "--name-only", "--diff-filter=U", cwd=project).split()
    assert _conflicted_files(project) == []


def _conflicted_files(project):
    """The project-relative paths of files under *project* holding a conflict
    hunk, outside .git and symlinks, judged by the marker grammar the update's
    own jobs refuse on (scripts/jobs/conflict_guard.py)."""
    return sorted(
        str(p.relative_to(project))
        for p in project.rglob("*")
        if p.is_file()
        and not p.is_symlink()
        and ".git/" not in str(p)
        # A binary file decodes lossily; a hunk is whole marker lines either way.
        and conflict_guard.has_conflict(p.read_bytes().decode("utf-8", "replace"))
    )


def test_the_conflict_scan_names_a_hunk_and_not_a_quoted_marker(tmp_path):
    """A shipped test may quote marker text as data (tests/integration/
    test_mcp_servers.py does); only a hunk copier could have written counts."""
    (tmp_path / "hunk.txt").write_text(
        "<<<<<<< before updating\nours\n=======\ntheirs\n>>>>>>> after updating\n"
    )
    (tmp_path / "quoted.py").write_text(
        'MARKS = "<<<<<<< before\\n{}\\n=======\\n{}\\n>>>>>>> after\\n"\n'
    )
    assert _conflicted_files(tmp_path) == ["hunk.txt"]


def test_updated_project_still_passes_its_own_gate(upgraded):
    """The real judge: the upgraded tree is still a structurally valid project."""
    _, project, _, _ = upgraded
    r = subprocess.run(
        [sys.executable, "scripts/check_structure.py"],
        cwd=str(project),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr


# --- freshness: an update restamps what it changed, and nothing else -----------


def _governed(project, rev=None):
    """{relpath: text} of every governed document, at *rev* or in the work tree."""
    names = _git("ls-files", "-z", "--", "*.md", cwd=project).split("\0")
    if rev is None:
        names += _git(
            "ls-files", "-o", "--exclude-standard", "-z", "--", "*.md", cwd=project
        ).split("\0")
    out = {}
    for name in sorted(n for n in set(names) if n):
        path = project / name
        if path.is_symlink():
            continue
        if rev is None:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
        else:
            shown = subprocess.run(
                ["git", "show", "%s:%s" % (rev, name)],
                cwd=str(project),
                capture_output=True,
                text=True,
            )
            if shown.returncode != 0:
                continue  # not in that revision: a document the update added
            text = shown.stdout
        if review_docs.updated_span(text):
            out[name] = text
    return out


def _unstamped(text):
    start, end = review_docs.updated_span(text)
    return text[:start] + text[end:]


def _stamp(text):
    start, end = review_docs.updated_span(text)
    return text[start:end]


def test_an_update_restamps_exactly_the_docs_it_changed(upgraded):
    """The last `_migrations` entry, observed: a document whose body the update
    changed (or delivered) carries the update day; every other document keeps
    the day it was generated on. A restamp of an unchanged document would be
    churn in every update diff; a changed one left behind fails the project's
    own freshness gate the day after the update."""
    _, project, _, update_day = upgraded
    before, after = _governed(project, "HEAD"), _governed(project)
    assert len(after) > 10, "too few governed documents to prove anything"
    changed = sorted(
        n
        for n in after
        if n not in before or _unstamped(after[n]) != _unstamped(before[n])
    )
    assert _UPSTREAM_DOC in changed, changed
    restamped = sorted(n for n in after if _stamp(after[n]) == update_day)
    assert restamped == changed
    for name in sorted(set(after) - set(changed)):
        assert after[name] == before[name], name
    records = review_docs.collect(str(project))
    assert records and review_docs.stale_findings(records, update_day) == []


def test_the_cycle_commits_are_dated_by_its_pinned_days(upgraded):
    """The fixture's own guard: every commit the cycle makes carries the day
    its documents were stamped on, whatever the clock says. A commit dated by
    the clock is later than the pinned days once the clock passes them, and
    restamp_docs then raises every stamp to it: the three update cases above
    and below went red on the calendar alone (measured: all 138 governed
    documents restamped, two days after the template's newest stamp)."""
    template, project, _, update_day = upgraded
    generated_day = (
        datetime.date.fromisoformat(update_day) - datetime.timedelta(days=1)
    ).isoformat()

    def days(repo, *revs):
        log = _git("log", "--format=%ad %cd", "--date=format:%Y-%m-%d", *revs, cwd=repo)
        return set(log.split())

    assert days(project) == {generated_day}
    assert days(template, "-1") == {update_day}


@pytest.fixture(scope="module")
def no_op_update(tmp_path_factory):
    """generate -> commit -> `copier update` to the SAME template commit, a day
    later. Yields the project."""
    mp = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("copier_noop_update")
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    mp.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    try:
        template = _clone_template(work / "template", work)
        generated_epoch, _ = doc_stamps.epoch_after_newest_stamp(template, days=1)
        update_epoch, _ = doc_stamps.epoch_after_newest_stamp(template, days=2)
        project = work / "proj"
        with doc_stamps.pinned_day(generated_epoch):
            copier.run_copy(
                str(template),
                str(project),
                data={"project_name": "demo_proj", "frontend_stack": "none"},
                defaults=True,
                vcs_ref="HEAD",
                unsafe=True,
                quiet=True,
            )
            _git("init", "--quiet", "-b", "main", cwd=project)
            _git("add", "-A", cwd=project)
            _git("commit", "--quiet", "-m", "generated from keel", cwd=project)
        with doc_stamps.pinned_day(update_epoch):
            copier.run_update(
                str(project),
                defaults=True,
                overwrite=True,
                vcs_ref="HEAD",
                unsafe=True,
                quiet=True,
            )
        yield project
    finally:
        mp.undo()


def test_a_no_op_update_on_a_later_day_leaves_the_tree_clean(no_op_update):
    """Nothing changed upstream, so nothing may change downstream — in
    particular no document may be restamped merely because the update ran on a
    later day. A dirty tree after a no-op update is noise every project would
    have to commit or revert, every time."""
    status = _git("status", "--porcelain", cwd=no_op_update)
    assert status == "", status


@pytest.fixture(scope="module")
def rej_update(tmp_path_factory):
    """generate -> commit -> the template changes ONE non-document file ->
    `copier update --conflict rej` a day later. Yields the project.

    `--conflict rej` is copier's other documented mode: what fails to merge is
    left as `<file>.rej` beside the file instead of inline markers. Every
    governed document's stamp line is a hunk the update's patch carries, so a
    stamp written in one of copier's renders and not in another fails to apply
    there (measured: one `.rej` per document when the copy task skipped the
    real project)."""
    mp = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("copier_rej_update")
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    mp.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    try:
        template = _clone_template(work / "template", work)
        generated_epoch, _ = doc_stamps.epoch_after_newest_stamp(template, days=1)
        update_epoch, _ = doc_stamps.epoch_after_newest_stamp(template, days=2)
        project = work / "proj"
        with doc_stamps.pinned_day(generated_epoch):
            copier.run_copy(
                str(template),
                str(project),
                data={"project_name": "demo_proj", "frontend_stack": "none"},
                defaults=True,
                vcs_ref="HEAD",
                unsafe=True,
                quiet=True,
            )
            _git("init", "--quiet", "-b", "main", cwd=project)
            _git("add", "-A", cwd=project)
            _git("commit", "--quiet", "-m", "generated from keel", cwd=project)
        editorconfig = template / ".editorconfig"
        editorconfig.write_text(editorconfig.read_text() + _UPSTREAM_EDIT)
        with doc_stamps.pinned_day(update_epoch):
            _git("add", "-A", cwd=template)
            _git("commit", "--quiet", "-m", "template improves", cwd=template)
            copier.run_update(
                str(project),
                defaults=True,
                overwrite=True,
                vcs_ref="HEAD",
                unsafe=True,
                quiet=True,
                conflict="rej",
            )
        yield project
    finally:
        mp.undo()


def test_a_rej_mode_update_leaves_no_rejects_and_touches_no_document(rej_update):
    rejects = sorted(str(p.relative_to(rej_update)) for p in rej_update.rglob("*.rej"))
    assert rejects == [], rejects
    changed = sorted(
        line[3:]
        for line in _git(
            "status", "--porcelain", "--untracked-files=all", cwd=rej_update
        ).splitlines()
    )
    assert changed == [".copier-answers.yml", ".editorconfig"], changed


# --- retirement: what an update must REMOVE when an answer changes -------------
#
# `_exclude` is a GENERATION-time filter and nothing more. On update copier renders
# the old template copy with the UNION of the old and new excludes — deliberately,
# "to prevent deletion" (copier/_main.py) — so an excluded path is never retired,
# only never created. Retirement needs `_migrations`, which is a separate mechanism
# with a separate trust requirement; both halves are pinned here.


@pytest.fixture(scope="module")
def restacked(tmp_path_factory):
    """generate with one frontend stack -> commit -> `copier update` to the other.

    The ordinary reason anyone re-answers a question, and the case `_exclude`
    structurally cannot handle. Yields (project, refusal), where `refusal` is the
    error from the deliberate no-trust attempt made first: `_check_unsafe` is the
    very first statement of `run_update`, so that attempt cannot have mutated
    anything, and folding it in here buys the trust assertion without a second
    ~15s generate/commit cycle.
    """
    mp = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("copier_restack")
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    mp.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    try:
        template = _clone_template(work / "template", work)
        project = work / "proj"
        copier.run_copy(
            str(template),
            str(project),
            data={"project_name": "demo_proj", "frontend_stack": "react-vite"},
            defaults=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
        _git("init", "--quiet", "-b", "main", cwd=project)
        _git("add", "-A", cwd=project)
        _git("commit", "--quiet", "-m", "generated from keel", cwd=project)

        with pytest.raises(copier.errors.UnsafeTemplateError) as refusal:
            copier.run_update(
                str(project),
                defaults=True,
                overwrite=True,
                data={"frontend_stack": "astro"},
                vcs_ref="HEAD",
                unsafe=False,
                quiet=True,
            )

        copier.run_update(
            str(project),
            defaults=True,
            overwrite=True,
            data={"frontend_stack": "astro"},
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
        yield project, refusal.value
    finally:
        mp.undo()


def test_update_retires_the_frontend_stack_the_new_answer_declined(restacked):
    """The declined stack must be GONE, not merely un-recreated."""
    project, _ = restacked
    assert (project / "src" / "frontend" / "astro").is_dir()
    assert not (project / "src" / "frontend" / "react-vite").exists(), (
        "`copier update` left the previously-chosen frontend on disk while "
        ".copier-answers.yml says the project uses the other one — _exclude cannot "
        "retire a path, so this needs a mirroring _migrations entry"
    )


def test_restacked_project_records_only_the_new_answer(restacked):
    """Disk and answers must agree; a stale tree with a fresh answers file is the
    same defect wearing a disguise."""
    project, _ = restacked
    assert _answers(project)["frontend_stack"] == "astro"


def test_restacked_project_still_passes_its_own_gate(restacked):
    """The real judge, and why this matters beyond tidiness: a stale stack leaves
    files of the old stack and a stack config/project.json does not declare, which check_structure reports as errors. The project's own gate goes red
    through no act of its own."""
    project, _ = restacked
    r = subprocess.run(
        [sys.executable, "scripts/check_structure.py"],
        cwd=str(project),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_update_without_trust_refuses_a_template_carrying_migrations(restacked):
    """Retirement is not free: `_migrations` run arbitrary commands, so copier classes
    the template as unsafe and `copier update` now REFUSES without `--trust` instead of
    silently skipping them. That makes `--trust` part of the documented update command
    rather than a nicety — pinned here so the docs and the behaviour cannot drift.
    Generation needs it too, for `_tasks` rather than `_migrations`
    (docs/adr/keel/K-0010-generation-needs-trust-to-stamp-docs.md); that refusal is pinned in
    test_copier_generation.py."""
    _, refusal = restacked
    assert "migrations" in str(refusal)


def _update(project, **data):
    copier.run_update(
        str(project),
        defaults=True,
        overwrite=True,
        data=data,
        vcs_ref="HEAD",
        unsafe=True,
        quiet=True,
    )


def _ci_files(project):
    """{adapter name: bytes} for each CI adapter file in *project*."""
    return {
        name: path.read_bytes()
        for name, path in sorted(ci_adapters.present(project).items())
    }


def _structure_rc(project):
    r = subprocess.run(
        [sys.executable, "scripts/check_structure.py"],
        cwd=str(project),
        capture_output=True,
        text=True,
    )
    return r.returncode, r.stdout + r.stderr


@pytest.fixture(scope="module")
def ci_rechosen(tmp_path_factory):
    """Two projects re-answering ci_pipeline through `copier update`.

    The first is generated with github, updated to gitlab, updated to gitlab
    again, then back to github, committing after each. The second is generated
    with both and the project replaces .gitlab-ci.yml with its own file, which
    carries no marker line, before updating to github. Yields {stage: (answers,
    adapter files, git status, check_structure rc and output, parity faults)} plus the
    second project's own file and its state after the update."""
    mp = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("copier_ci_rechosen")
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    mp.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))

    def generate(project, answer):
        copier.run_copy(
            str(template),
            str(project),
            data={
                "project_name": "demo_proj",
                "frontend_stack": "none",
                "ci_pipeline": answer,
            },
            defaults=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
        _git("init", "--quiet", "-b", "main", cwd=project)
        _git("add", "-A", cwd=project)
        _git("commit", "--quiet", "-m", "generated from keel", cwd=project)

    def state(project):
        status = _git("status", "--porcelain", cwd=project)
        record = (
            _answers(project)["ci_pipeline"],
            _ci_files(project),
            status,
            _structure_rc(project),
            ci_adapters.parity_faults(project),
        )
        _git("add", "-A", cwd=project)
        if status:
            _git("commit", "--quiet", "-m", "update", cwd=project)
        return record

    try:
        template = _clone_template(work / "template", work)
        stages = {}
        moved = work / "moved"
        generate(moved, "github")
        stages["generated github"] = state(moved)
        for stage, answer in (
            ("to gitlab", "gitlab"),
            ("gitlab again", "gitlab"),
            ("back to github", "github"),
        ):
            _update(moved, ci_pipeline=answer)
            stages[stage] = state(moved)

        owned = work / "owned"
        generate(owned, "both")
        own = (
            b"# the project's own GitLab pipeline\nlint:\n  script:\n    - make lint\n"
        )
        (owned / ".gitlab-ci.yml").write_bytes(own)
        _git("commit", "--quiet", "-am", "our own gitlab pipeline", cwd=owned)
        _update(owned, ci_pipeline="github")
        stages["own file, to github"] = state(owned)
        yield stages, own
    finally:
        mp.undo()


def test_update_moves_a_project_between_ci_adapters(ci_rechosen):
    """Re-answering ci_pipeline retires the keel adapter not chosen and
    delivers the chosen one: disk and answers agree at every stage, the
    delivered adapter runs config/project.json ci_pipeline.steps, and the
    project's own check_structure stays green."""
    stages, _ = ci_rechosen
    want = {
        "generated github": ["github"],
        "to gitlab": ["gitlab"],
        "gitlab again": ["gitlab"],
        "back to github": ["github"],
    }
    for stage, adapters in want.items():
        answer, files, _, (rc, out), faults = stages[stage]
        assert answer == adapters[0], (stage, answer)
        assert faults == [], (stage, faults)
        assert sorted(files) == adapters, (stage, sorted(files))
        assert rc == 0, (stage, out)
    scheduled = ".github/workflows/scheduled.yml"
    assert " D %s\n" % scheduled in stages["to gitlab"][2], stages["to gitlab"][2]
    # git names an untracked folder whole: GitLab's project tracked none of it.
    assert "?? .github/\n" in stages["back to github"][2], stages["back to github"][2]
    for stage in ("to gitlab", "back to github"):
        assert stages[stage][2], "%s changed nothing in the tree" % stage


def test_a_repeated_ci_answer_update_changes_nothing(ci_rechosen):
    """The retirement migration runs on every update whose answer declines
    github; with ci.yml already gone it must be a no-op, so a second update
    to the same answer leaves the tree clean and the adapter's bytes alone."""
    stages, _ = ci_rechosen
    assert stages["gitlab again"][2] == ""
    assert stages["gitlab again"][1] == stages["to gitlab"][1]


def test_update_keeps_a_ci_file_the_project_wrote_itself(ci_rechosen):
    """A `.gitlab-ci.yml` with no `# keel-adapter: gitlab` line is the
    project's own, so declining gitlab keeps it byte-identical: the marker is
    the only licence the migration has to delete."""
    stages, own = ci_rechosen
    answer, files, status, (rc, out), faults = stages["own file, to github"]
    assert faults == [], faults
    assert answer == "github"
    assert files.get("gitlab") == own, sorted(files)
    assert "github" in files
    assert ".gitlab-ci.yml" not in status, status
    assert rc == 0, out


def _update_stderr(project, work, **data):
    """`copier update` of *project* to *data*, with what its migrations wrote
    to stderr: they inherit the file descriptor, so it is captured there."""
    log = work / ("stderr-%s.log" % project.name)
    saved = os.dup(2)
    try:
        with open(str(log), "wb") as fh:
            os.dup2(fh.fileno(), 2)
            try:
                _update(project, **data)
            finally:
                os.dup2(saved, 2)
    finally:
        os.close(saved)
    return log.read_text("utf-8")


_CI_EDIT = "# a line the project added\n"
_OWN_GITLAB = (
    b"# the project's own GitLab pipeline\nlint:\n  script:\n    - make lint\n"
)


@pytest.fixture(scope="module")
def ci_declined(tmp_path_factory):
    """Projects whose update declines an adapter, generated with both, each
    with the declined adapter edited or left as keel rendered it, committed,
    then updated, two generated before the ci_pipeline question, and a github
    project that wrote its own .gitlab-ci.yml, updated to github again. Yields
    {(answer, kind): (declined path, its bytes before, its bytes after or None
    when it is gone, stderr, parity faults)}."""
    mp = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("copier_ci_declined")
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    mp.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    paths = ci_adapters.pipeline(_ROOT)["adapters"]
    cases = [
        ("gitlab", "edited", "both", "HEAD"),
        ("gitlab", "unedited", "both", "HEAD"),
        ("github", "edited", "both", "HEAD"),
        ("github", "unedited", "both", "HEAD"),
        ("gitlab", "pre-question edited", None, None),
        ("gitlab", "pre-question unedited", None, None),
        ("github", "own, never chosen", "github", "HEAD"),
    ]
    try:
        template = _clone_template(work / "template", work)
        # The parent of the commit that gave ci.yml its marker line, which is
        # older than the ci_pipeline question: a project generated there has
        # neither.
        added = _git(
            "log",
            "--reverse",
            "--format=%H",
            "-S",
            ci_adapters.marker(_ROOT, "github"),
            "--",
            paths["github"],
            cwd=template,
        ).split()[0]
        found = {}
        for answer, kind, start, ref in cases:
            project = work / ("%s-%s" % (answer, kind))
            data = {"project_name": "demo_proj", "frontend_stack": "none"}
            if start:
                data["ci_pipeline"] = start
            copier.run_copy(
                str(template),
                str(project),
                data=data,
                defaults=True,
                vcs_ref=ref or added + "^",
                unsafe=True,
                quiet=True,
            )
            _git("init", "--quiet", "-b", "main", cwd=project)
            _git("add", "-A", cwd=project)
            _git("commit", "--quiet", "-m", "generated from keel", cwd=project)
            declined = paths["github" if answer == "gitlab" else "gitlab"]
            if kind == "own, never chosen":
                (project / declined).write_bytes(_OWN_GITLAB)
                _git("add", declined, cwd=project)
                _git("commit", "--quiet", "-m", "our own pipeline", cwd=project)
            elif not kind.endswith(" unedited") and kind != "unedited":
                with (project / declined).open("a") as fh:
                    fh.write(_CI_EDIT)
                _git("commit", "--quiet", "-am", "our edit", cwd=project)
            before = (project / declined).read_bytes()
            err = _update_stderr(project, work, ci_pipeline=answer)
            found[(answer, kind)] = (
                declined,
                before,
                (project / declined).read_bytes()
                if (project / declined).exists()
                else None,
                err,
                ci_adapters.parity_faults(project),
            )
        yield found
    finally:
        mp.undo()


@pytest.mark.parametrize("answer", ["gitlab", "github"])
def test_an_update_never_deletes_the_declined_adapter_the_project_edited(
    ci_declined, answer
):
    """Declining an adapter the project edited keeps it byte-identical, though
    it still carries keel's marker line, and one stderr line names it and what
    to do; the one left as keel rendered it (a `.jinja` twin for gitlab) is
    removed and nothing is said."""
    path, before, after, err, faults = ci_declined[(answer, "edited")]
    assert after == before, "the edited %s was not kept as it was:\n%s" % (path, err)
    lines = [line for line in err.splitlines() if line.startswith("kept " + path)]
    assert len(lines) == 1, err
    assert "the project edited it" in lines[0], lines
    assert "git rm %s" % path in lines[0], lines
    assert faults == [], faults
    path, before, after, err, faults = ci_declined[(answer, "unedited")]
    assert after is None, "the unedited %s survived:\n%s" % (path, err)
    assert path not in err, err
    assert faults == [], faults


def test_a_ci_yml_from_before_the_marker_is_judged_by_its_edit_not_its_line(
    ci_declined,
):
    """A project generated before the ci_pipeline question has a ci.yml with
    no marker line. Moved to gitlab, the edited one is kept with one stderr
    line saying it predates the marker, that the edit is why it stays, and
    that its GitHub steps run beside the GitLab job until `git rm`; the
    unedited one copier removes before any migration runs, silently."""
    path, before, after, err, faults = ci_declined[("gitlab", "pre-question edited")]
    assert ci_adapters.marker(_ROOT, "github").encode() not in before, before
    assert after == before, "the edited %s was not kept as it was:\n%s" % (path, err)
    lines = [line for line in err.splitlines() if line.startswith("kept " + path)]
    assert len(lines) == 1, err
    assert "keel did not write it" not in lines[0], lines
    assert "because keel wrote it before that line existed" in lines[0], lines
    assert "and the project edited it" in lines[0], lines
    assert "github steps beside the job of the adapter it chooses now" in lines[0], (
        lines
    )
    assert "git rm %s" % path in lines[0], lines
    assert faults == [], faults
    path, before, after, err, faults = ci_declined[("gitlab", "pre-question unedited")]
    assert after is None, "the unedited %s survived:\n%s" % (path, err)
    assert path not in err, err
    assert faults == [], faults


def test_an_update_says_nothing_of_a_ci_file_no_answer_ever_chose(ci_declined):
    """A github project that wrote its own .gitlab-ci.yml, updated github to
    github: ci_pipeline never chose gitlab, so the file is kept byte-identical
    and no line says ci_pipeline no longer chooses it."""
    path, before, after, err, faults = ci_declined[("github", "own, never chosen")]
    assert after == before == _OWN_GITLAB, err
    assert path not in err, err
    assert "no longer chooses" not in err, err
    assert faults == [], faults


@pytest.fixture(scope="module")
def unshowcased(tmp_path_factory):
    """generate WITH the showcase -> commit -> `copier update` declining it.

    The other reason anyone re-answers: a project that took the bundled demo to see
    how the thing works, then wants it gone. `_exclude` cannot deliver that — the
    tree already has the files — so this is the live proof for the showcase
    migrations, in the same shape as `restacked`. Kept as a separate module-scoped
    fixture rather than folded into that one because a project cannot restack its
    frontend and drop the showcase in a single update without conflating which
    answer removed what.
    """
    mp = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("copier_unshowcase")
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    mp.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    try:
        template = _clone_template(work / "template", work)
        project = work / "proj"
        copier.run_copy(
            str(template),
            str(project),
            data={
                "project_name": "demo_proj",
                "frontend_stack": "react-vite",
                "showcase": True,
            },
            defaults=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
        assert (project / "src" / "backend" / "showcase").is_dir(), (
            "the fixture must start FROM a project that has the showcase, or the "
            "retirement below proves nothing"
        )
        _git("init", "--quiet", "-b", "main", cwd=project)
        _git("add", "-A", cwd=project)
        _git("commit", "--quiet", "-m", "generated from keel", cwd=project)

        copier.run_update(
            str(project),
            defaults=True,
            overwrite=True,
            data={"showcase": False},
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
        yield project
    finally:
        mp.undo()


def test_update_retires_the_showcase_the_new_answer_declined(unshowcased):
    """Every part of it, not just the package: a half-retired showcase leaves a REST
    app importing a router that is gone, or a `site-static` target calling a deleted
    exporter. Both are silent until someone runs them."""
    survivors = [
        p
        for p in (
            "src/backend/showcase",
            "api/rest_fastapi/showcase_api.py",
            "scripts/jobs/export_showcase_static.py",
            "scripts/jobs/build_llms_txt.py",
            "tests/unit/backend/test_showcase.py",
            "tests/integration/test_showcase_content_scan.py",
            "tests/integration/test_showcase_repo.py",
            "tests/integration/test_showcase_api.py",
            "tests/integration/test_showcase_live_levels.py",
            "tests/unit/scripts/test_export_showcase_static.py",
            "tests/unit/scripts/test_build_llms_txt.py",
            "docs/guides/showcase-site.md",
        )
        if (unshowcased / p).exists()
    ]
    assert not survivors, (
        "`copier update` recorded showcase=false but left these on disk: %s" % survivors
    )


def test_retiring_the_showcase_keeps_what_never_depended_on_it(unshowcased):
    """The migrations must not over-reach. The corpus outlives the showcase — mcp/,
    the agents and scripts/query_corpus.py all read wiki/corpus.json — so deleting
    its producers along with the demo would break working surfaces to tidy up an
    unrelated one. (`wiki/corpus.json` itself is not asserted here: it is a generated
    view no project ships, built by `make site-data`. That no migration deletes it is
    pinned in test_copier_generation.py, where copier.yml is already parsed.)"""
    for kept in (
        "mcp",
        "agents",
        "api/rest_fastapi/aad",
        "scripts/query_corpus.py",
        "scripts/jobs/build_corpus.py",
        "scripts/jobs/link_corpus.py",
        "scripts/jobs/check_corpus.py",
        "src/backend/example_feature",
        "src/frontend/react-vite",
    ):
        assert (unshowcased / kept).exists(), (
            "%s does not depend on the showcase but the retirement removed it" % kept
        )


def test_unshowcased_project_records_the_new_answer_and_passes_its_own_gate(
    unshowcased,
):
    """Disk and answers agree, and the project's own gate is the judge of that."""
    assert _answers(unshowcased)["showcase"] is False
    r = subprocess.run(
        [sys.executable, "scripts/check_structure.py"],
        cwd=str(unshowcased),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr


# --- update reaches a fixed point (docs/guides/idempotency.md §6) ----------------


@pytest.fixture(scope="module", params=["github", "gitlab", "both"])
def unmoved(tmp_path_factory, request):
    """A project generated, committed, and then UPDATED against the very revision
    it was generated from, once per ci_pipeline answer: each answer ships a
    different CI adapter set and runs a different retirement migration on
    update. Yields the project path, with git clean-or-not as the whole
    assertion below."""
    mp = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("copier_update_noop")
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    mp.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    try:
        template = _clone_template(work / "template", work)
        project = work / "proj"
        copier.run_copy(
            str(template),
            str(project),
            data={
                "project_name": "demo_proj",
                "frontend_stack": "none",
                "ci_pipeline": request.param,
            },
            defaults=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
        _git("init", "--quiet", "-b", "main", cwd=project)
        _git("add", "-A", cwd=project)
        _git("commit", "--quiet", "-m", "generated from keel", cwd=project)
        copier.run_update(
            str(project),
            defaults=True,
            overwrite=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
        yield project
    finally:
        mp.undo()


def test_updating_a_project_already_on_this_revision_changes_nothing(unmoved):
    """Running the upgrade channel when there is nothing to deliver must be a
    no-op, or nobody can safely run it to find out. The assertion is the project's
    own git status: an update that rewrote a file it did not need to would show
    here even if copier reported success."""
    assert _git("status", "--porcelain", cwd=unmoved) == "", (
        "`copier update` against the recorded revision dirtied the working tree"
    )


def test_the_noop_update_leaves_the_recorded_revision_alone(unmoved):
    """The other half: a no-op must not quietly advance `_commit` either, or the
    next real update starts from a revision this project never received."""
    assert _answers(unmoved)["_commit"], "the answers file lost its revision"


# ---- a stamp-only conflict, resolved by the update's own migration ----------
# A toy template, not a keel clone, so the test owns every date it asserts and
# runs in seconds. v1 has no restamp task, as keel before 3bc2f8a had none, so
# the base, the project and v2 each carry their own stamp, which is the shape
# that conflicts. The resolver and the modules it imports are copied from
# this working tree, so the job under test is the one being edited.
_TOY_JOB = "scripts/jobs/resolve_stamp_conflicts.py"
_TOY_SHIPPED = (
    _TOY_JOB,
    "config/project.json",
)
_TOY_MIGRATION = (
    "_migrations:\n"
    '  - command: ["{{ _copier_python }}", "%s", "--quiet"]\n'
    "    when: \"{{ _stage == 'after' }}\"\n" % _TOY_JOB
)


def _toy_doc(date, body="body line"):
    return (
        "---\ntitle: t\nowner: TBD\nupdated: %s\n---\n\n# t\n\n"
        "First paragraph.\n\nSecond paragraph.\n\nThird paragraph.\n\n"
        "%s\n" % (date, body)
    )


@pytest.fixture
def stamp_conflicted(tmp_path, monkeypatch):
    """(project, env): a toy project generated at v1, whose own commit moved
    docs/a.md's stamp (only) and docs/b.md's stamp and body line, updated with
    `conflict="inline"` to a v2 that moved the same lines its own way."""
    work = tmp_path / "work"
    work.mkdir()
    git_vars = hermetic_git.git_env_vars(work)
    for var, value in git_vars.items():
        monkeypatch.setenv(var, value)
    monkeypatch.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    template = tmp_path / "toy-template"
    template.mkdir()
    (template / "copier.yml").write_text("project_name:\n  type: str\n  default: toy\n")
    (template / "{{ _copier_conf.answers_file }}.jinja").write_text(
        "{{ _copier_answers|to_nice_yaml -}}\n"
    )
    script_copy.copy_with_imports(template, _ROOT, _TOY_SHIPPED)
    (template / "docs").mkdir()
    (template / "docs/a.md").write_text(_toy_doc("2026-01-01"))
    (template / "docs/b.md").write_text(_toy_doc("2026-01-01"))
    _git("init", "--quiet", "-b", "main", cwd=template)
    _git("add", "-A", cwd=template)
    _git("commit", "--quiet", "-m", "v1", cwd=template)
    _git("tag", "v1", cwd=template)

    (template / "docs/a.md").write_text(_toy_doc("2026-02-02"))
    (template / "docs/b.md").write_text(
        _toy_doc("2026-02-02", "body line, the template's way")
    )
    with (template / "copier.yml").open("a") as fh:
        fh.write(_TOY_MIGRATION)
    _git("commit", "--quiet", "-am", "v2", cwd=template)
    _git("tag", "v2", cwd=template)

    project = tmp_path / "toy-project"
    with plumbum.local.env(**git_vars):
        copier.run_copy(
            str(template), str(project), defaults=True, vcs_ref="v1", quiet=True
        )
    _git("init", "--quiet", "-b", "main", cwd=project)
    _git("add", "-A", cwd=project)
    _git("commit", "--quiet", "-m", "generated at v1", cwd=project)
    (project / "docs/a.md").write_text(_toy_doc("2026-03-03"))
    (project / "docs/b.md").write_text(
        _toy_doc("2026-03-03", "body line, the project's way")
    )
    _git("commit", "--quiet", "-am", "the project touches both", cwd=project)

    with plumbum.local.env(**git_vars):
        copier.run_update(
            str(project),
            vcs_ref="v2",
            conflict="inline",
            unsafe=True,
            defaults=True,
            overwrite=True,
            quiet=True,
        )
    return project, hermetic_git.git_env(work)


def test_a_real_update_resolves_a_stamp_only_conflict_and_keeps_a_content_one(
    stamp_conflicted,
):
    """The migration is wired into copier.yml's shape and runs after copier's
    merge: a document that conflicts only on its stamp ends merged at the later
    date, one that also conflicts on content keeps copier's markers, and a
    second run of the job in the project changes nothing."""
    project, env = stamp_conflicted
    a = (project / "docs/a.md").read_text()
    assert not [
        ln for ln in a.splitlines() if ln.startswith(("<<<<<<<", "=======", ">>>>>>>"))
    ], a
    assert "\nupdated: 2026-03-03\n" in a, a
    unmerged = sorted(
        {
            ln.split("\t", 1)[1]
            for ln in _git("ls-files", "-u", cwd=project).splitlines()
        }
    )
    assert unmerged == ["docs/b.md"], unmerged
    b = (project / "docs/b.md").read_text()
    assert "<<<<<<< before updating\nbody line, the project's way\n" in b, b
    assert ">>>>>>> after updating\n" in b, b

    index = project / ".git" / "index"
    before = (
        a,
        b,
        index.read_bytes(),
        index.stat().st_mtime_ns,
    )
    again = subprocess.run(
        [sys.executable, _TOY_JOB, "--quiet"],
        cwd=str(project),
        env=env,
        capture_output=True,
        text=True,
    )
    assert again.returncode == 0, again.stderr
    left = exit_line.read(again.stderr).before
    assert left == "left docs/b.md: more than one hunk\n", again.stderr
    after = (
        (project / "docs/a.md").read_text(),
        (project / "docs/b.md").read_text(),
        index.read_bytes(),
        index.stat().st_mtime_ns,
    )
    assert after == before


_RULES_EDIT = "\nA rule this project wrote into its own agent-rules file.\n"
_NESTED_RULES = "docs/AGENT.md"
# What the newer template changed in the renamed files: a line far from the
# project's edit, and, in one more file, the line the project changed too.
_RULES_ADDED = "\nA rule the newer template added.\n"
_CLASHING_RULES = "ops/AGENT.md"
_CLASH = "\n%s line at the end, where both sides wrote one.\n"


def _after_the_heading(text, added):
    """*text* with *added* under its first `# ` heading."""
    head, sep, rest = text.partition("\n# ")
    title, newline, body = rest.partition("\n")
    assert sep and newline, text[:200]
    return head + sep + title + newline + added + body


@pytest.fixture(scope="module")
def renamed_rules(tmp_path_factory):
    """A project generated while the rules file was AGENT.md and CLAUDE.md a
    symlink to it, the project's edit to two of them (the root's and one below it), then `copier update` to a
    template that names the file AGENTS.md and holds CLAUDE.md as a regular
    one-line import. Yields the project directory and the update's stderr."""
    mp = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("copier_rules_rename")
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    mp.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    try:
        template = _clone_template(work / "template", work)
        generated_epoch, _ = doc_stamps.epoch_after_newest_stamp(template, days=1)
        update_epoch, _ = doc_stamps.epoch_after_newest_stamp(template, days=2)
        new_head = _git("rev-parse", "HEAD", cwd=template).strip()

        # the template as it was: AGENT.md everywhere, and each CLAUDE.md a link to it
        rules = [
            line
            for line in _git("ls-files", cwd=template).splitlines()
            if line.endswith("AGENTS.md")
        ]
        for name in rules:
            old_name = name[: -len("AGENTS.md")] + "AGENT.md"
            _git("mv", name, old_name, cwd=template)
            link = template / (name[: -len("AGENTS.md")] + "CLAUDE.md")
            link.unlink()
            link.symlink_to("AGENT.md")
        _git("add", "-A", cwd=template)
        _git("commit", "--quiet", "-m", "the old rules file name", cwd=template)

        project = work / "proj"
        with doc_stamps.pinned_day(generated_epoch):
            copier.run_copy(
                str(template),
                str(project),
                data={"project_name": "demo_proj", "frontend_stack": "none"},
                defaults=True,
                vcs_ref="HEAD",
                unsafe=True,
                quiet=True,
            )
            _git("init", "--quiet", "-b", "main", cwd=project)
            _git("add", "-A", cwd=project)
            _git("commit", "--quiet", "-m", "generated from keel", cwd=project)
            for name in ("AGENT.md", _NESTED_RULES):
                old = project / name
                old.write_text(old.read_text() + _RULES_EDIT)
            old = project / _CLASHING_RULES
            old.write_text(old.read_text() + _CLASH % "The project's")
            _git("add", "-A", cwd=project)
            _git("commit", "--quiet", "-m", "my rules", cwd=project)

        # the template as it is now
        for name in rules:
            old_name = name[: -len("AGENTS.md")] + "AGENT.md"
            claude = name[: -len("AGENTS.md")] + "CLAUDE.md"
            _git("rm", "-q", "-f", old_name, claude, cwd=template)
            _git("checkout", new_head, "--", name, claude, cwd=template)
        for old_name in ("AGENT.md", _NESTED_RULES):
            new = template / old_name.replace("AGENT.md", "AGENTS.md")
            new.write_text(_after_the_heading(new.read_text(), _RULES_ADDED))
        new = template / _CLASHING_RULES.replace("AGENT.md", "AGENTS.md")
        new.write_text(new.read_text() + _CLASH % "The template's")
        _git("add", "-A", cwd=template)
        _git("commit", "--quiet", "-m", "the new rules file name", cwd=template)

        with doc_stamps.pinned_day(update_epoch):
            stderr = _update_stderr(project, work)
        yield project, stderr
    finally:
        mp.undo()


def test_an_update_carries_an_edited_rules_file_to_its_new_name(renamed_rules):
    """The project's edit to the root and to a nested AGENT.md survives in the
    AGENTS.md beside it with what the template changed there, stamp included,
    and no conflict; no AGENT.md is left anywhere."""
    project, _stderr = renamed_rules
    assert list(project.rglob("AGENT.md")) == []
    for name in ("AGENTS.md", _NESTED_RULES.replace("AGENT.md", "AGENTS.md")):
        text = (project / name).read_text()
        assert text.endswith(_RULES_EDIT), name
        assert _RULES_ADDED in text, name
        assert not conflict_guard.has_conflict(text), name


def test_a_line_the_project_and_the_template_both_changed_is_a_conflict_in_the_new_file(
    renamed_rules,
):
    project, _stderr = renamed_rules
    new = _CLASHING_RULES.replace("AGENT.md", "AGENTS.md")
    text = (project / new).read_text()
    assert conflict_guard.has_conflict(text), text[-400:]
    ours, theirs = (_CLASH.strip() % who for who in ("The project's", "The template's"))
    assert text.index(ours) < text.index("\n=======\n") < text.index(theirs)
    assert _conflicted_files(project) == [new]


def test_an_update_names_each_carried_rules_file_on_stderr(renamed_rules):
    """An unedited AGENT.md is renamed without a word; an edited one is named,
    and named again after the lines of every other migration."""
    _project, stderr = renamed_rules
    lines = stderr.splitlines()
    first = [ln for ln in lines if ln.startswith("carried ")]
    last = [ln for ln in lines if ln.startswith("this update carried ")]
    clash = "carried %s to %s" % (
        _CLASHING_RULES,
        _CLASHING_RULES.replace("AGENT.md", "AGENTS.md"),
    )
    for said in (first, last):
        assert len(said) == 3, stderr
        assert any("carried AGENT.md to AGENTS.md" in ln for ln in said)
        assert any("carried %s" % _NESTED_RULES in ln for ln in said)
        assert ["conflict in" in ln or "holds a conflict" in ln for ln in said] == [
            clash in ln for ln in said
        ], said
    kept = [i for i, ln in enumerate(lines) if ln.startswith("kept ")]
    assert lines.index(last[0]) > max(kept + [lines.index(first[-1])])


def test_an_update_replaces_every_claude_md_link_with_the_one_line_import(
    renamed_rules,
):
    """Each CLAUDE.md ends as a regular file holding the import, not a link, and
    no AGENT.md is written through an old link."""
    project, _stderr = renamed_rules
    stubs = list(project.rglob("CLAUDE.md"))
    assert len(stubs) > 10
    for claude in stubs:
        assert not claude.is_symlink(), claude
        assert claude.read_bytes() == b"@AGENTS.md\n", claude


def test_an_updated_project_still_passes_its_own_structure_gate(renamed_rules):
    """Its one error is the conflict, until a person resolves that."""
    project, _stderr = renamed_rules
    new = project / _CLASHING_RULES.replace("AGENT.md", "AGENTS.md")
    rc, out = _structure_rc(project)
    errors = [ln for ln in out.splitlines() if ln.startswith("ERROR ")]
    assert rc == 1 and len(errors) == 1, out
    assert "ops/AGENTS.md" in errors[0] and "merge-conflict marker" in errors[0]
    conflicted = new.read_text()
    marks = ("<" * 7, "=" * 7, ">" * 7)
    kept = [
        ln for ln in conflicted.splitlines(keepends=True) if not ln.startswith(marks)
    ]
    try:
        new.write_text("".join(kept))
        rc, out = _structure_rc(project)
    finally:
        new.write_text(conflicted)
    assert rc == 0, out


_OWN_PAGES = b"name: our own pages\non: push\njobs: {}\n"
_OWN_FILES = {
    ".github/workflows/pages.yml": _OWN_PAGES,
    "src/frontend/notes.txt": b"the project's own notes\n",
    "docs/design/keel-hardening-plan.md": b"# our own plan\n",
    "tests/integration/test_copier_update.py": b"# our own test\n",
}


@pytest.fixture(scope="module")
def own_paths(tmp_path_factory):
    """A project generated with frontend_stack none that wrote, at paths a
    retirement migration names, files of its own, then updated with the same
    answer. Yields the project."""
    mp = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("copier_own_paths")
    for var, value in hermetic_git.git_env_vars(work).items():
        mp.setenv(var, value)
    mp.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    try:
        template = _clone_template(work / "template", work)
        project = work / "proj"
        copier.run_copy(
            str(template),
            str(project),
            data={"project_name": "demo_proj", "frontend_stack": "none"},
            defaults=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
        _git("init", "--quiet", "-b", "main", cwd=project)
        _git("add", "-A", cwd=project)
        _git("commit", "--quiet", "-m", "generated from keel", cwd=project)
        for rel, body in _OWN_FILES.items():
            (project / rel).parent.mkdir(parents=True, exist_ok=True)
            (project / rel).write_bytes(body)
        _git("add", "-A", cwd=project)
        _git("commit", "--quiet", "-m", "our own files", cwd=project)
        _update(project, frontend_stack="none")
        yield project
    finally:
        mp.undo()


@pytest.mark.parametrize("rel", sorted(_OWN_FILES))
def test_an_update_keeps_a_file_the_project_wrote_at_a_retired_path(own_paths, rel):
    """A retirement removes a path only when the previous render wrote it and
    the project left it: the answer `frontend_stack: none` never wrote these,
    so an update with the same answer leaves each byte as the project wrote it."""
    assert (own_paths / rel).read_bytes() == _OWN_FILES[rel]
