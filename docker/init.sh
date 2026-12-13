#!/bin/sh
set -eu

# Configuration
AGENT_DIR="${HOME:-/home/pi}/.pi/agent"
TOOLS_DIR="${HOME:-/home/pi}/tools"
DEFAULTS_DIR="${PI_DEFAULTS_DIR:-/opt/pi-defaults}"
INSTALL_DEFAULT_PACKAGES="${PI_DEFAULT_PACKAGES_ON_INIT:-true}"
INSTALL_CUSTOM_EXTENSIONS="${PI_CUSTOM_EXTENSIONS_ON_INIT:-true}"
INSTALL_CUSTOM_SKILLS="${PI_CUSTOM_SKILLS_ON_INIT:-true}"
INSTALL_GLOBAL_AGENTS="${PI_GLOBAL_AGENTS_ON_INIT:-true}"
INSTALL_DEFAULT_MCP="${PI_DEFAULT_MCP_ON_INIT:-true}"
INSTALL_DEFAULT_MODELS="${PI_DEFAULT_MODELS_ON_INIT:-true}"
INSTALL_DEFAULT_SETTINGS="${PI_DEFAULT_SETTINGS_ON_INIT:-true}"
FORCE_INIT="${PI_FORCE_INIT:-false}"
INIT_MARKER="$AGENT_DIR/.pi-initialized"
INIT_PENDING="$AGENT_DIR/.pi-initializing"
PACKAGE_FILE="$DEFAULTS_DIR/packages.txt"
FAILED_PACKAGES="$AGENT_DIR/.pi-failed-packages"

validate_boolean() {
    case "$2" in
        true|false) ;;
        *) printf '[pi-init] Invalid %s: expected true or false.\n' "$1" >&2; exit 1 ;;
    esac
}

validate_boolean PI_DEFAULT_PACKAGES_ON_INIT "$INSTALL_DEFAULT_PACKAGES"
validate_boolean PI_CUSTOM_EXTENSIONS_ON_INIT "$INSTALL_CUSTOM_EXTENSIONS"
validate_boolean PI_CUSTOM_SKILLS_ON_INIT "$INSTALL_CUSTOM_SKILLS"
validate_boolean PI_GLOBAL_AGENTS_ON_INIT "$INSTALL_GLOBAL_AGENTS"
validate_boolean PI_DEFAULT_MCP_ON_INIT "$INSTALL_DEFAULT_MCP"
validate_boolean PI_DEFAULT_MODELS_ON_INIT "$INSTALL_DEFAULT_MODELS"
validate_boolean PI_DEFAULT_SETTINGS_ON_INIT "$INSTALL_DEFAULT_SETTINGS"
validate_boolean PI_FORCE_INIT "$FORCE_INIT"

log() {
    printf '[pi-init] %s\n' "$*"
}

warn_failed_packages() {
    printf '%s\n' '[pi-init] Some default packages failed. Retry with: docker compose run --rm pi pi-retry-packages' >&2
}

# Retry only exact sources still declared in the image. Never pass a source
# from the writable failure list directly to Pi.
install_packages() (
    mode=$1
    if [ -L "$FAILED_PACKAGES" ] || { [ -e "$FAILED_PACKAGES" ] && [ ! -f "$FAILED_PACKAGES" ]; }; then
        log "Invalid package retry file: $FAILED_PACKAGES" >&2
        exit 1
    fi
    if [ "$mode" = retry ] && [ ! -s "$FAILED_PACKAGES" ]; then
        log "No failed default packages to retry."
        exit 0
    fi

    failures=$(mktemp "$AGENT_DIR/.pi-failed-packages.XXXXXXXX")
    trap 'rm -f -- "$failures"' EXIT
    while IFS= read -r line || [ -n "$line" ]; do
        line=$(printf '%s' "$line" | tr -d '\r' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
        case "$line" in
            ""|\#*) continue ;;
            npm:*|git:*) ;;
            *) log "Invalid package source: $line"; exit 1 ;;
        esac

        if [ "$mode" = retry ]; then
            grep -Fxq -e "$line" "$FAILED_PACKAGES" || {
                [ "$?" -eq 1 ] && continue
                exit 1
            }
        fi
        log "Installing or updating package: $line"
        if pi install "$line" </dev/null; then
            continue
        else
            status=$?
            printf '%s\n' "$line" >> "$failures"
            printf '[pi-init] Warning: failed to install or update %s (exit %s)\n' "$line" "$status" >&2
        fi
    done < "$PACKAGE_FILE"

    if [ -s "$failures" ]; then
        mv -fT -- "$failures" "$FAILED_PACKAGES"
        warn_failed_packages
        if [ "$mode" = retry ]; then exit 1; fi
    else
        rm -f -- "$FAILED_PACKAGES"
    fi
)

