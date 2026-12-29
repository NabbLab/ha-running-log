"""Run real HA class fixtures against synthetic data, without an HTTP listener."""
from importlib.metadata import version
import sys
import unittest

import network_guard  # noqa: F401

installed = version("homeassistant")
print(f"HA {installed}; Python network/child process guard active", flush=True)
if len(sys.argv) >= 2:
    assert installed == sys.argv[1]
suite = unittest.defaultTestLoader.discover("tests/ha")
sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
