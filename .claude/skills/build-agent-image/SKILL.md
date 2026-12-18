---
name: build-agent-image
description: Export capabilities and build a custom agent Docker image for one or more connectors
argument-hint: <connector-name> [<connector-name>...] [--mode MODE]
disable-model-invocation: false
---

# Build Agent Image: Export and Build Docker Image

## Arguments

`$ARGUMENTS` contains:
- One or more connector names (required): e.g., `postgres`, `coalesce`, `postgres coalesce`
- `--mode MODE` (optional): `full`, `hybrid`, or `auto`. Default: `auto` (DW only; ignored for ETL and BI)

Parse any flags from `$ARGUMENTS`. Anything not prefixed with `--` is a connector name.

**If no connector name is provided:** List the available connectors under `connectors/`,
`etl_connectors/`, and `bi_connectors/` (excluding `_base`) and ask the user which one(s) to
build. Do not proceed until they respond.

## Step 1: Detect connector types and verify files

For each connector name, **auto-detect** whether it is a DW, ETL, or BI connector by checking
which directory it exists in:
- `connectors/<name>/` → DW connector
- `etl_connectors/<name>/` → ETL connector
- `bi_connectors/<name>/` → BI connector

**If found in none of these directories:** Stop and tell the user the connector was not found.
Suggest running `/create-connector <name>` (DW), `/create-connector <name> --etl` (ETL), or
`/create-connector <name> --bi` (BI).

**If found in multiple directories:** Ask the user which one they mean and wait for a response.

**For each DW connector**, check that these files exist:
- `connectors/<name>/connector.py`
- `connectors/<name>/manifest.json`
- `connectors/<name>/requirements.txt`

If any are missing, stop and tell the user to run `/create-connector <name>` first.

Note: If `connectors/<name>/Dockerfile.extra` exists with system dependency instructions, those are automatically included in the agent image build — no extra steps needed.

**For each ETL connector**, check that these files exist:
- `etl_connectors/<name>/connector.py`
- `etl_connectors/<name>/manifest.json`

If any are missing, stop and tell the user to run `/create-connector <name> --etl` first.

ETL connectors do not require an export step — the `manifest.json` in `etl_connectors/<name>/` is the single source of truth (status mappings are authored there directly). Skip Steps 2–4 and go directly to Step 5.

**For each BI connector**, check that these files exist:
- `bi_connectors/<name>/connector.py`
- `bi_connectors/<name>/manifest.json`

If any are missing, stop and tell the user to run `/create-connector <name> --bi` first.

BI connectors, like ETL connectors, do not require an export step — the `manifest.json` in `bi_connectors/<name>/` is the single source of truth. Skip Steps 2–4 and go directly to Step 5.

## Step 2: Check for existing export

Check if `output/<name>/manifest.json` already exists:

```bash
ls output/<name>/manifest.json 2>/dev/null
```

**If it exists:** Ask the user whether to re-export or use the existing export. If they want to re-export, continue to Step 3. If they want to use existing, skip to Step 4.

**If it doesn't exist:** Continue to Step 3.

## Step 3: Export capabilities

Run the full test suite with `--export`:

```bash
CONNECTOR=<name> docker compose run --rm test --export
```

This generates `output/<name>/manifest.json` and `output/<name>/templates/`. If tests fail, report the failures and stop — the connector needs fixing before an image can be built.

## Step 4: Choose connectors to include in the image

The agent image can bundle **multiple connectors**. Before building, check if
there are other connectors in the repo that already have exports.

**Scan for other exported connectors:**

```bash
ls -d output/*/manifest.json 2>/dev/null
```

Any directory under `output/` with a `manifest.json` is a connector that has been
previously exported and can be included.

**If other exported connectors exist besides the one from `$ARGUMENTS`:**

Present the user with the full list and ask which ones to include. Format the
prompt like this:

> The following connectors have been exported and can be included in the agent image:
>
> 1. **`oracle_db_11`** ← the connector you just built
> 2. **`cockroachdb`** — previously exported
> 3. **`microsoft_fabric`** — previously exported
>
> Which connectors should be included? Options:
> - **all** — include everything (default)
> - **only `oracle_db_11`** — just the one you're working on
> - Or list specific names, e.g. `oracle_db_11, cockroachdb`

Wait for the user to respond before proceeding.

**If no other exported connectors exist:** Skip this step — the image will contain
only the connector from `$ARGUMENTS`.

## Step 5: Choose the base image

By default the image is built on the published `montecarlodata/agent:latest-generic`, which ships
every integration's drivers. Ask the user whether to build on a **slim agent base image** instead:
one with only the integrations they select, built locally first. Explain the trade-off in one
line: smaller image and fewer scanner findings, but every package the connector imports must be in
its own `requirements.txt` or in a selected integration.

