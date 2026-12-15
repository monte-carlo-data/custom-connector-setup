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
            self.assertIn('"$APP_HOME/$VENV_DIR/bin/python" -m pip install ', line)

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

    def test_connector_names_need_no_quoting(self):
        for ok in ("postgres", "my_tool", "tool-2", "v1.2"):
            self.assertTrue(gen.CONNECTOR_NAME_PATTERN.match(ok), ok)
        for bad in ("my tool", "a;b", "$(x)", "../x", "", "-x"):
            self.assertFalse(gen.CONNECTOR_NAME_PATTERN.match(bad), bad)

class AgentVersionConstraintsTest(unittest.TestCase):
    """A connector requirement must not silently change a package already in the agent venv."""

    def test_each_install_is_constrained_by_a_fresh_snapshot(self):
        installs = [l for l in _dockerfile().splitlines() if "pip install" in l]
        self.assertEqual(len(installs), 3)
        for line in installs:
            freeze = line.index("-m pip list --format=freeze")
            install = line.index("-m pip install --no-cache-dir -c /tmp/mcd-constraints.txt -r ")
            self.assertLess(freeze, install)

    def test_snapshot_does_not_stay_in_the_image(self):
        for line in _dockerfile().splitlines():
            if "pip install" in line:
                self.assertIn("rm -f /tmp/mcd-constraints.txt", line)
        self.assertNotIn("mcd-constraints", "".join(
            l for l in _dockerfile().splitlines() if "pip install" not in l
        ))

    def test_install_keeps_pip_exit_code(self):
        line = next(l for l in _dockerfile().splitlines() if "pip install" in l)
        self.assertIn("|| rc=$?", line)
        self.assertIn('exit "$rc"', line)


class RelaxedChecksTest(unittest.TestCase):
    """Each check has its own opt-out; the others stay."""

    def _lines(self, **kwargs):
        return gen.generate_dockerfile(
            ["dw_one"], "latest", bi_connectors=["bi_one"], **kwargs
        ).splitlines()

    def test_allow_version_changes_drops_only_the_constraints(self):
        lines = self._lines(constrain_versions=False)
        installs = [l for l in lines if "pip install" in l]
        self.assertEqual(
            installs,
            [
                'RUN "$APP_HOME/$VENV_DIR/bin/python" -m pip install --no-cache-dir '
                "-r /opt/custom-connectors/dw_one/requirements.txt",
                'RUN "$APP_HOME/$VENV_DIR/bin/python" -m pip install --no-cache-dir '
                "-r /opt/custom-bi-connectors/bi_one/requirements.txt",
            ],
        )
        self.assertTrue(any(" -m pip check " in l for l in lines))
        self.assertTrue(any(l.startswith("RUN for f in ") for l in lines))

    def test_skip_pip_check_drops_only_pip_check(self):
        lines = self._lines(pip_check=False)
        self.assertFalse(any(" -m pip check " in l for l in lines))
        self.assertTrue(any(l.startswith("RUN for f in ") for l in lines))
        self.assertTrue(all(" -c /tmp/mcd-constraints.txt " in l for l in lines if "pip install" in l))

    def test_skip_import_check_drops_only_the_import_check(self):
        lines = self._lines(import_check=False)
        self.assertFalse(any(l.startswith("RUN for f in ") for l in lines))
        self.assertTrue(any(" -m pip check " in l for l in lines))
        self.assertTrue(all(" -c /tmp/mcd-constraints.txt " in l for l in lines if "pip install" in l))

    def test_flags_are_off_by_default(self):
        parser = gen.build_parser()
        args = parser.parse_args(["bi_one"])
        self.assertFalse(args.allow_version_changes or args.skip_pip_check or args.skip_import_check)
        args = parser.parse_args(
            ["--allow-version-changes", "--skip-pip-check", "--skip-import-check", "bi_one"]
        )
        self.assertTrue(args.allow_version_changes and args.skip_pip_check and args.skip_import_check)

if __name__ == "__main__":
    unittest.main()
