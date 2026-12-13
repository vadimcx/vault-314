# vault-314 documentation

## Workspace example

Suppose your host has these existing folders:

```text
/home/alex/projects/MyProject
/home/alex/exchange
/home/alex/reference
```

Set the parent projects folder and the other paths in `.env`:

```dotenv
HOST_WORKDIR=/home/alex/projects
HOST_EXCHANGE=/home/alex/exchange
HOST_READONLY=/home/alex/reference
```

Inside the container, `/home/alex/projects/MyProject` is available as `/workdir/MyProject`. Select `MyProject` in the start menu to work on it. Changes there affect the host files. Replace the example paths with your own.

Keep read-only folders outside writable mounts. The container runs as `agent` with UID/GID `1000`. The home directory stays `/home/pi`, so existing volume paths do not change.

To use an API key, set the variable for your provider in the same `.env` file (see [`.env.example`](../.env.example)). For example, for OpenAI:

```dotenv
OPENAI_API_KEY=your-openai-api-key
```

Replace the placeholder with your key and keep `.env` private. You can also use `/login` for OAuth inside the container.

## Launch

Validate the Compose configuration, build the image, and start Pi:

```bash
docker compose config --quiet
docker compose build --pull
docker compose run --rm pi
```

| Command | Action |
|---|---|
| `docker compose run --rm pi` | Open the start menu |
| `docker compose run --build --rm pi` | Rebuild the image and open the start menu (e.g. after editing `docker/startup.sh`) |
| `docker compose run --rm pi bash` | Open a shell |
| `docker compose run --rm pi pi --version` | Show Pi version |
| `docker compose run --rm pi pi-retry-packages` | Retry failed default packages without copying bundled files |
| `docker compose run --rm --workdir /workdir/MyProject pi` | Start in a project |

## Start menu

The start menu lets you pick a folder, resume a session, or update extensions and model catalogs.

| Menu key | Action |
|---|---|
| `r` | Open session picker (`Tab`: all folders) |
| `m` | Update model catalogs |
| `e` | Update installed Pi packages |
| `c` | Quit |

Updates run from `~` and return to the menu. Explicit commands, custom working directories, and non-interactive starts skip the menu.

## How to update

- To upgrade Pi, copy the `PI_VERSION` value from [`.env.example`](../.env.example) into your local `.env`. Rebuild after changing image versions or bundled files:

  ```bash
  docker compose build --pull
  docker compose run --rm pi
  ```

  Add `--no-cache` to refresh OS packages and floating versions.
- Bundled sources now live under `pi-defaults/`. If you have local edits to bundled files, carry them over to the new paths below before rebuilding. Paths inside the container and Docker volumes are unchanged.
- Rebuilding the image does not reapply bundled defaults to an existing agent volume. To apply them, choose which steps run with the switches below in `.env`, then run:

  ```bash
  docker compose run --rm -e PI_FORCE_INIT=true pi
  ```

  Alternatively, set `PI_FORCE_INIT=true` in `.env`; reset it to `false` afterward to avoid initialization on every start.
- All `PI_*_ON_INIT` switches default to `true`. Set one to `false` to skip that step. When upgrading from an older checkout, rename the step switches in `.env` to the names below before rebuilding. Keep their values. The old names are ignored; `PI_FORCE_INIT` is unchanged.

| Switch | When `true` during initialization |
|---|---|
| `PI_DEFAULT_PACKAGES_ON_INIT` | Install or update every package in `pi-defaults/packages.txt`; pinned versions stay pinned, floating versions refresh |
| `PI_CUSTOM_EXTENSIONS_ON_INIT` | Copy `pi-defaults/custom-extensions/` into Pi's `extensions/` |
| `PI_CUSTOM_SKILLS_ON_INIT` | Copy `pi-defaults/custom-skills/` into Pi's `skills/` |
| `PI_GLOBAL_AGENTS_ON_INIT` | Copy `pi-defaults/config/AGENTS.md` to Pi's global instructions; project instructions are unaffected |
| `PI_DEFAULT_MCP_ON_INIT` | Copy `pi-defaults/config/mcp.json` |
| `PI_DEFAULT_MODELS_ON_INIT` | Copy `pi-defaults/config/models.json` |
| `PI_DEFAULT_SETTINGS_ON_INIT` | Copy `pi-defaults/config/settings.json` before package installation |

- Enabled copies overwrite matching files, including whole JSON files; they do not merge them. Other files, symlinks and file/directory conflicts are preserved.
- Removed source files stay in the volume; missing copies return on the next enabled initialization. To retire a previously bundled skill on an existing installation, rebuild the image and remove that skill's directory from `~/.pi/agent/skills/` only.
- Copying `settings.json` replaces package registrations. Package installs can also edit it.
- An interrupted first setup retries automatically. A failed update on existing data or an older, empty `.pi-initializing` marker requires an explicit `PI_FORCE_INIT=true` after reviewing the overwrite switches.
- **Never use `docker compose down -v` for upgrades:** it deletes the persistent volumes. A Node.js major upgrade may require reinstalling persistent native dependencies.

### Retry failed packages

Package installation failures do not block startup. Normal launches show a reminder without trying the network again. To retry:

```bash
docker compose run --rm pi pi-retry-packages
```

This command skips all template copies even if `PI_FORCE_INIT=true`. It retries only failed sources still listed at the same version in the image, drops obsolete entries and returns a nonzero exit code if any retry fails. It does not install new or changed declarations. Failures from older images that did not record them cannot be retried this way.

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
- Root `AGENTS.md` governs this repository; `pi-defaults/config/AGENTS.md` provides global Pi instructions.
