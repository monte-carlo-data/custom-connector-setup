#!/usr/bin/env python3
"""Build a custom agent Docker image with connector artifacts.

Usage:
    python scripts/generate_agent_image.py
    python scripts/generate_agent_image.py postgres coalesce
    python scripts/generate_agent_image.py --version 0.0.11
    python scripts/generate_agent_image.py --mode hybrid postgres
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

AGENT_TYPE = "generic"

# The agent image's virtualenv interpreter. The agent runs from this venv, so connector
# packages must be installed and checked with it. Expanded by the shell at build time.
AGENT_PYTHON = '"$APP_HOME/$VENV_DIR/bin/python"'

# Connector names become paths in Dockerfile COPY and RUN lines, so they are limited to
# characters that need no quoting there.
CONNECTOR_NAME_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")  # used with fullmatch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONNECTORS_DIR = os.path.join(REPO_ROOT, "connectors")
ETL_CONNECTORS_DIR = os.path.join(REPO_ROOT, "etl_connectors")
BI_CONNECTORS_DIR = os.path.join(REPO_ROOT, "bi_connectors")
OUTPUT_DIR = os.path.join(REPO_ROOT, "output")

REQUIRED_SOURCE_FILES = ["connector.py", "manifest.json", "requirements.txt"]
ETL_REQUIRED_SOURCE_FILES = ["connector.py", "manifest.json", "requirements.txt"]
BI_REQUIRED_SOURCE_FILES = ["connector.py", "manifest.json", "requirements.txt"]


def read_dockerfile_extra(base_dir, name):
    """Read a connector's Dockerfile.extra, returning content or None.

    Returns None if the file doesn't exist or contains only comments/whitespace.
    """
    path = os.path.join(base_dir, name, "Dockerfile.extra")
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        content = f.read()
    # Check if there are any non-comment, non-blank lines
    has_instructions = any(
        line.strip() and not line.strip().startswith("#") for line in content.splitlines()
    )
    if not has_instructions:
        return None
    return content.strip()


def resolve_connector_dir(name):
    """Return (base_dir, connector_type) for a connector name.

    Checks connectors/<name>/, etl_connectors/<name>/, and bi_connectors/<name>/.
    """
    dw_path = os.path.join(CONNECTORS_DIR, name)
    etl_path = os.path.join(ETL_CONNECTORS_DIR, name)
    bi_path = os.path.join(BI_CONNECTORS_DIR, name)
    if os.path.isdir(dw_path):
        return CONNECTORS_DIR, "dw"
    if os.path.isdir(etl_path):
        return ETL_CONNECTORS_DIR, "etl"
    if os.path.isdir(bi_path):
        return BI_CONNECTORS_DIR, "bi"
    return None, None


def discover_etl_connectors():
    """Return ETL connector names from the etl_connectors/ directory."""
    if not os.path.isdir(ETL_CONNECTORS_DIR):
        return []
    return sorted(
        name
        for name in os.listdir(ETL_CONNECTORS_DIR)
        if not name.startswith("_")
        and not name.startswith(".")
        and os.path.isdir(os.path.join(ETL_CONNECTORS_DIR, name))
    )


def validate_etl_connector(name):
    """Validate that an ETL connector has all required artifacts. Returns list of errors."""
    errors = []

    for filename in ETL_REQUIRED_SOURCE_FILES:
        path = os.path.join(ETL_CONNECTORS_DIR, name, filename)
        if not os.path.isfile(path):
            errors.append(f"  - Missing etl_connectors/{name}/{filename}")

    manifest_path = os.path.join(ETL_CONNECTORS_DIR, name, "manifest.json")
    if os.path.isfile(manifest_path):
        with open(manifest_path) as f:
            manifest = json.load(f)
        connection_type = manifest.get("connection_type", "")
        if not connection_type.startswith("custom-etl-connector-"):
            errors.append(
                f"  - manifest.json connection_type must match 'custom-etl-connector-*', "
                f"got '{connection_type}'"
            )
        if "terminology" not in manifest:
            errors.append(f"  - manifest.json is missing required 'terminology' key")
        creds_schema = manifest.get("credentials_schema")
        if creds_schema is not None and not isinstance(creds_schema, dict):
            errors.append(
                f"  - manifest.json 'credentials_schema' must be a dict, "
                f"got {type(creds_schema).__name__}"
            )

    return errors


def build_etl_context(tmp_dir, connectors):
    """Copy ETL connector artifacts into the temporary build context.

    Copies only the files needed for the image — credentials.json and .env
    are explicitly excluded to prevent secrets from being baked into images.
    """
    _ETL_EXCLUDE = {"credentials.json", ".env"}
    for name in connectors:
        src = os.path.join(ETL_CONNECTORS_DIR, name)
        dest = os.path.join(tmp_dir, "custom-etl-connectors", name)
        shutil.copytree(
            src, dest,
            ignore=shutil.ignore_patterns(*_ETL_EXCLUDE),
        )


def discover_bi_connectors():
    """Return BI connector names from the bi_connectors/ directory."""
    if not os.path.isdir(BI_CONNECTORS_DIR):
        return []
    return sorted(
        name
        for name in os.listdir(BI_CONNECTORS_DIR)
        if not name.startswith("_")
        and not name.startswith(".")
        and os.path.isdir(os.path.join(BI_CONNECTORS_DIR, name))
    )


def validate_bi_connector(name):
    """Validate that a BI connector has all required artifacts. Returns list of errors."""
    errors = []

    for filename in BI_REQUIRED_SOURCE_FILES:
        path = os.path.join(BI_CONNECTORS_DIR, name, filename)
        if not os.path.isfile(path):
            errors.append(f"  - Missing bi_connectors/{name}/{filename}")

    manifest_path = os.path.join(BI_CONNECTORS_DIR, name, "manifest.json")
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path) as f:
                manifest = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            errors.append(f"  - manifest.json is not valid JSON: {e}")
            return errors
        connection_type = manifest.get("connection_type", "")
        if not connection_type.startswith("custom-bi-connector-"):
            errors.append(
                f"  - manifest.json connection_type must match 'custom-bi-connector-*', "
                f"got '{connection_type}'"
            )
        creds_schema = manifest.get("credentials_schema")
        if creds_schema is not None and not isinstance(creds_schema, dict):
            errors.append(
                f"  - manifest.json 'credentials_schema' must be a dict, "
                f"got {type(creds_schema).__name__}"
            )

    return errors


def build_bi_context(tmp_dir, connectors):
    """Copy BI connector artifacts into the temporary build context.

    Copies only the files needed for the image — credentials.json and .env
    are explicitly excluded to prevent secrets from being baked into images.
    """
    _BI_EXCLUDE = {"credentials.json", ".env"}
    for name in connectors:
        src = os.path.join(BI_CONNECTORS_DIR, name)
        dest = os.path.join(tmp_dir, "custom-bi-connectors", name)
        shutil.copytree(
            src, dest,
            ignore=shutil.ignore_patterns(*_BI_EXCLUDE),
        )


def discover_connectors():
    """Return connector names that have output directories."""
    if not os.path.isdir(OUTPUT_DIR):
        return []
    return sorted(
        name
        for name in os.listdir(OUTPUT_DIR)
        if os.path.isdir(os.path.join(OUTPUT_DIR, name)) and name != "_base"
    )


def detect_connector_mode(name):
    """Auto-detect whether a connector should use full or hybrid mode."""
    manifest_path = os.path.join(OUTPUT_DIR, name, "manifest.json")
    if not os.path.isfile(manifest_path):
        return "full"
    with open(manifest_path) as f:
        manifest = json.load(f)
    if manifest.get("capabilities", {}).get("supports_metadata"):
        return "full"
    return "hybrid"


def resolve_connector_mode(name, global_mode):
    """Resolve the effective mode for a connector given the global --mode flag."""
    if global_mode == "auto":
        return detect_connector_mode(name)
    return global_mode


def validate_connector(name, mode="full"):
    """Validate that a connector has all required artifacts. Returns list of errors."""
    errors = []

    manifest_path = os.path.join(OUTPUT_DIR, name, "manifest.json")
    if not os.path.isfile(manifest_path):
        errors.append(f"  - Missing output/{name}/manifest.json")
    else:
        with open(manifest_path) as f:
            manifest = json.load(f)
        if mode == "hybrid":
            if not manifest.get("capabilities", {}).get("supports_custom_sql_monitor"):
                errors.append(
                    f"  - Custom SQL monitor support has not been implemented — this is a requirement for hybrid mode."
                )
            if manifest.get("capabilities", {}).get("supports_metadata"):
                errors.append(
                    f"  - Metadata is implemented but hybrid mode requires metadata to be pushed externally."
                    f" Use --mode full instead, or remove MetadataQueryTemplates."
                )
        else:
            if not manifest.get("capabilities", {}).get("supports_metadata"):
                errors.append(
                    f"  - Metadata collection has not been implemented — this is a requirement."
                )
        creds_schema = manifest.get("credentials_schema")
        if creds_schema is not None and not isinstance(creds_schema, dict):
            errors.append(
                f"  - manifest.json 'credentials_schema' must be a dict, "
                f"got {type(creds_schema).__name__}"
            )

    templates_dir = os.path.join(OUTPUT_DIR, name, "templates")
    if not os.path.isdir(templates_dir) or not os.listdir(templates_dir):
        errors.append(f"  - Missing or empty output/{name}/templates/")

    for filename in REQUIRED_SOURCE_FILES:
        path = os.path.join(CONNECTORS_DIR, name, filename)
        if not os.path.isfile(path):
            errors.append(f"  - Missing connectors/{name}/{filename}")

    return errors


def check_metric_warnings(name):
    """Return a warning string if metric monitors are unsupported but some metrics pass, else None."""
    manifest_path = os.path.join(OUTPUT_DIR, name, "manifest.json")
    if not os.path.isfile(manifest_path):
        return None

    with open(manifest_path) as f:
        manifest = json.load(f)

    supports_ql = manifest.get("capabilities", {}).get("supports_full_query_language", False)
    metrics = manifest.get("metrics", {})
    passing_metrics = sorted(m for m, v in metrics.items() if v is True)

    if not supports_ql and passing_metrics:
        lines = [
            f"  {name}:",
            f"    supports_full_query_language = false",
            f"    {len(passing_metrics)} metric(s) have passing templates:",
        ]
        for metric in passing_metrics:
            lines.append(f"      - {metric}")
        lines.append(f"    Re-run tests to see which prerequisite templates are failing:")
        lines.append(f"      CONNECTOR={name} docker compose run --rm test -m ql_prerequisites")
        return "\n".join(lines)
    return None


def generate_dockerfile(
    connectors, version, base_image=None, etl_connectors=None, bi_connectors=None,
    constrain_versions=True, pip_check=True, import_check=True,
):
    """Generate Dockerfile contents for the custom agent image.

    constrain_versions=False (--allow-version-changes): connector installs may change the
    version of a package already in the agent venv.
    pip_check=False (--skip-pip-check), import_check=False (--skip-import-check): leave out
    that check.
    """
    from_image = base_image or f"montecarlodata/agent:{version}-{AGENT_TYPE}"
    lines = [f"FROM {from_image}", "", "ENV MCD_CUSTOM_CONNECTORS_ENABLED=true", ""]

    # The base agent image runs as a non-root user; switch to root for
    # package installation (apt-get, pip) then restore at the end.
    lines.append("USER root")
    lines.append("")
    # The agent runs from its own virtualenv ($APP_HOME/$VENV_DIR, which does
    # not see the system site-packages), so connector packages must be
    # installed with that venv's interpreter: a bare `pip` is the system one
    # and its packages are invisible to the agent at run time.
    lines.append(
        f'RUN test -x {AGENT_PYTHON} || {{ echo "Base image has no agent virtualenv at '
        f'$APP_HOME/$VENV_DIR; use a montecarlodata/agent generic image, a slim Generic '
        f'agent image built with hermes-agent scripts/build_slim_generic.sh, or one built '
        f'from either." >&2; exit 1; }}'
    )
    lines.append("")

    families = (
        ("Connector", CONNECTORS_DIR, "custom-connectors", connectors),
        ("ETL Connector", ETL_CONNECTORS_DIR, "custom-etl-connectors", etl_connectors or []),
        ("BI Connector", BI_CONNECTORS_DIR, "custom-bi-connectors", bi_connectors or []),
    )
    for label, source_dir, dest_dir, names in families:
        for name in names:
            lines.append(f"# {label}: {name}")
            extra_content = read_dockerfile_extra(source_dir, name)
            if extra_content:
                lines.append(extra_content)
            lines.append(f"COPY {dest_dir}/{name}/ /opt/{dest_dir}/{name}/")
            lines.append(
                _install_line(f"/opt/{dest_dir}/{name}/requirements.txt", constrain_versions)
            )
            lines.append("")

    lines.append("USER mcdagent")
    lines.append("")
    lines.extend(
        _dependency_checks(
            connectors, etl_connectors or [], bi_connectors or [], pip_check, import_check,
            constrain_versions,
        )
    )

    return "\n".join(lines)


def _install_line(requirements, constrain_versions):
    """The RUN line that installs one connector's requirements into the agent venv.

    Constrained (the default): the venv's current package versions are written with
    `pip list --format=freeze` (name==version even for packages installed from a URL,
    which pip does not accept as constraints) and passed to the install with -c. A
    connector requirement then cannot silently change the version of a package the agent
    ships or an earlier connector installed: pip fails the install and names the package.
    The snapshot is taken per connector, inside the same RUN, so it never stays in the
    image. Dockerfile.extra runs before it and is not constrained.
    """
    if not constrain_versions:
        return f"RUN {AGENT_PYTHON} -m pip install --no-cache-dir -r {requirements}"
    constraints = "/tmp/mcd-constraints.txt"
    log = "/tmp/mcd-pip-install.log"
    hint = (
        "A conflict with a (constraint) means this connector requires a different version "
        "of a package already in the agent virtualenv (shipped by the agent or installed by "
        "an earlier connector): align its requirements.txt with that version (if the agent "
        "ships the package, building the base image without the integration that ships it "
        "also works). To accept the version change: "
        "--allow-version-changes."
    )
    return (
        f"RUN {AGENT_PYTHON} -m pip list --format=freeze --disable-pip-version-check "
        f"> {constraints} || exit 1; "
        f"rc=0; {AGENT_PYTHON} -m pip install --no-cache-dir -c {constraints} -r {requirements} "
        f"> {log} 2>&1 || rc=$?; cat {log}; rm -f {constraints}; "
        f'if [ "$rc" -ne 0 ]; then grep -q "(constraint)" {log} && echo "{hint}" >&2; '
        f'rm -f {log}; exit "$rc"; fi; rm -f {log}'
    )


def _dependency_checks(
    connectors, etl_connectors, bi_connectors, pip_check, import_check, constrain_versions=True
):
    """Dockerfile lines that fail the build when a connector's packages don't fit the base.

    Run as the agent user after every connector is installed:
    - `pip check`: a broken requirement between installed packages (pip names both),
      for example one the version constraints could not express, or a broken base.
    - An import of each connector.py with the agent's interpreter, loaded the way the
      agent loads it: catches a module the connector imports but neither its
      requirements.txt nor the base image provides, such as a driver that a full
      agent image ships and a slim one does not.
    """
    paths = (
        [f"/opt/custom-connectors/{name}/connector.py" for name in connectors]
        + [f"/opt/custom-etl-connectors/{name}/connector.py" for name in etl_connectors]
        + [f"/opt/custom-bi-connectors/{name}/connector.py" for name in bi_connectors]
    )
    import_program = (
        "import importlib.util as u, sys; "
        "s = u.spec_from_file_location('connector_import_check', sys.argv[1]); "
        "s.loader.exec_module(u.module_from_spec(s))"
    )
    if constrain_versions:
        agent_only = "the base image itself is broken: --skip-pip-check."
    else:
        # With --allow-version-changes a connector install may have moved an agent package,
        # so a report naming only agent packages does not mean the base is broken.
        agent_only = (
            "a connector install may have changed an agent package (--allow-version-changes): "
            "align that connector requirements.txt with the version the agent needs; if none "
            "did, the base image itself is broken: --skip-pip-check."
        )
    lines = []
    if pip_check:
        lines.append(
        f"RUN {AGENT_PYTHON} -m pip check --disable-pip-version-check || {{ echo "
        '"pip check found a broken requirement (see above). If it names a connector package, '
        'align the versions in that connector requirements.txt. If it names only agent packages, '
        f'{agent_only}" >&2; exit 1; }}'
        )
    if import_check:
        lines.append(
        f"RUN for f in {' '.join(shlex.quote(p) for p in paths)}; do {AGENT_PYTHON} -c \"{import_program}\" \"$f\" || {{ echo "
        '"$f does not import with the agent interpreter (see the error above). A '
        'ModuleNotFoundError means a missing package: add it to that connector requirements.txt '
        '(a slim base image ships only its selected integrations). Any other error is raised by '
        'the module top-level code. If that code needs the deploy-time environment: '
        '--skip-import-check." '
        ">&2; exit 1; }; done"
        )
    if lines:
        lines = [
            "# Fail the build, not the agent at run time, when a connector's packages",
            "# conflict with the agent's or a module it imports is missing.",
        ] + lines + [""]
    return lines


def build_context(tmp_dir, connectors):
    """Copy connector artifacts into the temporary build context."""
    for name in connectors:
        dest = os.path.join(tmp_dir, "custom-connectors", name)
        os.makedirs(dest, exist_ok=True)

        # Copy source files from connectors/<name>/
        for filename in REQUIRED_SOURCE_FILES:
            shutil.copy2(os.path.join(CONNECTORS_DIR, name, filename), dest)

        # Copy Dockerfile.extra if present
        extra_path = os.path.join(CONNECTORS_DIR, name, "Dockerfile.extra")
        if os.path.isfile(extra_path):
            shutil.copy2(extra_path, dest)

        # Copy manifest.json from output/<name>/
        shutil.copy2(os.path.join(OUTPUT_DIR, name, "manifest.json"), dest)

        # Copy templates from output/<name>/templates/
        shutil.copytree(
            os.path.join(OUTPUT_DIR, name, "templates"),
            os.path.join(dest, "templates"),
        )


def build_parser():
    parser = argparse.ArgumentParser(
        description="Build a custom agent Docker image with connector artifacts"
    )
    parser.add_argument(
        "--version",
        default="latest",
        help="Agent base image version (default: latest)",
    )
    parser.add_argument(
        "names",
        nargs="*",
        help="Connector names to include. Auto-discovers from connectors/, etl_connectors/, and bi_connectors/ if omitted.",
    )
    parser.add_argument(
        "--docker-platform",
        default="linux/amd64",
        help="Docker platform for the image (default: linux/amd64)",
    )
    parser.add_argument(
        "--tag",
        default=None,
        help="Output image tag (default: custom-agent:{version}-generic)",
    )
    parser.add_argument(
        "--base-image",
        default=None,
        help="Override the base Docker image (e.g. local_agent for local testing)",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "full", "hybrid"],
        default="auto",
        help="Build mode: auto (default) detects per connector from manifest; full requires metadata support; hybrid requires custom SQL monitor support only (metadata pushed externally)",
    )
    parser.add_argument(
        "--allow-version-changes",
        action="store_true",
        help="Let connector installs change the version of a package already in the agent "
        "virtualenv. Off by default: such a change fails the install. Use it only for a version "
        "change you have tested with the agent.",
    )
    parser.add_argument(
        "--skip-pip-check",
        action="store_true",
        help="Leave out `pip check` after the installs. Use only when the base image itself "
        "already fails pip check.",
    )
    parser.add_argument(
        "--skip-import-check",
        action="store_true",
        help="Leave out the import of each connector.py at build time. Use only when its "
        "top-level code needs the deploy-time environment (an environment variable or a "
        "mounted file).",
    )
    return parser


def main():
    args = build_parser().parse_args()

    # Determine connectors to include.
    # When names are given, resolve each to its directory. Otherwise auto-discover both.
    if args.names:
        connectors = []
        etl_connectors = []
        bi_connectors = []
        for name in args.names:
            base_dir, connector_type = resolve_connector_dir(name)
            if connector_type == "dw":
                connectors.append(name)
            elif connector_type == "etl":
                etl_connectors.append(name)
            elif connector_type == "bi":
                bi_connectors.append(name)
            else:
                print(
                    f"Error: '{name}' not found in connectors/, etl_connectors/, or bi_connectors/.",
                    file=sys.stderr,
                )
                sys.exit(1)
    else:
        connectors = discover_connectors()
        etl_connectors = discover_etl_connectors()
        bi_connectors = discover_bi_connectors()

    if not connectors and not etl_connectors and not bi_connectors:
        print(
            "Error: No connectors found. Run tests and export first (DW only), "
            "scaffold one (create_connector.py <name> [--etl | --bi]), or pass connector names.",
            file=sys.stderr,
        )
        print(
            "\n  CONNECTOR=<name> docker compose run --rm test --export   # DW connectors only\n"
            "  python scripts/create_connector.py <name> [--etl | --bi]\n",
            file=sys.stderr,
        )
        sys.exit(1)

    invalid = [
        n for n in connectors + etl_connectors + bi_connectors
        if not CONNECTOR_NAME_PATTERN.fullmatch(n)
    ]
    if invalid:
        print(
            f"Error: invalid connector name(s): {', '.join(invalid)}. Use letters, digits, "
            "'_', '-' and '.' only, not starting with '-' or '.' (the name becomes a path in "
            "the image).",
            file=sys.stderr,
        )
        sys.exit(1)

    # Resolve per-connector modes and validate DW connectors
    connector_modes = {}
    for name in connectors:
        connector_modes[name] = resolve_connector_mode(name, args.mode)

    all_errors = {}
    for name in connectors:
        errors = validate_connector(name, mode=connector_modes[name])
        if errors:
            all_errors[name] = errors

    # Validate ETL connectors
    for name in etl_connectors:
        errors = validate_etl_connector(name)
        if errors:
            all_errors[name] = errors

    # Validate BI connectors
    for name in bi_connectors:
        errors = validate_bi_connector(name)
        if errors:
            all_errors[name] = errors

    if all_errors:
        print("Error: Some connectors are missing required artifacts:\n", file=sys.stderr)
        # DW connectors export their capabilities via the test suite; ETL and
        # BI manifests are authored in place, so point those at their dirs.
        dw_names = [n for n in all_errors if n in connector_modes]
        for name, errors in all_errors.items():
            if name in connector_modes:
                print(f"  {name} (mode: {connector_modes[name]}):", file=sys.stderr)
            elif name in bi_connectors:
                print(f"  {name} (bi):", file=sys.stderr)
            else:
                print(f"  {name} (etl):", file=sys.stderr)
            for err in errors:
                print(err, file=sys.stderr)
        if dw_names:
            print(
                "\nRun the full test suite and export first:\n"
                "  CONNECTOR=<name> docker compose run --rm test --export\n",
                file=sys.stderr,
            )
        else:
            print(
                "\nFix the artifacts in etl_connectors/<name>/ or "
                "bi_connectors/<name>/ directly — these connector types are "
                "manifest-authored and have no export step.\n",
                file=sys.stderr,
            )
        sys.exit(1)

    # Warn when metric templates exist but prerequisite support is missing
    warnings = []
    for name in connectors:
        warning = check_metric_warnings(name)
        if warning:
            warnings.append(warning)

    if warnings:
        print(file=sys.stderr)
        print("WARNING", file=sys.stderr)
        print("-------", file=sys.stderr)
        print(
            "Some connectors have passing metric templates but metric monitors\n"
            "will NOT be supported because prerequisite templates are incomplete.\n",
            file=sys.stderr,
        )
        for warning in warnings:
            print(warning, file=sys.stderr)
        print(file=sys.stderr)
        try:
            response = input("Continue anyway? [y/N] ")
        except EOFError:
            response = ""
        if response.lower() not in ("y", "yes"):
            print("Aborted.", file=sys.stderr)
            sys.exit(1)
        print()

    tag = args.tag or f"custom-agent:{args.version}-{AGENT_TYPE}"

    # Build in a temp directory
    tmp_dir = tempfile.mkdtemp(prefix="agent-build-")
    try:
        # Generate Dockerfile
        dockerfile_content = generate_dockerfile(
            connectors,
            args.version,
            base_image=args.base_image,
            constrain_versions=not args.allow_version_changes,
            pip_check=not args.skip_pip_check,
            import_check=not args.skip_import_check,
            etl_connectors=etl_connectors,
            bi_connectors=bi_connectors,
        )
        dockerfile_path = os.path.join(tmp_dir, "Dockerfile")
        with open(dockerfile_path, "w") as f:
            f.write(dockerfile_content)

        # Copy artifacts into build context
        if connectors:
            build_context(tmp_dir, connectors)
        if etl_connectors:
            build_etl_context(tmp_dir, etl_connectors)
        if bi_connectors:
            build_bi_context(tmp_dir, bi_connectors)

        base_image = args.base_image or f"montecarlodata/agent:{args.version}-{AGENT_TYPE}"

        # Build summary
        all_connector_names = []
        if connectors:
            all_connector_names.extend(connectors)
        if etl_connectors:
            all_connector_names.extend(f"{n} (etl)" for n in etl_connectors)
        if bi_connectors:
            all_connector_names.extend(f"{n} (bi)" for n in bi_connectors)
        print(f"Building image '{tag}' with connectors: {', '.join(all_connector_names)}")
        print(f"Base image: {base_image}")
        print(f"Docker platform: {args.docker_platform}")
        relaxed = [
            text for flag, text in (
                (args.allow_version_changes, "agent package versions may change"),
                (args.skip_pip_check, "pip check skipped"),
                (args.skip_import_check, "connector import check skipped"),
            ) if flag
        ]
        if relaxed:
            print(f"Build checks relaxed: {'; '.join(relaxed)}. Test the image before you deploy it.")
        for name in connectors:
            mode = connector_modes[name]
            mode_label = "hybrid (metadata pushed externally)" if mode == "hybrid" else "full"
            print(f"  {name}: {mode_label}")
        for name in etl_connectors:
            print(f"  {name}: etl")
        for name in bi_connectors:
            print(f"  {name}: bi")
        print()

        # Run docker build. --pull keeps the published base image fresh, but it
        # forces the base to be resolved from a registry — which fails outright
        # for a local-only image, the very case --base-image exists to support.
        build_cmd = ["docker", "build"]
        if not args.base_image:
            build_cmd.append("--pull")
        build_cmd += ["--platform", args.docker_platform, "-t", tag, "."]
        result = subprocess.run(build_cmd, cwd=tmp_dir, check=False)
        if result.returncode != 0:
            print("\nError: Docker build failed.", file=sys.stderr)
            sys.exit(result.returncode)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    print(f"\nSuccess! Image built: {tag}")
    print()
    if connectors:
        print("Connector modes:")
        hybrid_connectors = []
        for name in connectors:
            mode = connector_modes[name]
            mode_label = "hybrid (metadata pushed externally)" if mode == "hybrid" else "full"
            print(f"  {name}: {mode_label}")
            if mode == "hybrid":
                hybrid_connectors.append(name)
        print()
    else:
        hybrid_connectors = []
    if etl_connectors:
        print("ETL connectors:")
        for name in etl_connectors:
            print(f"  {name}")
        print()
    if bi_connectors:
        print("BI connectors:")
        for name in bi_connectors:
            print(f"  {name}")
        print()
    print("Next steps:")
    step = 1
    if connectors:
        print(f"  {step}. Verify DW connectors: docker run --rm --entrypoint ls {tag} /opt/custom-connectors/")
        step += 1
    if etl_connectors:
        print(f"  {step}. Verify ETL connectors: docker run --rm --entrypoint ls {tag} /opt/custom-etl-connectors/")
        step += 1
    if bi_connectors:
        print(f"  {step}. Verify BI connectors: docker run --rm --entrypoint ls {tag} /opt/custom-bi-connectors/")
        step += 1
    print(f"  {step}. Push to your container registry:")
    print(f"     docker tag {tag} <your-registry>/{tag}")
    print(f"     docker push <your-registry>/{tag}")
    if hybrid_connectors:
        step += 1
        print(f"  {step}. Configure your external metadata pipeline to push metadata for: {', '.join(hybrid_connectors)}")

    # Point users to credentials.json for self-hosted setup
    creds_files = []
    for name in connectors:
        creds_path = os.path.join(CONNECTORS_DIR, name, "credentials.json")
        if os.path.isfile(creds_path):
            creds_files.append(creds_path)
    for name in etl_connectors:
        creds_path = os.path.join(ETL_CONNECTORS_DIR, name, "credentials.json")
        if os.path.isfile(creds_path):
            creds_files.append(creds_path)
    for name in bi_connectors:
        creds_path = os.path.join(BI_CONNECTORS_DIR, name, "credentials.json")
        if os.path.isfile(creds_path):
            creds_files.append(creds_path)

    if creds_files:
        print()
        print("Self-hosted credentials")
        print("-----------------------")
        print("Use your credentials.json as the self-hosted credentials in Monte Carlo")
        print("(swap in production values if you used dev/test credentials):")
        for path in creds_files:
            print(f"  {os.path.relpath(path, REPO_ROOT)}")
        print()
        print("See: https://docs.getmontecarlo.com/docs/self-hosted-credentials")


if __name__ == "__main__":
    main()