- **Published image (default):** go to Step 6 without `--base-image`.
- **An existing local slim image:** ask for its tag and how it was built, and pass it as
  `--base-image <tag>` in Step 6. Only an image from the Generic agent's
  `scripts/build_slim_generic.sh` (hermes-agent) is deployable. One built from apollo-agent's
  `generic` target (earlier versions of this repository's instructions) is for build verification
  only: say so, and offer to build a slim Generic agent image instead.
- **Build a slim image now:** ask which integrations they need, which cloud the agent runs on
  (`aws`, `gcp`, `azure` or `none`) and which Generic agent release they deploy (`0.6.7` or later).
  The integration names, clouds and how to find the release's build number are in the Generic
  agent repository's `docs/slim-generic-agent.md`
  (https://github.com/monte-carlo-data/hermes-agent/blob/main/docs/slim-generic-agent.md). The
  build needs the release's build number: ask the user for it, or follow that document to read it
  from the published image. Pick the built-in integrations this agent also serves. Then clone the
  release tag, not the default branch, into a fresh directory and run the repository's script:

  ```bash
  HERMES_DIR="$(mktemp -d)/hermes-agent"
  git clone --depth 1 --branch v<version> \
    https://github.com/monte-carlo-data/hermes-agent.git "$HERMES_DIR"
  "$HERMES_DIR/scripts/build_slim_generic.sh" --integrations <comma-separated names> \
    --cloud <aws|gcp|azure|none> --build-number <build_number> --tag slim-agent:<version>
  ```

  and pass `--base-image slim-agent:<version>` in Step 6.

An image built on a slim Generic agent image (from `build_slim_generic.sh`) is deployable like one
built on the published image.
Tell the user it serves only the integrations and the cloud the slim image was built with, and that
adding an integration or upgrading means rebuilding both images. See README "Build on a slim agent
base image".


## Step 6: Build the Docker image

Build the command from the detected types (Step 1), the user's selection in Step 4 and the base
image from Step 5.

All connector names (DW, ETL, and BI) are passed as positional arguments. The script auto-detects each connector's type from its directory.

```bash
echo y | python scripts/generate_agent_image.py \
  <name1> <name2> <name3> \
  --mode <mode> \
  [--base-image <slim image tag> --tag <output tag>]
```

Where:
- All connector names are positional arguments (DW, ETL, and BI mixed freely)
- `<mode>` is from arguments or defaults to `auto` (applies to DW connectors only)
- Omit names to auto-discover all connectors
- `--base-image` only when the user chose a slim base in Step 5; then also pass `--tag`
  (e.g. `custom-agent:<version>-slim`), since the default tag is `custom-agent:latest-generic`

The generated Dockerfile installs each connector's requirements into the agent's virtualenv,
constrained to the versions already in that virtualenv (the agent's, and those earlier connectors
installed), then runs `pip check` and imports each
`connector.py` with the agent's interpreter. Any of these failing fails the build (see Step 7).
Add a relaxing flag only if the user asks after the matching failure, and only that one:
`--allow-version-changes` (a constraint conflict they have tested with the agent),
`--skip-pip-check` (the base image itself fails `pip check`), `--skip-import-check`
(connector top-level code that needs the deploy-time environment).

## Step 7: Report results

**If the build succeeds**, report:
- The image tag (e.g., `custom-agent:latest-generic`)
- Which connectors are included in the image (DW and/or ETL and/or BI) and their modes
- Verification commands:
  - DW: `docker run --rm --entrypoint ls <tag> /opt/custom-connectors/`
  - ETL: `docker run --rm --entrypoint ls <tag> /opt/custom-etl-connectors/`
  - BI: `docker run --rm --entrypoint ls <tag> /opt/custom-bi-connectors/`
- **If the base was a slim agent image (Step 5):** remind the user that the image serves only the
  integrations and cloud of that slim image. If the slim image was built from apollo-agent's
  `generic` target, say the image is for build verification only, do not deploy it, and skip the
  push instructions below.
- Push instructions:
  ```
  docker tag <tag> <your-registry>/<tag>
  docker push <your-registry>/<tag>
  ```
- Remind the user that their credential files (`connectors/<name>/credentials.json`, `etl_connectors/<name>/credentials.json`, or `bi_connectors/<name>/credentials.json`) are already in the format needed for self-hosted credentials — just swap in production values: https://docs.getmontecarlo.com/docs/self-hosted-credentials

**If the build fails**, read the Docker build output and diagnose:
- Missing base image: user may need to `docker pull` the agent base image
- pip install failure: check `requirements.txt` for correct package names
- Install failure with `The user requested (constraint) <package>==<version>`: the connector
  requires a different version of a package already in the agent virtualenv (shipped by the agent
  or installed by an earlier connector). Align the connector's `requirements.txt` with that
  version; if the agent ships the package, leaving out the integration that ships it (slim base)
  also works.
- `pip check` failure (`<agent package> has requirement X, but you have X <version>`): usually the
  connector pins a version that conflicts with the agent. Loosen or align the pin in the
  connector's `requirements.txt`; on a slim base, leaving out the integration that owns the pin
  also works. If the lines name only agent packages: with `--allow-version-changes`, a connector
  install may have changed an agent package (align that connector's `requirements.txt` with the
  version the agent needs); without it, or if no connector did, the base image itself is broken
  (`--skip-pip-check`).
- Import check failure (`<path>/connector.py does not import with the agent interpreter`, after a
  `ModuleNotFoundError`): the connector imports a package that is neither in its
  `requirements.txt` nor in the base image. Usual cause on a slim base: the connector relied on a
  driver the full image ships (or `pycarlo`). Add the package to the connector's `requirements.txt`.
  The check runs the module's top-level code at build time, without the runtime environment: an
  error other than `ModuleNotFoundError` (e.g. `KeyError` reading an env var at import) means the
  connector does work at import time; move it into a method.
- "Base image has no agent virtualenv": `--base-image` points at an image that is not a
  Monte Carlo agent image, a slim Generic agent image built with hermes-agent's
  `scripts/build_slim_generic.sh`, or one built from either.
- Missing artifacts: re-run the export step
