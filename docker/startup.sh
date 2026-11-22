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

# Clear the visible screen once, leaving terminal scrollback intact.
if [[ ${TERM:-dumb} != dumb ]]; then
    clear -x 2>/dev/null || true
fi

section_rule='─────────────────────'

menu_item() {
    printf '  │ %3s) %s\n' "$1" "$2"
}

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
    projects=("$workspace")
    for directory in "$projects_dir/"*; do
        # Only direct, accessible, non-hidden project directories; no symlinks.
        [ -d "$directory" ] || continue
        [ ! -L "$directory" ] || continue
        [ -r "$directory" ] && [ -x "$directory" ] || continue
        projects+=("$directory")
    done

    printf '%s\n' '' \
        '  ╔═══╗╔═══╗         ╔╗                   ╔╗ ╔╗╔═══╗' \
        '  ║╔═╗║║╔═╗║        ╔╝╚╗                  ║║ ║║║╔═╗║' \
        '  ╚╝╔╝║║║ ╚╝╔══╗╔═╗ ╚╗╔╝╔══╗ ╔╗╔═╗ ╔══╗╔═╗║╚═╝║║╚═╝║╔╗' \
        '  ╔═╝╔╝║║ ╔╗║╔╗║║╔╗╗ ║║ ╚ ╗║ ╠╣║╔╗╗║╔╗║║╔╝╚══╗║║╔══╝╠╣' \
        '  ║║╚═╗║╚═╝║║╚╝║║║║║ ║╚╗║╚╝╚╗║║║║║║║║═╣║║    ║║║║   ║║' \
        '  ╚═══╝╚═══╝╚══╝╚╝╚╝ ╚═╝╚═══╝╚╝╚╝╚╝╚══╝╚╝    ╚╝╚╝   ╚╝' \
        '' \
        "  ┌${section_rule} Folders ${section_rule}"
    for index in "${!projects[@]}"; do
        name=/
        if (( index > 0 )); then
            name=${projects[$index]##*/}
            # Show common names as-is; escape anything that could contain terminal controls.
            if [[ "$name" == *[![:alnum:]_.\ -]* ]]; then
                printf -v name '%q' "$name"
            fi
        fi
        if (( index % 2 == 1 )); then
            # shortcut: long rows may wrap; fit names to terminal width if needed.
            printf '  │ %3s) %-24s    %3s) %s\n' "$((index - 1))" "$left" "$index" "$name"
        elif (( index + 1 < ${#projects[@]} )); then
            left=$name
        else
            menu_item "$index" "$name"
        fi
    done
    if (( ${#projects[@]} == 1 )); then
        printf '  │      No project directories found.\n'
    fi
    printf '%s\n' "  ├${section_rule} Actions ${section_rule}"
    menu_item a 'Update model catalogs'
    menu_item b 'Update extensions (installed Pi packages)'
    menu_item c 'Cancel'
    printf '  ╰%s─────────%s\n  Selection: ' "$section_rule" "$section_rule"
    if ! IFS= read -r choice; then
        printf '\n[pi-startup] Selection cancelled.\n' >&2
        exit 130
    fi

    case "$choice" in
        0) exec "$@" ;;
        a|A) run_update 'Model catalogs' --models; continue ;;
        b|B) run_update 'Extensions' --extensions; continue ;;
        c|C) exit 0 ;;
    esac

    # Compare strings instead of evaluating user input as shell arithmetic.
    for index in "${!projects[@]}"; do
        if [ "$choice" = "$index" ]; then
            cd -- "${projects[$index]}"
            exec "$@"
        fi
    done

    printf 'Please enter one of the listed numbers, a, b, or c.\n'
done
