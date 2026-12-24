# vault-314 documentation

## Workspace example

Suppose your host has these existing folders:

```text
/home/alex/projects/MyProject
/home/alex/reference
```

Set the parent projects folder and the references folder in `.env`:

```dotenv
HOST_WORKDIR=/home/alex/projects
HOST_READONLY=/home/alex/reference
```

Inside the container, `/home/alex/projects/MyProject` is available as `/workdir/MyProject`. Select `MyProject` in the start menu to work on it. Changes there affect the host files. Replace the example paths with your own.

Keep read-only folders outside writable mounts.

To use an API key, set the variable for your provider in the same `.env` file (see [`.env.example`](../.env.example)). For example, for OpenAI:

```dotenv
OPENAI_API_KEY=your-openai-api-key
```

Replace the placeholder with your key and keep `.env` private. You can also use `/login` for OAuth inside the container.

## Git commit identity

To set the default author for commits made inside the container, add either or both values to the instance's env file:

```dotenv
GIT_USER_NAME="Alex Example"
GIT_USER_EMAIL=alex@example.org
```

The entrypoint writes nonempty values to the container user's `~/.gitconfig`, not the host or repository config. A blank value leaves that setting alone; a repository's local identity still wins. After rebuilding once to pick up this feature, later env changes take effect on the next `docker compose run --rm pi` for that instance. No `PI_FORCE_INIT` is needed.

## Container user and volumes

The image runs as `vault:vault` with home `/home/vault`. `AGENT_UID` and `AGENT_GID` default to `1000`. On Linux, set them in `.env` to match `id -u` and `id -g` **before the first build** if bind mounts require it. Use positive IDs not reserved by other accounts. Changing IDs requires a rebuild and does not change ownership of existing volumes or host files.

The default project and volume names are:

```dotenv
COMPOSE_PROJECT_NAME=vault-314
AGENT_VOLUME=pi-data
TOOLS_VOLUME=tools
```

### Parallel instances with separate storage

Use the same checkout with one private env file per instance. For example, copy the template to `.env.team-a` and `.env.team-b` (both names are Git-ignored):

```bash
cp -n .env.example .env.team-a
cp -n .env.example .env.team-b
```

Edit the two files as follows, using existing absolute host paths:

| Variable | `.env.team-a` | `.env.team-b` |
|---|---|---|
| `COMPOSE_PROJECT_NAME` | `vault-team-a` | `vault-team-b` |
| `AGENT_VOLUME` | Empty (`AGENT_VOLUME=`) | Empty (`AGENT_VOLUME=`) |
| `TOOLS_VOLUME` | Empty (`TOOLS_VOLUME=`) | Empty (`TOOLS_VOLUME=`) |
| `HOST_WORKDIR` | `/home/alex/team-a` | `/home/alex/team-b` |
| `HOST_READONLY` | `/home/alex/reference` | `/home/alex/reference` |

The project names group containers and give each instance its own default network and image tag. Leaving the volume variables empty gives the instances `vault-team-a-pi-data` and `vault-team-a-tools`, and `vault-team-b-pi-data` and `vault-team-b-tools`, respectively. Explicit volume names are used as-is: keeping `pi-data` and `tools` from the template would share both volumes on the same Docker daemon. Do not run instances against the same volumes in parallel. Read-only references may be shared, but keep them outside both writable workspace mounts.

From this checkout, start each instance in its own terminal. Unset any conflicting shell exports first: shell variables take precedence over `--env-file`.

```bash
# Terminal 1
docker compose --env-file .env.team-a config --quiet
docker compose --env-file .env.team-a run --build --rm pi

# Terminal 2
docker compose --env-file .env.team-b config --quiet
docker compose --env-file .env.team-b run --build --rm pi
```

Use the same `--env-file` for later runs and rebuilds. `--rm` removes the run container on exit, not the named volumes. Leave existing installations' names unchanged: selecting different volume names does not migrate settings, credentials or sessions. Use the original names to reconnect to existing data.

## Resource limits

Set these optional values in `.env`. Missing or empty values use the defaults below. Start a new container to apply changes; no rebuild or reinitialization is needed.

