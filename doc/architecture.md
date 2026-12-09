# vault-314 architecture

## Purpose

Run the Pi coding agent in a portable, non-root Docker container with persistent configuration and explicitly selected host folders. The image supplies tools and defaults; Docker volumes retain user state across container rebuilds.

## Runtime components

| Component | Responsibility |
|---|---|
| `pi` image | Ubuntu, Node.js, Pi, Playwright MCP and Chromium; runs as `agent` (1000:1000) |
| `orca` image | Same base plus a checksum-pinned Linux server bundle (x64/arm64); launches Pi locally |
| `start.sh` | Two-option host menu; inspects local images and shared Pi state, then runs Pi or shows connection instructions for a new or existing Orca server |
| Compose | Builds the image and supplies selected environment variables, mounts and persistent volumes |
| `pi-init` | Validates switches, initializes or updates enabled defaults, then executes the requested command |
| `pi-startup` | Lists direct subfolders of `/workdir` and offers session resume and global package/model updates on interactive starts there |
| Pi packages | Provide additional extensions, skills and other features declared in `pi-defaults/packages.txt` |
| Playwright MCP | Runs headless Chromium inside the container; its browser profile is persistent |

## Startup and initialization

1. Compose starts the image with `pi-init` as its entrypoint.
2. `pi-init` validates switches. An empty agent volume is initialized; an existing marked or nonempty unmarked volume is normally left unchanged. `PI_FORCE_INIT=true` explicitly reruns initialization.
3. Enabled custom extensions, skills and configuration are copied from `/opt/pi-defaults/`; enabled packages are installed or updated after configuration is copied. The repository does not ship custom skills by default.
4. The entrypoint executes the requested command. Pi runs `pi-startup`. Orca runs `orca-ide serve` in the foreground without automatic pairing; no second initialization script or Pi container is needed. The launcher can inspect existing Pi state using a disposable local container with a read-only volume and no network or init entrypoint. On Orca start it follows logs from the current container start until the configured TCP port accepts connections, then prints pairing instructions without generating a link.

An incomplete **first** initialization is marked for retry. Initialization is not transactional: a later error can leave earlier changes applied. A failed forced update on an already marked volume requires another explicit initialization. Individual package installation failures are warnings and do not prevent startup.

## Data and trust boundaries

| Location | Source | Access and lifetime |
|---|---|---|
| `/home/agent/.pi/agent` | `pi-agent-data` volume | Persistent settings, credentials, sessions, packages, extensions and skills |
| `/home/agent/tools` | `agent-tools` volume | Persistent tools, dependencies and browser profile |
| `/home/agent/orca` | `orca-data` volume (Orca only) | Runtime state (`ORCA_USER_DATA_PATH=~/orca/state`) and default worktrees |
| `/workdir` | `HOST_WORKDIR` bind mount | Host files: read, write and delete |
| `/exchange` | `HOST_EXCHANGE` bind mount | Host files: read, write and delete |
| `/readonly` | `HOST_READONLY` bind mount | Host files: read-only |
| `/opt/pi-defaults` | Image | Mirrors `pi-defaults/` in the repository; used during initialization |

- Containers are disposable; the named volumes are not. Their names are scoped to the Compose project. Keep the project name stable. Pi and Orca use the same Pi volumes; do not initialize or update them concurrently.
- Orca publishes only to host loopback. Pair explicitly from a private terminal. Paired clients can run commands and access Pi's credentials and writable mounts.
- Keep read-only host folders outside writable mounts. The agent and installed packages can access available credentials, writable files and the network.
- Host MCP services may be reachable through `host.docker.internal`. Docker isolation is not a substitute for trusting packages and projects.

## Architectural rules

- Preserve credentials, sessions, unrelated files and all persistent volumes during rebuilds and updates; never use `docker compose down -v` for upgrades.
- The `PI_*_ON_INIT` switches default to `true` and apply only during initialization. Disabling a switch does not remove or disable existing content.
- Copy enabled defaults and bundled files without following symlinks; preserve unrelated files and file/directory conflicts. Replace matching regular files atomically, preserving permissions. JSON files are replaced, not merged.
- Only the four files in `pi-defaults/config/` are managed as global configuration templates. Package installation can also modify `settings.json`.
- Removing a bundled source does not delete its persistent copy. A missing copy is restored on the next enabled initialization.
- Use Compose mounts to define host access and let Docker select the native architecture. Keep Node and npm version defaults aligned across `.env`, `.env.example`, Compose and the Dockerfile.
- Keep secrets out of source control, images and routine output. See [How to update](documentation.md#how-to-update) and [`.env.example`](../.env.example) for operational switches and update instructions.

## Verification

Run `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`. For lifecycle changes, use a disposable Compose project and test both fresh and restored volumes: start Pi alone, pair an Orca client, recreate the server, and verify the pair still works and Pi sessions and worktrees remain.
