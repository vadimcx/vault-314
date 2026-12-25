# vault-314 documentation

See the [quick start](../README.md#getting-started) for installation and [updates](../README.md#update-vault-314-and-pi).

## Workspace example

```dotenv
HOST_WORKDIR=/home/alex/projects
HOST_READONLY=/home/alex/reference
```

Select `MyProject` in the start menu to work in `/workdir/MyProject`. Edits and deletions affect `/home/alex/projects/MyProject` on the host. Leave `HOST_READONLY` blank to omit `/readonly`. Keep read-only folders outside writable mounts.

## Git commit identity

```dotenv
GIT_USER_NAME="Alex Example"
GIT_USER_EMAIL=alex@example.org
```

Nonempty values set the container user's Git identity on each launch. Repository settings take precedence. These are commit defaults, not login credentials.

## Container user and volumes

The container runs as `vault:vault` (`1000:1000`). On Linux, set `AGENT_UID` and `AGENT_GID` in `.env` to match `id -u` and `id -g` if needed **before building**. Use positive, available IDs. Changing IDs requires a rebuild and does not change existing file ownership.

| Volume | Container path | Contents |
|---|---|---|
| `<project>_pi-data` | `/home/vault/.pi/agent` | Settings, credentials, sessions, packages, extensions and skills |
| `<project>_tools` | `/home/vault/tools` | User tools, runtimes, caches and browser profiles |

`--rm` removes the container, not its volumes. Edit existing Pi configuration in `~/.pi/agent`. To customize **new** instances, edit [pi-defaults/](../pi-defaults/) before building.

## Parallel instances

Use a separate env file per instance. The project name doubles as the container hostname, so use up to 63 lowercase letters, digits or hyphens, starting and ending with a letter or digit. The user stays `vault` and home stays `/home/vault`.

For example, copy `.env.example` to `.env.work` and set:

```dotenv
COMPOSE_PROJECT_NAME=vault-work
HOST_WORKDIR=/home/alex/work
```

```bash
docker compose --env-file .env.work run --build --rm pi
```

Compose groups the containers, image and network under `vault-work` and creates `vault-work_pi-data` and `vault-work_tools`. Use the same `--env-file` for later launches and builds. Shell variables override env files. Do not run two instances against the same volumes. Choose separate writable folders for independent workspaces.

## Launch

| Command | Action |
|---|---|
| `docker compose config --quiet` | Validate settings without printing secrets |
| `docker compose run --rm pi bash` | Open a shell |
| `docker compose run --rm -T pi pi --version` | Print the Pi version |
| `docker compose run --rm --workdir /workdir/MyProject pi` | Start directly in a project |

## Start menu

| Key | Action |
|---|---|
| `0` or a folder number | Start in `/workdir` or the selected project |
| `r` | Resume a session (`Tab`: all folders) |
| `d` | Create a folder and start Pi there |
| `m` | Update model catalogs |
| `e` | Update installed Pi packages; exact npm versions stay pinned |
| `c` | Quit |

Updates run from `~` and return to the menu. Explicit commands, custom working directories and non-interactive starts skip the menu.

**Environment Status** runs four local checks once per menu session: filesystem mounts, container security, browser readiness and free storage. No connectivity test runs. Failures do not prevent Pi from starting. `0 issues` covers checks that ran; disabled or custom browser configurations can skip the browser probe. Storage warnings start below 1 GiB and become critical below 250 MiB.

If a bundled package fails to install, startup continues. Only pending packages still listed in the image retry on later starts. If installation is deferred because `~/.pi/agent/settings.json` is a symlink or directory, preserve your settings and restore a regular file before restarting.

## Resource limits

Optional `.env` overrides take effect on the next launch without rebuilding.

| Variable | Default | Limit |
|---|---|---|
| `CPU_LIMIT` | `4` | CPU cores; fractions allowed |
| `MEMORY_LIMIT` | `8g` | Memory for all container processes |
| `PIDS_LIMIT` | `1024` | Processes and threads |
| `SHM_SIZE` | `1g` | Shared memory (`/dev/shm`), not extra RAM |

## Browser sandbox

| `.env` setting | Default | Purpose |
|---|---|---|
| `PLAYWRIGHT_MCP_SANDBOX` | `true` | Require Chromium's sandbox with no automatic fallback |
| `BROWSER_SECCOMP_PROFILE` | `default` | Use Docker's seccomp policy |

If the menu reports **Browser: sandbox blocked**, review the [Playwright profile](architecture.md#security) before setting `BROWSER_SECCOMP_PROFILE=playwright` and relaunching. This changes seccomp for **all container processes**. The profile was tested on Rancher Desktop (Apple Silicon).
