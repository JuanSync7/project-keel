"""
title: makefile_reader — the rules of a Makefile and the make calls their recipes run
summary: Turns the text of a Makefile into its rules, and a recipe line into the make goals it runs, following quotes, wrappers and make's own references. It opens no file, runs no make and reports to nobody.

check_P, check_R, check_W and others in scripts/check_structure.py find and read the
files, call this module and report. What the text leaves open comes back as unresolved
or unmodelled, for the check to refuse. Nothing here imports check_structure.
"""

# 3.6-safe and stdlib-only: the pre-commit hook runs check_structure, which
# imports this, under whatever interpreter the machine has.
import collections
import fnmatch
import os
import posixpath
import re
import shlex
import sys
from typing import Any, Dict, List, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from markdown_reader import _once

_MAKE_ASSIGN = re.compile(
    r"^ *(?:(?:export|override) +)*([A-Za-z_][A-Za-z0-9_]*)\s*(:::=|::=|[:?+!]?=)\s*(.*?)\s*$",
    re.MULTILINE,
)
_MAKE_CONDITIONAL = re.compile(r"^(ifeq|ifneq|ifdef|ifndef|else|endif)\b")


def _recipe_command(line):
    """A recipe line as the shell sees it: the tab and any `@`/`-`/`+` prefix
    dropped, a line that is a shell comment reduced to nothing, and a trailing
    unquoted ` #comment` cut off."""
    cmd = line.lstrip("\t ").lstrip("@-+").lstrip()
    if cmd.startswith("#"):
        return ""
    quote, escaped, word_start = None, False, True
    for i, ch in enumerate(cmd):
        if escaped:
            escaped = False
            word_start = False
        elif ch == "\\" and quote != "'":
            escaped = True
        elif quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            word_start = False
        elif ch == "#" and word_start:
            return cmd[:i].rstrip()
        else:
            word_start = ch.isspace()
    return cmd


_DEFINE_OPEN = re.compile(r"^\s*(?:(?:override|export)\s+)*define(?=\s|$)")
_ENDEF = re.compile(r"^\s*endef\b")
# make strips `@`, `-`, `+` and blanks from the front of a recipe line, after
# expansion; `-` makes it carry on past a failure, so a guard behind one refuses
# and the recipe runs anyway (measured: `Error 1 (ignored)`, rc 0).
_RECIPE_PREFIX = re.compile(r"^[@+\- \t]*")
_RULE_HEAD = re.compile(r"^([^:#=\t][^:#=]*?)\s*(::?)(?!=)(.*)$")
# Refuse any assignment-shaped rule body, including computed names and every
# assignment operator; interpreting those would require make's evaluator.
_TARGET_VAR = re.compile(r"^[^;#]*=")
_SPECIAL_TARGET = re.compile(r"^\.[A-Z_]+$")
_RECURSE = re.compile(
    r"\$[({]MAKE(?:_COMMAND)?[)}]|\$MAKE\b"
    r"|(?:(?<![\w./-])|(?<=:-))(?:[\w./-]*/)?g?make(?![\w./-])"
)
# make flags that consume the next word, those that point make somewhere this
# check cannot follow (another directory or makefile, or rules given as text),
# and those that print and run no target. A short flag may sit in a cluster
# (`-sC sub`), and GNU make accepts a long one cut short (`--dir=sub`).
_FLAGS_WITH_ARG = ("--include-dir", "--old-file", "--what-if")
_FLAGS_ELSEWHERE = ("--file", "--directory", "--makefile", "--eval")
_FLAGS_PRINT_ONLY = ("-v", "--version", "-h", "--help")
_LETTERS_WITH_ARG = "IoW"
_LETTERS_ELSEWHERE = "CfE"
# These take a value in the same word; make also accepts a number in the next.
_LETTERS_WITH_OPTIONAL_ARG = "jlO"

MakeRule = collections.namedtuple(
    "MakeRule",
    "target help prereqs recursions unresolved recipe first_recipe lineno first_prefix",
)


def _make_words(text):
    """Whitespace-separated words, a `$(...)`/`${...}` reference kept whole."""
    words, cur, depth = [], "", 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "$" and i + 1 < len(text) and text[i + 1] in "({":
            depth += 1
            cur += text[i : i + 2]
            i += 2
            continue
        if depth and ch in ")}":
            depth -= 1
        if ch.isspace() and not depth:
            if cur:
                words.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    if cur:
        words.append(cur)
    return words


# What a substitution leaves in the word that holds it: a `$` keeps the word from
# reading as a literal name, and the first says the substituted text names make.
_BUILT, _OPAQUE = "$KEELBUILT", "$KEELOPAQUE"
# The program word of a shell assignment that stands alone and names make.
_ASSIGNS = "KEELASSIGNS"
# Programs that run the command in their own arguments: the options that take a
# value, the options that take none, and how many operands come before it. An
# option in neither list leaves the command unread, which a caller refuses.
_WRAPPERS: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...], int]] = {
    "builtin": ((), (), 0),
    "command": ((), ("-p",), 0),
    "doas": (("-u",), ("-n",), 0),
    "env": (("-u", "--unset"), ("-i", "--ignore-environment"), 0),
    "exec": (("-a",), ("-c", "-l"), 0),
    "ionice": (("-c", "--class", "-n", "--classdata"), ("-t", "--ignore"), 0),
    "nice": (("-n", "--adjustment"), (), 0),
    "nohup": ((), (), 0),
    "setsid": ((), ("-c", "-f", "-w", "--ctty", "--fork", "--wait"), 0),
    "stdbuf": (("-i", "-o", "-e", "--input", "--output", "--error"), (), 0),
    "sudo": (
        ("-u", "--user", "-g", "--group"),
        ("-E", "-H", "-n", "--preserve-env", "--set-home", "--non-interactive"),
        0,
    ),
    "time": (("-f", "--format", "-o", "--output"), ("-p", "-v", "-a"), 0),
    "timeout": (
        ("-s", "--signal", "-k", "--kill-after"),
        ("-v", "--verbose", "--foreground", "--preserve-status"),
        1,
    ),
}


