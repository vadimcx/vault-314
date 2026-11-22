# 2Container4Pi

Dockerized Pi with persistent storage, selectable host folders, web search, a headless browser preconfigured via Playwright MCP inside the container, questions with selectable answers and subagents.

![2Container4Pi demo](documentation/img/2container4Pi_dem.gif)

## Start

### Prerequisites

- Docker
- Docker Compose
- WSL on Windows *(or use equivalent PowerShell commands)*

### Setup

Clone this repository and enter its folder:

```bash
git clone https://github.com/vadimcx/2container4pi.git
cd 2container4pi
```

If you already cloned it, enter the existing `2container4pi` folder instead. Create `.env` there if it does not exist:

```bash
cp -n .env.example .env
```

Edit these values in `.env` to point to existing absolute host folders:

| Variable | Container path | Access |
|---|---|---|
| `HOST_PROJECTS` | `/workspace/projects` | Read, write, delete |
| `HOST_EXCHANGE` | `/workspace/exchange` | Read, write, delete |
| `HOST_READONLY` | `/workspace/readonly` | Read-only |

### Workspace example

Suppose your host has these existing folders:

```text
/home/alex/projects/MyProject
/home/alex/exchange
/home/alex/reference
```

Set the parent projects folder and the other paths in `.env`:

```dotenv
HOST_PROJECTS=/home/alex/projects
HOST_EXCHANGE=/home/alex/exchange
HOST_READONLY=/home/alex/reference
```

Inside the container, `/home/alex/projects/MyProject` is available as `/workspace/projects/MyProject`. Select `MyProject` in the startup menu to work on it. Changes there affect the host files. Replace the example paths with your own.

### Launch

Validate, build and start:

```bash
docker compose config --quiet
docker compose build --pull
docker compose run --rm pi
```

Keep read-only folders outside writable mounts. On Linux, the container user has UID/GID `1000`.

Select a folder or choose `0) /` to start in `/workspace`. Authenticate with `/login`, where supported, or set an API key in `.env`. Keep `.env` and credentials private.

| Command | Action |
|---|---|
| `docker compose run --rm pi` | Open project menu |
| `docker compose run --build --rm pi` | Rebuild the image and open the project menu (e.g. after editing `docker/startup.sh`) |
| `docker compose run --rm pi bash` | Open a shell |
| `docker compose run --rm pi pi --version` | Show Pi version |
| `docker compose run --rm --workdir /workspace/projects/MyProject pi` | Start in a project |

In the menu, `a` updates model catalogs, `b` updates installed Pi packages, and `c` quits. Explicit commands, custom working directories and non-interactive input skip the menu.

## Included components

The packages in [`packages.txt`](packages.txt) are installed by default:

- [pi-mcp-adapter](https://www.npmjs.com/package/pi-mcp-adapter) — connects MCP tools.
- [pi-web-access](https://www.npmjs.com/package/pi-web-access) — web search and page access.
- [pi-subagents](https://www.npmjs.com/package/pi-subagents) — delegates work to subagents.
- [rpiv-ask-user-question](https://www.npmjs.com/package/@juicesharp/rpiv-ask-user-question) — structured questions for the user.

Also included:

- Playwright MCP and headless Chromium for browser access.
- Custom [`pi-info.ts`](custom-extensions/pi-info.ts) extension for the startup header.
- [`ponytail`](custom-skills/ponytail/SKILL.md) and [`ponytail-review`](custom-skills/ponytail-review/SKILL.md) skills, providing the agent with development and review workflows.
- [`defaults/AGENTS.md`](defaults/AGENTS.md), providing the agent with global instructions.

## How to update

- Change `PI_VERSION` in `.env` to update Pi. Rebuild after changing image versions or bundled files:

  ```bash
  docker compose build --pull
  docker compose run --rm pi
  ```

  Add `--no-cache` to refresh OS packages and floating versions.
- Normal starts initialize only an empty agent volume. To apply bundled updates to an existing volume, set the switches below in `.env`, then run:

  ```bash
  docker compose run --rm -e PI_FORCE_INIT=true pi
  ```

  Alternatively, set `PI_FORCE_INIT=true` in `.env`; reset it to `false` afterward to avoid initialization on every start.
- All switches default to `true`. Set a switch to `false` to skip its installation and overwrites, even on a fresh volume. This does not remove or disable existing content.

| Switch | When `true` during initialization |
|---|---|
| `PI_INSTALL_DEFAULT_PACKAGES` | Install or update every package in `packages.txt`; pinned versions stay pinned, floating versions refresh |
| `PI_INSTALL_CUSTOM_EXTENSIONS` | Copy `custom-extensions/` into Pi's `extensions/` |
| `PI_INSTALL_CUSTOM_SKILLS` | Copy `custom-skills/` into Pi's `skills/` |
| `PI_INSTALL_GLOBAL_AGENTS` | Copy `defaults/AGENTS.md` to Pi's global instructions; project instructions are unaffected |
| `PI_INSTALL_DEFAULT_MCP` | Copy `defaults/mcp.json` |
| `PI_INSTALL_DEFAULT_MODELS` | Copy `defaults/models.json` |
| `PI_INSTALL_DEFAULT_SETTINGS` | Copy `defaults/settings.json` before package installation |

- Enabled copies overwrite matching files, including whole JSON files; they do not merge them. Other files, symlinks and file/directory conflicts are preserved.
- Removed source files stay in the volume; missing copies return on the next enabled initialization.
- Package installation may modify `settings.json` even when its copy switch is off. Failed package installations warn and continue; rerun initialization to retry.
- **Never use `docker compose down -v` for upgrades:** it deletes the persistent volumes. A Node.js major upgrade may require reinstalling persistent native dependencies.

## Persistence and access

| Volume | Container path | Contents |
|---|---|---|
| `pi-agent-data` | `/home/pi/.pi/agent` | Settings, credentials, sessions, packages, extensions, skills, MCP |
| `pi-tools` | `/home/pi/tools` | Tools, dependencies, browser profiles |

- Pi can install tools and dependencies in the volumes for use across restarts.
- Volume names are shared across checkouts on the same Docker daemon; do not run instances in parallel.
- Writable mounts allow host file changes and deletion. The agent and packages can access them, credentials and the network; use trusted packages and projects.
- Host MCP servers may be reachable through `host.docker.internal`; Playwright and Chromium run inside the container.
- Root `AGENTS.md` governs this repository; `defaults/AGENTS.md` provides global Pi instructions.

## Documentation

For architecture, initialization and data boundaries, see [architecture.md](documentation/architecture.md).
