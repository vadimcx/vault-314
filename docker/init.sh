#!/bin/sh
set -eu

export HOME="${HOME:-/home/vault}"
AGENT_DIR="$HOME/.pi/agent"
TOOLS_DIR="$HOME/tools"
ORCA_DIR="$HOME/orca"
FORCE_INIT="${PI_FORCE_INIT:-false}"
ORCA_FORCE_INIT="${ORCA_FORCE_INIT:-false}"

log() {
    printf '[pi-init] %s\n' "$*" >&2
}

validate_boolean() {
    case "$2" in
        true|false) ;;
        *) log "Invalid $1: expected true or false."; exit 1 ;;
    esac
}

validate_boolean PI_DEFAULT_PACKAGES_ON_INIT "${PI_DEFAULT_PACKAGES_ON_INIT:-true}"
validate_boolean PI_CUSTOM_EXTENSIONS_ON_INIT "${PI_CUSTOM_EXTENSIONS_ON_INIT:-true}"
validate_boolean PI_CUSTOM_SKILLS_ON_INIT "${PI_CUSTOM_SKILLS_ON_INIT:-true}"
validate_boolean PI_GLOBAL_AGENTS_ON_INIT "${PI_GLOBAL_AGENTS_ON_INIT:-true}"
validate_boolean PI_DEFAULT_MODELS_ON_INIT "${PI_DEFAULT_MODELS_ON_INIT:-true}"
validate_boolean PI_DEFAULT_SETTINGS_ON_INIT "${PI_DEFAULT_SETTINGS_ON_INIT:-true}"
validate_boolean PI_FORCE_INIT "$FORCE_INIT"
validate_boolean ORCA_FORCE_INIT "$ORCA_FORCE_INIT"

# Keep crash dumps off host mounts.
ulimit -S -c 0

# Never change ownership of mounted data at runtime.
for dir in "$AGENT_DIR" "$TOOLS_DIR" "$ORCA_DIR"; do
    if [ ! -e "$dir" ] && [ ! -L "$dir" ]; then continue; fi
    if [ -L "$dir" ] || [ ! -d "$dir" ] || [ ! -r "$dir" ] || [ ! -w "$dir" ] || [ ! -x "$dir" ]; then
        log "Cannot access $dir. Check AGENT_UID, AGENT_GID and volume permissions."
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

start() {
    if [ "${1:-}" = orca-ide ] && [ "${2:-}" = serve ] && orca-defaults --prepare; then
        if [ "$ORCA_FORCE_INIT" = true ]; then
            orca-defaults --force &
        else
            orca-defaults &
        fi
    fi
    exec "$@"
}

# Skip Pi package and template work on ordinary starts.
mode=init
if [ "${1:-}" = pi-retry-packages ]; then
    mode=retry
elif [ -e "$AGENT_DIR/.pi-initialized" ] || [ -L "$AGENT_DIR/.pi-initialized" ]; then
    if [ "$FORCE_INIT" = false ]; then
        log "Existing installation detected; skipping initialization."
        if [ ! -L "$AGENT_DIR/.pi-failed-packages" ] && [ -s "$AGENT_DIR/.pi-failed-packages" ]; then
            log "Retry failed packages with: docker compose exec orca-workspace pi-init pi-retry-packages"
        fi
        start "$@"
    fi
elif [ ! -d "$AGENT_DIR" ]; then
    mode=first
else
    existing=$(find "$AGENT_DIR" -mindepth 1 -print -quit)
    pending="$AGENT_DIR/.pi-initializing"
    if [ -z "$existing" ]; then
        mode=first
    elif [ ! -L "$pending" ] && [ -f "$pending" ] && grep -Fxq first-setup "$pending"; then
        log "Retrying incomplete first initialization."
    elif [ "$FORCE_INIT" = false ]; then
        log "Existing agent data detected; skipping initialization. Use PI_FORCE_INIT=true to update explicitly."
        start "$@"
    fi
fi

# Reserve stdout for the requested command, including during package installs.
node "$(dirname "$0")/pi-init.cjs" "$mode" >&2
if [ "$mode" = retry ]; then exit 0; fi
start "$@"