def _shell_operators(token):
    """A run of shell punctuation as the shell reads it: each redirection apart
    from the separators beside it, and a process substitution as the subshell it
    opens. Any other token comes back whole."""
    if len(token) < 2 or set(token) - set(";&|(){}!<>") or not set(token) & set("<>"):
        return [token]
    found, at = [], 0
    while at < len(token):
        end = at
        if token[at] in "<>" or token[at : at + 2] == "&>":
            end = at + 1
            while token[end : end + 1] in ("<", ">"):
                end += 1
            if token[end : end + 1] in ("&", "|"):
                end += 1
            # `<(` opens a subshell, and its command is read as any other.
            if token[end : end + 1] != "(":
                found.append(">")
        else:
            while end < len(token) and token[end] not in "<>":
                if token[end : end + 2] == "&>":
                    break
                end += 1
            found.append(token[at:end])
        at = end
    return found


def _recipe_commands(line: str) -> Tuple[List[List[str]], bool]:  # noqa: C901
    """Return shell command argv lists and whether every part was understood.

    Make references stay whole while shell substitutions and command-string
    wrappers contribute their own commands. Unsupported syntax retains an
    incomplete verdict so each caller can apply its conservative fallback.
    """
    commands = []  # type: List[List[str]]
    complete = True
    make_variables: Dict[str, str] = {}

    def make_reference(match: Any) -> str:
        key = "KEELMAKEVARIABLE%dTOKEN" % len(make_variables)
        while key in line:
            key += "X"
        make_variables[key] = match.group(0)
        return key

    def restored(word: str) -> str:
        for key, value in make_variables.items():
            word = word.replace(key, value)
        return word

    def parse(source: str, depth: int = 0) -> None:  # noqa: C901
        nonlocal complete
        if depth > 64:
            complete = False
            return
        source = source.lstrip("\t ").lstrip("@-+").lstrip()
        masked = []  # type: List[str]
        substitutions: Dict[str, str] = {}
        quote: Optional[str] = None
        i, word_start = 0, True

        def protect(value: str) -> str:
            key = "KEELRECIPEWORD%dTOKEN" % len(substitutions)
            while key in source:
                key += "X"
            substitutions[key] = value
            return key

        while i < len(source):
            ch = source[i]
            if ch == "\\" and quote != "'":
                masked.append(protect(""))
                masked.append(source[i : i + 2])
                i += 2
                word_start = False
                continue
            if (
                ch in "{}"
                and quote is None
                and not (
                    word_start and (ch == "}" or not source[i + 1 : i + 2].strip())
                )
            ):
                # A brace is an operator only as a word of its own.
                masked.append(protect(ch))
                word_start = False
                i += 1
                continue
            if ch == "#" and quote is None and word_start:
                end = source.find("\n", i)
                i = len(source) if end < 0 else end
                continue
            opening = source[i : i + 2]
            make_shell = re.match(r"\$\(shell\s+", source[i:])
            if (
                opening == "${"
                or (quote != "'" and (opening == "$(" or ch == "`"))
                or make_shell
            ):
                tick = ch == "`"
                start = i + (1 if tick else 2)
                end, level = start, 1
                inner_quote: Optional[str] = None
                closer = "`" if tick else ("}" if opening == "${" else ")")
                while end < len(source) and level:
                    char = source[end]
                    if char == "\\":
                        end += 2
                        continue
                    if tick:
                        level -= char == "`"
                    elif char == inner_quote:
                        inner_quote = None
                    elif char in "'\"" and inner_quote is None:
                        inner_quote = char
                    elif inner_quote is None:
                        level += (char == opening[1]) - (char == closer)
                    end += 1
                if level:
                    complete = False
                    masked.append(source[i:])
                    break
                value = source[i:end]
                if opening != "${":
                    body = source[start : end - 1]
                    parse(
                        body[make_shell.end() - 2 :] if make_shell else body, depth + 1
                    )
                    value = _BUILT if _RECURSE.search(restored(body)) else _OPAQUE
                masked.append(protect(value))
                i = end
                word_start = False
                continue
            if ch == quote:
                quote = None
            elif ch in "'\"" and quote is None:
                quote = ch
                # shlex removes quotes and escapes. A protected empty prefix
                # keeps quoted punctuation and reserved words from splitting.
                masked.append(ch + protect(""))
                i += 1
                word_start = False
                continue
            masked.append(";" if ch == "\n" and quote is None else ch)
            word_start = quote is None and (ch.isspace() or ch in ";&|(){}")
            i += 1
        lexer = shlex.shlex("".join(masked), posix=True, punctuation_chars=";&|(){}!<>")
        lexer.commenters = ""
        lexer.whitespace_split = True
        try:
            tokens = list(lexer)
        except ValueError:  # noqa: DROP001 -- unbalanced shell text marks the recipe incomplete, which its caller reports as unresolved
            complete = False
            return
        words = []  # type: List[str]
        segments = []  # type: List[List[str]]
        redirect = False
        for token in [t for word in tokens for t in _shell_operators(word)] + [";"]:
            if re.fullmatch(r"[<>]+&?|&>", token):
                if words and words[-1].isdigit():
                    words.pop()
                redirect = True
                continue
            if redirect:
                if re.fullmatch(r"[;&|(){}!]+", token):
                    complete = False
                redirect = False
                continue
            if re.fullmatch(r"[;&|(){}!]+", token) or (
                not words
                and token
                in (
                    "if",
                    "then",
                    "else",
                    "elif",
                    "do",
                    "while",
                    "until",
                )
            ):
                if words:
                    segments.append(words)
                words = []
            else:
                for key, value in substitutions.items():
                    token = token.replace(key, value)
                words.append(token)
        if redirect:
            complete = False
        for words in segments:
            while words:
                if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
                    assignment, words = words[0], words[1:]
                    if _RECURSE.search(restored(assignment)):
                        # Kept as a command of its own, so a caller can see make
                        # handed on: to the program it precedes, or to a later
                        # command that expands the variable.
                        commands.append(["export" if words else _ASSIGNS, assignment])
                    continue
                program = posixpath.basename(words[0])
                if program in ("type", "which"):
                    words = []
                    break
                if program not in _WRAPPERS:
                    break
                with_value, alone, operands = _WRAPPERS[program]
                words = words[1:]
                while words and words[0].startswith("-"):
                    option, words = words[0], words[1:]
                    if option == "--":
                        break
                    if program == "command" and re.fullmatch(r"-[pvV]+", option):
                        if "v" in option or "V" in option:
                            words = []
                            break
                    elif program == "env" and option.startswith(
                        ("-C", "--chdir", "-S", "--split-string")
                    ):
                        complete = False
                        if (
                            option in ("-C", "--chdir", "-S", "--split-string")
                            and words
                        ):
                            value, words = words[0], words[1:]
                        else:
                            value = (
                                option.split("=", 1)[-1]
                                if option.startswith("--")
                                else option[2:]
                            )
                        if option.startswith(("-S", "--split-string")):
                            parse(value, depth + 1)
                    elif option in with_value:
                        if words:
                            words = words[1:]
                        else:
                            complete = False
                    elif option not in alone and not any(
                        option.startswith(name + "=" if name[:2] == "--" else name)
                        for name in with_value
                    ):
                        complete = False
                if len(words) < operands:
                    complete = False
                words = words[operands:]
            if not words:
                continue
            program = posixpath.basename(words[0])
            shell_c = next(
                (
                    n + 1
                    for n, word in enumerate(words)
                    if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", word)
                ),
                None,
            )
            if program in ("bash", "sh", "dash", "ksh", "zsh") and shell_c is not None:
                at = shell_c
                if at < len(words):
                    parse(words[at], depth + 1)
                    if any(_names_make(restored(word)) for word in words[at + 1 :]):
                        complete = False  # the script reads make as `$1`
                else:
                    complete = False
            elif program == "eval":
                parse(" ".join(words[1:]), depth + 1)
            else:
                commands.append(words)

    # Protect make's variable references before unescaping dollars, so a
    # shell substitution such as $$(make) still runs its default goal.
    source = re.sub(
        r"\$\$|\$[({][A-Za-z_][A-Za-z0-9_]*[)}]",
        lambda m: "$" if m.group(0) == "$$" else make_reference(m),
        line,
    )
    parse(source)
    for words in commands:
        for i, word in enumerate(words):
            words[i] = restored(word)
    return commands, complete


