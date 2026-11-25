# vault-314 architecture

## Purpose

Run the Pi coding agent in a portable, non-root Docker container with persistent configuration and explicitly selected host folders. The image supplies tools and defaults; Docker volumes retain user state across container rebuilds.

## Repository structure

```text
.
├── Dockerfile              # Image, runtime tools and bundled sources
├── compose.yaml            # Build arguments, environment, mounts and volumes
├── .env.example            # Version, path, switch and credential template
├── AGENTS.md               # Repository maintenance instructions
├── README.md               # Setup and operational instructions
├── packages.txt            # Default external Pi packages
├── custom-extensions/      # Bundled Pi extensions
├── custom-skills/          # Bundled Pi skills
├── defaults/               # Global instructions and Pi configuration templates
├── docker/
│   ├── init.sh             # Initialization entrypoint
│   └── startup.sh          # Interactive launcher
├── doc/
│   └── architecture.md     # This document
└── tests/                  # Initialization and launcher unit tests
```

`.env` is local configuration, not a bundled source. The root `AGENTS.md` applies to repository work; `defaults/AGENTS.md` is installed as Pi's global instructions inside the container.

## Runtime components

| Component | Responsibility |
|---|---|
| Docker image | Ubuntu, Node.js, Pi, Playwright MCP, Chromium and supporting tools; runs as user `pi` |
| Compose | Builds the image and supplies selected environment variables, mounts and persistent volumes |
| `pi-init` | Validates switches, initializes or updates enabled defaults, then executes the requested command |
| `pi-startup` | Lists direct subfolders of `/workdir` and offers session resume and global package/model updates on interactive starts there |
| Pi packages | Provide additional extensions, skills and other features declared in `packages.txt` |
| Playwright MCP | Runs headless Chromium inside the container; its browser profile is persistent |

## Startup and initialization

1. Compose starts the image with `pi-init` as its entrypoint.
2. `pi-init` validates switches. An empty agent volume is initialized; an existing marked or nonempty unmarked volume is normally left unchanged. `PI_FORCE_INIT=true` explicitly reruns initialization.
3. Enabled custom extensions, skills and configuration are copied from `/opt/pi-defaults/`; enabled packages are installed or updated after configuration is copied.
4. The entrypoint executes the requested command. By default, `pi-startup` shows the project menu when appropriate and then starts Pi.

An incomplete **first** initialization is marked for retry. Initialization is not transactional: a later error can leave earlier changes applied. A failed forced update on an already marked volume requires another explicit initialization. Individual package installation failures are warnings and do not prevent startup.

## Data and trust boundaries

| Location | Source | Access and lifetime |
|---|---|---|
| `/home/pi/.pi/agent` | `pi-agent-data` volume | Persistent settings, credentials, sessions, packages, extensions and skills |
| `/home/pi/tools` | `pi-tools` volume | Persistent tools, dependencies and browser profile |
| `/workdir` | `HOST_WORKDIR` bind mount | Host files: read, write and delete |
| `/workspace/exchange` | `HOST_EXCHANGE` bind mount | Host files: read, write and delete |
| `/workspace/readonly` | `HOST_READONLY` bind mount | Host files: read-only |
| `/opt/pi-defaults` | Image | Bundled sources used during initialization |

- Containers are disposable; the named volumes are not. Their fixed names are shared across checkouts on the same Docker daemon.
- Keep read-only host folders outside writable mounts. The agent and installed packages can access available credentials, writable files and the network.
- Host MCP services may be reachable through `host.docker.internal`. Docker isolation is not a substitute for trusting packages and projects.

## Architectural rules

- Preserve credentials, sessions, unrelated files and both volumes during rebuilds and updates; never use `docker compose down -v` for upgrades.
- All installation switches default to `true` and apply only during initialization. Disabling a switch does not remove or disable existing content.
- Copy enabled defaults and bundled files without following symlinks; preserve unrelated files and file/directory conflicts. Replace matching regular files atomically, preserving permissions. JSON files are replaced, not merged.
- Only the four files in `defaults/` are managed as global configuration templates. Package installation can also modify `settings.json`.
- Removing a bundled source does not delete its persistent copy. A missing copy is restored on the next enabled initialization.
- Use Compose mounts to define host access and let Docker select the native architecture. Keep Node version defaults aligned across `.env`, Compose and the Dockerfile.
- Keep secrets out of source control, images and routine output. See `README.md` and `.env.example` for operational switches and update instructions.

## Verification

Run `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` for mocked initialization and launcher tests. Changes to container lifecycle or persistence also need fresh-volume and restored-volume integration checks.
