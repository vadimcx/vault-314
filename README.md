# vault-314

Dockerized Pi with persistent storage, selectable host folders, web search, a headless browser preconfigured via Playwright MCP inside the container, questions with selectable answers and subagents.

![vault-314 CLI demo](doc/msc/cli.gif)

## Getting started

### Prerequisites

- Docker with BuildKit and Docker Compose v2 or newer, running Linux containers
- WSL on Windows *(or use equivalent PowerShell commands)*

### Setup

Clone this repository and enter its folder:

```bash
git clone https://github.com/vadimcx/vault-314.git
cd vault-314
```

If you already cloned it, enter your existing checkout instead. Create `.env` there if it does not exist:

```bash
cp -n .env.example .env
```

Edit these values in `.env` to point to existing absolute host folders:

| Variable | Container path | Access |
|---|---|---|
| `HOST_WORKDIR` | `/workdir` | Read, write, delete |
| `HOST_READONLY` | `/readonly` | Read-only |

To use an API key, set the variable for your provider in `.env` (see [`.env.example`](.env.example)). For example, for OpenAI:

```dotenv
OPENAI_API_KEY=your-openai-api-key
```

Replace the placeholder with your key and keep `.env` private. You can also use `/login` for OAuth inside the container.

For Git commits, optionally set `GIT_USER_NAME` and `GIT_USER_EMAIL` in your instance's env file. These are [commit defaults](doc/documentation.md#git-commit-identity), not login credentials. Repository settings take precedence.

See the [workspace example](doc/documentation.md#workspace-example). The container runs as `vault:vault` (default `1000:1000`) with home `/home/vault`. If needed for Linux bind permissions, set `AGENT_UID` and `AGENT_GID` [before building](doc/documentation.md#container-user-and-volumes).

The example volume names are `pi-data` and `tools`. To run [parallel instances with separate storage](doc/documentation.md#parallel-instances-with-separate-storage), use a separate env file and Compose project name per instance, with `AGENT_VOLUME` and `TOOLS_VOLUME` left blank.

[Resource limits](doc/documentation.md#resource-limits) default to 4 CPUs, 8 GiB of memory, 1,024 tasks and 1 GiB of shared memory. Override them in `.env` without rebuilding.

Chromium's sandbox is on by default. If blocked, see [Browser sandbox](doc/documentation.md#browser-sandbox) for the optional seccomp profile tested on Rancher Desktop (Apple Silicon).

### Launch

Build and start with one command:

```bash
docker compose run --build --rm pi
```

Once the image is built, open the start menu without rebuilding:

```bash
docker compose run --rm pi
```

The **Environment Status** section of the [start menu](doc/documentation.md#start-menu) shows `0 issues` when the checks that ran pass, with a count if any were skipped. If any checks fail or warn, only those problems appear. Checks include an HTTPS request to npm (PyPI as fallback), not an update check.

If default package installations fail, startup continues. [Retry the failed packages](doc/documentation.md#retry-failed-packages) with the same Compose project and env file you used at launch; no configuration templates are reapplied.

See [Update & Rebuild](doc/documentation.md#update--rebuild) for updates and optional reinitialization. With `PI_FORCE_INIT=true`, enabled defaults replace matching files after validation. JSON files are replaced, not merged.

## Included components

The packages in [`pi-defaults/packages.txt`](pi-defaults/packages.txt) use the latest npm releases on first setup. Press `e` in the start menu to update them. [Existing installations with pinned versions](doc/documentation.md#switch-existing-packages-to-latest) need a one-time change.

- [pi-web-access](https://www.npmjs.com/package/pi-web-access) — web search and page access.
- [pi-subagents](https://www.npmjs.com/package/pi-subagents) — delegates work to subagents.
- [rpiv-ask-user-question](https://www.npmjs.com/package/@juicesharp/rpiv-ask-user-question) — structured questions for the user.

Also included:

- [Playwright MCP](https://github.com/microsoft/playwright-mcp) and headless Chromium for browser access. Use `/mcp` in Pi to see connection status.
- [`pi-defaults/config/AGENTS.md`](pi-defaults/config/AGENTS.md), providing the agent with global instructions.

## Documentation

- [documentation.md](doc/documentation.md) — launch commands, updates, rebuilds, persistence and access.
- [architecture.md](doc/architecture.md) — [repository structure](doc/architecture.md#repository-structure), initialization and data boundaries.
