"""Unit tests for the Dockerfile that scripts/generate_agent_image.py generates.

Stdlib only, no Docker: python3 -m unittest discover -s ci -p 'test_*.py'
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


if __name__ == "__main__":
    unittest.main()
