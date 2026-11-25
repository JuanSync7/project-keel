#!/usr/bin/env python3
"""
title: resolve_stamp_conflicts — resolves a copier conflict that is only a document's updated: stamp or the template's stamp insert beside an edited first key
kind: script
layer: n/a
summary: Copier's `after` migration on update, run after every other migration but before the restamp, which stays last. copier's inline update leaves a document conflicted when the project and the template both moved its frontmatter `updated:` value since the project's `_commit` (projects generated before every render was fresh on arrival, and renders that straddled midnight with no SOURCE_DATE_EPOCH: 95 of bedrock-platform's 111 conflicts, measured). `updated:` means touched and both sides touched it, so such a conflict has one right answer: the later date. This job reads `git ls-files -u` (through review_docs' `git_argv`) and, for each unmerged `*.md` path that is a regular file with a project stage (2) and a template stage (3), hands its bytes to `resolve_stamp_conflict`. That resolves only when copier's markers (read with any label) make exactly one hunk, each side of it is one line, that line is the frontmatter `updated:` value on both sides as review_docs' `updated_span` reads it, the two sides differ in nothing else, and both values are real calendar dates (four digits, two, two); the diff3 base section is ignored. Both rules read a date only from a text whose closed frontmatter block has exactly one top-level `updated:` key (the base, stage 2, stage 3 and the work tree's project side in the second rule), refuse a second key with its own reason, and carry the later date as the token itself, never re-rendered. A second rule resolves the conflict a project that edited its first frontmatter key (`title:`) meets, where the template's stamp insert sits directly above the edited line and the two are one hunk. It reads the base (stage 1), the template (stage 3) and the project (stage 2), and resolves only when the markers make exactly one hunk, the template is the base plus exactly one `schema: <family>/<n>` line as the first key and nothing else (its `updated:` value may or may not differ from the base's), stage 2 has a closed frontmatter block with no `schema:` key, bare or quoted, and a real `updated:` date, and the work tree's project side is stage 2's text, except that its `updated:` token may be stage 2's or stage 3's, the only two git leaves there. The result is stage 2 with the stamp line as its first key and the later `updated:` token as written and no other change, built from stage 2 and not from the markers. Anything else is refused with a reason and the bytes and the index untouched. Known limits, both left with a reason: a conflict of two hunks (the stamp and a distant `updated:`) and a `.md.jinja` twin. When both rules refuse, the second rule's reason is the one named, unless that rule did not apply (the template is not a stamp insert), in which case the first rule's is. The file is then written atomically (mode kept) as the project's text with the later date, and one `git update-index --index-info` puts its index entry back to stage 0 at stage 2's mode and sha, so it shows as a cleanly merged ` M` file. Every other unmerged path keeps its bytes and its stages and is named on stderr with a reason from the closed vocabulary `REASONS`; a file that is not unmerged is never opened. Exit 0 when every unmerged path was resolved or left with a reason, 2 on a git or write failure. It does not import check_structure, whose copy in a project mid-update may itself be conflicted, and before importing review_docs it asks scripts/jobs/conflict_guard.py whether a module it imports, or a fixed project file those modules declare reading (child_env's config/project.json), holds a hunk: if one does, it names the files and the rerun command (run as a migration with `--finish-with`, the command that finishes the update) and exits 2. Outputs are confined to the project root; an escape exits USAGE before mutation. Internal links and missing targets are allowed. Checks judge paths at call time, not a link swapped before writing.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_stamp_conflicts.py
"""

# 3.6-safe and stdlib-only on purpose: copier runs this under its own
# interpreter in a project that may have no virtualenv yet, and the host
# python3 here is 3.6.
import argparse
import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile

_JOBS = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(_JOBS)
for _dir in (_JOBS, _SCRIPTS):
    if _dir not in sys.path:
        sys.path.insert(0, _dir)
# copier runs this inside a project it has just written; importing the
# siblings below would otherwise leave __pycache__/*.pyc in it (the reason
# restamp_docs.py sets the same flag). Only when run as a script.
if __name__ == "__main__":
    sys.dont_write_bytecode = True

import conflict_guard  # noqa: E402

