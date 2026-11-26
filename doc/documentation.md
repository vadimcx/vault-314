# vault-314 documentation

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
- All installation switches default to `true`. Set one to `false` to skip that step.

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
- Copying `settings.json` replaces package registrations. Package installs can also edit it. Failed package installations warn and continue; rerun initialization to retry.
- **Never use `docker compose down -v` for upgrades:** it deletes the persistent volumes. A Node.js major upgrade may require reinstalling persistent native dependencies.

## Persistence and access

| Volume | Container path | Contents |
|---|---|---|
| `pi-agent-data` | `/home/pi/.pi/agent` | Settings, credentials, sessions, packages, extensions, skills, MCP |
| `pi-tools` | `/home/pi/tools` | Tools, dependencies, browser profiles |

- Pi can install tools and dependencies in the volumes for use across restarts.
- Volume names are shared across checkouts on the same Docker daemon; do not run instances in parallel.
- Writable mounts allow host file changes and deletion. The agent and packages can access them, credentials and the network; use trusted packages and projects.
- Shared files are mounted at `/exchange` and read-only references at `/readonly`. When upgrading from the old mount paths, keep the same host paths in `.env` and update any old references in your existing `~/.pi/agent/AGENTS.md` and custom scripts or configuration.
- Host MCP servers may be reachable through `host.docker.internal`; Playwright and Chromium run inside the container.
- Root `AGENTS.md` governs this repository; `defaults/AGENTS.md` provides global Pi instructions.