# Commands that print or test their arguments and never run one of them.
_RUNS_NO_ARGUMENT = frozenset(("echo", "printf", "test", "[", ":", "true", "false"))
# Commands whose arguments are data: text to report, files, packages, or a folder.
_TAKES_DATA = frozenset(
    (
        "[[",
        "apk",
        "apt",
        "apt-get",
        "basename",
        "brew",
        "case",
        "cat",
        "cd",
        "chdir",
        "chmod",
        "cmp",
        "cp",
        "diff",
        "dirname",
        "dnf",
        "egrep",
        "exit",
        "exit_fail",
        "fgrep",
        "grep",
        "hash",
        "head",
        "ln",
        "ls",
        "mkdir",
        "mv",
        "popd",
        "pushd",
        "realpath",
        "return",
        "rg",
        "rm",
        "rmdir",
        "stat",
        "tail",
        "touch",
        "unset",
        "wc",
        "yum",
    )
)
# Programs that run a command on another machine or in another root, or that add
# arguments of their own to it, so its goals are not the ones written.
_RUNS_ELSEWHERE = frozenset(
    ("chroot", "docker", "find", "kubectl", "parallel", "podman", "ssh", "xargs")
)
_SHELLS = frozenset(("bash", "dash", "ksh", "sh", "zsh"))
_CHANGES_FOLDER = frozenset(("cd", "chdir", "pushd", "popd"))
_SETS_VARIABLES = frozenset(("declare", "export", "local", "readonly", "typeset"))
_MAKE_VARIABLE_WORD = re.compile(
    r"\$\(MAKE(?:_COMMAND)?\)|\$\{MAKE(?:_COMMAND)?\}|\$MAKE"
)

