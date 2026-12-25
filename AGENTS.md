# vault-314

**Core principle:** The image owns the software. The volumes own the user data. Defaults are applied once.

- Use English for documentation, comments and user-facing output.
- Never commit or expose secrets. Preserve credentials, sessions and both Docker volumes; never use `docker compose down -v` for upgrades.
- Before changing Docker, initialization, persistence or bundled defaults, read `doc/architecture.md` and the relevant code and tests.
- When repository or configuration changes affect the architecture, update `doc/architecture.md` in the same change. Keep it brief: add or revise only essential details and remove outdated ones.
- Keep `.env.example` limited to instance settings. Document changes briefly in the existing style: quick start in `README.md`, advanced settings in `doc/documentation.md`.
- This file governs the repository. `pi-defaults/config/AGENTS.md` provides global instructions inside the container.
- Run relevant tests: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`. Test fresh and restored volumes for lifecycle changes; report checks not run.
