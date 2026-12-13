"""Unit tests for the Dockerfile that scripts/generate_agent_image.py generates.

Stdlib only, no Docker: python3 -m unittest discover -s ci -p 'check_*.py'
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import generate_agent_image as gen  # noqa: E402


def _dockerfile():
    return gen.generate_dockerfile(
        ["dw_one"], "latest", etl_connectors=["etl_one"], bi_connectors=["bi_one"]
    )


class InstallIntoAgentVenvTest(unittest.TestCase):
    """Connector packages must go into the agent's virtualenv: the agent runs from it, and it
    does not see the system site-packages a bare `pip` installs into."""

    def test_every_install_uses_the_agent_venv_interpreter(self):
        installs = [l for l in _dockerfile().splitlines() if "pip install" in l]
        self.assertEqual(len(installs), 3)
        for line in installs:
            self.assertTrue(
                line.startswith('RUN "$APP_HOME/$VENV_DIR/bin/python" -m pip install '), line
            )

    def test_no_bare_pip(self):
        for line in _dockerfile().splitlines():
            self.assertFalse(line.startswith("RUN pip "), line)

    def test_fails_early_without_an_agent_venv(self):
        lines = _dockerfile().splitlines()
        guard = next(i for i, l in enumerate(lines) if l.startswith('RUN test -x "$APP_HOME/$VENV_DIR/bin/python"'))
        first_install = next(i for i, l in enumerate(lines) if "pip install" in l)
        self.assertLess(guard, first_install)


class DependencyChecksTest(unittest.TestCase):
    """After the installs, as the agent user: pip check, then an import of each connector.py."""

    def test_checks_run_as_agent_user_after_installs(self):
        lines = _dockerfile().splitlines()
        user = lines.index("USER mcdagent")
        last_install = max(i for i, l in enumerate(lines) if "pip install" in l)
        pip_check = next(i for i, l in enumerate(lines) if " -m pip check " in l)
        imports = next(i for i, l in enumerate(lines) if l.startswith("RUN for f in "))
        self.assertLess(last_install, user)
        self.assertLess(user, pip_check)
        self.assertLess(pip_check, imports)

    def test_import_check_covers_every_connector(self):
        line = next(l for l in _dockerfile().splitlines() if l.startswith("RUN for f in "))
        for path in (
            "/opt/custom-connectors/dw_one/connector.py",
            "/opt/custom-etl-connectors/etl_one/connector.py",
            "/opt/custom-bi-connectors/bi_one/connector.py",
        ):
            self.assertIn(path, line)

    def test_import_check_quotes_paths(self):
        dockerfile = gen.generate_dockerfile([], "latest", bi_connectors=["my tool"])
        line = next(l for l in dockerfile.splitlines() if l.startswith("RUN for f in "))
        self.assertIn("'/opt/custom-bi-connectors/my tool/connector.py'", line)


class AgentVersionConstraintsTest(unittest.TestCase):
    """A connector requirement must not silently change a package the agent ships."""

    def test_installs_are_constrained_to_the_agent_venv_versions(self):
        lines = _dockerfile().splitlines()
        freeze = next(
            i for i, l in enumerate(lines)
            if "-m pip list --format=freeze" in l and l.endswith(f"> {gen.AGENT_CONSTRAINTS}")
        )
        installs = [i for i, l in enumerate(lines) if "pip install" in l]
        self.assertLess(freeze, installs[0])
        for i in installs:
            self.assertIn(f" -c {gen.AGENT_CONSTRAINTS} -r ", lines[i])


class SkipBuildChecksTest(unittest.TestCase):
    """--skip-build-checks drops the constraints and both checks, and keeps the venv install."""

    def test_skip_leaves_plain_venv_installs_only(self):
        dockerfile = gen.generate_dockerfile(
            ["dw_one"], "latest", bi_connectors=["bi_one"], build_checks=False
        )
        self.assertNotIn("pip list --format=freeze", dockerfile)
        self.assertNotIn(" -c ", dockerfile)
        self.assertNotIn("pip check", dockerfile)
        self.assertNotIn("RUN for f in ", dockerfile)
        installs = [l for l in dockerfile.splitlines() if "pip install" in l]
        self.assertEqual(
            installs,
            [
                'RUN "$APP_HOME/$VENV_DIR/bin/python" -m pip install --no-cache-dir '
                "-r /opt/custom-connectors/dw_one/requirements.txt",
                'RUN "$APP_HOME/$VENV_DIR/bin/python" -m pip install --no-cache-dir '
                "-r /opt/custom-bi-connectors/bi_one/requirements.txt",
            ],
        )

    def test_flag_is_off_by_default(self):
        parser = gen.build_parser()
        self.assertFalse(parser.parse_args(["bi_one"]).skip_build_checks)
        self.assertTrue(parser.parse_args(["--skip-build-checks", "bi_one"]).skip_build_checks)

if __name__ == "__main__":
    unittest.main()