# Before every import below: copier runs this in a project mid-update,
# where a module it imports may hold conflict markers, and that import
# would die on a SyntaxError traceback naming neither the file nor the
# remedy. Only when run as a script: an importer's imports are its own.
if __name__ == "__main__":
    conflict_guard.exit_if_conflicted(
        __file__,
        os.path.dirname(_SCRIPTS),
        "resolve_stamp_conflicts",
        conflict_guard.job_rerun(
            __file__,
            os.path.dirname(_SCRIPTS),
            sys.argv[1:],
            conflict_guard.finish_with_arg(sys.argv[1:]),
        ),
        search_path=(_JOBS, _SCRIPTS),
    )

import child_env  # noqa: E402
import config_loader  # noqa: E402
import review_docs  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402
from git_tree import PathEscape, confined_path  # noqa: E402

# The closed vocabulary of outcomes. RESOLVED is the only one that writes.
RESOLVED = "resolved"
# Refusals of the pure rule: the bytes are not a stamp-only conflict.
NOT_UTF8 = "not UTF-8"
UNBALANCED = "unbalanced markers"
NO_HUNK = "no conflict hunk"
MORE_THAN_ONE_HUNK = "more than one hunk"
SIDE_NOT_ONE_LINE = "a side is not one line"
LINE_ENDINGS_DIFFER = "line endings differ"
NO_FIELD = "no updated: field"
NOT_THE_STAMP_LINE = "the hunk is not the updated: line"
DIFFERS_OUTSIDE_STAMP = "differs outside the stamp"
UNPARSABLE_DATE = "unparsable date"
DUPLICATE_UPDATED = "more than one updated: key"
# Refusals of the stamp-insert rule, which also reads the template and the base.
NOT_THE_STAMP_INSERT = "the template differs from the base beyond the stamp"
ALREADY_STAMPED = "the project side already has a schema: key"
QUOTED_SCHEMA_KEY = "the project side has a quoted schema: key"
PROJECT_SIDE_DIFFERS = "the work tree's project side is not the index's"
NO_FRONTMATTER = "the project side has no closed frontmatter block"
REFUSALS = (
    NOT_UTF8,
    UNBALANCED,
    NO_HUNK,
    MORE_THAN_ONE_HUNK,
    SIDE_NOT_ONE_LINE,
    LINE_ENDINGS_DIFFER,
    NO_FIELD,
    NOT_THE_STAMP_LINE,
    DIFFERS_OUTSIDE_STAMP,
    UNPARSABLE_DATE,
    DUPLICATE_UPDATED,
    NOT_THE_STAMP_INSERT,
    ALREADY_STAMPED,
    QUOTED_SCHEMA_KEY,
    PROJECT_SIDE_DIFFERS,
    NO_FRONTMATTER,
)
# Skips of a path whose bytes are never read.
NOT_MARKDOWN = "not a Markdown document"
NO_PROJECT_SIDE = "no project side"
NO_TEMPLATE_SIDE = "no template side"
ABSENT = "absent from the work tree"
SYMLINK = "a symlink"
NOT_A_FILE = "not a regular file"
SKIPS = (
    NOT_MARKDOWN,
    NO_PROJECT_SIDE,
    NO_TEMPLATE_SIDE,
    ABSENT,
    SYMLINK,
    NOT_A_FILE,
)
REASONS = (RESOLVED,) + REFUSALS + SKIPS

# `git merge-file` markers, any label: conflict_guard owns the grammar, so the
# guard that refuses a conflicted import and this resolver read one marker set.
_OPEN = conflict_guard.OPEN
_BASE = conflict_guard.BASE
_SPLIT = conflict_guard.SPLIT
_CLOSE = conflict_guard.CLOSE
_MD = ".md"
_DATE_FORMAT = "%Y-%m-%d"
# Every top-level `updated:` key of a block, with or without a value:
# review_docs' `updated_span` reads the first one that has a value, so a
# second key makes "the" date unknowable.
_UPDATED_KEY = re.compile(r"^updated:", re.MULTILINE)
_ISO_TOKEN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_BOM = "\ufeff"
_NULL_SHA = "0" * 40
# The line the template inserts as the first frontmatter key. Read from the
# template's own bytes and not from scripts/corpus_level.py, which this job
# does not import: it may hold a hunk in a project mid-update.
_STAMP_LINE = re.compile(r"schema: [A-Za-z0-9._-]+/[0-9]+")


class JobError(Exception):
    """git failed, or a resolved file could not be written."""


_marker = conflict_guard.marker


def _eol(line):
    if line.endswith("\r\n"):
        return "\r\n"
    return "\n" if line.endswith("\n") else ""


