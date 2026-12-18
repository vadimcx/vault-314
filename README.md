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
| `HOST_EXCHANGE` | `/exchange` | Read, write, delete |
| `HOST_READONLY` | `/readonly` | Read-only |

To use an API key, set the variable for your provider in `.env` (see [`.env.example`](.env.example)). For example, for OpenAI:

```dotenv
OPENAI_API_KEY=your-openai-api-key
```

Replace the placeholder with your key and keep `.env` private. You can also use `/login` for OAuth inside the container.

See the [workspace example](doc/documentation.md#workspace-example). The default `agent` UID/GID is `1000:1000`. For Linux bind permissions or separate installations, configure `AGENT_UID`, `AGENT_GID`, `AGENT_VOLUME` and `TOOLS_VOLUME` [before building](doc/documentation.md#container-user-and-volumes).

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

If default package installations fail, startup continues. Retry [only the failed packages](doc/documentation.md#retry-failed-packages) without reapplying configuration templates:

```bash
docker compose run --rm pi pi-retry-packages
```

See [Update & Rebuild](doc/documentation.md#update--rebuild) for updates and optional reinitialization. With `PI_FORCE_INIT=true`, enabled defaults replace matching files after validation. JSON files are replaced, not merged.

## Included components

The packages in [`pi-defaults/packages.txt`](pi-defaults/packages.txt) are installed by default:

- [pi-web-access](https://www.npmjs.com/package/pi-web-access) — web search and page access.
- [pi-subagents](https://www.npmjs.com/package/pi-subagents) — delegates work to subagents.
- [rpiv-ask-user-question](https://www.npmjs.com/package/@juicesharp/rpiv-ask-user-question) — structured questions for the user.

Also included:

- [Playwright MCP](https://github.com/microsoft/playwright-mcp) and headless Chromium for browser access.
- Custom [`pi-info.ts`](pi-defaults/custom-extensions/pi-info.ts) extension for the startup header and MCP footer. Use `/mcp` for live connection status.
- [`pi-defaults/config/AGENTS.md`](pi-defaults/config/AGENTS.md), providing the agent with global instructions.

## Repository structure

```text
.
├── Dockerfile              # Image, runtime tools and bundled sources
├── compose.yaml            # Build arguments, environment, mounts and volumes
├── .env.example            # Version, path, switch and credential template
├── AGENTS.md               # Repository maintenance instructions
├── README.md               # Setup and quick start
├── pi-defaults/            # Bundled initialization sources
│   ├── config/             # Global instructions and Pi configuration templates
│   ├── packages.txt        # Default external Pi packages
│   ├── custom-extensions/  # Bundled Pi extensions
│   └── custom-skills/      # Optional custom Pi skills (empty by default)
├── docker/
│   ├── init.sh             # Initialization entrypoint
│   ├── pi-init.cjs         # Validate and apply defaults and packages
│   ├── startup.sh          # Interactive launcher
│   ├── system-checks.cjs   # Interactive system checks and summary
│   ├── browser-status.cjs  # Playwright/Chromium and sandbox checks
│   └── seccomp/            # Compose security options, Playwright policy and license
├── doc/
│   ├── architecture.md     # Runtime and design details
│   ├── documentation.md    # Launch, updates, rebuilds, persistence and access
│   └── msc/
│       ├── asciiart.txt    # ASCII art
│       └── cli.gif         # CLI demo
└── tests/                  # Initialization, launcher and Compose tests
```

`.env` is local configuration, not a bundled source. The root `AGENTS.md` applies to repository work; `pi-defaults/config/AGENTS.md` is installed as Pi's global instructions inside the container.

## Documentation

- [documentation.md](doc/documentation.md) — launch commands, updates, rebuilds, persistence and access.
- [architecture.md](doc/architecture.md) — architecture, initialization and data boundaries.
