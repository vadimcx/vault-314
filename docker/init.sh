#!/bin/sh
set -eu

# Configuration
AGENT_DIR="${HOME:-/home/pi}/.pi/agent"
TOOLS_DIR="${HOME:-/home/pi}/tools"
DEFAULTS_DIR="${PI_DEFAULTS_DIR:-/opt/pi-defaults}"
INSTALL_DEFAULT_PACKAGES="${PI_INSTALL_DEFAULT_PACKAGES:-true}"
INSTALL_CUSTOM_EXTENSIONS="${PI_INSTALL_CUSTOM_EXTENSIONS:-true}"
INSTALL_CUSTOM_SKILLS="${PI_INSTALL_CUSTOM_SKILLS:-true}"
INSTALL_GLOBAL_AGENTS="${PI_INSTALL_GLOBAL_AGENTS:-true}"
INSTALL_DEFAULT_MCP="${PI_INSTALL_DEFAULT_MCP:-true}"
INSTALL_DEFAULT_MODELS="${PI_INSTALL_DEFAULT_MODELS:-true}"
INSTALL_DEFAULT_SETTINGS="${PI_INSTALL_DEFAULT_SETTINGS:-true}"
FORCE_INIT="${PI_FORCE_INIT:-false}"
INIT_MARKER="$AGENT_DIR/.pi-initialized"
INIT_PENDING="$AGENT_DIR/.pi-initializing"

validate_boolean() {
    case "$2" in
        true|false) ;;
        *) printf '[pi-init] Invalid %s: expected true or false.\n' "$1" >&2; exit 1 ;;
    esac
}

validate_boolean PI_INSTALL_DEFAULT_PACKAGES "$INSTALL_DEFAULT_PACKAGES"
validate_boolean PI_INSTALL_CUSTOM_EXTENSIONS "$INSTALL_CUSTOM_EXTENSIONS"
validate_boolean PI_INSTALL_CUSTOM_SKILLS "$INSTALL_CUSTOM_SKILLS"
validate_boolean PI_INSTALL_GLOBAL_AGENTS "$INSTALL_GLOBAL_AGENTS"
validate_boolean PI_INSTALL_DEFAULT_MCP "$INSTALL_DEFAULT_MCP"
validate_boolean PI_INSTALL_DEFAULT_MODELS "$INSTALL_DEFAULT_MODELS"
validate_boolean PI_INSTALL_DEFAULT_SETTINGS "$INSTALL_DEFAULT_SETTINGS"
validate_boolean PI_FORCE_INIT "$FORCE_INIT"

log() {
    printf '[pi-init] %s\n' "$*"
}

# Existing data without a marker may come from an older installation. Never
# overwrite it automatically; an explicit update can initialize it later.
if [ "$FORCE_INIT" = false ] && [ -d "$AGENT_DIR" ]; then
    if [ -e "$INIT_MARKER" ] || [ -L "$INIT_MARKER" ]; then
        log "Existing installation detected; skipping initialization."
        exec "$@"
    fi
    if [ ! -f "$INIT_PENDING" ] && [ -n "$(find "$AGENT_DIR" -mindepth 1 -print -quit)" ]; then
        log "Existing agent data detected; skipping initialization. Use PI_FORCE_INIT=true to update explicitly."
        exec "$@"
    fi
fi

# Mark an unfinished first setup so a failed initialization can be retried.
mkdir -p "$AGENT_DIR"
if [ ! -e "$INIT_PENDING" ] && [ ! -L "$INIT_PENDING" ]; then
    (umask 077; : > "$INIT_PENDING")
fi

# Persistent directories
mkdir -p \
    "$AGENT_DIR/extensions" \
    "$AGENT_DIR/skills" \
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

# Custom extensions
if [ "$INSTALL_CUSTOM_EXTENSIONS" = true ]; then
    log "Installing custom extensions (overwriting matching files)..."
    sync_defaults "$DEFAULTS_DIR/custom-extensions" "$AGENT_DIR/extensions"
else
    log "Skipping custom extension installation and overwrites."
fi

# Custom skills
if [ "$INSTALL_CUSTOM_SKILLS" = true ]; then
    log "Installing custom skills (overwriting matching files)..."
    sync_defaults "$DEFAULTS_DIR/custom-skills" "$AGENT_DIR/skills"
else
    log "Skipping custom skill installation and overwrites."
fi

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

# Default packages
PACKAGE_FILE="$DEFAULTS_DIR/packages.txt"

if [ "$INSTALL_DEFAULT_PACKAGES" = false ]; then
    log "Skipping automatic installation and updates of default Pi packages."
elif [ -f "$PACKAGE_FILE" ]; then
    log "Installing or updating declared external Pi packages..."

    while IFS= read -r line || [ -n "$line" ]; do

        # Trim whitespace and CRLF.
        line=$(printf '%s' "$line" |
            tr -d '\r' |
            sed 's/^[[:space:]]*//;s/[[:space:]]*$//')

        case "$line" in
            ""|\#*) continue ;;
        esac

        case "$line" in
            npm:*|git:*) ;;
            *)
                log "Invalid package source: $line"
                exit 1
                ;;
        esac

        # Refresh declared sources, including already configured packages.
        log "Installing or updating package: $line"
        if pi install "$line"; then
            :
        else
            status=$?
            printf '[pi-init] Warning: failed to install or update %s (exit %s); continuing startup.\n' "$line" "$status" >&2
        fi

    done < "$PACKAGE_FILE"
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