# A package-only retry must never apply templates, even with PI_FORCE_INIT.
if [ "${1:-}" = pi-retry-packages ]; then
    install_packages retry
    exit 0
fi

mkdir -p "$AGENT_DIR"
# Older empty pending markers could also represent failed forced updates.
# Only a setup known to have started on an empty volume may retry automatically.
if [ -e "$INIT_MARKER" ] || [ -L "$INIT_MARKER" ]; then
    if [ "$FORCE_INIT" = false ]; then
        log "Existing installation detected; skipping initialization."
        if [ ! -L "$FAILED_PACKAGES" ] && [ -s "$FAILED_PACKAGES" ]; then
            warn_failed_packages
        fi
        exec "$@"
    fi
elif [ ! -L "$INIT_PENDING" ] && [ -f "$INIT_PENDING" ] && grep -Fxq first-setup "$INIT_PENDING"; then
    log "Retrying incomplete first initialization."
else
    existing=$(find "$AGENT_DIR" -mindepth 1 -print -quit)
    if [ -z "$existing" ]; then
        (umask 077; printf '%s\n' first-setup > "$INIT_PENDING")
    elif [ "$FORCE_INIT" = false ]; then
        log "Existing agent data detected; skipping initialization. Use PI_FORCE_INIT=true to update explicitly."
        exec "$@"
    fi
fi

# Persistent directories
mkdir -p \
    "$TOOLS_DIR/bin" \
    "$TOOLS_DIR/browser" \
    "$TOOLS_DIR/python"

# Add missing files; atomically replace matching files, including JSON.
# Preserve unrelated files, permissions, symlinks and file/directory conflicts.
sync_defaults() {
    SOURCE_DIR="$1" TARGET_DIR="$2" \
    node <<'JS'
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");

const sourceRoot = process.env.SOURCE_DIR;
const targetRoot = process.env.TARGET_DIR;

function log(message) {
  console.log(`[pi-init] ${message}`);
}

function readJSON(file) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {
    // Keep template contents out of errors.
    throw new Error(`Cannot read valid JSON: ${file}`);
  }
}

function ensureDirectory(target) {
  const targetStat = fs.lstatSync(target, { throwIfNoEntry: false });
  if (targetStat && (targetStat.isSymbolicLink() || !targetStat.isDirectory())) {
    throw new Error(`Invalid target directory: ${target}`);
  }
  if (!targetStat) {
    fs.mkdirSync(target, { recursive: true });
  }
}