# The make functions, by what their expansion is made of.
_MAKE_SAYS = frozenset(("error", "eval", "file", "info", "warning"))
_MAKE_BUILDS = frozenset(
    (
        "abspath",
        "addprefix",
        "addsuffix",
        "basename",
        "dir",
        "filter",
        "filter-out",
        "findstring",
        "firstword",
        "flavor",
        "guile",
        "intcmp",
        "join",
        "lastword",
        "notdir",
        "origin",
        "patsubst",
        "realpath",
        "sort",
        "subst",
        "suffix",
        "wildcard",
        "word",
        "wordlist",
        "words",
    )
)
_MAKE_CHOOSES = frozenset(
    ("and", "call", "foreach", "if", "let", "or", "shell", "strip", "value")
)
# How many texts one line may expand to before it counts as undecided.
_MAX_READINGS = 64
# How many references one line may expand, and how deep one may sit in another.
_MAX_EXPANSIONS = 5000
_MAX_NESTING = 40

# Every value the makefiles give a variable, and the names whose value can reach
# text the caller looks for.
_MakeVariables = collections.namedtuple("_MakeVariables", "values relevant wants")


class _UndecidedText(Exception):
    """The text a make reference stands for cannot be settled from the makefiles."""


def _changes_calls(text):
    """Whether *text* names make or a command that moves the shell elsewhere."""
    return bool(_RECURSE.search(text.replace("$$", "$"))) or any(
        word in _CHANGES_FOLDER for word in text.replace(";", " ").split()
    )


def _assignment(line):
    """(name, appends, value) of a makefile line that assigns a variable, or None."""
    if "=" not in line:
        return None
    head, _, value = line.partition("=")
    words = head.rstrip(":?+!").split()
    while len(words) > 1 and words[0] in ("export", "override", "private"):
        words = words[1:]
    if len(words) != 1 or any(ch in words[0] for ch in ":#$"):
        return None
    value = _strip_make_comment(value.strip())
    if head.endswith("!"):
        value = "$(shell " + value + ")"
    return words[0], head.endswith("+"), value


def _make_variables(makefiles, wants=_changes_calls):
    """_MakeVariables over [(relpath, text)]. Every branch of a conditional
    counts, because which one make takes is not known here; a variable with more
    than _MAX_READINGS values holds None."""
    values = {}

    def assign(name, value, *, appends=False):
        have = values.setdefault(name, [])
        if have is None:
            return
        found = [old + " " + value for old in have] if appends and have else [value]
        have.extend(v for v in found if v not in have)
        if len(have) > _MAX_READINGS:
            values[name] = None

    for _, text in makefiles:
        if "=" not in text and "define" not in text:
            continue
        name, body, depth = None, [], 0
        for _lineno, line in _logical_lines(text):
            if line.startswith("\t") and not depth:
                continue
            opened = not line.startswith("\t") and _DEFINE_OPEN.match(line)
            if depth:
                if opened:
                    depth += 1
                elif not line.startswith("\t") and _ENDEF.match(line):
                    depth -= 1
                if depth:
                    body.append(line)
                elif name:
                    assign(name, "\n".join(body))
            elif opened:
                words = line[opened.end() :].split()
                name = words[0].rstrip(":?+!=") if words else None
                body, depth = [], 1
            else:
                found = _assignment(line)
                if found:
                    assign(found[0], found[2], appends=found[1])
    relevant = {
        name
        for name, texts in values.items()
        if texts is None or any(wants(text) for text in texts)
    }
    grown = bool(relevant)
    while grown:
        grown = False
        for name, texts in values.items():
            if name not in relevant and any(
                "$" in text and any(other in text for other in relevant)
                for text in texts
            ):
                relevant.add(name)
                grown = True
    return _MakeVariables(values, relevant, wants)


def _reference_end(text, start):
    """The index past the `$(...)` or `${...}` that opens at *start*, counting
    only that reference's own kind of bracket as make does, or None."""
    opening = text[start + 1]
    closing = {"(": ")", "{": "}"}[opening]
    depth, index = 1, start + 2
    while depth and index < len(text):
        depth += (text[index] == opening) - (text[index] == closing)
        index += 1
    return None if depth else index


def _make_arguments(text, opening, most=0):
    """The comma-separated arguments of a make function, the last one keeping
    every comma past *most* arguments (0: no limit)."""
    closing = {"(": ")", "{": "}"}[opening]
    found, depth, start = [], 0, 0
    for index, ch in enumerate(text):
        depth += (ch == opening) - (ch == closing)
        if ch == "," and not depth and (not most or len(found) < most - 1):
            found.append(text[start:index])
            start = index + 1
    return found + [text[start:]]


