# vault-314

Run Pi in a non-root Docker container with persistent storage, web search, headless Chromium via Playwright MCP, selectable answers and subagents.

![vault-314 CLI demo](doc/msc/cli.gif)

**The image owns the software. The volumes own the user data. Defaults are applied once.**

## Getting started

Use Docker with BuildKit and Docker Compose v2 or newer, running Linux containers. On Windows, use WSL or equivalent PowerShell commands.

```bash
git clone https://github.com/vadimcx/vault-314.git
cd vault-314
cp -n .env.example .env
```

Set `HOST_WORKDIR` in `.env` to an existing absolute host directory. Everything else is optional.

| Variable | Container path | Access |
|---|---|---|
| `HOST_WORKDIR` | `/workdir` | Read, write, delete |
| `HOST_READONLY` | `/readonly` | Read-only; leave blank to omit |

Keep references outside the writable workspace. On Linux, check [mount permissions](doc/documentation.md#container-user-and-volumes) before building. Use a distinct `COMPOSE_PROJECT_NAME` for each [instance](doc/documentation.md#parallel-instances).

Set a provider API key in `.env` or use `/login` in Pi for supported OAuth providers. Keep `.env` private. `GIT_USER_NAME` and `GIT_USER_EMAIL` set the optional [commit identity](doc/documentation.md#git-commit-identity).

## Launch

Build and start:

```bash
docker compose run --build --rm pi
```

On first launch, Pi copies the bundled defaults and installs [packages](pi-defaults/packages.txt). Failed packages retry automatically on the next start. For later launches:

```bash
docker compose run --rm pi
```

Pick a project in the [start menu](doc/documentation.md#start-menu). Press `e` to update installed packages or `m` to update model catalogs. Neither requires a rebuild.

## Update vault-314 and Pi

```bash
git pull --ff-only
docker compose run --build --rm pi
```

The [Dockerfile](Dockerfile) specifies the software versions. Rebuilding keeps both volumes and does not reapply templates. **Never use `docker compose down -v` for updates.**

## Documentation

- [Usage and settings](doc/documentation.md) — instances, storage, resource limits and browser troubleshooting.
- [Architecture](doc/architecture.md) — startup, security, bundled defaults and tests.
