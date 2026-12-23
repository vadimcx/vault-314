# Maintenance

Run commands from the checkout with your private `.env`.

| Action | Command |
|---|---|
| Check configuration | `docker compose config --quiet` |
| Inspect startup | `docker compose logs --tail 50 orca-workspace` |
| Open Pi directly | `docker compose exec orca-workspace pi` |
| Update Pi packages | `docker compose exec -w /home/vault orca-workspace pi update --extensions` |
| Update model catalogs | `docker compose exec -w /home/vault orca-workspace pi update --models` |
| Retry failed packages only | `docker compose exec orca-workspace pi-init pi-retry-packages` |
| Apply Orca defaults to an existing profile | `docker compose exec orca-workspace orca-defaults --force` |
| Rebuild and start | `docker compose up --build --wait` |

Recreate the service after editing `.env`. `ORCA_FORCE_INIT=true` runs `orca-defaults --force` on every server start. It overwrites only the configured agent settings and browser default, and adds missing MCP servers without replacing existing entries. This is separate from `PI_FORCE_INIT` and does not reset pairings, sessions or volumes.

Close active sessions before updates. To upgrade Orca, override `ORCA_VERSION` in `.env` and add the matching [release](https://github.com/stablyai/orca/releases) checksums for both Linux archives to `docker/orca-<tag>.sha256` before rebuilding.

## Storage and defaults

Stop the service before backing up all three volumes. **Never use `docker compose down -v` for updates.** Keep the project and volume names stable. For an independent installation, use a different project name, port and volume names. Set `ORCA_VOLUME` explicitly: leaving it blank selects `orca-data` regardless of the project name.

An empty Pi volume initializes automatically. To deliberately reapply defaults, back up first, disable unwanted steps in [`.env`](../.env.example), then run:

```sh
docker compose stop
docker compose run --rm -e PI_FORCE_INIT=true orca-workspace true
docker compose up -d
```

Enabled copies replace matching files, not just individual JSON keys. Replacing `settings.json` resets package registrations; installing packages can also edit it. Disabled steps leave existing files alone.