def _make_readings(source, variables):  # noqa: C901
    """(texts, shell texts): every text make can hand on for *source* once its
    functions and the relevant variables are expanded, and every command a
    `$(shell ...)` in it runs. Both branches of a condition count. `$$` and a
    reference to any other variable stay as written; a value built by a text
    function is left as an opaque variable. Raises _UndecidedText for a reference
    that can hold what the caller looks for and is not settled by the makefiles."""
    values, relevant, wants = variables
    ran = []  # type: List[str]
    opaque, built = "$(%s)" % _OPAQUE[1:], "$(%s)" % _BUILT[1:]

    def joined(texts):
        return list(collections.OrderedDict.fromkeys(texts))

    spent = [0, 0]  # the expansions made so far, and the ones now open

    def expand(text, scope, active):
        spent[0] += 1
        spent[1] += 1
        if spent[0] > _MAX_EXPANSIONS or spent[1] > _MAX_NESTING:
            raise _UndecidedText(source)
        texts = expanded(text, scope, active)
        spent[1] -= 1
        return texts

    def expanded(text, scope, active):
        out, at = [""], 0
        while True:
            start = text.find("$", at)
            if start < 0 or start + 1 >= len(text):
                return [head + text[at:] for head in out]
            if text[start + 1] in "({":
                end = _reference_end(text, start)
                if end is None:
                    raise _UndecidedText(text)
                parts = reference(text[start:end], scope, active)
            else:
                end = start + 2
                name = text[start + 1]
                parts = (
                    [text[start:end]]
                    if name == "$"
                    else variable(name, text[start:end], scope, active)
                )
            if len(out) * len(parts) > _MAX_READINGS:
                if any(wants(part) for part in parts):
                    raise _UndecidedText(text)
                parts = [opaque]
            out = [head + text[at:start] + part for head in out for part in parts]
            at = end

    def variable(name, whole, scope, active):
        if name in scope:
            return scope[name]
        if name.isdigit() and "0" in scope:
            return [""]
        if name not in relevant:
            return [whole]
        if name in active or values[name] is None:
            raise _UndecidedText(whole)
        return joined(
            text
            for value in values[name]
            for text in expand(value, scope, active + (name,))
        )

    def reference(whole, scope, active):
        opening, body = whole[1], whole[2:-1].lstrip()
        words = body.split(None, 1)
        function = words[0] if words else ""
        if not (
            len(words) == 2 and function in _MAKE_SAYS | _MAKE_BUILDS | _MAKE_CHOOSES
        ):
            return named(body, whole, scope, active)
        rest = words[1]
        if function == "shell":
            commands = expand(rest, scope, active)
            ran.extend(commands)
            return [built if any(wants(text) for text in commands) else opaque]
        if function in _MAKE_SAYS:
            expand(rest, scope, active)
            return [""]
        if function in _MAKE_BUILDS:
            if any(wants(text) for text in expand(rest, scope, active)):
                raise _UndecidedText(whole)
            return [opaque]
        if function == "strip":
            return expand(rest, scope, active)
        if function == "value":
            return variable(rest.strip(), opaque, scope, active)
        if function == "if":
            parts = _make_arguments(rest, opening, 3) + [""]
            condition(parts[0], scope, active)
            return joined(
                text for part in parts[1:3] for text in expand(part, scope, active)
            )
        if function in ("or", "and"):
            parts = _make_arguments(rest, opening)
            return joined(
                [text for part in parts for text in expand(part, scope, active)] + [""]
            )
        if function in ("foreach", "let"):
            parts = _make_arguments(rest, opening, 3)
            if len(parts) < 3:
                raise _UndecidedText(whole)
            items = expand(parts[1], scope, active)
            inner = dict(scope)
            for name in parts[0].split():
                inner[name] = (
                    joined(word for item in items for word in item.split())
                    if any(wants(item) for item in items)
                    else ["$(%s)" % name]
                )
            return expand(parts[2], inner, active)
        parts = _make_arguments(rest, opening)
        name = parts[0].strip()
        params = {
            str(at): expand(part, scope, active) for at, part in enumerate(parts) if at
        }
        params["0"] = [name]
        handed = any(wants(text) for part in params.values() for text in part)
        if name in relevant or (handed and values.get(name)):
            if name in active or values[name] is None:
                raise _UndecidedText(whole)
            return joined(
                text
                for value in values[name]
                for text in expand(value, params, active + (name,))
            )
        if handed or can_be_relevant(name):
            raise _UndecidedText(whole)
        return [opaque]

    def condition(text, scope, active):
        # Only a command it runs matters; what it compares reaches no shell.
        if "$" in text and "shell" in text:
            expand(text, scope, active)

    def can_be_relevant(name):
        if "$" not in name:
            return False
        return any(
            fnmatch.fnmatchcase(each, glob)
            for glob in _name_globs(name, values)
            for each in relevant
        )

    def named(body, whole, scope, active):
        if "$" in body:
            if can_be_relevant(body.split(":", 1)[0]):
                raise _UndecidedText(whole)
            expand(body, scope, active)
            return [opaque]
        name = body.split(":", 1)[0]
        if name != body:
            # A substitution reference edits the value it stands for.
            if name in relevant:
                raise _UndecidedText(whole)
            return [opaque]
        return variable(name, whole, scope, active)

    return expand(source, {}, ()), ran