function syncFile(source, target) {
  const targetStat = fs.lstatSync(target, { throwIfNoEntry: false });
  // Preserve symlinks and non-files.
  if (targetStat && !targetStat.isFile()) {
    log(`Keeping existing symlink or non-file: ${target}`);
    return;
  }

  // Validate JSON before copying.
  if (source.endsWith(".json")) {
    readJSON(source);
  }

  if (!targetStat) {
    try {
      fs.copyFileSync(source, target, fs.constants.COPYFILE_EXCL);
      log(`Added: ${target}`);
    } catch (error) {
      if (error.code !== "EEXIST") {
        throw error;
      }
    }
    return;
  }

  // Replace atomically, preserving permissions.
  const tmp = path.join(path.dirname(target), `.pi-copy-${crypto.randomUUID()}.tmp`);
  try {
    fs.copyFileSync(source, tmp, fs.constants.COPYFILE_EXCL);
    fs.chmodSync(tmp, targetStat.mode & 0o777);
    fs.renameSync(tmp, target);
    log(`Updated: ${target}`);
  } finally {
    if (fs.existsSync(tmp)) {
      fs.unlinkSync(tmp);
    }
  }
}

function syncDirectory(source, target) {
  ensureDirectory(target);
  for (const entry of fs.readdirSync(source, { withFileTypes: true })) {
    const src = path.join(source, entry.name);
    const dst = path.join(target, entry.name);
    if (entry.isSymbolicLink()) {
      log(`Skipping symlink: ${src}`);
    } else if (entry.isDirectory()) {
      const dstStat = fs.lstatSync(dst, { throwIfNoEntry: false });
      if (dstStat && !dstStat.isDirectory()) {
        log(`Keeping existing symlink or non-directory: ${dst}`);
        continue;
      }
      syncDirectory(src, dst);
    } else if (entry.isFile()) {
      syncFile(src, dst);
    }
  }
}

const sourceStat = fs.lstatSync(sourceRoot, { throwIfNoEntry: false });
if (sourceStat?.isSymbolicLink()) {
  log(`Skipping symlink: ${sourceRoot}`);
} else if (sourceStat?.isDirectory()) {
  log(`Checking defaults: ${sourceRoot}`);
  syncDirectory(sourceRoot, targetRoot);
} else if (sourceStat?.isFile()) {
  ensureDirectory(path.dirname(targetRoot));
  syncFile(sourceRoot, targetRoot);
}
JS
}

install_custom_dir() {
    target="$AGENT_DIR/${1}s"
    if [ -L "$target" ] || { [ -e "$target" ] && [ ! -d "$target" ]; }; then
        log "Keeping existing symlink or non-directory: $target"
        return
    fi
    mkdir -p "$target"
    if [ "$2" = true ]; then
        log "Installing custom ${1}s (overwriting matching files)..."
        sync_defaults "$DEFAULTS_DIR/custom-${1}s" "$target"
    else
        log "Skipping custom $1 installation and overwrites."
    fi
}

install_custom_dir extension "$INSTALL_CUSTOM_EXTENSIONS"
install_custom_dir skill "$INSTALL_CUSTOM_SKILLS"

# Default files
install_default_file() {
    if [ "$2" = true ]; then
        log "Installing default file (overwriting existing file): $1"
        sync_defaults "$DEFAULTS_DIR/config/$1" "$AGENT_DIR/$1"
    else
        log "Skipping default file installation and overwrite: $1"
    fi
}

install_default_file AGENTS.md "$INSTALL_GLOBAL_AGENTS"
install_default_file mcp.json "$INSTALL_DEFAULT_MCP"
install_default_file models.json "$INSTALL_DEFAULT_MODELS"
install_default_file settings.json "$INSTALL_DEFAULT_SETTINGS"

if [ "$INSTALL_DEFAULT_PACKAGES" = false ]; then
    log "Skipping automatic installation and updates of default Pi packages."
elif [ -f "$PACKAGE_FILE" ]; then
    install_packages all
fi

# Record completion only after all required initialization steps have succeeded.
# Individual package failures remain warnings and can be retried explicitly.
if [ ! -e "$INIT_MARKER" ] && [ ! -L "$INIT_MARKER" ]; then
    (umask 077; : > "$INIT_MARKER")
fi
if [ -f "$INIT_PENDING" ] && [ ! -L "$INIT_PENDING" ]; then
    rm -f "$INIT_PENDING"
fi
log "Initialization completed."
exec "$@"
