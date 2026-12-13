# vault-314 architecture

## Purpose

Run the Pi coding agent in a portable, non-root Docker container with persistent configuration and explicitly selected host folders. The image supplies tools and defaults; Docker volumes retain user state across container rebuilds.

## Runtime components

| Component | Responsibility |
|---|---|
| Docker image | Ubuntu, Node.js, Pi, Playwright MCP, Chromium and supporting tools; runs as user `agent` |
| Compose | Builds the image and supplies selected environment variables, mounts and persistent volumes |
| `pi-init` | Validates switches, initializes or updates enabled defaults, then executes the requested command |
| `pi-startup` | Lists direct subfolders of `/workdir` and offers session resume and global package/model updates on interactive starts there |
| Pi packages | Provide additional extensions, skills and other features declared in `pi-defaults/packages.txt` |
| Playwright MCP | Runs headless Chromium inside the container; its browser profile is persistent |

BuildKit caches APT indexes and npm downloads outside the image. Playwright MCP installs full Chromium without the separate Headless Shell. Pi and uv are installed afterward so their updates reuse the browser layer.

## Startup and initialization

1. Compose starts the image with `pi-init` as its entrypoint.
2. `pi-init` validates switches. An empty agent volume is initialized; an existing marked or nonempty unmarked volume is normally left unchanged. `PI_FORCE_INIT=true` explicitly reruns initialization.
3. Enabled custom extensions, skills and configuration are copied from `/opt/pi-defaults/`; enabled packages are installed or updated after configuration is copied. The repository does not ship custom skills by default.
4. The entrypoint executes the requested command. By default, `pi-startup` shows the start menu when appropriate and then starts Pi.

Only setup begun on an empty volume writes `first-setup` to `.pi-initializing`, permitting automatic retry. Legacy empty markers are ambiguous and require explicit initialization, as do failed updates of existing installations. Initialization is not transactional: a later error can leave earlier changes applied.

Package failures warn without blocking startup. `pi-init` records failed sources in `.pi-failed-packages` in the agent volume. Its `pi-retry-packages` command bypasses initialization and retries only exact matches from the current `packages.txt`.

## Data and trust boundaries

| Location | Source | Access and lifetime |
|---|---|---|
| `/home/pi/.pi/agent` | `pi-agent-data` volume | Persistent settings, credentials, sessions, packages, extensions and skills |
| `/home/pi/tools` | `pi-tools` volume | Persistent tools, dependencies and browser profile |
| `/workdir` | `HOST_WORKDIR` bind mount | Host files: read, write and delete |
| `/exchange` | `HOST_EXCHANGE` bind mount | Host files: read, write and delete |
| `/readonly` | `HOST_READONLY` bind mount | Host files: read-only |
| `/opt/pi-defaults` | Image | Mirrors `pi-defaults/` in the repository; used during initialization |

- The `agent` account uses UID/GID `1000`, the `pi` group and `/home/pi` to keep existing volume paths and ownership compatible.
- Containers are disposable; the named volumes are not. Their fixed names are shared across checkouts on the same Docker daemon.
- Keep read-only host folders outside writable mounts. The agent and installed packages can access available credentials, writable files and the network.
- Host MCP services may be reachable through `host.docker.internal`. Docker isolation is not a substitute for trusting packages and projects.

## Architectural rules

- Preserve credentials, sessions, unrelated files and both volumes during rebuilds and updates; never use `docker compose down -v` for upgrades.
- The `PI_*_ON_INIT` switches default to `true` and apply only during initialization. Disabling a switch does not remove or disable existing content.
- Copy enabled defaults and bundled files without following symlinks; preserve unrelated files and file/directory conflicts. Replace matching regular files atomically, preserving permissions. JSON files are replaced, not merged.
- Only the four files in `pi-defaults/config/` are managed as global configuration templates. Package installation can also modify `settings.json`.
- Removing a bundled source does not delete its persistent copy. A missing copy is restored on the next enabled initialization.
- Use Compose mounts to define host access and let Docker select the native architecture. Keep Node and npm version defaults aligned across `.env`, `.env.example`, Compose and the Dockerfile.
- Keep secrets out of source control, images and routine output. See [How to update](documentation.md#how-to-update) and [`.env.example`](../.env.example) for operational switches and update instructions.

## Verification

Run `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` for mocked initialization and launcher tests. Changes to container lifecycle or persistence also need fresh-volume and restored-volume integration checks.
