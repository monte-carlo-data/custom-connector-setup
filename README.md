# custom-connector-setup

A toolkit for building custom database connectors, ETL pipeline connectors, and BI connectors for Monte Carlo. For database (DW) connectors, you implement base classes — providing connection logic and Jinja SQL templates for your database dialect — then run the included test suite to verify correctness and discover which metrics and capabilities your connector supports. For ETL connectors, you implement two Python methods that return structured run events and job metadata from your pipeline orchestrator. For BI connectors, you implement a single Python method that returns BI asset metadata (dashboards, analyses, cards) from your BI tool. All three produce a generic agent image that you host, deploy, and then register in Monte Carlo.

Supports multiple connectors side by side so you can build and test several at once.

## Using an AI Coding Agent

An AI coding agent can handle the entire workflow — from scaffolding and driver installation to implementing all ~100 template methods, running tests, and building the deployable image. You just provide the database credentials.

### Recommended: Claude Code skills

The repo includes skills that automate the full workflow end-to-end for both DW and ETL connectors.

**DW connector workflow:**

| Step | Skill                                                       | What it does                                                                                          |
| ---- | ----------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| 1    | `/create-connector <name>`                                  | Scaffold a new connector directory                                                                    |
| 2    | `/setup-connection <name>`                                  | Install driver, implement connection methods, stub `credentials.json` — **pauses for you to fill in credentials** |
| 3    | `/implement-connector <name> [hybrid]`                      | Implement all template methods section by section                                                     |
| 4    | `/build-agent-image <name> [--mode MODE]` | Export capabilities and build deployable Docker image                                                 |

**ETL connector workflow:**

| Step | Skill                                                       | What it does                                                                                          |
| ---- | ----------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| 1    | `/create-connector <name> --etl`                            | Scaffold an ETL connector with interactive prompts for terminology and an optional icon URL           |
| 2    | `/implement-etl-connector <name>`                           | Research vendor API, implement `fetch_metadata` and `fetch_run_details`, verify with tests — **pauses for you to fill in credentials** |
| 3    | `/build-agent-image <name>`                                 | Build deployable Docker image (auto-detects connector type)                                           |

**BI connector workflow:**

| Step | Skill                                                       | What it does                                                                                          |
| ---- | ----------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| 1    | `/create-connector <name> --bi`                             | Scaffold a BI connector with an optional icon URL prompt                                     |
| 2    | `/implement-bi-connector <name>`                            | Research vendor BI API, implement `fetch_metadata`, verify with tests — **pauses for you to fill in credentials** |
| 3    | `/build-agent-image <name>`                                 | Build deployable Docker image (auto-detects connector type)                                           |

The only manual step is filling in `credentials.json` when the implementation skill pauses. Everything else — scaffolding, API research, implementation, testing, and image building — is handled by the skills.

### Fallback: Other AI agents

If you're not using Claude Code, complete steps 1–6 of Quick Start below to set up connectivity, then provide `AGENTS.md` as context to your LLM along with the connector name. The agent will implement all remaining template methods, run tests iteratively, and export capabilities. Resume at step 10 to build the deployable image.

## DW Connector Quick Start

### 1. Create a connector

```bash
python scripts/create_connector.py <name>
```

This creates `connectors/<name>/` with:

- `connector.py` — base classes to implement (copy of the canonical template)
- `manifest.json` — unique `connection_type` identifier
- `credentials.json` — database credentials (gitignored)
- `requirements.txt` — database driver dependencies
- `Dockerfile.extra` — system dependency instructions (empty by default)

### 2. Implement the connector classes

Edit `connectors/<name>/connector.py` and fill in the base classes:

