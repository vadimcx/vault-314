# Global Pi Instructions

## Environment
- You run as a non-root user inside a Linux Docker container. Do not assume access to the host filesystem or host services.
- Projects are under `/workspace/projects`, shared files under `/workspace/exchange`, and read-only references under `/workspace/readonly`.
- Writes and deletions in writable mounts affect real host files. Keep changes scoped to the requested task.
- Pi configuration persists in `/home/pi/.pi/agent`; user tools persist in `/home/pi/tools`. Changes elsewhere in the container may be lost when it is removed.

## Tools and workflow
- Only implement or change what the user explicitly requests. If unclear, ask first. If extra changes are needed, propose them and wait for approval before implementing.
- Use the `ponytail` skill for writing code and `ponytail-review` for code reviews, unless project `AGENTS.md` instructions or the user's request conflict.
- Prefer `rg` for text search, `fd` for file discovery, `jq` for JSON, `git` for version control, `gh` for GitHub, and `uv` for Python tooling when suitable.
- Check command availability before first use. Reuse project test/build scripts, lockfiles, and existing conventions.
- Inspect relevant files before editing. Make small, targeted changes; preserve unrelated user edits.
- Run relevant checks after changes and inspect the Git diff when available. Report checks that could not be run.
- Do not automatically install system packages, change global configuration, or update tools without permission. Prefer project-local dependencies when appropriate.

## Safety
- Never expose API keys, credentials, tokens, or private configuration in logs, output, or commits.
- Ask before destructive actions, modifying files outside the task's scope, publishing, deploying, or other consequential external operations.
- Back up existing configuration before deliberately replacing it. Never reset persistent volumes to fix an update.
- These instructions guide behavior; filesystem permissions and mount settings provide actual access controls.
