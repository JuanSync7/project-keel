"""
title: Integration — the questions corpus search must answer
kind: tests
layer: n/a
summary: Builds this repository's corpus and asks query_corpus plain questions a keel user asks, each with the file a reader would want in the top three. Every question is asked of the tree as it stands and of the same tree with each long module summary cut to its first sentence.

The expected files were chosen by reading the repository, before any ranking was
tried. The first ten questions were written to choose the ranking by, the second
ten to check it once afterwards. A question search does not answer stays in the
table with its reason, so nobody reads a green run as "search finds everything".

The second tree moves the tail of each cut summary into the docstring body, the
way a long summary is meant to be shortened, so a summary can be cut without
losing the module.

Keel-only: a generated project adds its own documents and has its own questions.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import build_corpus as bc  # noqa: E402
import query_corpus as qc  # noqa: E402

pytestmark = pytest.mark.integration

_GUIDES = "docs/guides/"
# A module summary longer than this is cut in the second tree.
_LONG = 240


def _miss(question, *files, why):
    """A question whose file search does not put in the top three yet."""
    return pytest.param(question, files, marks=pytest.mark.xfail(reason=why))


_QUESTIONS = [
    # Written to choose the ranking by.
    ("where is a child process environment allowlisted", ("scripts/child_env.py",)),
    _miss(
        "which module reads the settings in config/project.json",
        "scripts/config_loader.py",
        why="the word `settings` is not in its title or summary",
    ),
    (
        "how do I update a generated project to a newer template",
        (_GUIDES + "generate-and-upgrade.md",),
    ),
    _miss(
        "how are committed secrets scanned for",
        "scripts/scan_secrets.py",
        why="it shares only `secrets`; `scanned` and `scan` stem apart",
    ),
    (
        "what does each exit code mean",
        ("scripts/exit_codes.py", _GUIDES + "limits-and-troubleshooting.md"),
    ),
    _miss(
        "how do I make a script safe to run twice",
        _GUIDES + "idempotency.md",
        why="it shares only `run` and `twice` with the question",
    ),
    (
        "what limits the memory a child process may use",
        ("scripts/resource_limits.py",),
    ),
    _miss(
        "how is a file written atomically",
        "scripts/atomic_write.py",
        why="it shares only `file`; `atomically` and `atomic` stem apart",
    ),
    (
        "how are the frontend's npm dependencies audited",
        ("scripts/audit_dependencies.py",),
    ),
    (
        "what talks to an OpenAI compatible model server",
        ("models/openai_compatible.py",),
    ),
    # Held back while the ranking was chosen.
    _miss(
        "how does a requirement trace to its tests",
        "scripts/traceability.py",
        "scripts/trace_requirements.py",
        "docs/specs/README.md",
        why="fifth once summaries are short: `tests` lets the tests of it in",
    ),
    ("how is a long script launched on a compute farm", ("scripts/launch.py",)),
    _miss(
        "how is the secret scanner installed",
        "scripts/install_scanner.py",
        why="fifth while its summary is long",
    ),
    _miss(
        "how do I set up a new machine",
        "scripts/setup_machine.py",
        why="it says `setup` and `setup_machine`, each one word",
    ),
    _miss(
        "what happens to an edited file the template retired",
        "scripts/jobs/keep_edited_retired.py",
        why="fourth while its summary is long",
    ),
    ("which style should a shell script follow", (_GUIDES + "shell-style.md",)),
    (
        "what caps how many model calls an agent makes",
        ("models/budget.py", "scripts/model_budget.py"),
    ),
    (
        "how is the visibility of a document decided",
        ("scripts/corpus_level.py", "CONVENTIONS.md"),
    ),
    (
        "how do I declare the control flow of an agent",
        (_GUIDES + "agent-runtimes.md",),
    ),
    _miss(
        "which script judges a repository not made from keel",
        "scripts/standard_checks.py",
        why="fourth while its summary is long",
    ),
]


def _shortened(doc):
    """*doc* with a long `summary:` line cut to its first sentence and the rest
    moved to a paragraph at the end of the docstring."""
    key = "summary: "
    lines = doc.splitlines()
    at = next((i for i, line in enumerate(lines) if line.startswith(key)), None)
    if at is None or len(lines[at]) - len(key) <= _LONG:
        return doc
    words = lines[at].split(" ")
    ends = [i for i, word in enumerate(words) if i and word.endswith((".", "!", "?"))]
    if not ends or ends[0] == len(words) - 1:
        return doc
    lines[at] = " ".join(words[: ends[0] + 1])
    return "%s\n\n%s" % ("\n".join(lines).rstrip(), " ".join(words[ends[0] + 1 :]))


@pytest.fixture(scope="module", params=["today", "short-summaries"])
def nodes(request):
    """The nodes of this repository's corpus, by id. The second tree goes through
    the real build too: only the docstrings it reads are shortened."""
    with pytest.MonkeyPatch.context() as patch:
        if request.param == "short-summaries":
            read, cut = bc.ast.get_docstring, []

            def shortened(node):
                doc = read(node)
                if doc is None or not isinstance(node, bc.ast.Module):
                    return doc
                short = _shortened(doc)
                if short != doc:
                    cut.append(short)
                return short

            patch.setattr(bc.ast, "get_docstring", shortened)
        corpus = bc.build_corpus(str(_ROOT))
        # Without a cut the second tree would only repeat the first.
        assert request.param == "today" or cut
    return {n["node_id"]: n for n in corpus["nodes"]}


@pytest.mark.parametrize("question, files", _QUESTIONS)
def test_the_file_a_reader_wants_is_in_the_top_three(nodes, question, files):
    top = [n["path"] for n in qc.rank(nodes, question, 3)]
    assert set(top) & set(files), "%s\n  found %s" % (question, top)
