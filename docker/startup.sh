#!/bin/bash
set -euo pipefail

# Interactive launcher only. Initialization belongs to pi-init.
# An alternate workspace root is useful when invoking this script outside Docker.
workspace="${PI_WORKSPACE_DIR:-/workspace}"
projects_dir="$workspace/projects"

if [ "$#" -eq 0 ]; then
    set -- pi
fi

# Explicit commands, piped input and an already chosen working directory must
# retain their normal behavior without an interactive project prompt.
if [ "$#" -ne 1 ] || [ "$1" != pi ] || \
   [ ! -t 0 ] || [ ! -t 1 ] || [ "$PWD" != "$workspace" ]; then
    exec "$@"
fi

run_update() {
    local label="$1"
    local status
    shift

    printf '\n[pi-startup] Updating %s...\n' "$label"
    # Do not exec: return to the launcher after success or failure.
    # The explicit target prevents accidentally updating Pi itself.
    if pi update "$@"; then
        printf '[pi-startup] %s update completed.\n' "$label"
    else
        status=$?
        printf '[pi-startup] %s update failed (exit %s). Returning to the menu.\n' \
            "$label" "$status" >&2
    fi
}

while true; do
    # Rescan on each visit so changes made during maintenance are visible.
    projects=()
    for directory in "$projects_dir/"*; do
        # Only direct, accessible, non-hidden project directories; no symlinks.
        [ -d "$directory" ] || continue
        [ ! -L "$directory" ] || continue
        [ -r "$directory" ] && [ -x "$directory" ] || continue
        projects+=("$directory")
    done

    printf '\n'
    printf '  +------------------------------------------+\n'
    printf '  |                 pi-d1dd1                 |\n'
    printf '  +------------------------------------------+\n'
    printf '\n  Projects\n  --------\n'
    if [ "${#projects[@]}" -eq 0 ]; then
        printf '    No project directories found.\n'
    else
        for index in "${!projects[@]}"; do
            # Shell-escape control characters to prevent terminal injection.
            # Paths themselves remain unchanged in the array.
            printf '    %d) %q\n' "$((index + 1))" "${projects[$index]##*/}"
        done
    fi
    printf '\n  Actions\n  -------\n'
    printf '    0) Start Pi in the workspace\n'
    printf '    m) Update model catalogs\n    e) Update extensions (installed Pi packages)\n'
    printf '    q) Cancel\n\n'
    printf '  Selection: '
    if ! IFS= read -r choice; then
        printf '\n[pi-startup] Selection cancelled.\n' >&2
        exit 130
    fi

    case "$choice" in
        0) exec "$@" ;;
        m|M) run_update 'Model catalogs' --models; continue ;;
        e|E) run_update 'Extensions' --extensions; continue ;;
        q|Q) exit 0 ;;
    esac

    # Compare strings instead of evaluating user input as shell arithmetic.
    for index in "${!projects[@]}"; do
        if [ "$choice" = "$((index + 1))" ]; then
            cd -- "${projects[$index]}"
            exec "$@"
        fi
    done

    printf 'Please enter one of the listed numbers, m, e, or q.\n'
done
