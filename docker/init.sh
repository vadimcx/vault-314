#!/bin/sh
set -eu

export HOME="${HOME:-/home/vault}"
AGENT_DIR="$HOME/.pi/agent"
export PLAYWRIGHT_MCP_SANDBOX="${PLAYWRIGHT_MCP_SANDBOX:-true}"
case "$PLAYWRIGHT_MCP_SANDBOX" in
    true|false) ;;
    *) echo '[pi-init] Invalid PLAYWRIGHT_MCP_SANDBOX: expected true or false.' >&2; exit 1 ;;
esac
# Keep Chromium crash dumps off host mounts.
ulimit -S -c 0

# Never change ownership of mounted data at runtime.
for dir in "$AGENT_DIR" "$HOME/tools"; do
    if [ ! -e "$dir" ] && [ ! -L "$dir" ]; then continue; fi
    if [ -L "$dir" ] || [ ! -d "$dir" ] || [ ! -r "$dir" ] || [ ! -w "$dir" ] || [ ! -x "$dir" ]; then
        echo "[pi-init] Cannot access $dir. Check AGENT_UID, AGENT_GID and volume permissions." >&2
        exit 1
    fi
done

# The container home is recreated independently of the Pi volume.
if [ -n "${GIT_USER_NAME:-}" ]; then
    git config --file "$HOME/.gitconfig" user.name "$GIT_USER_NAME"
fi
if [ -n "${GIT_USER_EMAIL:-}" ]; then
    git config --file "$HOME/.gitconfig" user.email "$GIT_USER_EMAIL"
fi

# Normal starts need no Node helper. Reserve stdout for the requested command.
if [ ! -e "$AGENT_DIR/.pi-initialized" ] || [ -e "$AGENT_DIR/.pi-failed-packages" ]; then
    node "$(dirname "$0")/pi-init.cjs" >&2
fi
exec "$@"