def _hunks(text):
    """(prefix, hunk, suffix) when *text* holds exactly one balanced hunk, where
    hunk is (ours_lines, theirs_lines); else a refusal reason. A `=======` line
    outside a hunk is content (a Markdown setext underline); inside the
    template's side it is ambiguous, so unbalanced."""
    out_lines = []
    hunks = []
    state = None
    ours = theirs = None
    for line in text.splitlines(keepends=True):
        if state is None:
            if _marker(line, _OPEN):
                state, ours, theirs = "ours", [], []
                hunks.append((len(out_lines), ours, theirs))
            elif _marker(line, _BASE) or _marker(line, _CLOSE):
                return UNBALANCED
            else:
                out_lines.append(line)
        elif state == "ours":
            if _marker(line, _BASE):
                state = "base"
            elif _marker(line, _SPLIT):
                state = "theirs"
            elif _marker(line, _OPEN) or _marker(line, _CLOSE):
                return UNBALANCED
            else:
                ours.append(line)
        elif state == "base":
            if _marker(line, _SPLIT):
                state = "theirs"
            elif _marker(line, _OPEN) or _marker(line, _BASE) or _marker(line, _CLOSE):
                return UNBALANCED
        else:
            if _marker(line, _CLOSE):
                state = None
            elif _marker(line, _OPEN) or _marker(line, _BASE) or _marker(line, _SPLIT):
                return UNBALANCED
            else:
                theirs.append(line)
    if state is not None:
        return UNBALANCED
    if not hunks:
        return NO_HUNK
    if len(hunks) > 1:
        return MORE_THAN_ONE_HUNK
    at, ours, theirs = hunks[0]
    return "".join(out_lines[:at]), (ours, theirs), "".join(out_lines[at:])


def _is_date(token):
    """Whether *token* is four digits, a dash, two digits, a dash, two digits and
    a real calendar date. The check only validates: a date written back is
    always the token itself, so a year below 1000 keeps its zero padding."""
    if not _ISO_TOKEN.fullmatch(token):
        return False
    try:
        datetime.datetime.strptime(token, _DATE_FORMAT)
    except ValueError:  # noqa: DROP001 -- False when it is not a calendar date, as documented
        return False
    return True


def _read_updated(text):
    """(span, token, None) for the one top-level `updated:` key in *text*'s
    closed frontmatter block, where span is review_docs' `updated_span` for it
    and token the value text there; (None, None, reason) otherwise, the reason
    NO_FIELD when there is none and DUPLICATE_UPDATED when the block has more
    than one. The one place this module reads a document's date."""
    span = review_docs.updated_span(text)
    if span is None:
        return None, None, NO_FIELD
    offset = len(_BOM) if text.startswith(_BOM) else 0
    # updated_span found a closing line, so the find cannot fail here.
    end = text.find("\n---", offset + 3)
    if len(_UPDATED_KEY.findall(text, offset, end)) > 1:
        return None, None, DUPLICATE_UPDATED
    return span, text[span[0] : span[1]], None


