# Architecture

The `vault-314` Compose project has one `orca-workspace` service, which runs the checksum-pinned Linux Orca server and Pi as `vault:vault`. Docker provides an init process, drops all capabilities, sets `no-new-privileges` and uses its default seccomp policy.

## Startup

1. [`pi-init`](../docker/init.sh) checks switches and volume access and applies nonempty `GIT_USER_NAME` and `GIT_USER_EMAIL` to the container’s `~/.gitconfig` on every start. Empty Pi storage initializes once; nonempty storage is preserved unless explicitly reinitialized.
2. [`pi-init.cjs`](../docker/pi-init.cjs) validates enabled [defaults](../pi-defaults/) before copying files and installing packages. It skips symlinks and file/directory conflicts. Interrupted first setup retries automatically; package failures are recorded for [manual retry](documentation.md).
3. The entrypoint marks an empty Orca profile before executing `orca-ide serve`. [`orca-defaults`](../docker/orca-defaults.cjs) then seeds marked profiles in the background through authenticated local RPC, not SQLite. `ORCA_FORCE_INIT=true` uses `--force` on every start, including for existing profiles without a marker. The marker tracks completed steps and the requested profile for a pending forced browser change.
4. `docker compose up --wait` waits for the TCP listener, not for defaults to finish. The port is published only on host loopback (default 6768). Pairing is manual.

Orca launches Pi in the chosen workspace. Pi uses the Orca CLI for tabs rendered by the paired desktop. Network requests, including localhost, go through the server. Disconnecting Desktop removes browser access, not the server.

## Storage

The `vault` account uses `/home/vault`. `AGENT_UID` and `AGENT_GID` default to `1000`. The image provides `~/!workdir` as a symlink to `/workdir` for Orca’s folder picker.

| Volume name in `.env.example` | Mount | Contents |
|---|---|---|
| `pi-data` | `/home/vault/.pi/agent` | Pi credentials, sessions, settings and packages |
| `tools` | `/home/vault/tools` | User tools, runtimes and caches |
| `orca-data` | `/home/vault/orca` | Server identity, pairings and databases in `state/`; managed worktrees in `workspaces/`; `.orca-defaults.json` marks applied defaults |

If unset or blank, `AGENT_VOLUME` and `TOOLS_VOLUME` use project-prefixed names, but `ORCA_VOLUME` always defaults to `orca-data`.

Use a local Docker volume for Orca's SQLite files and Unix sockets. The three [host mounts](../README.md#first-start) are separate. Paired clients and installed packages have the container user's access to credentials, files and the network.
