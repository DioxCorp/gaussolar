"""Load the pure-Python engine without importing Home Assistant.

``custom_components/gaussolar/__init__.py`` imports homeassistant, so the
engine module is loaded straight from its file as ``gaussolar_engine``.
"""

import importlib.util
import sys
from pathlib import Path

ENGINE_PATH = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "gaussolar"
    / "engine.py"
)

_spec = importlib.util.spec_from_file_location("gaussolar_engine", ENGINE_PATH)
_module = importlib.util.module_from_spec(_spec)
sys.modules["gaussolar_engine"] = _module
_spec.loader.exec_module(_module)

import pytest


@pytest.fixture(autouse=True)
def _gaussolar_test_defaults(monkeypatch, tmp_path):
    """Most tests are about Automatic; the data log goes to a temp folder."""
    try:
        from custom_components.gaussolar import datalog, manager
    except ImportError:  # Engine-only run, without Home Assistant.
        return
    monkeypatch.setattr(manager, "DEFAULT_AUTOMATIC", True)
    monkeypatch.setattr(datalog, "FOLDER", str(tmp_path / "gaussolar_log"))