| Variable | Default | Limit for the whole container |
|---|---|---|
| `CPU_LIMIT` | `4` | CPU time equivalent to four cores. Fractional values such as `1.5` are allowed. |
| `MEMORY_LIMIT` | `8g` | RAM available to Pi, Chromium, subagents and other processes combined. |
| `PIDS_LIMIT` | `1024` | Total processes and threads. |
| `SHM_SIZE` | `1g` | Size of `/dev/shm` for shared memory, not extra RAM. |

These are ceilings, not reservations. Docker or its VM may provide less. If builds or browser launches fail under heavy load, check the memory and task limits.

## Browser sandbox

| `.env` setting | Default | Purpose |
|---|---|---|
| `PLAYWRIGHT_MCP_SANDBOX` | `true` | Require Chromium's sandbox. No automatic fallback. |
| `BROWSER_SECCOMP_PROFILE` | `default` | Use the Docker engine's seccomp policy. |

**Ready** means Chromium started with its sandbox in a temporary profile. If **blocked**, Docker's policy may restrict namespaces or `chroot`. Set `BROWSER_SECCOMP_PROFILE=playwright` and start a new container. This changes seccomp for **all container processes**.

Tested on Rancher Desktop (Apple Silicon). Other runtimes may need adjustments. Ask your agent to review the profile for your host before changing it.

## Launch

Validate the Compose configuration, build the image, and start Pi:

```bash
docker compose config --quiet
docker compose build --pull
docker compose run --rm pi
```

