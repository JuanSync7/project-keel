"""
title: Integration — the swallowed-error gate catches each planted fault
kind: tests
layer: n/a
summary: The self-test of tests/integration/test_swallowed_error_gate.py, kept in the template (docs/adr/keel/K-0033-tests-of-keel-s-own-scripts-stay-in-the-template.md): each handler, call and suppression that drops an error, and the ones that act or explain. It imports the readers it proves from that file, which ships. Not a writer: it writes only under pytest's tmp_path.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))
from test_swallowed_error_gate import (  # noqa: E402
    swallow_findings,
)

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration


# --- fixtures: each rule can fail ---------------------------------------------------


def _project(tmp_path, text):
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "mod.py").write_text(text, encoding="utf-8")
    return root


def _wrap(handler):
    return "def f():\n    try:\n        g()\n%s" % handler


@pytest.mark.parametrize(
    "handler, what",
    [
        ("    except:\n        pass\n", "a bare `except:`"),
        ("    except:\n        raise\n", "a bare `except:`"),
        ("    except Exception:\n        pass\n", "`except Exception`"),
        ("    except BaseException:\n        return None\n", "`except BaseException`"),
        (
            "    except (ValueError, Exception):\n        return 0\n",
            "`except Exception`",
        ),
        ("    except builtins.Exception:\n        ...\n", "`except Exception`"),
        ("    except Exception as exc:\n        return\n", "`except Exception`"),
        ("    except Exception:  # noqa: BLE001\n        pass\n", "`except Exception`"),
        (
            "    except Exception:  # noqa: BLE001 --  \n        pass\n",
            "`except Exception`",
        ),
        ("    except Exception:\n        return -1\n", "`except Exception`"),
        ("    except Exception:\n        return []\n", "`except Exception`"),
        ("    except Exception:\n        return {}\n", "`except Exception`"),
        ("    except Exception:\n        return ()\n", "`except Exception`"),
        (
            "    except Exception:\n        return {'ok': False, 'n': -1}\n",
            "`except Exception`",
        ),
        ("    except Exception:\n        x = None\n", "`except Exception`"),
        (
            "    except Exception:  # noqa: BLE001 E722\n        pass\n",
            "`except Exception`",
        ),
    ],
    ids=[
        "bare pass",
        "bare raise",
        "Exception pass",
        "BaseException return None",
        "tuple return constant",
        "attribute ellipsis",
        "bound name dropped",
        "suppression without reason",
        "suppression with blank reason",
        "return a negative constant",
        "return an empty list",
        "return an empty dict",
        "return an empty tuple",
        "return a container of constants",
        "assign a constant and fall through",
        "space-separated codes, no reason",
    ],
)
def test_a_swallowing_handler_is_a_finding(tmp_path, handler, what):
    result = swallow_findings(_project(tmp_path, _wrap(handler)))
    assert len(result["findings"]) == 1, result
    assert result["findings"][0].startswith("src/mod.py:4: %s" % what), result


@pytest.mark.parametrize(
    "handler",
    [
        "    except Exception:\n        raise\n",
        "    except Exception as exc:\n        raise RuntimeError('g') from exc\n",
        "    except Exception as exc:\n        log(exc)\n        return 1\n",
        "    except ValueError as exc:\n        log(exc)\n",
        "    except Exception:  # noqa: BLE001 -- g's failure is reported by g\n"
        "        pass\n",
        "    except:  # noqa: E722 — the probe may fail in any way\n        return None\n",
        "    except (\n        Exception\n    ):  # noqa: BLE001: any probe failure\n"
        "        pass\n",
        "    except Exception:  # noqa: BLE001 E722 -- g's failure is reported by g\n"
        "        pass\n",
        "    except Exception as exc:\n        return [exc]\n",
    ],
    ids=[
        "re-raise",
        "raise from",
        "uses the error",
        "narrow type that uses the error",
        "reasoned BLE001",
        "reasoned E722",
        "reason on the clause's last line",
        "space-separated codes with a reason",
        "returns the error in a container",
    ],
)
def test_a_handler_that_handles_or_explains_is_no_finding(tmp_path, handler):
    result = swallow_findings(_project(tmp_path, _wrap(handler)))
    assert result["findings"] == [] and result["narrow"] == [], result
    assert result["handlers"] == 1, result


def _loop(handler):
    return "def f():\n    for x in xs:\n        try:\n            g(x)\n%s" % handler


@pytest.mark.parametrize(
    "text, what",
    [
        (_wrap("    except ValueError:\n        pass\n"), "`except ValueError`"),
        (
            _wrap("    except (KeyError, OSError):\n        ...\n"),
            "`except (KeyError, OSError)`",
        ),
        (
            _wrap("    except os.error as exc:\n        'ignored'\n"),
            "`except os.error`",
        ),
        (
            _loop("        except ValueError:\n            continue\n"),
            "`except ValueError`",
        ),
        (
            _loop("        except ValueError:\n            break\n"),
            "`except ValueError`",
        ),
        (
            _wrap("    except ValueError:\n        return None\n"),
            "`except ValueError` that puts a fixed value in place of the error",
        ),
        (
            _wrap("    except KeyError:\n        return -1\n"),
            "`except KeyError` that puts a fixed value in place of the error",
        ),
        (
            _wrap("    except OSError:\n        return\n"),
            "`except OSError` that puts a fixed value in place of the error",
        ),
        (
            _wrap("    except ValueError:\n        found = []\n"),
            "`except ValueError` that puts a fixed value in place of the error",
        ),
        (
            _wrap("    except ValueError:\n        found: dict = {}\n"),
            "`except ValueError` that puts a fixed value in place of the error",
        ),
        (
            _wrap("    except ValueError:  # noqa: DROP001\n        pass\n"),
            "`except ValueError`",
        ),
        (
            _wrap(
                "    except ValueError:  # noqa: BLE001 -- wrong code\n        pass\n"
            ),
            "`except ValueError`",
        ),
    ],
    ids=[
        "pass",
        "tuple ellipsis",
        "attribute string",
        "continue",
        "break",
        "return None",
        "return a signed constant",
        "bare return",
        "assign an empty list",
        "annotated assign of an empty dict",
        "suppression without reason",
        "another rule's code",
    ],
)
def test_a_narrow_handler_that_only_drops_the_error_is_a_finding(tmp_path, text, what):
    result = swallow_findings(_project(tmp_path, text))
    assert result["findings"] == [], result
    assert len(result["narrow"]) == 1, result
    line = result["narrow"][0]
    assert line.split(": ", 1)[1].startswith(what), result
    assert "# noqa: DROP001 --" in line, line


@pytest.mark.parametrize(
    "handler",
    [
        "    except ValueError:  # noqa: DROP001 -- the probe may find no value\n"
        "        pass\n",
        "    except ValueError:\n        raise\n",
        "    except ValueError:  # noqa: DROP001 -- absent is None, as documented\n"
        "        return None\n",
        "    except ValueError:\n        cleanup()\n",
        "    except ValueError:\n        return fallback()\n",
        "    except ValueError as exc:\n        found = [str(exc)]\n",
        "    except Exception:  # noqa: BLE001 -- g reports its own failure\n"
        "        pass\n",
    ],
    ids=[
        "reasoned DROP001",
        "re-raise",
        "reasoned fixed value",
        "does work",
        "returns computed work",
        "keeps the error",
        "broad type is the broad rule's",
    ],
)
def test_a_narrow_handler_that_acts_or_explains_is_no_finding(tmp_path, handler):
    result = swallow_findings(_project(tmp_path, _wrap(handler)))
    assert result["narrow"] == [], result


def _calls(body):
    return (
        "def f():\n    try:\n        g()\n    except Exception:\n        raise\n" + body
    )


@pytest.mark.parametrize(
    "body, what, code",
    [
        (
            "import contextlib\nwith contextlib.suppress(OSError):\n    h()\n",
            "`contextlib.suppress(...)`",
            "DROP002",
        ),
        (
            "import contextlib as cl\nwith cl.suppress(OSError):\n    h()\n",
            "`contextlib.suppress(...)`",
            "DROP002",
        ),
        (
            "from contextlib import suppress\nwith suppress(OSError):\n    h()\n",
            "`contextlib.suppress(...)`",
            "DROP002",
        ),
        (
            "from contextlib import suppress as quiet\nwith quiet(OSError):\n    h()\n",
            "`contextlib.suppress(...)`",
            "DROP002",
        ),
        (
            "shutil.rmtree(d, ignore_errors=True)\n",
            "`ignore_errors=True`",
            "DROP003",
        ),
        (
            "shutil.rmtree(\n    d,\n    ignore_errors=True,\n)\n",
            "`ignore_errors=True`",
            "DROP003",
        ),
        (
            "shutil.rmtree(d, ignore_errors=True)  # noqa: DROP003\n",
            "`ignore_errors=True`",
            "DROP003",
        ),
        (
            "shutil.rmtree(d, ignore_errors=True)  # noqa: DROP002 -- wrong code\n",
            "`ignore_errors=True`",
            "DROP003",
        ),
    ],
    ids=[
        "module attribute",
        "module alias",
        "imported name",
        "imported alias",
        "ignore_errors",
        "ignore_errors over lines",
        "suppression without reason",
        "another rule's code",
    ],
)
def test_a_call_that_drops_an_error_is_a_finding(tmp_path, body, what, code):
    result = swallow_findings(_project(tmp_path, _calls(body)))
    assert len(result["calls"]) == 1, result
    line = result["calls"][0]
    assert line.split(": ", 1)[1].startswith(what), result
    assert "# noqa: %s --" % code in line, line


@pytest.mark.parametrize(
    "body",
    [
        "import contextlib\n"
        "with contextlib.suppress(OSError):  # noqa: DROP002 -- h is best effort\n"
        "    h()\n",
        "shutil.rmtree(\n    d,\n    ignore_errors=True,\n)  # noqa: DROP003 -- scratch\n",
        "shutil.rmtree(d, ignore_errors=False)\n",
        "shutil.rmtree(d, ignore_errors=flag)\n",
        "with suppress(OSError):\n    h()\n",
        "import contextlib\nwith contextlib.nullcontext():\n    h()\n",
        "with other.suppress(OSError):\n    h()\n",
    ],
    ids=[
        "reasoned DROP002",
        "reasoned DROP003 after the closing bracket",
        "ignore_errors False",
        "ignore_errors not a constant",
        "suppress not from contextlib",
        "another contextlib call",
        "suppress of another module",
    ],
)
def test_a_call_that_keeps_or_explains_the_error_is_no_finding(tmp_path, body):
    result = swallow_findings(_project(tmp_path, _calls(body)))
    assert result["calls"] == [], result


@pytest.mark.parametrize("code", ["DROP001", "DROP002", "DROP003"])
def test_a_blank_reason_on_a_gate_owned_code_is_a_finding(tmp_path, code):
    text = _calls("x = 1  # noqa: %s\n" % code)
    result = swallow_findings(_project(tmp_path, text))
    assert result["blank"] == [
        "src/mod.py:6: `# noqa: %s` gives no reason; say after the codes why "
        "the error may be dropped, or handle it" % code
    ], result


def test_a_blank_suppression_reason_is_a_finding_wherever_it_stands(tmp_path):
    text = (
        "def f():\n"
        "    try:\n"
        "        g()\n"
        "    except Exception as exc:  # noqa: BLE001\n"
        "        log(exc)\n"
        "x = 1  # noqa: E501\n"
    )
    result = swallow_findings(_project(tmp_path, text))
    assert result["findings"] == [], result
    assert result["blank"] == [
        "src/mod.py:4: `# noqa: BLE001` gives no reason; say after the codes why "
        "the error may be dropped, or handle it"
    ], result


def test_a_tree_with_no_handler_is_an_error_not_a_pass(tmp_path):
    with pytest.raises(st.SourceTreeError, match="zero items"):
        swallow_findings(_project(tmp_path, "x = 1\n"))


def test_a_tree_with_no_python_file_is_an_error_not_a_pass(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    with pytest.raises(st.SourceTreeError, match="zero items"):
        swallow_findings(root)


def test_space_separated_codes_are_all_codes_never_the_reason(tmp_path):
    """ruff reads codes separated by spaces as well as commas, so a second
    code is no reason for the first."""
    text = (
        "def f():\n"
        "    try:\n"
        "        g()\n"
        "    except Exception as exc:  # noqa: BLE001 E722\n"
        "        log(exc)\n"
    )
    result = swallow_findings(_project(tmp_path, text))
    assert result["blank"] == [
        "src/mod.py:4: `# noqa: BLE001, E722` gives no reason; say after the codes "
        "why the error may be dropped, or handle it"
    ], result


@pytest.mark.parametrize(
    "argument",
    [
        "ignore_errors=1",
        "ignore_errors=-2",
        "ignore_errors='yes'",
        "ignore_errors=b'yes'",
        "ignore_errors=1.5",
        "**{'ignore_errors': True}",
        "**{'ignore_errors': 3}",
        "**{**{'ignore_errors': True}}",
    ],
)
def test_truthy_ignore_keyword_requires_a_reason(tmp_path, argument):
    text = _calls("cleanup(path, %s)\n" % argument)
    result = swallow_findings(_project(tmp_path, text))
    assert len(result["calls"]) == 1, result
    assert "# noqa: DROP003 --" in result["calls"][0], result


@pytest.mark.parametrize(
    "argument",
    [
        "ignore_errors=False",
        "ignore_errors=0",
        "ignore_errors=''",
        "ignore_errors=None",
        "ignore_errors=flag",
        "**{'ignore_errors': False}",
        "**{'ignore_errors': flag}",
        "**options",
        "**{'other': True}",
        "**{'ignore_errors': True, 'ignore_errors': False}",
    ],
)
def test_nontruthy_dynamic_or_reasoned_ignore_keyword_is_allowed(tmp_path, argument):
    # A dynamic option does not prove that this call drops a failure.
    result = swallow_findings(
        _project(tmp_path, _calls("cleanup(path, %s)\n" % argument))
    )
    assert result["calls"] == [], result


@pytest.mark.parametrize(
    "argument",
    [
        "ignore_cleanup_errors=True",
        "ignore_cleanup_errors=1",
        "**{'ignore_cleanup_errors': True}",
    ],
)
def test_cleanup_ignore_keyword_requires_a_reason(tmp_path, argument):
    result = swallow_findings(
        _project(tmp_path, _calls("TemporaryDirectory(%s)\n" % argument))
    )
    assert len(result["calls"]) == 1, result
    assert "# noqa: DROP003 --" in result["calls"][0], result


@pytest.mark.parametrize(
    "body",
    [
        "TemporaryDirectory(ignore_cleanup_errors=False)\n",
        "TemporaryDirectory(ignore_cleanup_errors=flag)\n",
        "TemporaryDirectory(**{'ignore_cleanup_errors': False})\n",
        "TemporaryDirectory(ignore_cleanup_errors=True)  # noqa: DROP003 -- scratch is disposable\n",
    ],
)
def test_cleanup_ignore_keyword_that_keeps_or_explains_errors_is_allowed(
    tmp_path, body
):
    result = swallow_findings(_project(tmp_path, _calls(body)))
    assert result["calls"] == [], result


@pytest.mark.parametrize("keyword", ["onerror", "onexc"])
@pytest.mark.parametrize("value", ["None", "0", "'ignored'", "[]", "{'ok': False}"])
def test_error_callback_that_only_drops_requires_a_reason(tmp_path, keyword, value):
    body = "shutil.rmtree(path, %s=lambda *args: %s)\n" % (keyword, value)
    result = swallow_findings(_project(tmp_path, _calls(body)))
    assert len(result["calls"]) == 1, result
    assert "# noqa: DROP003 --" in result["calls"][0], result


@pytest.mark.parametrize(
    "body",
    [
        "shutil.rmtree(path, onerror=lambda *args: log(args))\n",
        "shutil.rmtree(path, onexc=lambda *args: args[-1])\n",
        "shutil.rmtree(path, onerror=None)\n",
        "def handle(*args):\n    log(args)\n    raise args[-1]\n"
        "shutil.rmtree(path, onerror=handle)\n",
        "shutil.rmtree(path, onexc=lambda *args: None)  # noqa: DROP003 -- scratch may remain\n",
    ],
)
def test_error_callback_that_acts_or_explains_is_allowed(tmp_path, body):
    result = swallow_findings(_project(tmp_path, _calls(body)))
    assert result["calls"] == [], result


@pytest.mark.parametrize(
    "body",
    [
        "import contextlib\ns = contextlib.suppress\nwith s(Exception):\n    h()\n",
        "import contextlib as cl\ns = cl.suppress\nt = s\nwith t(OSError):\n    h()\n",
        "from contextlib import suppress as quiet\ns = quiet\nwith s(OSError):\n    h()\n",
        "from contextlib import *\nwith suppress(Exception):\n    h()\n",
        "import contextlib\ndef local():\n    s = contextlib.suppress\n    with s(Exception):\n        h()\n",
    ],
)
def test_bound_or_star_imported_suppress_requires_a_reason(tmp_path, body):
    result = swallow_findings(_project(tmp_path, _calls(body)))
    assert len(result["calls"]) == 1, result
    assert "# noqa: DROP002 --" in result["calls"][0], result


@pytest.mark.parametrize(
    "body",
    [
        "s = other.suppress\nwith s(Exception):\n    h()\n",
        "from other import *\nwith suppress(Exception):\n    h()\n",
        "import contextlib\ns = contextlib.nullcontext\nwith s():\n    h()\n",
        "import contextlib\ns = contextlib.suppress\n"
        "with s(Exception):  # noqa: DROP002 -- optional cleanup\n    h()\n",
        "from contextlib import *\n"
        "with suppress(Exception):  # noqa: DROP002 -- optional cleanup\n    h()\n",
    ],
)
def test_unrelated_or_reasoned_suppress_binding_is_allowed(tmp_path, body):
    result = swallow_findings(_project(tmp_path, _calls(body)))
    assert result["calls"] == [], result


@pytest.mark.parametrize(
    "caught, bucket", [("ValueError", "narrow"), ("Exception", "findings")]
)
@pytest.mark.parametrize(
    "expression",
    [
        "dict()",
        "list()",
        "set()",
        "tuple()",
        "str()",
        "f''",
        "f'absent'",
        "dict(a=1)",
        "list((1, 2))",
        "SENTINEL",
    ],
)
def test_fixed_constructor_string_or_module_name_requires_a_reason(
    tmp_path, caught, bucket, expression
):
    text = "SENTINEL = {'ok': False}\n" + _wrap(
        "    except %s:\n        return %s\n" % (caught, expression)
    )
    result = swallow_findings(_project(tmp_path, text))
    assert len(result[bucket]) == 1, result


@pytest.mark.parametrize(
    "caught, bucket, code",
    [("ValueError", "narrow", "DROP001"), ("Exception", "findings", "BLE001")],
)
@pytest.mark.parametrize(
    "prefix, expression",
    [
        ("", "dict(a=compute())"),
        ("", "list(compute())"),
        ("", "f'{compute()}'"),
        ("SENTINEL = compute()\n", "SENTINEL"),
        ("SENTINEL = None\nSENTINEL = compute()\n", "SENTINEL"),
        ("SENTINEL = None\nSENTINEL += compute()\n", "SENTINEL"),
        ("", "unknown"),
        ("dict = compute\n", "dict()"),
    ],
)
def test_computed_or_rebound_fixed_candidate_is_allowed(
    tmp_path, caught, bucket, code, prefix, expression
):
    # A name or constructor that can compute a value does not prove a drop.
    text = prefix + _wrap("    except %s:\n        return %s\n" % (caught, expression))
    result = swallow_findings(_project(tmp_path, text))
    assert result[bucket] == [], result


@pytest.mark.parametrize(
    "caught, code", [("ValueError", "DROP001"), ("Exception", "BLE001")]
)
@pytest.mark.parametrize(
    "expression", ["dict()", "list()", "set()", "tuple()", "str()", "f''", "SENTINEL"]
)
def test_reasoned_fixed_constructor_string_or_module_name_is_allowed(
    tmp_path, caught, code, expression
):
    text = "SENTINEL = None\n" + _wrap(
        "    except %s:  # noqa: %s -- absent is the documented fallback\n        return %s\n"
        % (caught, code, expression)
    )
    result = swallow_findings(_project(tmp_path, text))
    assert result["narrow"] == [] and result["findings"] == [], result


@pytest.mark.parametrize("parameter", ["SENTINEL", "dict"])
def test_local_binding_shadows_a_fixed_module_value(tmp_path, parameter):
    text = "SENTINEL = None\n" + _wrap(
        "    except ValueError:\n        return %s\n"
        % ("dict()" if parameter == "dict" else parameter)
    ).replace("def f():", "def f(%s):" % parameter)
    result = swallow_findings(_project(tmp_path, text))
    assert result["narrow"] == [], result


@pytest.mark.parametrize("argument", ["ignore_errors=1", "**{'ignore_errors': True}"])
def test_reasoned_truthy_ignore_keyword_is_allowed(tmp_path, argument):
    body = "cleanup(path, %s)  # noqa: DROP003 -- disposable scratch\n" % argument
    result = swallow_findings(_project(tmp_path, _calls(body)))
    assert result["calls"] == [], result


@pytest.mark.parametrize(
    "body, expected",
    [
        ("import contextlib\ns = contextlib.suppress\ns = s(Exception)\n", 1),
        ("from contextlib import suppress\nsuppress = suppress(Exception)\n", 1),
        (
            "import contextlib\ncl = contextlib\ns: object = cl.suppress\nwith s(Exception):\n    h()\n",
            1,
        ),
        (
            "from contextlib import suppress\nfrom other import suppress\nwith suppress(Exception):\n    h()\n",
            0,
        ),
        (
            "from contextlib import suppress as s\ndef f(s):\n    with s(Exception):\n        h()\n",
            0,
        ),
        (
            "import contextlib\ndef first():\n    s = contextlib.suppress\ndef second(s):\n    with s(Exception):\n        h()\n",
            0,
        ),
        (
            "import contextlib\ns = contextlib.suppress\ns = other\nwith s(Exception):\n    h()\n",
            0,
        ),
    ],
)
def test_suppress_bindings_follow_scope_and_assignment_order(tmp_path, body, expected):
    # Rebinding affects later calls; it cannot change the call on its own right side.
    result = swallow_findings(_project(tmp_path, _calls(body)))
    assert len(result["calls"]) == expected, result


@pytest.mark.parametrize(
    "prefix",
    [
        "if flag:\n    SENTINEL = None\n",
        "SENTINEL, other = (None, True)\n",
        "SENTINEL: object = None\n",
        "SENTINEL = OTHER\nOTHER = dict()\n",
    ],
)
def test_single_fixed_module_binding_forms_are_findings(tmp_path, prefix):
    text = prefix + _wrap("    except ValueError:\n        return SENTINEL\n")
    result = swallow_findings(_project(tmp_path, text))
    assert len(result["narrow"]) == 1, result
