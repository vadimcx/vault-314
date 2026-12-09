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

Keep read-only folders outside writable mounts. On Linux, the container user has UID/GID `1000`.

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
| `docker compose run --rm --workdir /workdir/MyProject pi` | Start in a project |

`./start.sh` offers **1) Pi** (interactive) and **2) Orca server** (background). The labels say **Set up and run** when Pi needs initialization, **Build and run** when the selected image is missing, or **Run** when ready. With an existing volume but neither image available for inspection, the menu indicates the required build; `pi-init` decides whether setup is needed at launch. Press Ctrl+C to cancel.

For Orca, the launcher shows build output and the current startup logs until the server accepts TCP connections. It reports an early exit or timeout (default 600 seconds; set `ORCA_START_TIMEOUT` in the host shell to override). It then shows the pairing command on success and returns to the shell. Closing the terminal does not stop Orca. **Show Orca connection info** uses the running server without restarting or automatically pairing it.

Use one mode at a time; stop Orca before switching to standalone Pi, especially before initialization or package updates.

## Orca server

```bash
docker compose --profile orca up -d --build orca
docker compose exec orca orca-ide pair --address 127.0.0.1
```

Run `pair` once the server is ready. Paste the private link into the Orca desktop client's **Add server** dialog. It grants shell access with the agent's permissions; never share it in logs. On the server, open an existing folder under `/workdir` and select Pi. No clone or `orca.yaml` is required. Stop the server with `docker compose stop orca`; its volumes remain in place.

Pi's Playwright tools are separate from Orca browser panes, which are not included in the server-only build.

Both modes read one Compose `.env`; only selected variables reach the containers. `ORCA_PORT` defaults to `6768`. The host port is bound to `127.0.0.1`; for another computer, forward that port over SSH. `ORCA_PAIRING_ADDRESS` sets the advertised address, not the bind address. Pass the client-reachable address to `pair --address`. See [upstream pairing instructions](https://orca.dev/docs/remote-servers).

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

- End active sessions, stop Orca if running, then back up the volumes. Update the checkout and compare `.env.example` with your local `.env`; keep your paths and credentials. After changing image versions or bundled files, rebuild explicitly with the matching Compose commands:

  ```bash
  docker compose build --pull pi
  docker compose run --rm pi
  # Or, for the server:
  docker compose --profile orca build --pull orca
  docker compose --profile orca up -d orca
  ```

  Add `--no-cache` to refresh OS packages and floating versions.
- For a new Orca release, pin its tag in `ORCA_VERSION` and add `docker/orca-<tag>.sha256` with both Linux archive digests from the [release](https://github.com/stablyai/orca/releases). Keep `.env.example` and the Compose fallback in sync. The image verifies the native archive before extraction. No in-place server update is required.
- Rebuilding the image does not reapply bundled defaults to an existing agent volume. To apply them, choose which steps run with the switches below in `.env`, then run:

  ```bash
  docker compose run --rm -e PI_FORCE_INIT=true pi
  ```

  Alternatively, set `PI_FORCE_INIT=true` in `.env`; reset it to `false` afterward to avoid initialization on every start.
- All `PI_*_ON_INIT` switches default to `true`. Set one to `false` to skip that step.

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
- Copying `settings.json` replaces package registrations. Package installs can also edit it. Failed package installations warn and continue; rerun initialization to retry.
- **Never use `docker compose down -v` for upgrades:** it deletes the persistent volumes. A Node.js major upgrade may require reinstalling persistent native dependencies.

## Persistence and access

| Volume | Container path | Contents |
|---|---|---|
| `pi-agent-data` | `/home/agent/.pi/agent` | Settings, credentials, sessions, packages, extensions, skills, MCP |
| `agent-tools` | `/home/agent/tools` | Tools, dependencies, browser profiles |
| `orca-data` | `/home/agent/orca` | Server state and pairings (`state/`), default worktrees; Orca only |

- Pi can install tools and dependencies in the volumes for use across restarts.
- Compose scopes volumes to its project name (`vault-314` by default). Keep that name stable across rebuilds and restore all volumes for the mode you use. Losing `orca-data` requires pairing clients again.
- Writable mounts allow host file changes and deletion. The agent and packages can access them, credentials and the network; use trusted packages and projects.
- Shared files are mounted at `/exchange` and read-only references at `/readonly`.
- Host MCP servers may be reachable through `host.docker.internal`; Playwright and Chromium run inside the container.
- Root `AGENTS.md` governs this repository; `pi-defaults/config/AGENTS.md` provides global Pi instructions.
