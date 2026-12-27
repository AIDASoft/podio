#!/usr/bin/env python3
"""Regression tests for ROOT-free podio package initialization."""

import os
import subprocess
import sys
import unittest

PYTHON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _run_python(code):
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{PYTHON_ROOT}:{existing}" if existing else PYTHON_ROOT
    preamble = (
        "import os, sys, types\n"
        f"if not os.path.exists({os.path.join(PYTHON_ROOT, 'podio', '__version__.py')!r}):\n"
        "    _ver = types.ModuleType('podio.__version__')\n"
        "    _ver.__version__ = '0.0.0'\n"
        "    sys.modules['podio.__version__'] = _ver\n"
    )
    return subprocess.run(
        [sys.executable, "-c", preamble + code],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


class TestRootFreeImport(unittest.TestCase):
    """Verify narrow optional-dependency guards in podio.__init__."""

    def test_import_without_root(self):
        code = """
import sys
sys.modules["ROOT"] = None
sys.modules["cppyy"] = None
import podio
assert isinstance(podio.__version__, str) and podio.__version__
assert "reading" in podio.__all__
assert hasattr(podio, "reading")
for name in ("Frame", "LinkNavigator", "LinkCollection", "ReturnFrom", "ReturnTo", "version"):
    assert name not in podio.__all__, f"{name} should not be in __all__"
    assert not hasattr(podio, name), f"{name} should not be present without ROOT"
"""
        result = _run_python(code)
        self.assertEqual(result.returncode, 0, msg=result.stderr + result.stdout)

    def test_missing_cppyy_skips_only_frame(self):
        code = """
import sys
import types

root = types.ModuleType("ROOT")
g_interp = types.SimpleNamespace(LoadFile=lambda _hdr: 0)
version_cls = type("Version", (), {"__init__": lambda self: None})
podio_ns = types.SimpleNamespace(
    version=types.SimpleNamespace(Version=version_cls),
    ReturnFrom=object(),
    ReturnTo=object(),
    LinkCollection=object(),
)
root.gInterpreter = g_interp
root.podio = podio_ns

sys.modules["ROOT"] = root
sys.modules["cppyy"] = None

import podio
assert "Frame" not in podio.__all__
assert not hasattr(podio, "Frame")
for name in ("LinkNavigator", "LinkCollection", "ReturnFrom", "ReturnTo", "version", "reading", "__version__"):
    assert name in podio.__all__, f"{name} missing from __all__"
    assert hasattr(podio, name), f"{name} missing from podio"
"""
        result = _run_python(code)
        self.assertEqual(result.returncode, 0, msg=result.stderr + result.stdout)

    def test_unrelated_module_not_found_propagates(self):
        code = """
import builtins
import sys

real_import = builtins.__import__
def fake_import(name, *args, **kwargs):
    if name.endswith("frame"):
        raise ModuleNotFoundError("boom", name="unrelated_missing_dep")
    return real_import(name, *args, **kwargs)

builtins.__import__ = fake_import
sys.modules["ROOT"] = None
try:
    import podio
except ModuleNotFoundError as exc:
    assert exc.name == "unrelated_missing_dep", exc.name
else:
    raise AssertionError("Expected unrelated ModuleNotFoundError to propagate")
"""
        result = _run_python(code)
        self.assertEqual(result.returncode, 0, msg=result.stderr + result.stdout)

    def test_arrow_io_requires_root(self):
        code = """
import sys
sys.modules["ROOT"] = None
try:
    import podio.arrow_io
except ModuleNotFoundError as exc:
    assert exc.name == "ROOT", exc.name
else:
    raise AssertionError("Expected ModuleNotFoundError for ROOT")
"""
        result = _run_python(code)
        self.assertEqual(result.returncode, 0, msg=result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
