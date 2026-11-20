# Pi Docker project

- Use English for documentation, comments and user-facing output.
- Never commit or expose secrets. Preserve credentials, sessions and both Docker volumes; never use `docker compose down -v` for upgrades.
- Before changing Docker, initialization, persistence or bundled defaults, read `documentation/architecture.md` and the relevant code and tests.
- Keep `.env.example` and `README.md` in sync with changes to switches and overwrite behavior.
- This file governs the repository. `defaults/AGENTS.md` provides global instructions inside the container.
- Run relevant tests: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`. Test fresh and restored volumes for lifecycle changes; report checks not run.
