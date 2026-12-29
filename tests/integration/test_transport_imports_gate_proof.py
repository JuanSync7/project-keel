"""
title: Integration — the transport name gate catches each planted collision
kind: tests
layer: n/a
summary: Proves that the gate on transport names catches each planted fault: a module or package named the same under src/ and a transport, a stale or blank declaration, and a transport directory that is missing.

The gate itself, test_transport_imports_gate.py, ships to projects; its proof stays in
the template (ADR K-0033). It also proves that scripts/import_paths.py puts back what
it changed when the import fails.
"""

import runpy
import sys
import types
from pathlib import Path

import pytest
from test_transport_imports_gate import name_collisions

_ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.integration


def _project(root, declarations=None):
    import json

    (root / "config").mkdir()
    (root / "config/project.json").write_text(
        json.dumps(
            {
                "transports": {"available": {"rest": "api/rest"}},
                "import_layers": {"bare_name_collisions": declarations or {}},
            }
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("package", [False, True])
def test_collision_gate_judges_modules_and_namespace_packages(tmp_path, package):
    _project(tmp_path)
    (tmp_path / "src").mkdir()
    transport = tmp_path / "api/rest"
    transport.mkdir(parents=True)
    (tmp_path / "src/widget.py").write_text("")
    if package:
        (transport / "widget").mkdir()
        (transport / "widget/child.py").write_text("")
        expected = "src/widget.py | api/rest/widget"
    else:
        (transport / "widget.py").write_text("")
        expected = "src/widget.py | api/rest/widget.py"
    assert name_collisions(tmp_path) == [expected]


def test_collision_gate_refuses_zero_scanned_directories(tmp_path):
    _project(tmp_path)
    with pytest.raises(ValueError, match="zero scanned"):
        name_collisions(tmp_path)


@pytest.mark.parametrize("present", ["source", "transport", "neither"])
def test_collision_declaration_does_not_apply_to_absent_paths(tmp_path, present):
    pair = "src/app | api/rest/app.py"
    _project(tmp_path, {pair: "public names retained"})
    (tmp_path / "src").mkdir()
    (tmp_path / "api/rest").mkdir(parents=True)
    if present == "source":
        (tmp_path / "src/app").mkdir()
    if present == "transport":
        (tmp_path / "api/rest/app.py").write_text("")
    assert name_collisions(tmp_path) == []


def test_collision_declaration_is_stale_when_existing_paths_do_not_collide(tmp_path):
    pair = "src/widget.py | api/rest/other.py"
    _project(tmp_path, {pair: "public names retained"})
    (tmp_path / "src").mkdir()
    (tmp_path / "api/rest").mkdir(parents=True)
    (tmp_path / "src/widget.py").write_text("")
    (tmp_path / "api/rest/other.py").write_text("")
    with pytest.raises(ValueError, match="stale bare-name declarations"):
        name_collisions(tmp_path)


def test_collision_gate_refuses_a_missing_declared_transport(tmp_path):
    _project(tmp_path)
    (tmp_path / "src").mkdir()
    with pytest.raises(ValueError, match="declared transport.*api/rest"):
        name_collisions(tmp_path)


def test_collision_gate_reports_no_declared_transports(tmp_path, capsys):
    import json

    _project(tmp_path)
    (tmp_path / "src").mkdir()
    manifest = tmp_path / "config/project.json"
    data = json.loads(manifest.read_text())
    data["transports"]["available"] = {}
    manifest.write_text(json.dumps(data))
    assert name_collisions(tmp_path) == []
    assert "no declared transports" in capsys.readouterr().out


@pytest.mark.parametrize("reason", ["", "  ", 3])
def test_collision_gate_refuses_blank_declarations(tmp_path, reason):
    _project(tmp_path, {"src/x.py | api/rest/x.py": reason})
    (tmp_path / "src").mkdir()
    with pytest.raises(ValueError, match="reasons"):
        name_collisions(tmp_path)


def test_scoped_path_rule_restores_on_failure(tmp_path):
    rule = runpy.run_path(str(_ROOT / "scripts/import_paths.py"))
    before = sys.path.copy()
    with pytest.raises(RuntimeError), rule["project_imports"](str(tmp_path)):
        assert str(tmp_path / "src") in sys.path
        raise RuntimeError("import failed")
    assert sys.path == before


@pytest.mark.parametrize("cached", [False, True])
def test_path_loader_restores_a_failed_module_entry(tmp_path, monkeypatch, cached):
    broken = tmp_path / "broken.py"
    broken.write_text('raise RuntimeError("broken dependency")\n', encoding="utf-8")
    name = "_keel_failed_import_test"
    previous = types.ModuleType(name)
    if cached:
        monkeypatch.setitem(sys.modules, name, previous)
    else:
        monkeypatch.delitem(sys.modules, name, raising=False)
    rule = runpy.run_path(str(_ROOT / "scripts/import_paths.py"))
    with pytest.raises(RuntimeError, match="broken dependency"):
        rule["load_module"](str(broken), name)
    assert sys.modules.get(name) is (previous if cached else None)


def test_a_declared_module_does_not_exempt_a_same_named_package(tmp_path):
    pair = "src/widget.py | api/rest/widget.py"
    _project(tmp_path, {pair: "existing public entry"})
    (tmp_path / "src").mkdir()
    (tmp_path / "src/widget.py").write_text("")
    transport = tmp_path / "api/rest"
    transport.mkdir(parents=True)
    (transport / "widget.py").write_text("")
    assert name_collisions(tmp_path) == []
    (transport / "widget").mkdir()
    assert name_collisions(tmp_path) == ["src/widget.py | api/rest/widget"]


@pytest.mark.parametrize(
    ("before", "expected"),
    [
        (["/ours", "/lib"], ["/co", "/co/scripts", "/co/src", "/ours", "/lib"]),
        (
            ["/co/api/rest", "/lib", "/co/src"],
            ["/co", "/co/scripts", "/co/src", "/co/api/rest", "/lib"],
        ),
        (
            ["/ours", "/co", "/co/scripts", "/co/api/rest", "/lib", "/co/src"],
            ["/ours", "/co", "/co/scripts", "/co/src", "/co/api/rest", "/lib"],
        ),
        (
            ["/ours", "/co", "/co/scripts", "/lib", "/co/src"],
            ["/ours", "/co", "/co/scripts", "/lib", "/co/src"],
        ),
    ],
    ids=["missing", "editable-install", "placed-by-the-caller", "no-other-folder"],
)
def test_a_folder_outside_the_checkout_keeps_its_place(monkeypatch, before, expected):
    helper = runpy.run_path(str(_ROOT / "scripts/import_paths.py"))
    monkeypatch.setattr(sys, "path", list(before))
    with helper["project_imports"]("/co"):
        assert sys.path == expected
    assert sys.path == before


def test_a_checkout_reached_through_a_link_still_goes_before_its_transport(
    monkeypatch, tmp_path
):
    (tmp_path / "co").mkdir()
    (tmp_path / "link").symlink_to("co")
    root, entry = str(tmp_path / "link"), str(tmp_path / "co/api/rest")
    helper = runpy.run_path(str(_ROOT / "scripts/import_paths.py"))
    monkeypatch.setattr(sys, "path", [entry, root + "/src"])
    with helper["project_imports"](root):
        assert sys.path == [root, root + "/scripts", root + "/src", entry]


@pytest.mark.parametrize("entry", ["", None, b"/bytes"])
def test_a_path_entry_nobody_can_resolve_is_left_alone(monkeypatch, tmp_path, entry):
    gone = tmp_path / "gone"
    gone.mkdir()
    helper = runpy.run_path(str(_ROOT / "scripts/import_paths.py"))
    monkeypatch.chdir(gone)
    gone.rmdir()
    monkeypatch.setattr(sys, "path", [entry, "/lib"])
    with helper["project_imports"]("/co"):
        assert sys.path == ["/co", "/co/scripts", "/co/src", entry, "/lib"]
    assert sys.path == [entry, "/lib"]
