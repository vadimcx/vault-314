# vault-314 architecture

**The image owns the software. The volumes own the user data. Defaults are applied once.**

## Runtime components

| Component | Responsibility |
|---|---|
| [Dockerfile](../Dockerfile) | Software versions, Ubuntu, Node.js, Pi, uv, Playwright MCP, Chromium and CLI tools; runs as `vault:vault` |
| [compose.yaml](../compose.yaml) | Project-scoped storage, host mounts, runtime environment and [resource limits](documentation.md#resource-limits) |
| [docker/compose-fragments.yaml](../docker/compose-fragments.yaml) | Selects the seccomp profile with or without the optional `/readonly` bind |
| [docker/init.sh](../docker/init.sh) | Validates sandbox and volume access, sets Git identity, runs setup when needed and executes the command |
| [docker/pi-init.cjs](../docker/pi-init.cjs) | First setup, interrupted setup recovery and pending package installs |
| [docker/startup.sh](../docker/startup.sh) | Interactive [start menu](documentation.md#start-menu) in `/workdir` |
| [pi-defaults/](../pi-defaults/) | Image templates, custom extensions, skills and package declarations |

BuildKit caches APT and npm downloads outside the image. Chromium follows the Playwright version used by MCP. Pi, uv and the user account come after the browser layer so their updates reuse it.

## First setup

1. Only an empty Pi volume starts setup. Validate package declarations and JSON before writing defaults. An interrupted first setup resumes from `.pi-initializing` without replacing existing files.
2. Copy `AGENTS.md`, `mcp.json`, `models.json` and `settings.json` from `config/`, plus `custom-extensions/` and `custom-skills/`. Skip symlinks and conflicts. Queue packages and rename the marker to `.pi-initialized` before installing.
3. Run `pi install` from home with a 60-second timeout per package. Remove each success from `.pi-failed-packages`. Failures warn and retry on later starts only for exact matches in the image's `packages.txt`. Defer installs if `settings.json` is a symlink or non-regular file, since Pi writes registrations there.

Diagnostics go to stderr. Normal starts skip setup. Rebuilds and menu updates never copy templates into existing installations. Unpinned npm packages resolve at installation, not image build.

## Storage and access

Compose uses `COMPOSE_PROJECT_NAME` as the container hostname and to scope both [persistent volumes](documentation.md#container-user-and-volumes), the network and the local image tag. `/workdir` is writable; `/readonly` is mounted only when configured. Host folders must already exist. Never change mount ownership at runtime or remove volumes during updates.

The root `AGENTS.md` governs repository work. `pi-defaults/config/AGENTS.md` supplies Pi's global instructions on first setup. Keep `.env` private and outside the image.

## Security

Compose drops all capabilities and sets `no-new-privileges`. The entrypoint disables core dumps. Pi's built-in MCP client uses the configured Playwright server with a persistent browser profile. Chromium's sandbox is on by default, without an unsandboxed fallback.

The optional [Playwright profile](../docker/seccomp/playwright.json) replaces Docker's policy container-wide. It adds `clone`, `setns` and `unshare` per [Playwright's guidance](https://playwright.dev/docs/docker), plus `chroot` for Chromium, to [Moby a0fa708](https://github.com/moby/profiles/blob/a0fa70805f742f7da15b367770d802ea2a86c68b/seccomp/default.json) ([Apache-2.0](../docker/seccomp/LICENSE)). Review it when upgrading Docker.

`system-checks.cjs` checks mounts, security, browser readiness and storage once per interactive menu in a clean environment with a five-second timeout. It leaves volume permissions to `init.sh` and makes no connectivity requests. `browser-status.cjs` probes only the bundled browser configuration, using a temporary profile. Checks are advisory. Installed packages can access credentials, writable files and the network; use trusted packages and projects.

## Verification

Run `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`. Compose rendering requires the Compose CLI, not a daemon. For lifecycle changes, also verify fresh and restored volumes in disposable Docker projects.
