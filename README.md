# 2Container4Pi

Pi in Docker with persistent storage, selected host folders, web search, a headless browser, subagents and development skills.

## Start

Install and start Docker with Compose. In the project folder, create `.env` if it does not exist:

```bash
cp -n .env.example .env
```

Edit these values in `.env` to point to existing absolute host folders:

| Variable | Container path | Access |
|---|---|---|
| `HOST_PROJECTS` | `/workspace/projects` | Read, write, delete |
| `HOST_EXCHANGE` | `/workspace/exchange` | Read, write, delete |
| `HOST_READONLY` | `/workspace/readonly` | Read-only |

Then validate, build and start:

```bash
docker compose config --quiet
docker compose build --pull
docker compose run --rm pi
```

On Windows, use WSL or equivalent PowerShell commands. Keep read-only folders outside writable mounts. On Linux, the container user has UID/GID `1000`.

Select a project or `0` for the workspace. Authenticate with `/login`, where supported, or set an API key in `.env`. Keep `.env` and credentials private.

| Command | Action |
|---|---|
| `docker compose run --rm pi` | Open project menu |
| `docker compose run --rm pi bash` | Open a shell |
| `docker compose run --rm pi pi --version` | Show Pi version |
| `docker compose run --rm --workdir /workspace/projects/MyProject pi` | Start in a project |

In the menu, `m` updates model catalogs, `e` updates installed Pi packages, and `q` quits. Explicit commands, custom working directories and non-interactive input skip the menu.

## How to update

- To update Pi, change `PI_VERSION` in `.env`, then rebuild and start:

  ```bash
  docker compose build --pull
  docker compose run --rm pi
  ```

  Rebuild after changing other image versions or bundled files too. Add `--no-cache` to the build to refresh OS packages and floating versions.
- Normal starts initialize only an empty agent volume; existing volumes are left untouched. To apply bundled updates to an existing volume, review the switches below, back up custom edits, then run:

  ```bash
  docker compose run --rm -e PI_FORCE_INIT=true pi
  ```

  Alternatively, set `PI_FORCE_INIT=true` in `.env` before starting. Set it back to `false` afterward, or initialization will run on every start.
- Set the switches in `.env` **before** initialization. All default to `true`; to update only selected items, leave those `true` and set the others to `false`. A `false` switch skips installation and overwrites, including on a fresh volume; it does not remove or disable existing content.

| Switch | When `true` during initialization |
|---|---|
| `PI_INSTALL_DEFAULT_PACKAGES` | Install or update every package in `packages.txt`; pinned versions stay pinned, floating versions refresh |
| `PI_INSTALL_CUSTOM_EXTENSIONS` | Copy `custom-extensions/` into Pi's `extensions/` |
| `PI_INSTALL_CUSTOM_SKILLS` | Copy `custom-skills/` into Pi's `skills/` |
| `PI_INSTALL_GLOBAL_AGENTS` | Copy `defaults/AGENTS.md` to Pi's global instructions; project instructions are unaffected |
| `PI_INSTALL_DEFAULT_MCP` | Copy `defaults/mcp.json` |
| `PI_INSTALL_DEFAULT_MODELS` | Copy `defaults/models.json` |
| `PI_INSTALL_DEFAULT_SETTINGS` | Copy `defaults/settings.json` before package installation |

Enabled copies overwrite matching files, including whole JSON files, rather than merging them. Other files, symlinks and file/directory conflicts are preserved. Removed source files are not deleted from the volume; missing copies return on the next enabled initialization. Package installation can still modify `settings.json` when its copy switch is off. Package failures warn and continue; rerun initialization to retry.

Never use `docker compose down -v` for upgrades: it removes the persistent volumes. A Node.js major upgrade may require reinstalling persistent native dependencies.

## Persistence and access

| Volume | Container path | Contents |
|---|---|---|
| `pi-agent-data` | `/home/pi/.pi/agent` | Settings, credentials, sessions, packages, extensions, skills, MCP |
| `pi-tools` | `/home/pi/tools` | Tools, dependencies, browser profiles |

- Volume names are shared across checkouts on the same Docker daemon; do not run instances in parallel.
- Writable mounts allow changes and deletion on the host. The agent and installed packages can access those mounts, credentials and the network; use trusted packages and projects.
- Host MCP servers may be reachable through `host.docker.internal`; Playwright and Chromium run inside the container.
- Root `AGENTS.md` governs this repository; `defaults/AGENTS.md` provides the container's global Pi instructions.

## Review and tests

| Check | Result |
|---|---|
| Unit tests | 53 passed |
| Compose configuration | Validated |
| Forced initialization | A failed forced update on a marked volume is not retried automatically; inspect the error and rerun explicitly. |
| Partial updates | Initialization is not transactional; a later error may leave earlier files updated. |
| Coverage | Static review only; no penetration test, Docker integration test or dependency vulnerability audit. |

Run unit tests with Node.js, Bash and Python 3:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Tests mock Pi and do not require Docker or API calls.
