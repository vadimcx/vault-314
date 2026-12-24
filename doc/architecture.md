# vault-314 architecture

## Purpose

Run the Pi coding agent in a portable, non-root Docker container with persistent configuration and explicitly selected host folders. The image supplies tools and defaults; Docker volumes retain user state across container rebuilds.

## Runtime components

| Component | Responsibility |
|---|---|
| Docker image | Ubuntu, Node.js, Pi, Playwright MCP, Chromium, Poppler PDF tools and other utilities; runs as `vault:vault` |
| Compose | Configures the build, environment, mounts and [resource limits](documentation.md#resource-limits); extends one security fragment from `docker/seccomp/profiles.yaml`, drops all capabilities and sets `no-new-privileges` |
| `pi-init` | Validates switches and volume access, invokes `pi-init.cjs` only for initialization or package retries, then executes the requested command |
| `pi-startup` | Lists and creates direct subfolders of `/workdir` and offers session resume and global package/model updates on interactive starts there |
| Pi packages | Provide extensions and skills from `pi-defaults/packages.txt`; unpinned npm sources resolve at installation, not image build |
| Pi built-in MCP | Connects the servers in `~/.pi/agent/mcp.json`; no MCP adapter is installed |
| Playwright MCP | Runs headless Chromium with a persistent browser profile; `PLAYWRIGHT_MCP_SANDBOX` defaults to `true` with no unsandboxed fallback |

BuildKit caches APT indexes, archives and npm downloads outside the image. The Node stage supplies only the selected npm version. Pi, uv and the user account follow the Chromium layer so their updates reuse the browser download.

`BROWSER_SECCOMP_PROFILE=default` uses the engine's policy. The optional [playwright profile](../docker/seccomp/playwright.json) replaces it for the entire container. It adds one rule to [Moby a0fa708](https://github.com/moby/profiles/blob/a0fa70805f742f7da15b367770d802ea2a86c68b/seccomp/default.json) ([Apache-2.0](../docker/seccomp/LICENSE)): `clone`, `setns` and `unshare` per [Playwright's guidance](https://playwright.dev/docs/docker), plus `chroot` for Chromium's namespace sandbox. No container capabilities are added. Review the profile when upgrading Docker.

## Startup and initialization

1. Compose starts the image with `pi-init` as its entrypoint.
2. `pi-init` validates switches and volume access, then applies nonempty `GIT_USER_NAME` and `GIT_USER_EMAIL` to the container's `~/.gitconfig` on every start, independently of Pi storage. An empty Pi volume is initialized; an existing marked or nonempty unmarked volume is normally left unchanged. `PI_FORCE_INIT=true` explicitly reruns initialization.
3. A single Node process validates package declarations and builds a copy plan for enabled defaults in `/opt/pi-defaults/`, checking JSON before writes. It copies files before installing packages.
4. `pi-init` sends diagnostics and installation output to stderr, then executes the requested command. By default, `pi-startup` shows the interactive menu when appropriate.

Once per [interactive menu](documentation.md#start-menu), `pi-startup` runs `system-checks.cjs` in a clean environment with a five-second timeout. HTTPS connectivity and the [sandbox launch](documentation.md#browser-sandbox) overlap with local checks. `browser-status.cjs` verifies MCP's expected Chromium executable before launching one temporary profile; custom commands never run. Results are advisory. `pi-init` disables core dumps to keep crash data off host mounts.

Only setup begun on an empty volume writes `first-setup` to `.pi-initializing`, permitting automatic retry. Reapplying defaults requires an explicit retry on failure. Initialization is not transactional: a later error can leave earlier changes applied.

Package failures warn without blocking startup. `pi-init` records failed sources in `.pi-failed-packages` in the Pi volume. Its `pi-retry-packages` command bypasses initialization and retries only exact matches from the current `packages.txt`.

## Data and trust boundaries

| Location | Default source | Access and lifetime |
|---|---|---|
| `/home/vault/.pi/agent` | `pi-data` volume | Persistent settings, credentials, sessions, packages, extensions and skills |
| `/home/vault/tools` | `tools` volume | Persistent tools, dependencies and browser profile |
| `/workdir` | `HOST_WORKDIR` bind mount | Host files: read, write and delete |
| `/readonly` | `HOST_READONLY` bind mount | Host files: read-only |
| `/opt/pi-defaults` | Image | Mirrors `pi-defaults/` in the repository; used during initialization |

- `AGENT_UID` and `AGENT_GID` default to `1000` at build time. The runtime never changes mount ownership.
- Each Compose project has its own containers and default network. The explicit `pi-data` and `tools` volume names in `.env.example` are shared across projects on the same daemon. Unset or blank `AGENT_VOLUME` and `TOOLS_VOLUME` use project-prefixed names; see [parallel instances](documentation.md#parallel-instances-with-separate-storage).
- Keep read-only host folders outside writable mounts. The agent and installed packages can access available credentials, writable files and the network.
- Host MCP services may be reachable through `host.docker.internal`. Docker isolation is not a substitute for trusting packages and projects.

## Architectural rules

- Preserve credentials, sessions, unrelated files and both volumes during rebuilds; never use `docker compose down -v` to rebuild.
- The `PI_*_ON_INIT` switches default to `true` and apply only during initialization. Disabling a switch does not remove or disable existing content.
- Copy enabled defaults and bundled files without following symlinks; preserve unrelated files and file/directory conflicts. Replace matching regular files atomically, preserving permissions. JSON files are replaced, not merged.
- Only the four files in `pi-defaults/config/` are managed as global configuration templates. Because `pi install` also writes `settings.json`, initialization and retry defer package installation if that path is a symlink or another non-regular file.
- Removing a bundled source does not delete its persistent copy. A missing copy is restored on the next enabled initialization.
- Use Compose mounts to define host access and let Docker select the native architecture. Keep Node and npm version defaults aligned across `.env`, `.env.example`, Compose and the Dockerfile.
- Keep secrets out of source control, images and routine output. See [Update & Rebuild](documentation.md#update--rebuild) and [`.env.example`](../.env.example) for update commands and initialization switches.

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
│   ├── custom-extensions/  # Optional custom Pi extensions (empty by default)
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

## Verification

Run `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` for initialization, launcher and seccomp tests. The Compose configuration tests require the Compose CLI, not a running daemon. Changes to container lifecycle or persistence also need fresh-volume and restored-volume integration checks.
