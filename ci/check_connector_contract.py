"""The connector lifecycle the agent runs, checked against every template and CI sample.

The agent loads connector.py with importlib, constructs the class, sets `credentials`, and then
calls the methods below. A connector without one of them builds and imports fine but fails on a
live agent (`'Connector' object has no attribute 'setup_connection'`), so the build checks in
ci/slim_base/run.sh can't catch it.

What apollo-agent's proxy clients call (apollo/integrations/custom*/..._proxy_client.py):
- BI and ETL: `Connector().setup_connection()` when the client opens, then the fetch methods,
  then `close_connection()` when it closes.
- Warehouse: `BaseConnector().create_connection()` and `create_cursor()` when the client opens,
  `execute_query()` and `fetch_all_results()` per query, `close_connection()` when it closes.

Stdlib only, no Docker or network: python3 -m unittest discover -s ci -p 'check_*.py'
Third-party modules a sample imports are replaced with stubs; ci/slim_base/run.sh runs
sample_ok with its real requirements through the agent's own client inside the built image.
"""
import importlib.util
import json
import os
import sys
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CI_SAMPLES_DIR = os.path.join(REPO_ROOT, "ci", "slim_base")

# Class the agent constructs and the methods it calls, by connector kind.
CONTRACT = {
    "warehouse": (
        "BaseConnector",
        ["create_connection", "create_cursor", "execute_query", "fetch_all_results", "close_connection"],
    ),
    "etl": ("Connector", ["setup_connection", "close_connection", "fetch_metadata", "fetch_run_details"]),
    "bi": ("Connector", ["setup_connection", "close_connection", "fetch_metadata"]),
}

# The scaffolds scripts/create_connector.py copies into every new connector. They load without
# stubs: a scaffold must import with the standard library alone.
TEMPLATES = {
    "warehouse": os.path.join(REPO_ROOT, "connectors", "_base", "connector.py"),
    "etl": os.path.join(REPO_ROOT, "etl_connectors", "_base", "connector.py"),
    "bi": os.path.join(REPO_ROOT, "bi_connectors", "_base", "connector.py"),
}

FAKE_CREDENTIALS = {"api_key": "fake-token"}


def load_like_the_agent(path, stub_missing=False):
    """Load connector.py the way apollo-agent's loader does (spec_from_file_location +
    exec_module). With stub_missing, each module it can't import is replaced with a stub.

    Stubs stay in sys.modules only while the caller's mock.patch.dict(sys.modules) is active.
    """
    if not stub_missing:
        spec = importlib.util.spec_from_file_location("connector_contract_check", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    for _ in range(20):
        spec = importlib.util.spec_from_file_location("connector_contract_check", path)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
            return module
        except ModuleNotFoundError as e:
            if not e.name or e.name in sys.modules:
                raise
            sys.modules[e.name] = mock.MagicMock(name=e.name)
    raise AssertionError(f"{path}: too many missing modules to stub")


def ci_samples():
    """(name, kind, path) of each CI sample connector."""
    samples = []
    for name in sorted(os.listdir(CI_SAMPLES_DIR)):
        manifest_path = os.path.join(CI_SAMPLES_DIR, name, "manifest.json")
        if os.path.isfile(manifest_path):
            with open(manifest_path) as f:
                kind = json.load(f)["asset_class"]
            samples.append((name, kind, os.path.join(CI_SAMPLES_DIR, name, "connector.py")))
    return samples


class ConnectorContractTest(unittest.TestCase):
    def assert_has_contract(self, cls, kind, label):
        missing = [m for m in CONTRACT[kind][1] if not callable(getattr(cls, m, None))]
        self.assertEqual(
            missing, [], f"{label}: the agent calls {', '.join(missing)}, which it doesn't define"
        )

    def test_templates_define_every_method_the_agent_calls(self):
        for kind, path in TEMPLATES.items():
            with self.subTest(kind=kind), mock.patch.dict(sys.modules):
                class_name, _ = CONTRACT[kind]
                module = load_like_the_agent(path)
                cls = getattr(module, class_name, None)
                self.assertIsNotNone(cls, f"{path} has no class {class_name}")
                self.assert_has_contract(cls, kind, path)
                # The template's lifecycle hooks run as they are (no-ops until implemented).
                connector = cls()
                connector.credentials = dict(FAKE_CREDENTIALS)
                if kind == "warehouse":
                    connector.connection = connector.create_connection()
                    connector.cursor = connector.create_cursor()
                else:
                    connector.setup_connection()
                connector.close_connection()

    def test_ci_samples_run_the_agent_lifecycle(self):
        samples = ci_samples()
        self.assertTrue(samples, f"no CI samples found under {CI_SAMPLES_DIR}")
        for name, kind, path in samples:
            with self.subTest(sample=name), mock.patch.dict(sys.modules):
                self.assertIn(kind, ("bi", "etl"), f"{name}: no lifecycle check for {kind}")
                module = load_like_the_agent(path, stub_missing=True)
                self.assert_has_contract(module.Connector, kind, name)
                connector = module.Connector()
                connector.credentials = dict(FAKE_CREDENTIALS)
                connector.setup_connection()
                self.assertIsInstance(connector.fetch_metadata(limit=1, offset=0), list)
                if kind == "etl":
                    self.assertIsInstance(connector.fetch_run_details(limit=1, offset=0), list)
                connector.close_connection()


if __name__ == "__main__":
    unittest.main()
