# vault-314

Dockerized Pi with persistent storage, selectable host folders, web search, a headless browser preconfigured via Playwright MCP inside the container, questions with selectable answers and subagents.

![vault-314 terminal demo](doc/img/terminal.gif)

## 

### Prerequisites

- Docker & Docker Compose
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

### Workspace example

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

Inside the container, `/home/alex/projects/MyProject` is available as `/workdir/MyProject`. Select `MyProject` in the startup menu to work on it. Changes there affect the host files. Replace the example paths with your own.

### Launch

Validate, build and start:

```bash
docker compose config --quiet
docker compose build --pull
docker compose run --rm pi
```

Keep read-only folders outside writable mounts. On Linux, the container user has UID/GID `1000`.

Select a folder or choose `0) /` to start directly in `/workdir`. Authenticate with `/login`, where supported, or set an API key in `.env`. Keep `.env` and credentials private.

| Command | Action |
|---|---|
| `docker compose run --rm pi` | Open project menu |
| `docker compose run --build --rm pi` | Rebuild the image and open the project menu (e.g. after editing `docker/startup.sh`) |
| `docker compose run --rm pi bash` | Open a shell |
| `docker compose run --rm pi pi --version` | Show Pi version |
| `docker compose run --rm --workdir /workdir/MyProject pi` | Start in a project |

| Menu key | Action |
|---|---|
| `r` | Open session picker (`Tab`: all folders) |
| `m` | Update model catalogs |
| `e` | Update installed Pi packages |
| `c` | Quit |

Updates run from `~` and return to the menu. Explicit commands, custom working directories, and non-interactive starts skip the menu.

An image rebuild does not reapply bundled defaults to an existing volume. To apply bundled updates, run once with `PI_FORCE_INIT=true` and use the `PI_INSTALL_*` switches in your `.env` to choose which steps run (see [`.env.example`](.env.example)). Enabled config copies replace whole files, including package registrations in `settings.json`; installing default packages can also edit that file separately.

For update instructions and details on persistent storage and access, see the [documentation](doc/documentation.md).

## Repository structure

```text
.
├── Dockerfile              # Image, runtime tools and bundled sources
├── compose.yaml            # Build arguments, environment, mounts and volumes
├── .env.example            # Version, path, switch and credential template
├── AGENTS.md               # Repository maintenance instructions
├── README.md               # Setup and quick start
├── packages.txt            # Default external Pi packages
├── custom-extensions/      # Bundled Pi extensions
├── custom-skills/          # Bundled Pi skills
├── defaults/               # Global instructions and Pi configuration templates
├── docker/
│   ├── init.sh             # Initialization entrypoint
│   └── startup.sh          # Interactive launcher
├── doc/
│   ├── architecture.md     # Runtime and design details
│   └── documentation.md    # Updates, persistence and access
└── tests/                  # Initialization and launcher unit tests
```

`.env` is local configuration, not a bundled source. The root `AGENTS.md` applies to repository work; `defaults/AGENTS.md` is installed as Pi's global instructions inside the container.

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

## Documentation

- [documentation.md](doc/documentation.md) — update instructions, persistence and access.
- [architecture.md](doc/architecture.md) — architecture, initialization and data boundaries.
