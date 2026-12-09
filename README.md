# vault-314

Run Pi alone or with an optional [Orca server](https://orca.dev/docs/remote-servers). Both modes use the same projects, Pi logins and tools.

![vault-314 CLI demo](doc/msc/cli.gif)

### Prerequisites

- Docker & Docker Compose (`jq` on the host for the optional `./start.sh` menu)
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

Open the host menu (Bash on Linux, macOS or WSL):

```bash
./start.sh
```

Choose **1** for Pi in the terminal or **2** for the Orca background server. The labels show whether setup or an image build is needed. Orca streams its startup output, then the menu prints the pairing command and returns to the shell. You can close the terminal without stopping Orca. If Orca is already running, option 2 shows connection info without restarting it.

To build and launch directly instead:

```bash
docker compose run --build --rm pi                   # Pi only; no Orca download
docker compose --profile orca up -d --build orca     # Orca with Pi
```

[Pair your Orca client](doc/documentation.md#orca-server) from a private terminal. The server is published on loopback only; the server-only build does not include a browser client. See [updates](doc/documentation.md#how-to-update) for rebuilding without resetting volumes.

## Included components

The packages in [`pi-defaults/packages.txt`](pi-defaults/packages.txt) are installed by default:

- [pi-mcp-adapter](https://www.npmjs.com/package/pi-mcp-adapter) — connects MCP tools.
- [pi-web-access](https://www.npmjs.com/package/pi-web-access) — web search and page access.
- [pi-subagents](https://www.npmjs.com/package/pi-subagents) — delegates work to subagents.
- [rpiv-ask-user-question](https://www.npmjs.com/package/@juicesharp/rpiv-ask-user-question) — structured questions for the user.

Also included:

- [Playwright MCP](https://github.com/microsoft/playwright-mcp) and headless Chromium for browser access.
- Custom [`pi-info.ts`](pi-defaults/custom-extensions/pi-info.ts) extension for the startup header.
- [`pi-defaults/config/AGENTS.md`](pi-defaults/config/AGENTS.md), providing the agent with global instructions.

## Repository structure

```text
.
├── start.sh                # Host mode selector
├── Dockerfile              # Pi and Orca image targets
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
│   ├── startup.sh          # In-container Pi menu
│   └── orca-v*.sha256      # Pinned server archive checksums
├── doc/
│   ├── architecture.md     # Runtime and design details
│   ├── documentation.md    # Launch, updates, persistence and access
│   └── msc/
│       ├── asciiart.txt    # ASCII art
│       └── cli.gif         # CLI demo
└── tests/                  # Initialization and launcher unit tests
```

`.env` is local configuration, not a bundled source. The root `AGENTS.md` applies to repository work; `pi-defaults/config/AGENTS.md` is installed as Pi's global instructions inside the container.

## Documentation

- [documentation.md](doc/documentation.md) — launch commands, updates, persistence and access.
- [architecture.md](doc/architecture.md) — architecture, initialization and data boundaries.
