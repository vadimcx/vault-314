# vault-314

Dockerized Pi with persistent storage, selectable host folders, web search, a headless browser preconfigured via Playwright MCP inside the container, questions with selectable answers and subagents.

![vault-314 CLI demo](doc/msc/cli.gif)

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

To use an API key, set the variable for your provider in `.env` (see [`.env.example`](.env.example)). For example, for OpenAI:

```dotenv
OPENAI_API_KEY=your-openai-api-key
```

Replace the placeholder with your key and keep `.env` private. You can also use `/login` for OAuth inside the container.

For an example of how host folders map into the container, see the [workspace example](doc/documentation.md#workspace-example).

### Launch

Validate, build and start:

```bash
docker compose config --quiet
docker compose build --pull
docker compose run --rm pi
```

Or build and start with one command:

```bash
docker compose run --build --rm pi
```

Keep read-only folders outside writable mounts. On Linux, the container user has UID/GID `1000`.

The start menu lets you pick a folder, resume a session, or update extensions and model catalogs.

| Command | Action |
|---|---|
| `docker compose run --rm pi` | Open the start menu |
| `docker compose run --build --rm pi` | Rebuild the image and open the start menu (e.g. after editing `docker/startup.sh`) |
| `docker compose run --rm pi bash` | Open a shell |
| `docker compose run --rm pi pi --version` | Show Pi version |
| `docker compose run --rm --workdir /workdir/MyProject pi` | Start in a project |

For details on persistent storage, updates, workspace access, and the start menu, see the [documentation](doc/documentation.md).

## Included components

The packages in [`packages.txt`](packages.txt) are installed by default:

- [pi-mcp-adapter](https://www.npmjs.com/package/pi-mcp-adapter) — connects MCP tools.
- [pi-web-access](https://www.npmjs.com/package/pi-web-access) — web search and page access.
- [pi-subagents](https://www.npmjs.com/package/pi-subagents) — delegates work to subagents.
- [rpiv-ask-user-question](https://www.npmjs.com/package/@juicesharp/rpiv-ask-user-question) — structured questions for the user.

Also included:

- [Playwright MCP](https://github.com/microsoft/playwright-mcp) and headless Chromium for browser access.
- Custom [`pi-info.ts`](custom-extensions/pi-info.ts) extension for the startup header.
- [`defaults/AGENTS.md`](defaults/AGENTS.md), providing the agent with global instructions.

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
├── custom-skills/          # Optional custom Pi skills
├── defaults/               # Global instructions and Pi configuration templates
├── docker/
│   ├── init.sh             # Initialization entrypoint
│   └── startup.sh          # Interactive launcher
├── doc/
│   ├── architecture.md     # Runtime and design details
│   ├── documentation.md    # Updates, persistence and access
│   └── msc/
│       ├── asciiart.txt    # ASCII art
│       └── cli.gif         # CLI demo
└── tests/                  # Initialization and launcher unit tests
```

`.env` is local configuration, not a bundled source. The root `AGENTS.md` applies to repository work; `defaults/AGENTS.md` is installed as Pi's global instructions inside the container.

## Documentation

- [documentation.md](doc/documentation.md) — update instructions, persistence and access.
- [architecture.md](doc/architecture.md) — architecture, initialization and data boundaries.