def _name_globs(text, values):
    """The names *text*, a list of names with variables in it, can stand for, as
    fnmatch patterns: `*` wherever the makefiles do not settle the value."""

    def swap(pattern, new, word):
        if "%" not in pattern:
            pattern, new = "%" + pattern, "%" + new
        before, after = pattern.split("%", 1)
        size = len(before) + len(after)
        if len(word) >= size and word.startswith(before) and word.endswith(after):
            return [new.replace("%", word[len(before) : len(word) - len(after)], 1)]
        return [word, new.replace("%", "*", 1)] if "*" in word else [word]

    def replaced(pattern, new, texts):
        return [
            " ".join(out for word in text.split() for out in swap(pattern, new, word))
            for text in texts
        ]

    def look_up(name, active):
        if name in active or not values.get(name):
            return ["*"]
        return [t for value in values[name] for t in read(value, active + (name,))]

    def reference(whole, active):
        body = whole[2:-1].strip()
        words = body.split(None, 1)
        if len(words) < 2:
            name, colon, edit = body.partition(":")
            if "$" in name:
                return ["*"]
            if not colon:
                return look_up(name, active)
            old, _, new = edit.partition("=")
            return ["*"] if "$" in edit else replaced(old, new, look_up(name, active))
        parts = _make_arguments(words[1], whole[1])
        function, last = words[0], parts[-1]
        if function in ("sort", "strip", "wildcard"):
            return read(words[1], active)
        if function == "if":
            return [t for part in parts[1:] for t in read(part, active)]
        if function == "filter":
            return [text.replace("%", "*") for text in read(parts[0], active)]
        if function == "filter-out":
            return read(last, active)
        if function in ("addprefix", "addsuffix") and len(parts) == 2:
            return [
                " ".join(
                    extra + word if function == "addprefix" else word + extra
                    for word in text.split()
                )
                for extra in read(parts[0].strip(), active)
                for text in read(last, active)
            ]
        if function == "patsubst" and len(parts) == 3 and "$" not in parts[0]:
            return [
                text
                for new in read(parts[1].strip(), active)
                for text in replaced(parts[0].strip(), new, read(last, active))
            ]
        return ["*"]

    spent = [0, 0]  # as in _make_readings

    def read(source, active):
        spent[0] += 1
        spent[1] += 1
        if spent[0] > _MAX_EXPANSIONS or spent[1] > _MAX_NESTING:
            texts = ["*"]
        else:
            texts = expanded(source, active)
        spent[1] -= 1
        return texts

    def expanded(source, active):
        out, at = [""], 0
        while True:
            start = source.find("$", at)
            if start < 0 or start + 1 >= len(source):
                return [head + source[at:] for head in out]
            end = start + 2
            parts = ["*"]
            if source[start + 1] in "({":
                end = _reference_end(source, start) or len(source)
                parts = reference(source[start:end], active)
            out = [head + source[at:start] + part for head in out for part in parts]
            if len(out) > _MAX_READINGS:
                return ["*"]
            at = end

    return sorted({word for name in read(text, ()) for word in name.split()})


def _names_make(word):
    """Whether *word* names a make program, whatever variable stands in front of
    it: `$(Q)$(MAKE)` and `$(BIN)/make` do."""
    while word:
        if _MAKE_VARIABLE_WORD.fullmatch(word):
            return True
        end = _reference_end(word, 0) if word[:2] in ("$(", "${") else None
        if end is None:
            break
        word = word[end:].lstrip("@+-")
    return posixpath.basename(word) in ("make", "gmake")


def _make_call(words):
    """The make command *words* runs, from its program word on, or None.

    make is the program itself, or an argument a driver runs: the make
    variable anywhere, or a make program right after `--`. A command that only
    prints its arguments, or reads them as data, runs none of them."""
    for i, word in enumerate(words):
        if _MAKE_VARIABLE_WORD.fullmatch(word) or (
            _names_make(word) and (i == 0 or words[i - 1] == "--")
        ):
            return words[i:]
        if i == 0 and posixpath.basename(word) in _RUNS_NO_ARGUMENT | _TAKES_DATA:
            return None
    return None


def _make_goals(call, moved):
    """(goals, unresolved) of one make call, its words from the program on.
    *moved* says a command before it can have changed the folder."""
    goals, takes_next, may_count = [], False, False
    for word in call[1:]:
        if takes_next:
            takes_next = False
            continue
        if not word or (may_count and word.isdigit()):
            may_count = False
            continue
        may_count = False
        if word in _FLAGS_PRINT_ONLY:
            return [], []
        if word.startswith("--"):
            flag, has_value, _ = word.partition("=")
            if "$" in flag or (
                len(flag) > 2 and any(f.startswith(flag) for f in _FLAGS_ELSEWHERE)
            ):
                moved = True
            takes_next = flag in _FLAGS_WITH_ARG and not has_value
            may_count = flag in ("--jobs", "--load-average")
        elif word.startswith("-"):
            for at, letter in enumerate(word[1:], 2):
                if letter in _LETTERS_ELSEWHERE or letter == "$":
                    moved = True
                if letter in _LETTERS_WITH_ARG:
                    takes_next = at == len(word)
                if letter in _LETTERS_WITH_OPTIONAL_ARG:
                    may_count = at == len(word)
                if (
                    letter
                    in _LETTERS_ELSEWHERE
                    + _LETTERS_WITH_ARG
                    + _LETTERS_WITH_OPTIONAL_ARG
                    + "$"
                ):
                    break
        elif "=" not in word.split("$", 1)[0]:
            goals.append(word)
    if moved:
        return [], [" ".join(call)]
    if not goals:
        return [], ["%s (its default goal)" % call[0]]
    built = [goal for goal in goals if any(ch in goal for ch in "$`{*?[")]
    return [goal for goal in goals if goal not in built], built


def _expands_shell_name(word, name):
    """Whether *word* holds the shell variable *name*, as `$name` or `${name...`."""
    for lead in ("$", "${"):
        at = word.find(lead + name)
        while at >= 0:
            after = word[at + len(lead + name) :][:1]
            if not (after.isalnum() or after == "_"):
                return True
            at = word.find(lead + name, at + 1)
    return False


def _runs_make(text):
    """Whether *text*, run as a command or used as a program name, runs make."""
    return (
        _names_make(text)
        or bool(_MAKE_VARIABLE_WORD.search(text))
        or (bool(_RECURSE.search(text)) and any(_line_calls(text, text)))
    )


