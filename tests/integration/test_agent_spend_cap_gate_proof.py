"""
title: Integration — the model-call cap scan catches each way of reaching an agent
kind: tests
layer: n/a
summary: Proves that the gate test_agent_spend_cap_gate.py can fail: each planted way a script, server or route can load an agent package is found, and a probe that runs none of it is not. The gate itself, test_agent_spend_cap_gate.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "hooks"))

from test_agent_spend_cap_gate import (  # noqa: E402
    _DYNAMIC,
    _agent_reaching_names,
    _imported_names,
    _imports_an_agent_package,
    _names,
)

pytestmark = pytest.mark.integration


# Each shape a doer can reach models through, as the files that build it: the
# doer is the last file, and the scan must count it as reaching.
_REACH_SHAPES = {
    "a loader another module exports under a new name": {
        "scripts/bridge.py": "from scripts.import_paths import load_module as load\n",
        "scripts/probe_helper.py": "import models\n",
        "scripts/probe_doer.py": (
            "from pathlib import Path\nfrom scripts.bridge import load\n"
            "load(str(Path(__file__).with_name('probe_helper.py')), 'x')\n"
        ),
    },
    "a sibling under scripts/jobs/": {
        "scripts/jobs/probe_helper.py": "import models\n",
        "scripts/jobs/probe_doer.py": "import probe_helper\n",
    },
    "a file loaded by a helper fetched from the run module's names": {
        "scripts/probe_helper.py": "import models\n",
        "scripts/probe_doer.py": (
            "import runpy\nfrom pathlib import Path\n"
            "_names = runpy.run_path(str(Path(__file__).with_name('quiet.py')))\n"
            "_names['load_module'](str(Path(__file__).with_name('probe_helper.py')))\n"
        ),
    },
    "the shared file loader under another name": {
        "models/probe.py": "import models\n",
        "scripts/probe_doer.py": (
            "from scripts.import_paths import load_module as load\n"
            "load('models/probe.py', '_probe')\n"
        ),
    },
    "a package directory inside a resolved path": {
        "models/probe.py": "import models\n",
        "scripts/probe_doer.py": (
            "import runpy\n"
            "from pathlib import Path\n"
            "ROOT = Path(__file__).resolve().parents[1]\n"
            "runpy.run_path(str((ROOT / 'models').resolve() / 'probe.py'))\n"
        ),
    },
    "a loader read from a run module by a variable key": {
        "models/probe.py": "import models\n",
        "scripts/probe_doer.py": (
            "import runpy\n"
            "ns = runpy.run_path('scripts/import_paths.py')\n"
            "key = 'load_module'\n"
            "ns[key]('models/probe.py', '_probe')\n"
        ),
    },
    "a loader read from a module run by name": {
        "models/probe.py": "import models\n",
        "scripts/probe_doer.py": (
            "import runpy\n"
            "ns = runpy.run_module('scripts.import_paths')\n"
            "key = 'load_module'\n"
            "ns[key]('models/probe.py', '_probe')\n"
        ),
    },
    "the shared file loader re-exported and renamed": {
        "models/probe.py": "import models\n",
        "scripts/probe_loads.py": "from scripts.import_paths import load_module\n",
        "scripts/probe_doer.py": (
            "from scripts.probe_loads import load_module as load\n"
            "load('models/probe.py', '_probe')\n"
        ),
    },
    "a loader kept from a run module and called later": {
        "models/probe.py": "import models\n",
        "scripts/probe_doer.py": (
            "import runpy\n"
            "ns = runpy.run_path('scripts/import_paths.py')\n"
            "load = ns['load_module']\n"
            "load('models/probe.py', '_probe')\n"
        ),
    },
    "a loader fetched with get from a run module": {
        "models/probe.py": "import models\n",
        "scripts/probe_doer.py": (
            "import runpy\n"
            "ns = runpy.run_path('scripts/import_paths.py')\n"
            "ns.get('load_module')('models/probe.py', '_probe')\n"
        ),
    },
    "a helper's helper": {
        "scripts/probe_low.py": "from models import get_model\n",
        "scripts/probe_mid.py": "import probe_low\n",
        "scripts/probe_doer.py": "import probe_mid\n",
    },
    "a package": {
        "scripts/probe_pkg/__init__.py": "import models\n",
        "scripts/probe_doer.py": "from probe_pkg import thing\n",
    },
    "a from-import of a helper": {
        "scripts/probe_helper.py": "import runtimes\n",
        "scripts/probe_doer.py": "from scripts import probe_helper\n",
    },
    "importlib.import_module of a helper": {
        "scripts/probe_helper.py": "import evals\n",
        "scripts/probe_doer.py": (
            "import importlib\nhelper = importlib.import_module('scripts.probe_helper')\n"
        ),
    },
    "__import__ of a package": {
        "scripts/probe_doer.py": "models = __import__('models')\n",
    },
    "a helper loaded by its file path": {
        "scripts/probe_helper.py": "import agents\n",
        "scripts/probe_doer.py": (
            "import importlib.util, os\n"
            "_HELPER = os.path.join(os.path.dirname(__file__), 'probe_helper.py')\n"
            "spec = importlib.util.spec_from_file_location('helper', _HELPER)\n"
        ),
    },
    "a load whose module the scan cannot name": {
        "scripts/probe_doer.py": (
            "import importlib, sys\nimportlib.import_module(sys.argv[1])\n"
        ),
    },
    "a literal prefix joined to a name the scan cannot read": {
        "scripts/probe_doer.py": (
            "import importlib, sys\nimportlib.import_module('scripts.' + sys.argv[1])\n"
        ),
    },
    "an f-string around a name the scan cannot read": {
        "scripts/probe_doer.py": (
            "import importlib, sys\nimportlib.import_module(f'{sys.argv[1]}.backend')\n"
        ),
    },
    "a from-list the scan cannot read": {
        "scripts/probe_doer.py": (
            "import sys\n__import__('scripts', fromlist=[sys.argv[1]])\n"
        ),
    },
    "a from-list that is not a literal list": {
        "scripts/probe_doer.py": (
            "import sys\n__import__('scripts', fromlist=sys.argv[1:])\n"
        ),
    },
    "a directory the scan cannot read inside a literal path": {
        "scripts/probe_doer.py": (
            "import os, runpy, sys\nrunpy.run_path(os.path.join(os.path.dirname("
            "__file__), sys.argv[1], 'run.py'))\n"
        ),
    },
    "import_module under another name": {
        "scripts/probe_doer.py": (
            "import sys\nfrom importlib import import_module as load\n"
            "load(sys.argv[1])\n"
        ),
    },
    "import_module assigned to a name": {
        "scripts/probe_doer.py": (
            "import importlib, sys\nload = importlib.import_module\nload(sys.argv[1])\n"
        ),
    },
    "import_module fetched by getattr": {
        "scripts/probe_doer.py": (
            "import importlib, sys\ngetattr(importlib, 'import_module')(sys.argv[1])\n"
        ),
    },
    "an imported import_module passed as a value": {
        "scripts/probe_doer.py": (
            "import sys\nfrom importlib import import_module\n"
            "list(map(import_module, sys.argv[1:]))\n"
        ),
    },
    "a loader fetched by a getattr the scan cannot read": {
        "scripts/probe_doer.py": (
            "import runpy, sys\ngetattr(runpy, sys.argv[1])(sys.argv[2])\n"
        ),
    },
    "import_module passed as a value": {
        "scripts/probe_doer.py": (
            "import importlib, sys\nlist(map(importlib.import_module, sys.argv[1:]))\n"
        ),
    },
    "an agent package's __init__ run by its file path": {
        "scripts/probe_doer.py": (
            "import os, runpy\nrunpy.run_path(os.path.join(os.path.dirname(__file__),"
            " '..', 'models', '__init__.py'))\n"
        ),
    },
    "a literal file name under a directory the scan cannot read": {
        "scripts/probe_doer.py": (
            "import os, runpy, sys\nrunpy.run_path(os.path.join(sys.argv[1], 'x.py'))\n"
        ),
    },
    "a file path the scan cannot read": {
        "scripts/probe_doer.py": (
            "import os, runpy, sys\nrunpy.run_path(os.path.join(os.path.dirname("
            "__file__), sys.argv[1] + '.py'))\n"
        ),
    },
}


@pytest.mark.parametrize("shape", sorted(_REACH_SHAPES))
def test_a_doer_reaching_models_through_any_import_chain_is_seen(tmp_path, shape):
    files = _REACH_SHAPES[shape]
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, "utf-8")
    doer = tmp_path / list(files)[-1]
    reaching = _agent_reaching_names(tmp_path)
    assert _imports_an_agent_package(doer, reaching, tmp_path), shape


# Each way a doer can load a helper that reaches no agent package, written
# whole in literals, so the scan names the helper instead of counting the load
# as one it cannot read.
_QUIET_SHAPES = {
    "a file loaded by a helper fetched from the run module's names": (
        "import runpy\nfrom pathlib import Path\n"
        "_ROOT = str(Path(__file__).resolve().parents[1])\n"
        "_names = runpy.run_path(str(Path(_ROOT) / 'scripts' / 'probe_helper.py'))\n"
        "_names['load_module'](str(Path(__file__).with_name('probe_helper.py')), 'x')\n"
    ),
    "a plain import": "import probe_helper\n",
    "a name joined from two literals": (
        "import importlib\nimportlib.import_module('scripts.' + 'probe_helper')\n"
    ),
    "a module-level name bound to a literal": (
        "import importlib\n_NAME = 'scripts.probe_helper'\n"
        "importlib.import_module(_NAME)\n"
    ),
    "a literal file path under the doer's directory": (
        "import os, runpy\nrunpy.run_path(os.path.join(os.path.dirname(__file__),"
        " 'probe_helper.py'))\n"
    ),
}


@pytest.mark.parametrize("shape", sorted(_QUIET_SHAPES))
def test_a_doer_reaching_no_agent_package_is_not_seen(tmp_path, shape):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/probe_helper.py").write_text("import json\n", "utf-8")
    doer = tmp_path / "scripts/probe_doer.py"
    doer.write_text(_QUIET_SHAPES[shape], "utf-8")
    assert not _imports_an_agent_package(
        doer, _agent_reaching_names(tmp_path), tmp_path
    )


def test_optional_dependency_probes_do_not_count_as_agent_loads():
    path = _ROOT / "scripts/optional_import.py"
    assert list(_imported_names(path)).count(_DYNAMIC) == 2
    assert _DYNAMIC not in _names(path, _ROOT)
