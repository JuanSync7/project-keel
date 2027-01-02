"""The last line of every vault program: its exit code, the code's name and what it means (R-CODE-31).

A program's `if __name__ == "__main__"` block is one call, `exits.run("<script name>", main, TABLE)`. run calls
main, turns however it ended into an exit code, prints the line on stderr and exits with that code. stdout
keeps only the program's own output, so a caller that reads it (a hook reading JSON, a pipe) is not disturbed.

How main can end, and the code each way gives:
- returns None or an int: that int (None is 0);
- `raise SystemExit("message")`: the message, then 1;
- `raise SystemExit(n)`, argparse's own usage exit among them: n;
- any other exception: its traceback, then `bug` (1 unless the program's table has a code of its own for it);
- a print that fails because the reader of stdout is gone (a pipe into `head`): 141, the shell's code for SIGPIPE
  (128 + 13), with no traceback: what main had still to do was not done;
- Ctrl-C: 130, the shell's code for SIGINT (128 + 2). A program that turns a hangup or a terminate into
  SystemExit(129) or SystemExit(143) gets their names on the line too.

Output that could not be written (a full disk) turns a 0 into 1: the program did not deliver what it says it did.
A reader that is gone when main has ended leaves the program's own code, and so does a run started with no stdout.

The table is the program's list of (code, NAME, what it means), the one table its docs carry (R-CODE-6). It
starts with the codes of CONVENTION, which a program may name in its own words (rulepack's 1 is NO, a check
that ran and said no), and adds the program's own codes. A code main returns that is not in it is still
returned, and its line says UNLISTED, so a missing row shows up instead of reading as a known answer.
Codes 126 and above are the shell's own and are refused in a table.

Written for the host's own python3 (3.6): sync.sh and the session hook run it.
"""
import os
import select
import sys
import traceback

CONVENTION = [
    (0, "OK", "it did what was asked, or there was nothing to do"),
    (1, "FAILED", "it could not finish, or a check ran and the answer is no; the message above says which"),
    (2, "USAGE", "it was called wrongly: check the command line against the script's docstring"),
]
UNLISTED = ("UNLISTED", "this code is not in the program's exit table, which is a bug in the program")
READER_GONE = 141
INTERRUPTED = (130, "INTERRUPTED", "stopped by Ctrl-C before it finished")
SIGNALLED = {INTERRUPTED[0]: INTERRUPTED[1:], 129: ("HANGUP", "stopped by a hangup before it finished"),
             READER_GONE: ("READER_GONE", "stopped before it finished: the reader of its output went away"),
             143: ("TERMINATED", "stopped by a terminate signal before it finished")}
SHELL_CODES = 126  # 126 and above: not executable, not found, killed by a signal


def check_table(table):
    """Refuse a table that repeats a code, takes a shell code, or does not start with the convention's codes."""
    codes = [row[0] for row in table]
    if len(set(codes)) != len(codes):
        raise ValueError("exit table repeats a code: %s" % codes)
    if codes[:len(CONVENTION)] != [row[0] for row in CONVENTION]:
        raise ValueError("exit table must start with the codes of exits.CONVENTION (0 OK, 1 FAILED, 2 USAGE)")
    if any(c >= SHELL_CODES or c < 0 for c in codes):
        raise ValueError("exit table takes a code the shell uses (126 and above) or a negative one: %s" % codes)


def describe(prog, code, table=CONVENTION):
    """-> the line for `code`: "<prog>: exit <code> <NAME>: <what it means>"."""
    rows = {c: (name, means) for c, name, means in table}
    if code in SIGNALLED:
        rows[code] = SIGNALLED[code]
    name, means = rows.get(code, UNLISTED)
    return "%s: exit %d %s: %s" % (prog, code, name, means)


def _reader_gone():
    """True when stdout is the pipe that broke. Nothing is written to learn it: stdout may still have its reader."""
    try:
        if hasattr(select, "poll"):
            pipe = select.poll()
            pipe.register(sys.stdout.fileno(), 0)
            return any(event & select.POLLERR for _, event in pipe.poll(0))
        sys.stdout.flush()   # Windows: what the failed print left in the buffer fails again
    except BrokenPipeError:
        return True
    except (AttributeError, OSError, ValueError):  # allow R-CODE-7: no stdout, or a closed one, is no pipe that broke
        pass
    return False


def _code(main, bug):
    """Call main -> its exit code, after printing what the way it ended asks for (a message, a traceback)."""
    try:
        code = main()
    except SystemExit as e:
        code = e.code
        if code is not None and not isinstance(code, int):
            print(code, file=sys.stderr)
            return 1
    except KeyboardInterrupt:
        return INTERRUPTED[0]
    except Exception as e:
        if isinstance(e, BrokenPipeError) and _reader_gone():
            return READER_GONE
        traceback.print_exc()
        return bug
    return 0 if code is None else code


def _silence_stdout():
    """Point fd 1 at the null device: text still buffered that could not be written would fail again when the
    interpreter shuts down, and turn the exit code into 120."""
    try:
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, sys.stdout.fileno())
        os.close(null)
    except (OSError, ValueError):  # allow R-CODE-7: stdout is closed for good, so nothing is left to flush
        pass


def run(prog, main, table=CONVENTION, bug=1):
    """Run main(), print its exit line on stderr and exit with its code. Never returns."""
    check_table(table)
    code = _code(main, bug)
    try:
        if sys.stdout is not None:  # None: started with stdout closed, so there was never anywhere to print to
            sys.stdout.flush()  # the program's output comes before the line, even when both go to one file
    except (OSError, ValueError) as e:  # stdout closed, full, or its reader gone: the line still comes
        print("%s: stdout could not be flushed (%s): its last output may be lost" % (prog, e), file=sys.stderr)
        # a reader that is gone asked for no more, and a program that closed stdout itself has written it all
        if code == 0 and isinstance(e, OSError) and not isinstance(e, BrokenPipeError):
            code = 1
        _silence_stdout()
    print(describe(prog, code, table), file=sys.stderr)
    sys.exit(code)