def _command_calls(words, moved, feeds_make):
    """(goals, unresolved) of one simple command. make named anywhere the command
    is not known to treat as data counts: a call whose goals can be read gives
    them, and anything else is unresolved rather than assumed to run nothing."""
    program = posixpath.basename(words[0])
    if program in _RUNS_NO_ARGUMENT or program in _TAKES_DATA:
        return [], []
    whole = " ".join(words)
    if _BUILT[1:] in words[0]:
        return [], [whole]  # the program is the output of a command naming make
    if feeds_make and program in _SHELLS and not [w for w in words[1:] if w[0] != "-"]:
        return [], [whole]  # a shell that reads its script from the pipe
    call = _make_call(words)
    if call is not None:
        return _make_goals(call, moved or program in _RUNS_ELSEWHERE)
    goals, unresolved = [], []
    for word in words:
        if not _RECURSE.search(word):
            continue
        if len(word.split()) > 1 and _recipe_commands(word)[0] != [[word]]:
            found, opaque = _line_calls(word, word)
            goals.extend(found)
            if not (found or opaque) and not _MAKE_VARIABLE_WORD.search(word):
                continue  # the text only prints or tests the word
        unresolved = [whole]
    return goals, unresolved


def _line_calls(line, source):
    """(goals, unresolved) of one line of shell text. *source* is the text it was
    read from, for what reaches a shell through a pipe."""
    # Four checks read the same recipes, and no reader changes the answer.
    commands, complete = _once(_recipe_commands, line)
    if not complete and _RECURSE.search(line.replace("$$", "$")):
        return [], [line.strip()]
    feeds_make = bool(_RECURSE.search(source.replace("$$", "$")))
    moved = any(
        posixpath.basename(words[0]) in _CHANGES_FOLDER
        and words[1:] not in (["."], ["$(CURDIR)"], ["${CURDIR}"])
        for words in commands
    )
    goals, unresolved, holders = [], [], []
    for words in commands:
        program = posixpath.basename(words[0])
        if program == _ASSIGNS or program in _SETS_VARIABLES:
            for word in words[1:]:
                name, _, value = word.partition("=")
                if value and _runs_make(value):
                    holders.append(name)
                    if program != _ASSIGNS:
                        unresolved.append(word)
        elif program == "for":
            if any(_runs_make(word) for word in words[3:]):
                holders.append(words[1])
        elif (
            any(_expands_shell_name(word, name) for name in holders for word in words)
            and program not in _RUNS_NO_ARGUMENT
            and program not in _TAKES_DATA
        ):
            unresolved.append(" ".join(words))
        else:
            found, opaque = _command_calls(words, moved, feeds_make)
            goals.extend(found)
            unresolved.extend(opaque)
    return goals, unresolved


def _recursions(cmd, variables=None):
    """(goals, unresolved) of the make calls one recipe command makes.

    A call to make is a make program or variable where a command runs: at the
    front of a command, behind a wrapper such as `timeout`, after a driver's
    `--`, or in the text make's functions, *variables* and the shell's own
    substitutions leave there. Its goals are edges. Where make is named and the
    text does not settle whether or what it runs, the command is unresolved."""
    variables = variables or _MakeVariables({}, (), _changes_calls)
    if "make" not in cmd.lower() and not any(
        name in cmd or "$($" in cmd or "$(${" in cmd for name in variables.relevant
    ):
        return [], []
    try:
        texts, ran = _make_readings(cmd, variables)
    except _UndecidedText:  # noqa: DROP001 -- returned as unresolved, which check_W reports and the gate runner refuses
        return [], [cmd.strip()]
    goals, unresolved = [], []
    for text in texts + ran:
        for line in text.split("\n"):
            if _RECURSE.search(text.replace("$$", "$")) or _BUILT[1:] in line:
                found, opaque = _line_calls(line, text)
                goals.extend(found)
                unresolved.extend(opaque)
    for mark in (_BUILT, _OPAQUE):
        unresolved = [
            text.replace("$(%s)" % mark[1:], "$(...)").replace(mark, "$(...)")
            for text in unresolved
        ]
    return (
        list(collections.OrderedDict.fromkeys(goals)),
        list(collections.OrderedDict.fromkeys(unresolved)),
    )


# `.RECIPEPREFIX = >` (or :=, ?=, += ...) changes the character that opens a recipe
# line, so a reader that looks for a tab sees no recipe after it.
_RECIPEPREFIX_ASSIGN = re.compile(r"\.RECIPEPREFIX\s*(?:::?|[?+!])?=")


def _rule_stop(body, stops=";#"):
    """Index of the first unescaped delimiter in stops outside make references,
    or None. By default, `;` opens a recipe and `#` opens a make comment.

    One scan answers both, as make's own does. It skips a `$(...)` or `${...}`
    reference, counting only that reference's own kind of bracket, and a
    character behind an odd number of backslashes, which make reads literally.
    """
    index, escaped = 0, False
    while index < len(body):
        ch = body[index]
        if ch == "$" and index + 1 < len(body):
            opening = body[index + 1]
            index += 2
            closing = {"(": ")", "{": "}"}.get(opening)
            depth = 1 if closing else 0
            while depth and index < len(body):
                depth += (body[index] == opening) - (body[index] == closing)
                index += 1
            escaped = False
            continue
        if ch in stops and not escaped:
            return index
        escaped = ch == "\\" and not escaped
        index += 1
    return None