| Command | Action |
|---|---|
| `docker compose run --rm pi` | Open the start menu |
| `docker compose run --build --rm pi` | Rebuild the image and open the start menu (e.g. after editing `docker/startup.sh`) |
| `docker compose run --rm pi bash` | Open a shell |
| `docker compose run --rm -T pi pi --version` | Print just the Pi version on stdout; initialization logs go to stderr |
| `docker compose run --rm pi pi-retry-packages` | [Retry failed packages](#retry-failed-packages) for the default instance |
| `docker compose run --rm --workdir /workdir/MyProject pi` | Start in a project |

## Start menu

The start menu lets you pick or create a folder, resume a session, or update extensions and model catalogs.

| Menu key | Action |
|---|---|
| `r` | Open session picker (`Tab`: all folders) |
| `d` | Enter a name to create a new, non-hidden folder directly under `/workdir` and start Pi there. Press Enter with no name to cancel. |
| `m` | Update model catalogs |
| `e` | Update installed Pi packages (exact npm versions stay pinned) |
| `c` | Quit |

Updates run from `~` and return to the menu. Explicit commands, custom working directories, and non-interactive starts skip the menu.

The **Environment Status** section summarizes seven checks: HTTPS connectivity, both persistent volumes, workspace mounts, container security, Playwright MCP with its expected Chromium build, the [browser sandbox](#browser-sandbox), and free space. It lists problems if any are found; otherwise it shows `0 issues`. Checks run once, never install anything, and do not block selection.

- Connectivity uses an HTTPS `HEAD` request to `registry.npmjs.org`, falling back to `pypi.org`. This checks reachability, not provider access or software versions.
- Disabled or custom Playwright servers skip both browser checks. A disabled sandbox or failed Playwright check skips only the sandbox launch. If no problems are found, the summary notes how many checks were skipped.
- Storage reports the lowest available space across `/workdir` and both volumes: low below 1 GiB, critical below 250 MiB.

## Update & Rebuild

**Packages and models:** Use `e` for installed Pi packages or `m` for model catalogs in the [start menu](#start-menu). No rebuild needed.

**Pi and the container image:**

1. To update vault-314, run `git pull --ff-only` in the repository. Skip this step for a local rebuild.
2. To update Pi, set `PI_VERSION` in `.env`. See [`.env.example`](../.env.example) for the project's version pins. Keep your local paths and credentials.
3. Rebuild and start Pi:

```bash
docker compose build --pull
docker compose run --rm pi
```

Also rebuild after changing `AGENT_UID`, `AGENT_GID`, `Dockerfile`, scripts in `docker/` or `pi-defaults/`. `--pull` refreshes base images, not pinned versions. Add `--no-cache` to rerun all build steps.

Rebuilding preserves both volumes and does not reapply bundled defaults. **Never use `docker compose down -v` for updates:** it deletes both volumes.

### Switch existing packages to latest

New installations use unversioned npm sources from [`packages.txt`](../pi-defaults/packages.txt). Rebuilding alone does not change existing registrations, and menu option `e` skips exact npm versions. To switch the three defaults without reapplying configuration templates, run these commands once inside the container:

```bash
cd ~
pi install npm:pi-web-access
pi install npm:pi-subagents
pi install npm:@juicesharp/rpiv-ask-user-question
```

Use `e` for future updates. To pin a package again, run `pi install` with its versioned source from the commented lines in `packages.txt`. For future initializations, replace the corresponding unversioned line with the pinned one and rebuild.

### Reapply bundled defaults

Only use this step if you want to apply bundled defaults to an existing installation. All `PI_*_ON_INIT` switches default to `true`. Before running the command, set any steps you want to skip to `false` in `.env`.

```bash
docker compose run --rm -e PI_FORCE_INIT=true pi
```

Keep `PI_FORCE_INIT=false` in `.env` to avoid overwriting files on every start.

| Switch | When `true` during initialization |
|---|---|
| `PI_DEFAULT_PACKAGES_ON_INIT` | Install or update every package in `pi-defaults/packages.txt`; pinned versions stay pinned, floating versions refresh |
| `PI_CUSTOM_EXTENSIONS_ON_INIT` | Copy `pi-defaults/custom-extensions/` into Pi's `extensions/` |
| `PI_CUSTOM_SKILLS_ON_INIT` | Copy `pi-defaults/custom-skills/` into Pi's `skills/` |
| `PI_GLOBAL_AGENTS_ON_INIT` | Copy `pi-defaults/config/AGENTS.md` to Pi's global instructions; project instructions are unaffected |
| `PI_DEFAULT_MCP_ON_INIT` | Copy `pi-defaults/config/mcp.json` |
| `PI_DEFAULT_MODELS_ON_INIT` | Copy `pi-defaults/config/models.json` |
| `PI_DEFAULT_SETTINGS_ON_INIT` | Copy `pi-defaults/config/settings.json` before package installation |

- Initialization checks enabled JSON templates and package declarations before copying files or installing packages. Invalid input stops the operation. Later I/O errors can still leave partial changes.
- Enabled copies overwrite matching files, including whole JSON files; they do not merge them. Other files, symlinks and file/directory conflicts are preserved.
- Removing a bundled file does not delete its copy in the volume. For example, fresh installs no longer include the `pi-info.ts` header/footer extension; existing installs keep their copy. Missing copies of still-bundled files are restored on the next enabled initialization.
- Copying `settings.json` replaces package registrations. Package installs can also edit it.
- An interrupted first setup retries automatically. If reapplying defaults fails, review the switches before running the command again.

### Retry failed packages

Package installation failures do not block startup. If `~/.pi/agent/settings.json` is a symlink or another non-regular file, installation is skipped and the packages are queued. Before retrying, make sure that path is either absent or a regular file; preserve any existing settings you need.

Normal launches show a reminder. Use **the same Compose options as at launch**, including `--env-file` and `-p` if used. Choose only the command for your instance:

```bash
# Default instance
docker compose run --rm pi pi-retry-packages

# Instance originally launched with --env-file .env.team-a
docker compose --env-file .env.team-a run --rm pi pi-retry-packages
```

This command skips all template copies even if `PI_FORCE_INIT=true`. It retries only recorded failures that still match `pi-defaults/packages.txt` in the image, drops unmatched entries and returns a nonzero exit code if any retry fails.

## Persistence and access

| Default volume | Container path | Contents |
|---|---|---|
| `pi-data` | `/home/vault/.pi/agent` | Settings, credentials, sessions, packages, extensions, skills, MCP |
| `tools` | `/home/vault/tools` | Tools, dependencies, browser profiles |

- Pi can install tools and dependencies in the volumes for use across restarts.
- Use [separate volumes](#parallel-instances-with-separate-storage) when running multiple instances or testing branches with different bundled defaults.
- Writable mounts allow host file changes and deletion. The agent and packages can access them, credentials and the network; use trusted packages and projects.
- Read-only references are mounted at `/readonly`.
- Compose drops all Linux capabilities and sets `no-new-privileges`. Playwright and Chromium run inside the same container as Pi. Only browse trusted sites.
- Host MCP servers may be reachable through `host.docker.internal`.
- Root `AGENTS.md` governs this repository; `pi-defaults/config/AGENTS.md` provides global Pi instructions.