def resolve_stamp_conflict(data):
    """(bytes, RESOLVED) when *data*, a file copier left conflicted, is a
    stamp-only conflict: the project's text with the later of the two
    `updated:` dates and no marker. (None, reason) otherwise, the reason one of
    REFUSALS. Pure: no I/O."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:  # noqa: DROP001 -- NOT_UTF8 is a refusal the caller reports while leaving the conflict untouched
        return None, NOT_UTF8
    parsed = _hunks(text)
    if not isinstance(parsed, tuple):
        return None, parsed
    prefix, (ours, theirs), suffix = parsed
    if len(ours) != 1 or len(theirs) != 1:
        return None, SIDE_NOT_ONE_LINE
    if _eol(ours[0]) != _eol(theirs[0]):
        return None, LINE_ENDINGS_DIFFER
    sides = []
    for line in (ours[0], theirs[0]):
        whole = prefix + line + suffix
        span, token, why = _read_updated(whole)
        if why is not None:
            return None, why
        if not (len(prefix) <= span[0] and span[1] <= len(prefix) + len(line)):
            return None, NOT_THE_STAMP_LINE
        sides.append((whole, span, token))
    (o_text, o_span, o_token), (t_text, t_span, t_token) = sides
    if o_text[: o_span[0]] + o_text[o_span[1] :] != (
        t_text[: t_span[0]] + t_text[t_span[1] :]
    ):
        return None, DIFFERS_OUTSIDE_STAMP
    if not (_is_date(o_token) and _is_date(t_token)):
        return None, UNPARSABLE_DATE
    # The later token as written: fixed-width ISO dates order as text.
    later = max(o_token, t_token)
    out = o_text[: o_span[0]] + later + o_text[o_span[1] :]
    return out.encode("utf-8"), RESOLVED


def _without_updated(text):
    """(text with its frontmatter `updated:` value cut out, None), or (None,
    reason) as `_read_updated` refuses it."""
    span, _, why = _read_updated(text)
    if why is not None:
        return None, why
    return text[: span[0]] + text[span[1] :], None


def _block(text):
    """The lines of *text*'s frontmatter block, between its two `---` lines, or
    None when it has no block or one that never closes."""
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        return None
    for at in range(1, len(lines)):
        if lines[at] == "---":
            return lines[1:at]
    return None


def _schema_spellings(block):
    """(bare, quoted): how many top-level lines of *block* name the key
    `schema` plainly, and how many with one pair of matching quotes round it.
    A line is top-level when it is not indented; its name is what stands before
    the first colon, as scripts/corpus_level.py reads it, restated here because
    this job does not import it."""
    bare = quoted = 0
    for line in block:
        if line[:1] in (" ", "\t") or ":" not in line:
            continue
        name = line.partition(":")[0].strip()
        if name == "schema":
            bare += 1
        elif (
            len(name) > 2
            and name[0] == name[-1]
            and name[0] in "\"'"
            and name[1:-1] == "schema"
        ):
            quoted += 1
    return bare, quoted


def resolve_stamp_insert_conflict(data, base, template, project):
    """(bytes, RESOLVED) when *data*, a file copier left conflicted, is the
    stamp insert meeting an edited first key: one hunk, the template
    (*template*, stage 3) is the common base (*base*, stage 1) plus the stamp
    line as its first frontmatter key and nothing else (its `updated:` value
    may or may not differ from the base's), and *project* (stage 2) has a closed block with no `schema:` key,
    bare or quoted, and a real `updated:` date. The result is exactly *project*
    with the stamp line as its first key and the later of the two `updated:`
    dates, built from stage 2 and not from the work tree, so no byte of the
    project's text is chosen by the markers. (None, reason) otherwise, the
    reason one of REFUSALS. Stage 2 is judged on its own (a closed block, no
    `schema:` key, one real `updated:` date) before the work tree is compared
    with it, so the reason named is the one true of stage 2. The work tree's
    text must then equal *project*, except that its `updated:` token may be
    stage 2's or stage 3's, the only two git leaves there; any other value is a
    hand edit and PROJECT_SIDE_DIFFERS. NOT_THE_STAMP_INSERT means this rule
    does not apply and the caller keeps the other rule's reason. Pure: no I/O.

    Known limits, both left with a reason: a conflict of two hunks (the stamp
    and a distant `updated:`), and a `.md.jinja` twin, which run() skips as not
    Markdown."""
    try:
        text, base_text, theirs, mine = (
            data.decode("utf-8"),
            base.decode("utf-8"),
            template.decode("utf-8"),
            project.decode("utf-8"),
        )
    except UnicodeDecodeError:  # noqa: DROP001 -- NOT_UTF8 is a refusal the caller reports while leaving the conflict untouched
        return None, NOT_UTF8
    parsed = _hunks(text)
    if not isinstance(parsed, tuple):
        return None, parsed
    prefix, (ours, _theirs), suffix = parsed
    lines = theirs.splitlines(keepends=True)
    if len(lines) < 2 or lines[0].rstrip("\r\n") != "---":
        return None, NOT_THE_STAMP_INSERT
    stamp = lines[1].rstrip("\r\n")
    if not _STAMP_LINE.fullmatch(stamp):
        return None, NOT_THE_STAMP_INSERT
    cut = "".join(lines[:1] + lines[2:])
    if cut != base_text:
        (a, why_a), (b, why_b) = _without_updated(cut), _without_updated(base_text)
        if DUPLICATE_UPDATED in (why_a, why_b):
            return None, DUPLICATE_UPDATED
        if a is None or a != b:
            return None, NOT_THE_STAMP_INSERT
    base_block = _block(base_text)
    if base_block is None or _schema_spellings(base_block) != (0, 0):
        return None, NOT_THE_STAMP_INSERT
    if _read_updated(base_text)[2] == DUPLICATE_UPDATED:
        return None, DUPLICATE_UPDATED
    # Stage 2 is judged on its own before the work tree is compared with it, so
    # the reason named is the one that is true of stage 2.
    block = _block(mine)
    if block is None:
        return None, NO_FRONTMATTER
    bare, quoted = _schema_spellings(block)
    if bare:
        return None, ALREADY_STAMPED
    if quoted:
        return None, QUOTED_SCHEMA_KEY
    m_span, m_token, why = _read_updated(mine)
    if why is not None:
        return None, why
    _, t_token, why = _read_updated(theirs)
    if why is not None:
        return None, why
    if not (_is_date(m_token) and _is_date(t_token)):
        return None, UNPARSABLE_DATE
    # The hunk's project side is the index's apart from the `updated:` value: a
    # hand edit of the work tree since copier wrote it would otherwise be
    # dropped without a word. Git merges the template's later date clean
    # outside the hunk when the project left its own alone, so the work tree
    # carries stage 3's token while stage 2 carries the project's; it can leave
    # no other token there, so any other value is an edit and is refused.
    worktree = prefix + "".join(ours) + suffix
    if worktree != mine:
        w_span, w_token, why = _read_updated(worktree)
        if why == DUPLICATE_UPDATED:
            return None, why
        if why is not None or w_token not in (m_token, t_token):
            return None, PROJECT_SIDE_DIFFERS
        if worktree[: w_span[0]] + worktree[w_span[1] :] != (
            mine[: m_span[0]] + mine[m_span[1] :]
        ):
            return None, PROJECT_SIDE_DIFFERS
    # The later token as written: fixed-width ISO dates order as text.
    later = max(m_token, t_token)
    out = (mine[: m_span[0]] + later + mine[m_span[1] :]).splitlines(keepends=True)
    out.insert(1, stamp + _eol(out[0]))
    return "".join(out).encode("utf-8"), RESOLVED


def _git(root, args, stdin=None):
    """git's stdout (bytes) at *root*, filters off. Raises JobError naming the
    command on any failure."""
    try:
        argv = review_docs.git_argv(root, *args)
        env = child_env.build_child_env()
    except (review_docs.GitConfigError, child_env.ChildEnvError) as e:
        raise JobError("git %s: %s" % (args[0], e)) from e
    try:
        proc = subprocess.run(
            argv,
            cwd=root,
            input=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
    except OSError as e:
        raise JobError("git %s: %s" % (args[0], e)) from e
    if proc.returncode != 0:
        raise JobError(
            "git %s: %s"
            % (" ".join(args), os.fsdecode(proc.stderr).strip() or "failed")
        )
    return proc.stdout


def _blob(root, stage):
    """The bytes of the object a `(mode, sha)` index stage names."""
    return _git(root, ["cat-file", "blob", stage[1]])


def unmerged(root):
    """{path: {stage: (mode, sha)}} for every path `git ls-files -u` lists."""
    found = {}
    out = _git(root, ["ls-files", "-u", "-z"])
    for entry in out.split(b"\0"):
        if not entry:
            continue
        meta, _, path = os.fsdecode(entry).partition("\t")
        mode, sha, stage = meta.split(" ")
        found.setdefault(path, {})[stage] = (mode, sha)
    return found


def _skip(root, rel, stages):
    """A SKIPS reason when *rel* must not be read, else None."""
    if not rel.endswith(_MD):
        return NOT_MARKDOWN
    if "2" not in stages:
        return NO_PROJECT_SIDE
    if "3" not in stages:
        return NO_TEMPLATE_SIDE
    full = os.path.join(root, *rel.split("/"))
    if os.path.islink(full):
        return SYMLINK
    if not os.path.lexists(full):
        return ABSENT
    if not os.path.isfile(full):
        return NOT_A_FILE
    return None


def _write_atomic(path, data):
    """Replace *path* with *data* in one rename, keeping its mode, so a reader
    or a crash never sees half a document (restamp_docs' shape, restated so
    neither job imports the other)."""
    fd, tmp = tempfile.mkstemp(
        dir=os.path.dirname(path),
        prefix="." + os.path.basename(path) + ".",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def run(root):
    """(resolved, left, failed): the paths resolved, (path, reason) for each
    one left, and failure messages. Raises JobError when the worklist cannot be
    read."""
    resolved, left, failed = [], [], []
    staged = []
    work = sorted(unmerged(root).items())
    destinations = {}
    for rel, _stages in work:
        full = os.path.join(root, *rel.split("/"))
        parent = confined_path(root, os.path.dirname(full))
        destinations[rel] = (
            os.path.join(parent, os.path.basename(full))
            if os.path.islink(full)
            else confined_path(root, full)
        )
    for rel, stages in work:
        reason = _skip(root, rel, stages)
        if reason is not None:
            left.append((rel, reason))
            continue
        full = destinations[rel]
        try:
            with open(full, "rb") as fh:
                data = fh.read()
        except OSError as e:
            failed.append("%s: %s" % (rel, e))
            continue
        out, reason = resolve_stamp_conflict(data)
        if out is None and "1" in stages:
            try:
                out, second = resolve_stamp_insert_conflict(
                    data,
                    _blob(root, stages["1"]),
                    _blob(root, stages["3"]),
                    _blob(root, stages["2"]),
                )
            except JobError as e:
                failed.append("%s: %s" % (rel, e))
                continue
            # The second rule's reason is the one that says why a conflict it
            # applies to was left; when it does not apply, the first rule's
            # reason is the true one.
            if out is None and second != NOT_THE_STAMP_INSERT:
                reason = second
        if out is None:
            left.append((rel, reason))
            continue
        try:
            _write_atomic(full, out)
        except OSError as e:
            failed.append("%s: %s" % (rel, e))
            continue
        mode, sha = stages["2"]
        staged.append("0 %s\t%s\0%s %s 0\t%s\0" % (_NULL_SHA, rel, mode, sha, rel))
        resolved.append(rel)
    if staged:
        # One call, mode-0 removal before the stage-0 entry, as copier records
        # the stages itself; -z so no path needs quoting.
        try:
            _git(
                root,
                ["update-index", "-z", "--index-info"],
                os.fsencode("".join(staged)),
            )
        except JobError as e:
            failed.append(
                "%s; the markers are gone from %s but the index still lists "
                "them unmerged" % (e, ", ".join(resolved))
            )
            resolved = []
    return resolved, left, failed


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Resolve each copier conflict whose only hunk is a "
        "document's frontmatter updated: stamp, to the later date. Every other "
        "conflict is left as copier wrote it and named."
    )
    parser.add_argument(
        "--root", default=None, help="the project (default: the current directory)"
    )
    parser.add_argument(
        "--quiet", action="store_true", help="no resolved count; left paths still named"
    )
    parser.add_argument(
        conflict_guard.FINISH_FLAG,
        dest="finish_with",
        metavar="PYTHON",
        default=None,
        help="run as a copier update migration: a refusal names the command "
        "that finishes the update under this interpreter",
    )
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root or os.getcwd())
    if not os.path.isdir(root):
        return report(
            ExitCode.USAGE,
            "resolve_stamp_conflicts: the root is not an existing directory",
            config_loader.checkout_name(root),
            "pass --root a checkout directory that exists, then rerun",
        )
    try:
        resolved, left, failed = run(root)
    except (JobError, PathEscape) as e:
        refusal = config_loader.refusal_cause(e)
        if refusal is not None and not isinstance(refusal, config_loader.ConfigAbsent):
            return report(
                ExitCode.USAGE
                if config_loader.is_conflict(refusal)
                else ExitCode.CONFIG,
                "resolve_stamp_conflicts: the manifest cannot be used",
                "; ".join(refusal.lines),
                "repair config/project.json, resolving any hunk, then rerun",
            )
        return report(
            ExitCode.USAGE,
            "resolve_stamp_conflicts: cannot read the update's conflicts",
            str(e),
            "fix what it names, then finish the update",
        )
    if not args.quiet and (resolved or left or failed):
        sys.stderr.write("resolved %d stamp-only conflict(s)\n" % len(resolved))
    for rel, reason in left:
        sys.stderr.write("left %s: %s\n" % (rel, reason))
    for message in failed:
        sys.stderr.write("resolve_stamp_conflicts: %s\n" % message)
    if not failed:
        return ExitCode.SUCCESS
    return report(
        ExitCode.USAGE,
        "resolve_stamp_conflicts: a stamp-only conflict could not be resolved",
        "%d file(s), each named above" % len(failed),
        "resolve each by hand, then finish the update",
    )


if __name__ == "__main__":
    finish(main())