def make_target_rules(
    text, specials=None, unmodelled=None, computed=None, variables=None
):
    """Every explicit rule in one makefile's text, as MakeRule records in order.

    Reads what make reads: `\\`-continuations joined (lineno is the rule's first
    physical line), `define`...`endef` bodies, assignments, target-specific
    variables, pattern rules, `$`-named and dotted special targets skipped, one
    record per target on a multi-target line. help is the text after `## `
    (None without one); prereqs drops order-only `|` and moves `$`-references to
    unresolved; recursions are the goals of the make calls in the recipe, read
    with the variables *text* assigns, or with *variables* (_make_variables) when
    the caller has read more makefiles than this one. A list passed as computed
    receives the record of each rule the result skips for a variable in its name.
    A list passed as specials receives (name, lineno) for each dotted special
    target the records skip. A list passed as unmodelled receives (lineno, kind,
    name) for each construct this reader does not model and a gate must not pass
    in silence: kind "recipeprefix" for a `.RECIPEPREFIX` assignment (which moves
    where a recipe starts), kind "inline" for any rule whose recipe
    follows a `;` on the rule line with non-whitespace text after it (name is
    its first target). An empty inline recipe contributes no prerequisites."""
    rules, skipped, current = [], [], []
    if variables is None:
        variables = _make_variables([("", text)])
    for first, line in _logical_lines(text, skip_defines=True):
        start = first - 1
        stripped = line.strip()
        if (
            unmodelled is not None
            and not line.startswith("\t")
            and _RECIPEPREFIX_ASSIGN.search(_strip_make_comment(line))
        ):
            unmodelled.append((start + 1, "recipeprefix", ""))
        if line.startswith("\t"):
            if not current:
                continue
            cmd = _recipe_command(line)
            if not cmd:
                continue
            found, opaque = _recursions(cmd, variables)
            prefix = _RECIPE_PREFIX.match(line.lstrip("\t ")).group(0)
            for rec in current:
                if not rec["recipe"]:
                    rec["first_prefix"] = prefix.replace(" ", "").replace("\t", "")
                rec["recipe"].append(cmd)
                rec["recursions"].extend(found)
                rec["unresolved"].extend(opaque)
            continue
        if (
            not stripped
            or stripped.startswith("#")
            or _MAKE_CONDITIONAL.match(stripped)
        ):
            continue
        if _MAKE_ASSIGN.fullmatch(line):
            current = []
            continue
        m = _RULE_HEAD.fullmatch(line) if _rule_stop(line, ":#") is not None else None
        if not m:
            current = []
            continue
        names, rest = _make_words(m.group(1).rstrip("& ")), m.group(3)
        stop = _rule_stop(rest)
        inline_at = stop if stop is not None and rest[stop] == ";" else None
        # After the `;` a hash belongs to the shell recipe, yet a `## ` there is
        # still read as help so the refusal can name an annotated target.
        hash_at = rest.find("#", stop) if stop is not None else -1
        body = rest if stop is None else rest[:stop]
        help_ = None
        if hash_at >= 0:
            hm = re.match(r"##(?:\s+(.*)|\s*$)", rest[hash_at:])
            if hm:
                help_ = (hm.group(1) or "").strip()
        if (
            _TARGET_VAR.match(body)
            or "%" in m.group(1)
            or ("%" in body and ":" in body)
        ):
            current = []
            continue
        if (
            inline_at is not None
            and unmodelled is not None
            and rest[inline_at + 1 :].strip()
        ):
            unmodelled.append((start + 1, "inline", names[0]))
        prereqs, unresolved = [], []
        for word in _make_words(body):
            if word == "|":
                continue
            (unresolved if "$" in word else prereqs).append(word)
        current = []
        for name in names:
            if _SPECIAL_TARGET.fullmatch(name) and specials is not None:
                specials.append((name, start + 1))
            if _SPECIAL_TARGET.fullmatch(name):
                continue
            rec = {
                "target": name,
                "help": help_,
                "prereqs": list(prereqs),
                "recursions": [],
                "unresolved": list(unresolved),
                "recipe": [],
                "lineno": start + 1,
                "first_prefix": "",
            }
            current.append(rec)
            (skipped if "$" in name else rules).append(rec)

    def record(r):
        return MakeRule(
            r["target"],
            r["help"],
            r["prereqs"],
            r["recursions"],
            r["unresolved"],
            r["recipe"],
            r["recipe"][0] if r["recipe"] else None,
            r["lineno"],
            r["first_prefix"],
        )

    if computed is not None:
        computed.extend(record(r) for r in skipped)
    return [record(r) for r in rules]


def _strip_make_comment(value):
    """An assignment's value as make stores it: an unescaped `#` starts a make
    comment there, even inside shell quotes."""
    m = re.search(r"(?<!\\)#", value)
    return value if m is None else value[: m.start()].rstrip()


def _logical_lines(text, *, skip_defines=False):
    """[(first line number, text)]: each line with its backslash continuations
    joined, as make reads it. skip_defines omits nested definition bodies."""
    out, buf, start = [], None, 0
    for n, raw in enumerate(text.split("\n"), 1):
        raw = raw.rstrip("\r")
        if buf is None:
            buf, start = raw, n
        else:
            buf += raw.lstrip(" \t")
        if (len(buf) - len(buf.rstrip("\\"))) % 2:
            buf = buf[:-1].rstrip(" \t") + " "
            continue
        out.append((start, buf))
        buf = None
    if buf is not None:
        out.append((start, buf))
    if skip_defines:
        visible, depth = [], 0
        for first, line in out:
            if not line.startswith("\t") and _DEFINE_OPEN.match(line):
                depth += 1
                if depth == 1:
                    # Preserve a non-rule boundary so recipes cannot attach
                    # through a definition to the preceding target.
                    visible.append((first, "define"))
            elif depth:
                if not line.startswith("\t") and _ENDEF.match(line):
                    depth -= 1
            else:
                visible.append((first, line))
        return visible
    return out
