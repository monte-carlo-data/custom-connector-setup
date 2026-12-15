# Agent Instructions

The connector workflow is driven by four Claude Code skills. Run them in order:

| Step | Skill                                                         | What it does                                                              |
| ---- | ------------------------------------------------------------- | ------------------------------------------------------------------------- |
| 1    | `/create-connector <name>`                                    | Scaffold a new connector directory                                        |
| 2    | `/setup-connection <name>`                                    | Install driver, implement connection methods, verify with `-m connection` |
| 3    | `/implement-connector <name> [hybrid]`                        | Implement all template methods section by section                         |
| 4    | `/build-agent-image <name> [--mode MODE]` | Export capabilities and build Docker image                                |

Each skill file (`.claude/skills/*/SKILL.md`) contains detailed step-by-step instructions. Use `/implement-connector <name> hybrid` for connectors where metadata is pushed externally.

**Credentials validation:** The scaffolded `manifest.json` includes an optional `credentials_schema` field (cerberus format) that enables server-side validation of self-hosted credentials. See [README section 5b](README.md#5b-add-a-credentials-schema-optional) for format details.

## System Dependencies

If a connector needs system-level packages (ODBC drivers, native libraries), add them to `connectors/<name>/Dockerfile.extra` as raw Dockerfile instructions (`RUN`, `ENV`, `ARG`), then regenerate the test Dockerfile:

```bash
python scripts/generate_test_dockerfile.py
docker compose build
```

The `Dockerfile.extra` contents are automatically included in the agent image built by `generate_agent_image.py`.

## Agent image build checks

`generate_agent_image.py` installs each connector's `requirements.txt` into the agent's virtualenv, constrained to the versions already there (a connector that needs a different version of an agent package fails the install), then fails the build if `pip check` finds a broken requirement or if a `connector.py` does not import with the agent's interpreter. Each check has its own opt-out (`--allow-version-changes`, `--skip-pip-check`, `--skip-import-check`); see README section 11 for when to use each. List every package a connector imports in its `requirements.txt`: a slim agent base image (`--base-image`, see README "Build on a slim agent base image") ships only its selected integrations' drivers.

## Quick Reference: Test Commands

```bash
# Connection
CONNECTOR=<name> docker compose run --rm test -m connection

# Metadata (full mode)
CONNECTOR=<name> docker compose run --rm test -m metadata

# Custom SQL monitors
CONNECTOR=<name> docker compose run --rm test -m custom_monitors

# Query language prerequisites
CONNECTOR=<name> docker compose run --rm test -m ql_prerequisites

# Query language metrics
CONNECTOR=<name> docker compose run --rm test -m ql_metrics

# Functional validation (optional)
CONNECTOR=<name> docker compose run --rm test -m functional

# All tests
CONNECTOR=<name> docker compose run --rm test

# Single test
CONNECTOR=<name> docker compose run --rm test tests/test_ql_prerequisites.py::test_equality -v

# Export capabilities
CONNECTOR=<name> docker compose run --rm test --export
```

## ETL Connector Workflow

ETL connectors monitor pipeline tools (Coalesce, Talend, etc.) by returning structured dicts with run/metadata events. Each connector is a self-contained `Connector` class (same pattern as DW connectors) and doesn't require SQL templates.

**Reference implementation:** this repo ships no worked ETL example. Study the public [Matillion DPC (Maia) connector](https://github.com/monte-carlo-data/mcd-public-resources/tree/main/custom_connectors/matillion_maia) (in `monte-carlo-data/mcd-public-resources`) for a complete `fetch_metadata`/`fetch_run_details` implementation before writing your own.

**Terminology note:** the manifest maps `job` and `task` (always required) and optionally `group`. `group` only applies when the vendor hosts the same job across multiple named environments (e.g. Dev/Prod); most connectors omit it entirely — do not invent a group where the vendor has none.

The ETL workflow has its own Claude Code skills:

| Step | Skill                                                                                           | What it does                                                  |
| ---- | ----------------------------------------------------------------------------------------------- | ------------------------------------------------------------- |
| 1    | `/create-connector <name> --etl`                                                                | Scaffold ETL connector with prompts for terminology and optional icon URL   |
| 2    | `/implement-etl-connector <name>`                                                               | Research vendor API, implement connector methods, verify with tests |
| 3    | `/validate-etl-connector <name>`                                                                | Print one asset + one recent run as JSON to inspect the mapping before building |
| 4    | `/build-agent-image <name>`                                                                     | Build deployable agent image (auto-detects connector type)    |

Each skill file (`.claude/skills/*/SKILL.md`) contains detailed step-by-step instructions.

### ETL Test Commands

```bash
# Connection
CONNECTOR=<name> docker compose run --rm test -m etl_connection

# Metadata
CONNECTOR=<name> docker compose run --rm test -m etl_metadata

# Run details
CONNECTOR=<name> docker compose run --rm test -m etl_run_details

# All ETL tests
CONNECTOR=<name> docker compose run --rm test -m etl_connection,etl_metadata,etl_run_details

# Inspect output — print one asset + one recent run as JSON (post-implementation gate).
# Not a pytest run, so override the entrypoint.
CONNECTOR=<name> docker compose run --rm --entrypoint python test \
  scripts/validate_etl_connector.py
```

Each test group includes **capability tests** that probe optional features (groups, tasks, lineage, schedule, error details, webhook mode, etc.). Features absent from the returned data show as `xfail`. After the tests, an **ETL Capability Summary** prints showing which features are implemented — review it to identify opportunities to enrich the connector.

### Combined Agent Images

To ship a DW connector and an ETL connector in a single agent image:

```bash
python scripts/generate_agent_image.py <dw-name> <etl-name>
```