| Class                         | Purpose                                                                                                                                               |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `BaseConnector`               | Connection lifecycle — `create_connection`, `create_cursor`, `execute_query`, `fetch_all_results`, `close_connection`                                  |
| `MetadataQueryTemplates`      | Jinja templates for discovering databases, schemas, tables, and columns                                                                               |
| `QueryLogCollectionTemplates` | Jinja template for fetching query logs                                                                                                                |
| `CustomSQLMonitorTemplates`   | Jinja templates for custom SQL monitor operations (count wrapping, row limits)                                                                        |
| `QueryLanguageTemplates`      | ~90 Jinja templates covering type casting, date/time functions, aggregations, comparisons, string operations, and more                                |
| `FunctionalTestOperations`    | _(Optional)_ Jinja templates for functional validation — DDL/DML operations (create/drop table, insert rows, add/drop columns) that let the test suite run metadata collection before and after each mutation to confirm metrics actually update. This validates that your metadata sources reflect real-time changes. See [Functional Validation Tests](#functional-validation-tests) for details. |

Every template method returns a template string. Most use format-string placeholders like `{x}` (substituted later by the backend); some use Jinja `{{ variable }}` syntax. For example:

```python
def get_avg_function_template(self) -> str:
    return "AVG({x})"                                   # placeholder — {x} substituted later

def get_casting_to_numeric_expression_template(self) -> str:
    return "CAST({{ expression }} AS NUMERIC)"           # Jinja variable — rendered at template time
```

Each method's docstring documents which pattern it uses, the expected variables, and example implementations for common databases. See [How Templates Work](#how-templates-work) for details.

### 3. Add your database driver

Add your driver to `connectors/<name>/requirements.txt`:

```
psycopg2-binary==2.9.9
```

Then rebuild the Docker image:

```bash
docker compose build
```

### 4. Add system dependencies (optional)

If your database driver requires system-level libraries (ODBC drivers, native clients, etc.), add the installation commands to `connectors/<name>/Dockerfile.extra`:

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    unixodbc-dev \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
```

Then regenerate the test Dockerfile:

```bash
python scripts/generate_test_dockerfile.py
```

The `Dockerfile.extra` contents are injected into both the test image and the deployable agent image. The `create_connector.py` script and the `/setup-connection` skill regenerate the test Dockerfile automatically — you only need to run the command above if you edit `Dockerfile.extra` manually after initial setup.

`Dockerfile.extra` supports `RUN`, `ENV`, and `ARG` instructions. `COPY` is not supported because the agent image builds in a temporary directory.

### 5. Configure credentials

Add your database credentials to `connectors/<name>/credentials.json`:

```json
{
  "connect_args": {
    "host": "localhost",
    "port": 5432,
    "database": "mydb",
    "user": "myuser",
    "password": "mypassword"
  }
}
```

The keys in `connect_args` are whatever your `create_connection()` method expects via `self.credentials`:

```python
def create_connection(self):
    import psycopg2
    return psycopg2.connect(
        host=self.credentials["host"],
        port=int(self.credentials["port"]),
        database=self.credentials["database"],
        user=self.credentials["user"],
        password=self.credentials["password"],
    )
```

This same JSON format is used for [self-hosted credentials](https://docs.getmontecarlo.com/docs/self-hosted-credentials) when deploying — just swap in production values.

### 5b. Add a credentials schema (optional)

You can add a `credentials_schema` to your `manifest.json` to enable server-side validation of self-hosted credentials. When present, the agent validates credentials against this schema at setup time — catching missing fields, wrong types, and typos before they surface at query time.

The schema uses [cerberus](https://docs.python-cerberus.org/) format. Add it as a top-level key in `manifest.json`:

```json
{
  "connection_type": "custom-connector-abc1234",
  "connection_name": "my-warehouse",
  "asset_class": "warehouse",
  "credentials_schema": {
    "connect_args": {
      "type": "dict",
      "required": true,
      "schema": {
        "host": { "type": "string", "required": true },
        "port": { "type": "integer", "required": true },
        "database": { "type": "string", "required": true },
        "user": { "type": "string", "required": true },
        "password": { "type": "string", "required": true }
      }
    }
  }
}
```

The schema validates the entire `credentials.json` payload, so the keys must be wrapped under a top-level `connect_args` dict (as shown above) — it is **not** a mirror of `self.credentials`, which is the already-unwrapped *contents* of `connect_args`. Omitting the `connect_args` wrapper is the most common mistake. The inner `schema` keys should match what your `create_connection()` method reads from `self.credentials`. Common cerberus rules:

| Rule | Example | Meaning |
|------|---------|---------|
| `type` | `"string"`, `"integer"`, `"boolean"`, `"dict"` | Value type |
| `required` | `true` | Field must be present |
| `allowed` | `["oauth", "basic"]` | Value must be one of these |
| `schema` | `{ "key": { ... } }` | Nested dict validation |

If `credentials_schema` is absent or empty (`{}`), no validation is performed — credentials are accepted as-is (the current behavior). This keeps the field fully backwards compatible.

ETL connectors use the same format — add `credentials_schema` to `etl_connectors/<name>/manifest.json`.

See the [cerberus documentation](https://docs.python-cerberus.org/) for the full rule set.

### 6. Build the Docker image

```bash
docker compose build
```

Some database drivers include native libraries built for a specific architecture. If you hit errors loading `.so` files, rebuild with the correct platform:

```bash
docker compose build --build-arg TARGETPLATFORM=linux/amd64
```

Rebuild whenever you change `requirements.txt` or `Dockerfile.extra` (remember to regenerate the test Dockerfile first if you changed `Dockerfile.extra`).

### 7. Verify the connection

```bash
CONNECTOR=<name> docker compose run --rm test -m connection
```

This runs two quick checks: connection creation and cursor creation. Fix any credential or networking issues before moving on.

If only one connector exists, you can omit `CONNECTOR=`:

```bash
docker compose run --rm test -m connection
```

### 8. Implement and test section by section

Work through each section of `connector.py` incrementally. Implement the methods for one section, run its corresponding tests, fix any failures, then move on to the next section.

```bash
# Metadata collection
CONNECTOR=<name> docker compose run --rm test -m metadata

# Query language prerequisites (needed for metric monitors)
CONNECTOR=<name> docker compose run --rm test -m ql_prerequisites

# Query language metric templates
CONNECTOR=<name> docker compose run --rm test -m ql_metrics

# Custom SQL monitors
CONNECTOR=<name> docker compose run --rm test -m custom_monitors

# Functional validation (optional)
CONNECTOR=<name> docker compose run --rm test -m functional
```

Rebuild the Docker image (`docker compose build`) after changing `connector.py` or `requirements.txt`.

### 9. Run the full suite and export

Once all sections pass individually, run the full test suite with `--export` to generate the manifest and passing templates:

```bash
CONNECTOR=<name> docker compose run --rm test --export
```

Note: `--export` requires the full test suite (no `-m` filter).

### 10. Review capabilities

After a full test run with `--export`, `output/<name>/manifest.json` is generated with:

- **connection_type** — unique identifier for this connector
- **connection_name** — connector directory name
- **capabilities** — which features your connector supports (metadata collection, query logs, custom SQL monitors, metric monitors, etc.)
- **metrics** — which metrics your connector supports, derived from template results and the metrics mapping
- **credentials_schema** — cerberus validation schema for self-hosted credentials (if defined in source manifest)

Passing templates are exported to `output/<name>/templates/`.

### 11. Build a deployable agent image

Once your connector passes tests and templates are exported, package everything into a custom agent image:

```bash
python scripts/generate_agent_image.py
```

This takes the public `montecarlodata/agent:latest-generic` image as a base and layers on your connector artifacts. The resulting custom agent image contains:

- **Exported templates** (`output/<name>/templates/`) — the passing Jinja templates
- **Manifest** (`output/<name>/manifest.json`) — capabilities and supported metrics
- **Connector code** (`connector.py`) — your connection and execution logic
- **Driver dependencies** (`requirements.txt`, `Dockerfile.extra`) — database drivers and system libraries, installed into the agent's own virtualenv so the agent can import them

The build checks that each connector fits the agent it is layered on, and fails instead of shipping an image that breaks at run time:

- **Package versions are fixed**: each connector's requirements are installed with the versions already in the agent's virtualenv as constraints, so a connector cannot silently upgrade or downgrade a package the agent ships or an earlier connector installed. A connector that needs a different version fails the install, and pip names the package (`The user requested (constraint) ...`). Align the version in the connector's `requirements.txt` or, on a [slim base image](#build-on-a-slim-agent-base-image), leave out the integration that ships it.
- **`pip check`**: after the installs, any broken requirement between installed packages fails the build. pip names both packages.
- **Import check**: each `connector.py` is imported with the agent's interpreter, the way the agent loads it. A module the connector imports but neither its `requirements.txt` nor the base image provides fails here. List every package the connector imports in its `requirements.txt`, even one today's full agent image happens to ship, such as `pycarlo`. The import runs the module's top-level code, so keep work such as opening connections inside methods.

Python packages go in `requirements.txt`, not `Dockerfile.extra`: a bare `pip install` there uses the system interpreter, which the agent does not run from, and `Dockerfile.extra` runs outside the version constraints.

Each check has its own opt-out, for one case each; the other checks still run. The build summary lists any you used. Test the image before you deploy it.

| Flag | Leaves out | Use only when |
| ---- | ---------- | ------------- |
| `--allow-version-changes` | The version constraints | You have tested the agent with the version the connector needs |
| `--skip-pip-check` | `pip check` | The base image itself already fails `pip check` |
| `--skip-import-check` | The import check | The connector's top-level code needs the deploy-time environment (an environment variable or a mounted file) |

Connector names may contain only letters, digits, `_`, `-` and `.`, and may not start with `-` or `.`.

**Credentials are NOT included in the image.** Your `credentials.json` stays local and is never copied into the image. Production credentials are provided at deploy time via [self-hosted credentials](https://docs.getmontecarlo.com/docs/self-hosted-credentials).

The generic agent is an egress-only agent that works across all supported platforms (Docker Compose, Kubernetes, EKS, AKS, GKE). See [Generic Agent Platforms](https://docs.getmontecarlo.com/docs/generic-agent-platforms) for deployment options.

**Options:**

| Argument/Flag       | Default                          | Description                          |
| ------------------- | -------------------------------- | ------------------------------------ |
| `names`              | auto-discover all                | Positional connector names to include (DW and/or ETL) |
| `--version`          | `latest`                         | Agent base image version             |
| `--docker-platform`  | `linux/amd64`                    | Docker platform for the image        |
| `--tag`              | `custom-agent:{version}-generic` | Output image tag                     |
| `--base-image`       | `montecarlodata/agent:{version}-generic` | Base agent image, e.g. a [slim base image](#build-on-a-slim-agent-base-image) built locally |
| `--mode`             | `auto`                           | `auto`, `full`, or `hybrid` — DW connectors only |
| `--allow-version-changes`, `--skip-pip-check`, `--skip-import-check` | off | Relax one [build check](#11-build-a-deployable-agent-image) each |

Include specific connectors:

```bash
python scripts/generate_agent_image.py postgres mysql
```

Include an ETL connector:

```bash
python scripts/generate_agent_image.py coalesce
```

Combined DW + ETL image:

```bash
python scripts/generate_agent_image.py postgres coalesce
```

When invoked without any names, both DW connectors (from `output/`) and ETL connectors (from `etl_connectors/`) are auto-discovered.

**Modes:**

|                       | Full (default)                           | Hybrid                                                                                   |
| --------------------- | ---------------------------------------- | ---------------------------------------------------------------------------------------- |
| Metadata & query logs | Collected by the agent                   | Pushed externally                                                                        |
| Requires              | `supports_metadata == true`              | `supports_custom_sql_monitor == true`                                                    |
| Metric monitors       | Optional (warning if prereqs incomplete) | Optional (warning if prereqs incomplete)                                                 |
| Classes to implement  | All 5                                    | BaseConnector + CustomSQLMonitorTemplates (+ QueryLanguageTemplates for metric monitors) |

Full mode (default) — the agent handles metadata collection and metric monitors:

```bash
python scripts/generate_agent_image.py
```

Hybrid mode — metadata is pushed externally, the agent only needs metric monitor support:

```bash
python scripts/generate_agent_image.py --mode hybrid
```

Verify the image:

```bash
docker run --rm --entrypoint ls custom-agent:latest-generic /opt/custom-connectors/
```

### 12. Deploy, register, and connect

Your custom agent image is ready. The remaining steps — deploying the agent to your infrastructure, registering it in Monte Carlo, and adding the connection — are handled through the Monte Carlo UI and documented here:

**[Custom Connectors — Deploy the Agent](https://docs.getmontecarlo.com/docs/custom-connectors#4-deploy-the-agent)**

Push the image to your container registry, deploy it to your platform, then follow the guide to register the agent and add the connection in Monte Carlo. Your local `connectors/<name>/credentials.json` is already in the format needed for [self-hosted credentials](https://docs.getmontecarlo.com/docs/self-hosted-credentials) — just swap in production values and configure them at deploy time.

### 13. Clean up

When you're done, remove the Docker image and any stopped containers:

```bash
docker compose down --rmi local
```

Nothing is installed on your machine — everything runs inside the container.

## ETL Connector Quick Start

ETL connectors monitor pipeline orchestration tools (Coalesce, Talend, Control-M, etc.) by returning structured event data. Unlike DW connectors which provide SQL templates, ETL connectors implement two Python methods that return plain dicts. The agent framework handles pushing data to Monte Carlo.

> **Reference implementation.** For a complete, worked ETL connector built on this framework, see the public [Matillion DPC (Maia) example](https://github.com/monte-carlo-data/mcd-public-resources/tree/main/custom_connectors/matillion_maia) in `monte-carlo-data/mcd-public-resources`. It's the best model for how `fetch_metadata` and `fetch_run_details` come together on a real vendor API. (Additional DW/ETL examples live alongside it under [`custom_connectors/`](https://github.com/monte-carlo-data/mcd-public-resources/tree/main/custom_connectors).)

1. **Create:**

   ```bash
   python scripts/create_connector.py <name> --etl
   ```

2. **Implement:** Edit `etl_connectors/<name>/connector.py` — implement `fetch_metadata()` and `fetch_run_details()`.

3. **Add credentials:** Fill in `etl_connectors/<name>/credentials.json` with your vendor API credentials only.

4. **Test:**

   ```bash
   CONNECTOR=<name> docker compose run --rm test -m etl_connection
   ```

5. **Inspect the output:** Print one asset and one recent run as JSON so you can eyeball how the connector maps the vendor's data into Monte Carlo's model — job name, tasks, group, and optional extras — before building the image. The unit tests confirm the output is *well-formed*; this shows the actual shape.

   ```bash
   CONNECTOR=<name> docker compose run --rm --entrypoint python test \
     scripts/validate_etl_connector.py
   ```

   It calls `fetch_metadata` (limit 1) and `fetch_run_details` (last 1 hour, limit 1) and prints both.

6. **Build:**

   ```bash
   python scripts/generate_agent_image.py --etl-connection <name>
   ```

7. **Deploy, register, and connect:**

   Push the image to your container registry and follow the Monte Carlo documentation to deploy the agent, register it, and add the connection:

   **[Custom Connectors — Deploy the Agent](https://docs.getmontecarlo.com/docs/custom-connectors#4-deploy-the-agent)**

   Once the connection is registered, Monte Carlo will provide a **webhook URL**, **token ID**, and **token key** for your ETL connector. See [Webhook-Triggered Run Collection](#webhook-triggered-run-collection) below for how to use these to get near-real-time failure alerts.

### Connector contract

```python
class Connector:
    def setup_connection(self): ...          # required — initialize API client using self.credentials
    def close_connection(self): ...          # required — clean up sessions
    def fetch_metadata(self, limit, offset) -> list[dict]: ...                            # required
    def fetch_run_details(self, run_ids?, window_start?, window_end?, limit, offset) -> list[dict]: ...    # required
```

The agent sets `self.credentials` (a dict from `credentials.json`'s `connect_args`) as an attribute before calling any methods — no `__init__` needed. All four methods are required: the agent calls `setup_connection` when it opens the connector and `close_connection` when it is done. Without `setup_connection` the connector fails on the agent with `'Connector' object has no attribute 'setup_connection'`; without `close_connection` the agent logs an error each time it closes the connector. If your vendor needs no client or cleanup, keep them as no-ops (`pass`), as the scaffold has them. The two fetch methods do all the work:

- `fetch_metadata(limit, offset)` — returns dicts describing jobs/tasks (pipelines, workflows, DAGs). Each dict must have `job_source_id` and `name`. This is structural metadata only — no run history. `limit` and `offset` support pagination.
- `fetch_run_details(run_ids?, window_start?, window_end?, limit, offset)` — returns dicts with status, timing, errors, and task-level details. Each dict must have `job_source_id`, `run_source_id`, `status`, and `event_time`. Operates in two modes:
  - **Polling mode** (`window_start`/`window_end` provided, no `run_ids`): fetch all runs that fall within the fixed `[window_start, window_end)` window (closed lower bound, open upper bound). Both bounds are timezone-aware `datetime` objects. The agent pins this window once and passes the same bounds unchanged across every paginated call, so pages never skip or duplicate runs — don't derive the window from `now()`. `limit`/`offset` paginate results.
  - **Webhook mode** (`run_ids` provided): fetch details for specific runs by ID, regardless of time window. Used when a webhook notifies Monte Carlo about a run (e.g. a failure) and we need error details and task-level breakdown.

### Dict schema reference

Connectors return plain dicts. The expected keys are defined by the dataclass models in [`pycarlo.features.ingestion.etl`](https://github.com/monte-carlo-data/python-sdk/blob/main/pycarlo/features/ingestion/etl/models.py) — these serve as the canonical schema reference. The test validators check returned dicts against this schema, but connector code never imports the models directly.

| Schema | Required keys | Purpose |
| --- | --- | --- |
| `EtlAsset` | `job_source_id`, `name` | Job/task metadata (schedule, owner, inputs/outputs) |
| `EtlRunEvent` | `job_source_id`, `run_source_id`, `status`, `event_time` | Run state changes (start/end time, error details, task runs) |

Common nested dict structures (all optional):

| Structure | Keys | Used in |
| --- | --- | --- |
| group | `source_id` (req), `name`, `group_type`, `schedule`, `attributes` | `EtlAsset` — identifies the workspace/project; `EtlRunEvent` — which group a run belongs to (see below) |
| task | `task_source_id` (req), `name` (req), `task_type`, `description`, `inputs`, `outputs` | `EtlAsset` tasks list |
| error | `message`, `code`, `failure_type` | `EtlRunEvent` — required when status is failed/error |
| schedule | `kind`, `cron_expression`, `interval_seconds`, `event_trigger` | `EtlAsset`, `EtlGroup` |
| owner | `primary_email`, `primary_name` | `EtlAsset` |
| asset_ref | `asset_type`, `role`, `fully_qualified_name` | `EtlAsset`/`EtlTask`/`EtlRunEvent` inputs/outputs |
| tag | `key`, `value` | `EtlAsset` properties |

Omit `None` values and empty lists from returned dicts — the agent expects sparse dicts with only populated fields.

**`group` on a run (optional).** When the same job exists in multiple groups under one container (e.g. the same mapping in both a `dev` and a `prod` workspace), a run belongs to just one of those groups. Set the same nested `group` dict used on `EtlAsset` (`source_id` required; `name`, `group_type`, etc. optional) on the run event to say which one. Omit it and Monte Carlo picks the group automatically, so a job that lives in a single group needs nothing. Supply the group's `source_id`; Monte Carlo resolves the rest — connectors never supply an internal group id.

### Lineage via inputs/outputs

The `inputs` and `outputs` fields on assets, tasks, and run events let Monte Carlo connect your ETL pipelines to the warehouse tables (or views, files, etc.) it already monitors. This enables cross-domain lineage — you can see which pipelines feed which tables, and when a pipeline fails, Monte Carlo can trace the downstream impact.

Each entry is an `asset_ref` dict:

```python
{
    "asset_type": "TABLE",              # TABLE, VIEW, FILE, TOPIC, DATASET, or DASHBOARD
    "role": "INPUT",                    # INPUT or OUTPUT — must match the list it's in
    "fully_qualified_name": "prod.analytics.revenue"  # vendor-native identifier
}
```

`fully_qualified_name` is the typical identifier for custom connectors (the alternative, `mcon`, is Monte Carlo's internal identifier and generally not available to connector code). At least one of the two must be provided.

**Where to populate lineage:**

| Level | Field | When to use |
| --- | --- | --- |
| `EtlAsset` | `inputs`/`outputs` | Static lineage — what the job always reads/writes |
| `EtlTask` | `inputs`/`outputs` | Task-level lineage within a job |
| `EtlRunEvent` | `inputs`/`outputs` | Runtime lineage — what was actually read/written in a specific run (use when lineage can vary between runs) |

**Example** — a job that reads from two tables and writes to one:

```python
{
    "job_source_id": "pipeline-123",
    "name": "Build revenue model",
    "inputs": [
        {"asset_type": "TABLE", "role": "INPUT", "fully_qualified_name": "raw.billing.charges"},
        {"asset_type": "TABLE", "role": "INPUT", "fully_qualified_name": "raw.billing.refunds"},
    ],
    "outputs": [
        {"asset_type": "TABLE", "role": "OUTPUT", "fully_qualified_name": "prod.analytics.revenue"},
    ],
}
```

Lineage is optional — if your ETL tool doesn't expose which tables a job reads or writes, simply omit the `inputs`/`outputs` fields. The test validators will check the structure of any asset refs you do return.

### Alternative: lineage via SQL query tagging

When a connector can't determine lineage from the vendor API — for example, a pipeline executes free-form SQL (script activities, stored procedures, dynamic queries) — Monte Carlo also supports **tagging the SQL queries themselves with pipeline identifiers**. Monte Carlo ingests the tags through its standard query-log collection on the monitored warehouse and matches them back to the ETL pipeline, creating table ↔ pipeline lineage edges without any connector involvement.

The tag is a JSON comment embedded in the query (or a native query tag where the warehouse strips comments, e.g. Snowflake's `QUERY_TAG`). For a **custom ETL connector** (this repo), tag the SQL with the same `source_id`s your connector reports — `mcd_job_id` carries the asset's `job_source_id` and `mcd_task_id` carries a task's `task_source_id`:

```sql
-- {"mcd_job_id": "my-pipeline", "mcd_task_id": "my-task"}
INSERT INTO PUBLIC.MY_TABLE ...;
```

Monte Carlo resolves those `source_id`s to the job/task your connector ingested and attaches the table ↔ pipeline edges to the same nodes — no `inputs`/`outputs` and no extra connector code required. `mcd_task_id` is optional but requires `mcd_job_id` (a task is resolved relative to its job).

This works for **all Monte Carlo ETL integrations** — only the tag keys differ per integration. Requirements: the warehouse running the SQL is monitored by Monte Carlo (query logs enabled), and the ETL connection is registered. Vendor-specific docs with warehouse-specific syntax:

- [Azure Data Factory in lineage](https://docs.getmontecarlo.com/docs/adf-in-lineage)
- [Airflow in lineage](https://docs.getmontecarlo.com/docs/airflow-in-lineage)

Recognized tag keys (each accepts the listed aliases; uppercase variants of the first alias also work):

| Integration | Identifier | Accepted tag keys |
| --- | --- | --- |
| Custom ETL (and other unified integrations) | Job | `mcd_job_id` — the asset's `job_source_id` |
| Custom ETL | Task | `mcd_task_id` — a task's `task_source_id` (requires `mcd_job_id`) |
| Custom ETL | Connection | `mcd_resource_id` — the registered ETL connection's resource UUID (disambiguation only) |
| Airflow | DAG | `dag_id` (recommended), `dag`, `dag_name`, `airflow_dag`, `airflow_dag_id` |
| Airflow | Task | `task_id` (recommended), `task`, `task_name`, `airflow_task`, `airflow_task_id` |
| ADF | Pipeline | `adf_pipeline_name` |
| ADF | Activity | `adf_activity_name` |
| dbt | Invocation | `dbt_invocation_id`, `invocation_id` |
| dbt | Node | `dbt_node_id`, `model_id`, `node_id` |
| dbt | Node name | `dbt_model`, `dbt_model_name`, `model_name`, `node_name` |
| dbt | Target | `dbt_target`, `dbt_target_name`, `target_name` |
| dbt Cloud | Job / Run | `dbt_cloud_job_id`, `dbt_cloud_run_id` |

When multiple connections of the same integration type exist (e.g. two custom ETL, ADF, or Airflow connections with overlapping job names), add a tag naming the connection so Monte Carlo resolves the right one — `mcd_resource_id` (the connection's resource UUID) for custom ETL, `mc_integration_name` for ADF, `airflow_env` for Airflow.

> **Note:** the `mcd_resource_id` resource UUID is assigned by Monte Carlo when the integration is registered — you won't have it until you've finished building the agent image, registering it, and adding the integration. It's only needed for disambiguation, so skip it until then (and omit it entirely if the job's `source_id` is unique across your connections).

Query tagging complements `inputs`/`outputs`: asset refs describe what the vendor API knows statically, while tags capture lineage from SQL the API can't see. Use both where appropriate.

### Manifest format

```json
{
  "connection_type": "custom-etl-connector-{7hex}",
  "connection_name": "coalesce",
  "asset_class": "etl",
  "terminology": { "group": "Workspace", "job": "Mapping", "task": "Step" },
  "credentials_schema": {},
  "icon_url": "https://example.com/vendor-icon.svg",
  "run_status_mapping": { "Succeeded": "success", "Failed": "failed" },
  "task_run_status_mapping": { "Done": "success", "Error": "error" }
}
```

The `terminology` field maps Monte Carlo's generic concepts to the terms your orchestrator uses. `job` and `task` are always expected; **`group` is optional** and many connectors omit it (the `powerbi_dataflow` and most single-environment tools have no group). Only include `group` when the vendor can host the same job in multiple named environments (e.g. Dev and Prod) that a run needs to be attributed to — see the [`group` on a run](#dict-schema-reference) note above. The optional `credentials_schema` field enables server-side credential validation — see [step 5b](#5b-add-a-credentials-schema-optional) for details.

`icon_url` is optional — a publicly reachable image URL (SVG/PNG) used as the integration's icon in the Monte Carlo UI. The scaffold script prompts for it; it can also be added to `manifest.json` later (rebuild and redeploy the agent image for the change to take effect).

> By providing an image URL, you confirm you have the right to use and display this image in connection with Monte Carlo's services.

`run_status_mapping` is **required**. It maps vendor-native run status strings to Monte Carlo canonical statuses (e.g. `success`, `failed`, `in_progress`, `queued`). Keys are vendor-native status strings (case-insensitive matching at runtime). Values must be members of `ETL_RUN_STATUS_VALUES` from pycarlo. The scaffold stubs an empty `run_status_mapping` — populate it as you discover the vendor's status vocabulary during implementation. The test framework validates the mapping values and fails if any vendor statuses returned during testing are not covered by the mapping. `task_run_status_mapping` is optional — when absent, task runs use `run_status_mapping` as a fallback.

### ETL test commands

```bash
# Connection test
CONNECTOR=<name> docker compose run --rm test -m etl_connection

# Metadata test — validates fetch_metadata returns well-formed dicts
CONNECTOR=<name> docker compose run --rm test -m etl_metadata

# Run details test — validates fetch_run_details returns well-formed dicts
CONNECTOR=<name> docker compose run --rm test -m etl_run_details

# Mapping inspection — auto-selects the job with the most recent run and prints
# how its asset + runs map into Monte Carlo's model (post-implementation gate,
# not a pytest run).
CONNECTOR=<name> docker compose run --rm --entrypoint python test \
  scripts/validate_etl_connector.py
```

Each test group also runs **capability tests** that check for optional features (groups, tasks, lineage, schedule, error details, etc.). Features that aren't present in the returned data show as `xfail` rather than failures. After the tests finish, a summary table prints which features your connector implements:

```
=================== ETL Capability Summary -- coalesce ====================

  Metadata Features:
    Group (workspace/project) ............. YES
    Tasks (sub-job breakdown) ............. YES
    Inputs (static lineage) ...............  -
    ...

  8/17 optional features implemented
===========================================================================
```

### Webhook-Triggered Run Collection

By default, Monte Carlo polls your ETL connector every 60 minutes, calling `fetch_run_details` in **polling mode** (with `window_start`/`window_end` bounding a ~60-minute window) to collect all recent runs. This catches failures within that window, but it means a failed run could take up to an hour to appear in Monte Carlo.

For faster failure detection, you can configure your ETL tool to POST to a webhook that triggers an immediate run collection. When you register the connection in Monte Carlo, you receive:

- **Webhook URL**
- **Token ID** and **Token Key** (for authentication)

When Monte Carlo receives a webhook event, it triggers a run collection job on your connector. You can optionally include query parameters to filter which runs are collected — otherwise, all recent runs are collected (the same as a normal polling cycle, just triggered immediately).

**When to use it:** If your ETL tool supports failure callbacks or event notifications (e.g. posting to a URL when a pipeline fails), point it at the webhook URL. Failed runs will surface in Monte Carlo immediately instead of waiting for the next polling cycle.

**Optional query parameters:** The webhook URL accepts optional query parameters to scope the collection:

- `?job_run_id=<run_id>` — collect a specific run
- `?job_source_id=<job_id>` — collect recent runs for a specific job

When these are included, your connector's `fetch_run_details` is called with `run_ids` populated (webhook mode). When omitted, it runs in the normal polling mode. This is the same two-mode design built into the connector contract.

The webhook ignores any request body — all parameters are passed as query strings.

See the [Monte Carlo documentation](https://docs.getmontecarlo.com/docs/custom-connectors) for full webhook setup details.

## BI Connector Quick Start

BI connectors monitor BI tools (Looker, Domo, Oracle Analytics Server, etc.) by returning structured asset metadata. They are the simplest connector kind: a single Python method returns plain dicts describing the BI assets, and the agent framework pushes them to Monte Carlo. There are no runs, no webhooks, and no SQL templates.

1. **Create:** Scaffold your own connector with `/create-connector <name> --bi`, or run:

   ```bash
   python scripts/create_connector.py <name> --bi
   ```

2. **Implement:** Edit `bi_connectors/<name>/connector.py` — implement `fetch_metadata()`.

3. **Add credentials:** Fill in `bi_connectors/<name>/credentials.json` with your vendor API credentials only.

4. **Test:**

   ```bash
   CONNECTOR=<name> docker compose run --rm test -m bi_connection
   CONNECTOR=<name> docker compose run --rm test -m bi_metadata
   ```

5. **Preview** the actual output before deploying — `bi_metadata` checks the dicts' *shape*, not their *content*. Preview runs `fetch_metadata` and prints exactly what will be collected as a table (one row per asset: `TYPE`, `NAME`, `READS` table inputs, `UPSTREAM` BI assets by name) plus a field-coverage line:

   ```bash
   CONNECTOR=<name> python scripts/preview.py                  # table + coverage
   CONNECTOR=<name> python scripts/preview.py --raw            # full dicts as JSON
   CONNECTOR=<name> python scripts/preview.py --limit 5        # cheap spot-check
   ```

   (Or via Docker: `CONNECTOR=<name> docker compose run --rm preview`.)

   Sanity-check that `asset_type` labels, table FQNs (clean `database.schema.table`, no SQL quoting), and lineage edges read correctly — fix and re-run before building the image.

6. **Build:**

   ```bash
   python scripts/generate_agent_image.py <name>
   ```

7. **Deploy, register, and connect:**

   Push the image to your container registry and follow the Monte Carlo documentation to deploy the agent, register it, and add the connection:

   **[Custom Connectors — Deploy the Agent](https://docs.getmontecarlo.com/docs/custom-connectors#4-deploy-the-agent)**

### Connector contract

The scaffolded `connector.py` is a standalone class — implement its stubs in place:

```python
class Connector:
    def setup_connection(self): ...          # required — initialize API client using self.credentials
    def close_connection(self): ...          # required — clean up sessions
    def fetch_metadata(self, limit, offset) -> list[dict]: ...   # required — the only fetch method
```

All three methods are required: the agent calls `setup_connection` when it opens the connector and
`close_connection` when it is done. Without `setup_connection` the connector fails on the agent with
`'Connector' object has no attribute 'setup_connection'`; without `close_connection` the agent logs an
error each time it closes the connector. If your vendor needs no client or cleanup, keep them as
no-ops (`pass`), as the scaffold has them.

Connector code must not import `bi_connectors._base` — only the connector's own directory is baked
into the agent image, so a `_base` import fails at runtime with `No module named 'bi_connectors'`.
The base module is authoring-time only (template + test validators).

The agent sets `self.credentials` (a dict from `credentials.json`'s `connect_args`) before calling any methods. `fetch_metadata(limit, offset)` returns dicts describing the BI assets; `limit`/`offset` paginate. **There is no `fetch_run_details` and no webhook** — BI assets have no run/execution pipeline.

### Dict schema reference

Connectors return plain dicts matching the models in [`pycarlo.features.ingestion.bi`](https://github.com/monte-carlo-data/python-sdk/blob/main/pycarlo/features/ingestion/bi/models.py) (requires pycarlo >= 0.15.240) — these are the canonical schema reference. The test validators check returned dicts against this schema; connector code never imports the models directly.

| Schema | Required keys | Purpose |
| --- | --- | --- |
| `BiAsset` | `asset_source_id`, `name`, `asset_type` | BI asset metadata (dashboard/analysis/card/workbook) |

Optional keys: `description`, `asset_url`, `folder`, `view_count`, `is_certified`, `certification_note`, `is_archived`, plus:

| Structure | Keys | Purpose |
| --- | --- | --- |
| owner | `email`, `name`, `source_id` (all optional) | Asset owner |
| bi_asset_ref | `asset_source_id` (req), `relationship_type` (`CONTAINED_IN`/`DERIVES_FROM`/`REFERENCES`) | BI→BI lineage via `upstream_assets`/`downstream_assets` |
| asset_ref | `asset_type`, `role` (`INPUT`), `fully_qualified_name`/`mcon` | Warehouse-table lineage via `inputs` |
| tag | `key`, `value` | `BiAsset` properties |

- **`asset_source_id` is the identity seed** — it must be vendor-stable across renames/moves, or Monte Carlo treats the asset as new.
- **`container_source_id` is unsupported in v1** — never set it on a BI→BI ref (it's dropped server-side).
- Omit `None` values and empty lists — the agent expects sparse dicts.

### Manifest format

```json
{
  "connection_type": "custom-bi-connector-{7hex}",
  "connection_name": "looker",
  "asset_class": "bi",
  "credentials_schema": {},
  "icon_url": "https://example.com/vendor-icon.svg"
}
```

There is no `terminology` block (unlike ETL) — the asset kind is per-asset display data on each returned dict's `asset_type`, not a connector-level noun. `credentials_schema` and `icon_url` behave exactly as for DW/ETL connectors (see [step 5b](#5b-add-a-credentials-schema-optional)).

### Lineage

- **BI→BI** (dashboard contains analysis, card derives from dataset) uses `upstream_assets`/`downstream_assets` bi_asset_ref dicts.
- **Table lineage** (a dashboard reads warehouse tables) uses `inputs` asset-ref dicts — same shared `asset_ref` shape as ETL, with `role: "INPUT"`.
- If the BI tool queries the warehouse directly and the API can't tell you which tables an asset reads, use **SQL query tagging** instead (see [Alternative: lineage via SQL query tagging](#alternative-lineage-via-sql-query-tagging)) — tag the BI-generated SQL with the asset's `asset_source_id`.

## Requirements

- [Docker](https://docs.docker.com/get-docker/)

## Project Structure

```
custom-connector-setup/
  connectors/
    _base/                                # Provided — do not edit
      connector.py                        # Canonical template with all base classes
      __init__.py                         # Exports the base classes
    <your-database>/                      # Created by you (one directory per connector)
      connector.py                        # Your implementation (fill in stubs)
      credentials.json                    # Database credentials (gitignored)
      manifest.json                       # connection_type, connection_name, asset_class, credentials_schema
      requirements.txt                    # Database driver deps
      Dockerfile.extra                    # System dependency instructions (optional)
  etl_connectors/
    _base/                                # Provided — do not edit
      connector.py                        # Connector template (copied into new connectors)
      validators.py                       # Cross-field validation for returned dicts
    <your-etl-tool>/                      # Created by you
      connector.py                        # Your implementation
      credentials.json                    # Vendor API credentials (gitignored)
      manifest.json                       # connection_type, name, terminology, credentials_schema
      requirements.txt                    # Vendor client library deps
      Dockerfile.extra                    # System dependencies (optional)
  bi_connectors/
    _base/                                # Provided — do not edit
      connector.py                        # Connector template (copied into new connectors)
      validators.py                       # Cross-field validation for returned dicts
    <your-bi-tool>/                       # Created by you
      connector.py                        # Your implementation (implements the base contract standalone)
      credentials.json                    # Vendor API credentials (gitignored)
      manifest.json                       # connection_type, connection_name, asset_class "bi", credentials_schema
      requirements.txt                    # Vendor client library deps
      Dockerfile.extra                    # System dependencies (optional)
  output/                                 # Auto-generated by --export (gitignored)
    <your-database>/
      manifest.json                       # Test results and supported features
      templates/                          # Passing .j2 templates
  ci/slim_base/                           # CI: sample connectors built on a slim agent image (run.sh)
  ci/check_generate_agent_image.py        # CI: unit tests for the generated Dockerfile (stdlib only)
  scripts/                                # Provided
    create_connector.py                   # Scaffolding helper (stdlib only)
    generate_agent_image.py               # Builds deployable custom agent Docker image
    generate_test_dockerfile.py           # Regenerates root Dockerfile from Dockerfile.extra files
  tests/                                  # Provided — do not edit
    conftest.py                           # Test fixtures (TestConnector, Templates, QueryTestHelper)
    capabilities_plugin.py                # Pytest plugin — generates manifest.json
    test_connection.py                    # Connection tests
    test_metadata_collection.py           # Metadata discovery tests
    test_custom_monitors.py               # Custom SQL monitor tests
    test_ql_prerequisites.py              # Prerequisite templates for metric monitors
    test_ql_metrics.py                    # Metric-specific templates (AVG, STDDEV, LENGTH, regexp, etc.)
    test_functional_validation.py         # Functional validation tests (real-time metadata accuracy)
  tests/etl/                              # ETL connector tests
    conftest.py                           # ETL-specific fixtures
    test_etl_connection.py                # ETL connection test
    test_etl_metadata.py                  # ETL metadata test
    test_etl_run_details.py               # ETL run details test
    test_etl_capabilities.py              # Per-feature capability tests (xfail when absent)
  tests/bi/                               # BI connector tests
    conftest.py                           # BI-specific fixtures
    test_bi_connection.py                 # BI connection test
    test_bi_metadata.py                   # BI metadata test
    test_bi_validators.py                 # Validator unit tests (no vendor needed)
  .claude/
    skills/                               # Claude Code automation skills
      create-connector/SKILL.md           # DW + ETL + BI scaffolding
      setup-connection/SKILL.md           # DW driver + connection
      implement-connector/SKILL.md        # DW template implementation
      implement-etl-connector/SKILL.md    # ETL API implementation
      implement-bi-connector/SKILL.md     # BI API implementation
      build-agent-image/SKILL.md          # DW + ETL + BI Docker image
  AGENTS.md                               # Instructions for AI coding agents
  pytest.toml                             # Pytest configuration and markers
  requirements.txt                        # Shared Python dependencies
  Dockerfile                              # Test runner image
  docker-compose.yml                      # Docker Compose configuration
```

## How Templates Work

All customer-provided SQL is expressed as Jinja templates running in a sandboxed environment (`jinja2.sandbox.ImmutableSandboxedEnvironment`). No raw Python code is ingested by the backend — connection and execution logic stays in your deployment only.

Templates produce SQL fragments and come in three flavors:

### Placeholder templates (most common)

These receive **no Jinja variables**. They output Python format-string placeholders like `{x}` that the backend substitutes later via `.format(x=field_name)`. Because they pass through Jinja untouched (single braces aren't Jinja syntax), the rendered template is the format string itself.

```python
def get_avg_function_template(self) -> str:
    return "AVG({x})"                     # {x} is a literal — NOT a Jinja variable

def get_is_gt_expression_template(self) -> str:
    return "{x} > {y}"                    # two placeholders
```

### Parameterized templates

These receive **named Jinja variables** (`{{ var }}`) that the backend passes as keyword arguments at render time. Use these when the template needs actual values to produce correct SQL.

```python
def get_casting_to_numeric_expression_template(self) -> str:
    return "CAST({{ expression }} AS NUMERIC)"

def add_from_clause_template(self) -> str:
    return "{{ select_clause }} FROM {{ from_expression }}"
```

Some templates are **hybrid** — they combine `{x}` placeholders with Jinja variables:

```python
def get_in_past_days_expression_template(self) -> str:
    return "{x} >= CURRENT_DATE - INTERVAL '{{ days }} days'"
```

### Static templates

No variables at all — the rendered output is always the same string.

```python
def current_timestamp_func_template(self) -> str:
    return "CURRENT_TIMESTAMP()"
```

Boolean capability flags are also templates that render to `"true"` or `"false"`:

```python
def supports_literal_select_template(self) -> str:
    return "true"  # SELECT 1 works without FROM
```

Each method's docstring documents which pattern it uses and what variables it expects. Read the docstring before implementing.

## How Tests Work

Tests use the `ql` fixture (a `QueryTestHelper` instance) that bridges your connector and templates:

```python
@pytest.mark.template(func="get_avg_function_template")
def test_avg(ql):
    data = [{"val": 10}, {"val": 20}, {"val": 30}]
    # Placeholder templates: render first, then .format() to substitute {x}
    avg_expr = ql.render(ql.templates.get_avg_function_template).format(x="val")
    result = ql.select_from_data_source(data, avg_expr)
    assert float(result) == pytest.approx(20.0)

@pytest.mark.template(func="get_casting_to_numeric_expression_template")
def test_cast_numeric(ql):
    data = [{"val": "42"}]
    # Parameterized templates: pass Jinja variables as keyword arguments
    cast_expr = ql.render(ql.templates.get_casting_to_numeric_expression_template, expression="val")
    result = ql.select_from_data_source(data, cast_expr)
    assert float(result) == pytest.approx(42.0)
```

The helper builds CTEs from Python dicts, renders templates, executes queries against your real database, and validates results.

## Functional Validation Tests

The standard tests verify that your metadata templates return correct data types, but they don't verify that the data is **real-time**. Functional validation tests catch stale sources (e.g. statistics tables that only update when stats are collected) by making actual database changes and verifying your metadata queries detect them.

### How it works

The tests create a test table, run metadata collection, mutate the table (insert rows, add columns), run collection again, and assert the changes are detected.

### Implementing `FunctionalTestOperations`

Add a `FunctionalTestOperations` class to your `connector.py`. All you need is a table identifier and Jinja templates for basic DDL/DML operations:

```python
class FunctionalTestOperations:
    def get_test_table_identifier(self) -> tuple:
        return ("my_database", "my_schema", "pandora_functional_test")

    def create_test_table_template(self) -> str:
        return "CREATE TABLE {{ schema }}.{{ table }} (id SERIAL PRIMARY KEY, value TEXT)"

    def insert_rows_template(self) -> str:
        return "INSERT INTO {{ schema }}.{{ table }} (value) SELECT 'row_' || g FROM generate_series(1, {{ num_rows }}) g"

    def add_column_template(self) -> str:
        return "ALTER TABLE {{ schema }}.{{ table }} ADD COLUMN {{ column_name }} {{ column_type }}"

    def drop_column_template(self) -> str:
        return "ALTER TABLE {{ schema }}.{{ table }} DROP COLUMN {{ column_name }}"

    def drop_test_table_template(self) -> str:
        return "DROP TABLE IF EXISTS {{ schema }}.{{ table }}"

    def create_lineage_query_template(self) -> str:
        return "SELECT * FROM {{ schema }}.{{ table }} WHERE 1=0"
```

`get_test_table_identifier()` returns `(database, schema, table)` — the single source of truth for the test table identity. The framework injects these as `{{ database }}`, `{{ schema }}`, and `{{ table }}` into every template, so the table name in the SQL always matches what the tests look for in metadata results.

### What the tests verify

| Test                                   | What it validates                              |
| -------------------------------------- | ---------------------------------------------- |
| `test_table_discovery_after_create`    | New table appears in metadata                  |
| `test_table_discovery_after_drop`      | Dropped table disappears from metadata         |
| `test_volume_change_after_insert`      | `row_count` increases after insert             |
| `test_byte_count_change_after_insert`  | `byte_count` increases after insert            |
| `test_freshness_change_after_insert`   | `last_update_time` advances after insert       |
| `test_schema_change_after_add_column`  | New column appears in column metadata          |
| `test_schema_change_after_drop_column` | Dropped column disappears from column metadata |
| `test_query_log_capture`               | Executed query appears in query logs           |

Tests auto-skip when stubs are not implemented or when the relevant feature (row_count, freshness, columns, query logs) is not supported by your connector.

### Running functional tests

```bash
CONNECTOR=<name> docker compose run --rm test -m functional
```

## Advanced Usage

### Build on a slim agent base image

The published `montecarlodata/agent:<version>-generic` image is the Generic agent with the drivers of every integration Monte Carlo supports. A slim Generic agent image ships only the integrations you select and the cloud SDKs of the one cloud it runs on. It is smaller, has fewer packages for your scanners to report, and leaves fewer agent pins for a connector's requirements to conflict with. You build it yourself; Monte Carlo does not publish slim images. Every slim image still serves custom connectors.

You build the slim Generic agent image first, then build the custom connector image on top of it with `--base-image`. The generator cannot slim the published image: packages removed in a later layer stay in the image.

1. Build the slim Generic agent image with the Generic agent repository's script, from a checkout of the release you deploy. The integration names, the `--cloud` values and how to find a release's build number are in [Building a slim Generic agent image](https://github.com/monte-carlo-data/hermes-agent/blob/main/docs/slim-generic-agent.md):

   ```bash
   git clone --depth 1 --branch v<version> https://github.com/monte-carlo-data/hermes-agent.git ../hermes-agent
   ../hermes-agent/scripts/build_slim_generic.sh --integrations snowflake,postgres --cloud aws \
     --build-number <build_number> --tag slim-agent:<version>
   ```

   Run it from this repository's root; the clone goes next to it, not inside it. `<version>` is the Generic agent release without the `v` (the version in the published `montecarlodata/agent:<version>-generic` tag, `0.6.7` or later), and `<build_number>` is that release's build number. The script refuses to build without the build number, and the image must report the right one: with a wrong one, Monte Carlo treats the agent as a different release.

2. Build the custom connector image on it. `--base-image` uses the local image as is, without pulling from a registry, and `--version` is not used for the base. Name the output with `--tag`, since the default is `custom-agent:latest-generic`:

   ```bash
   python scripts/generate_agent_image.py my_connector \
     --base-image slim-agent:<version> --tag custom-agent:<version>-slim
   ```

   The [build checks](#11-build-a-deployable-agent-image) matter most here. A connector that relied on a driver the full image ships fails the import check: add that package to the connector's `requirements.txt`, or select the integration that provides it. A version conflict with an agent package goes away if you leave out the integration that ships it.

3. Push the image to your registry and deploy it as you would the published Generic agent (see [step 12](#12-deploy-register-and-connect)). The slim image's limits carry over: it refuses connections of integrations it was built without, and credentials or storage of another cloud. To add an integration or move to a new release, rebuild both images.

`--base-image` accepts any image built from the Generic agent: the published image, a slim Generic agent image, or a local build (see [Testing with a local agent build](#testing-with-a-local-agent-build)). The generated Dockerfile checks that the base has the agent's virtualenv at `$APP_HOME/$VENV_DIR` and fails with `Base image has no agent virtualenv` otherwise; it installs the connectors' packages into that virtualenv and switches back to the agent's user, `mcdagent`. An image built from the agent library's `generic` target (apollo-agent, used by CI below and by earlier versions of this README) passes that check but is not the Generic agent: use it to build and check connector images, not to deploy. Rebuild such a base with the Generic agent's script (step 1) before you deploy.

CI runs the connector side of this flow on every change. It builds a two-integration slim agent image (`snowflake,postgres`) from the agent library repository ([apollo-agent](https://github.com/monte-carlo-data/apollo-agent)), whose `generic` target has the same virtualenv layout and user, and then the sample connectors in `ci/slim_base/`: one must build and run through the agent's BI client, and two must fail, one on a missing module and one on a version conflict with an agent package. To run it locally against a slim image that includes `snowflake` and not `databricks`, such as the one in step 1:

```bash
ci/slim_base/run.sh slim-agent:<version>
```

### Testing with a local agent build

By default, `generate_agent_image.py` pulls the public `montecarlodata/agent:<version>-generic` image from DockerHub as the base. That image is built from the Generic agent repository, [hermes-agent](https://github.com/monte-carlo-data/hermes-agent). To test against a local or unreleased version of it, build it locally and use `--base-image` to point at it:

```bash
# Clone and build the Generic agent locally (every integration, like the published image)
git clone https://github.com/monte-carlo-data/hermes-agent.git ../hermes-agent
docker build --platform linux/amd64 --target hermes-generic -t local-agent ../hermes-agent

# Use the local build as the base for your custom image
python scripts/generate_agent_image.py --base-image local-agent --tag custom-agent:local
```

A local build reports version `local`, build `0`: use it to build and check connector images, not to deploy. This is useful for debugging agent-side behavior or verifying your connector works with in-development agent changes before they're published.
