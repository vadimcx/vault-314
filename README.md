# vault-314

Run [Orca Server](https://orca.dev/docs/remote-servers) and Pi in one non-root Docker container. Orca Desktop on your host manages projects, sessions and browser tabs. Pi includes web search, subagents and structured questions.

## First start

Install Orca Desktop and Docker with Compose v2.17+ (Linux containers, x64 or ARM64). From this checkout:

```sh
cp -n .env.example .env
```

Set three **existing absolute paths** in `.env`:

| Variable | Container path | Access |
|---|---|---|
| `HOST_WORKDIR` | `/workdir` | Read/write projects |
| `HOST_EXCHANGE` | `/exchange` | Read/write shared files |
| `HOST_READONLY` | `/readonly` | Read-only references |

Keep references outside writable folders. The container runs as `vault:vault` (default `1000:1000`). On Linux, match `AGENT_UID` and `AGENT_GID` to your user if needed. Set a provider key in `.env` or use `/login` in Pi.

For Git commits, optionally set `GIT_USER_NAME` and `GIT_USER_EMAIL` in `.env`. These are container defaults, not login credentials. Repository settings take precedence. Run `docker compose up -d` after changing them.

```sh
docker compose up --build --wait
docker compose exec orca-workspace orca-ide pair --address 127.0.0.1
```

In Orca Desktop, paste the private link into **Settings → Remote Orca Servers → Add Server**. It grants shell access to the container and its writable mounts. On that server, choose **Browse host → Projects** (a shortcut to `/workdir`), open a project and select **Pi**.

For [browser automation](https://orca.dev/docs/browser/overview), choose **Settings → Browser → Remote server workspaces → This device**. Keep Desktop connected. Pi uses Orca's embedded browser, not your personal browser tabs.

## Daily use

```sh
docker compose up -d    # Start without pairing again
docker compose stop     # Keep all three volumes
```

Rebuilds preserve data in `pi-data`, `tools` and `orca-data` when using the example names. An empty `ORCA_VOLUME` also selects `orca-data`, even across Compose projects. Leave `PI_FORCE_INIT=false`: forcing initialization overwrites matching files for enabled `PI_*_ON_INIT` steps, including entire JSON files. See [configuration](.env.example), [maintenance](doc/documentation.md) and [architecture](doc/architecture.md).
