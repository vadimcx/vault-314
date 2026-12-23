#!/bin/bash
set -euo pipefail

# Interactive launcher only. Initialization belongs to pi-init.
# An alternate workdir is useful when invoking this script outside Docker.
workdir="${PI_WORKDIR:-/workdir}"

if [ "$#" -eq 0 ]; then
    set -- pi
fi

# Explicit commands, piped input and an already chosen working directory must
# retain their normal behavior without an interactive folder prompt.
if [ "$#" -ne 1 ] || [ "$1" != pi ] || \
   [ ! -t 0 ] || [ ! -t 1 ] || [ "$PWD" != "$workdir" ]; then
    exec "$@"
fi

section_rule='──────────────────────'

menu_cell() {
    local width=$1 text=$2
    if (( ${#text} > width )); then
        text=${text:0:width-3}...
    fi
    printf '%-*s' "$width" "$text"
}

menu_row() {
    printf '  │ '
    if (( $# == 2 )); then
        menu_cell 24 "$1"
        printf '   '
        menu_cell 25 "$2"
    else
        menu_cell 52 "$1"
    fi
    printf ' │\n'
}

folder_label() {
    # Set the label without spawning a subshell for every directory.
    local LC_ALL=C
    if [[ $1 == *[![:alnum:]_.\ -]* ]]; then
        printf -v name '%q' "$1"
    else
        name=$1
    fi
}

read_choice() {
    local tty_mode key status=1 LC_ALL=C
    tty_mode=$(stty -g) || return 1
    trap 'stty "$tty_mode"' EXIT
    trap 'exit 129' HUP
    trap 'exit 130' INT
    trap 'exit 143' TERM
    # Echo printable keys ourselves so Enter sends no newline to the terminal.
    stty -icanon -echo min 1 time 0 || exit 1
    choice=
    printf '  Selection: '
    while IFS= read -r -N 1 key; do
        case "$key" in
            $'\n'|$'\r') status=0; break ;;
            $'\004') if [[ -z $choice ]]; then break; fi ;;
            $'\b'|$'\177')
                if [[ -n $choice ]]; then
                    choice=${choice%?}
                    printf '\b \b'
                fi ;;
            [[:print:]]) choice+=$key; printf '%s' "$key" ;;
        esac
    done
    stty "$tty_mode" || exit 1
    trap - EXIT HUP INT TERM
    return "$status"
}

launch_pi() {
    printf ' Initializing ...'
    exec "$@"
}

run_update() {
    local label="$1"
    local status
    shift

    printf '\n[pi-startup] Updating %s...\n' "$label"
    # Do not exec: return to the menu after success or failure.
    # Use an explicit target outside the project to keep updates global.
    if (cd -- "${HOME:-/home/vault}" && pi update "$@"); then
        printf '[pi-startup] %s update completed.\n' "$label"
    else
        status=$?
        printf '[pi-startup] %s update failed (exit %s). Returning to the menu.\n' \
            "$label" "$status" >&2
    fi
}

system_section() {
    local row message color reset
    printf '%s\n' '  ├───────────────── Environment Status ─────────────────┤'
    for row in "${system_lines[@]}"; do
        message=${row#* }
        color= reset=
        if [[ ! -v NO_COLOR && ${TERM:-dumb} != dumb ]]; then
            case ${row%% *} in
                ok) color=$'\033[32m' ;;
                warning) color=$'\033[33m' ;;
                error) color=$'\033[31m' ;;
            esac
            if [[ -n $color ]]; then reset=$'\033[0m'; fi
        fi
        # Pad the visible text, excluding the color codes.
        printf '  │   %s%s%s%*s │\n' "$color" "$message" "$reset" "$((50 - ${#message}))" ''
    done
    printf '  ╰%s──────────%s╯\n' "$section_rule" "$section_rule"
}

# Probe once per interactive menu, never during explicit commands or updates.
system_status=$(
    env -i PATH=/usr/local/bin:/usr/bin:/bin HOME="${HOME:-/home/vault}" \
        PI_DEFAULTS_DIR="${PI_DEFAULTS_DIR:-/opt/pi-defaults}" \
        PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-/opt/ms-playwright}" \
        PLAYWRIGHT_MCP_SANDBOX="${PLAYWRIGHT_MCP_SANDBOX:-true}" \
        timeout -k 1s 5s node "$(dirname "$0")/system-checks.cjs" 2>/dev/null
) || system_status=
mapfile -t system_lines <<< "${system_status:-warning unavailable}"

notice=
while true; do
    # Rescan on each visit so changes made during maintenance are visible.
    folders=("$workdir")
    for directory in "$workdir/"*; do
        # Only direct, accessible, non-hidden directories; no symlinks.
        [ -d "$directory" ] || continue
        [ ! -L "$directory" ] || continue
        [ -r "$directory" ] && [ -x "$directory" ] || continue
        folders+=("$directory")
    done

    # Clear the visible screen before redrawing, leaving scrollback intact.
    if [[ ${TERM:-dumb} != dumb ]]; then
        clear -x 2>/dev/null || true
    fi

    printf '%s\n' '' \
        '__     __  _    _   _  _    _____        _____   _  _  _' \
        '\ \   / / / \  | | | || |  |_   _|      |___ /  / || || |' \
        ' \ \ / / / _ \ | | | || |    | |  ____   |_ \  |  || || |_' \
        '  \ V / / ___ \| |_| || |___ | | |_____| ___) | | ||__   _|' \
        '   \_/ /_/   \_\\___/ |_____||_|        |____/  |_|   |_|' \
        '' \
        "  ┌${section_rule}── Dirs ──${section_rule}┐"
    for index in "${!folders[@]}"; do
        name=/
        if (( index > 0 )); then
            folder_label "${folders[$index]##*/}"
        fi
        printf -v item '%3s) %s' "$index" "$name"
        if (( index % 2 == 1 )); then
            menu_row "$left" "$item"
        elif (( index + 1 < ${#folders[@]} )); then
            left=$item
        else
            menu_row "$item"
        fi
    done
    if (( ${#folders[@]} == 1 )); then
        menu_row '     No work folders found.'
    fi
    printf '%s\n' "  ├${section_rule}─ Actions ${section_rule}┤"
    menu_row '  r) Resume a session'
    menu_row '  d) New dir'
    menu_row '  m) Update model catalogs'
    menu_row '  e) Update extensions (installed Pi packages)'
    menu_row '  c) Cancel'
    system_section
    if [[ -n $notice ]]; then
        printf '  %s\n' "$notice"
        notice=
    fi
    if ! read_choice; then
        printf '\n[pi-startup] Selection cancelled.\n' >&2
        exit 130
    fi

    case "$choice" in
        0) launch_pi "$@" ;;
        r|R) launch_pi "$@" --resume ;;
        d|D)
            printf '\n  Directory name (Enter to cancel): '
            if ! read -r dirname || [[ -z $dirname ]]; then
                continue
            fi
            if [[ $dirname == .* || $dirname == */* || $dirname == *[[:cntrl:]]* ]]; then
                notice='Enter a non-hidden directory name without slashes or control characters.'
                continue
            fi
            directory="$workdir/$dirname"
            if ! mkdir -- "$directory" 2>/dev/null; then
                notice='Cannot create directory. Check the name, permissions and whether it already exists.'
                continue
            fi
            cd -- "$directory"
            launch_pi "$@"
            ;;
        m|M) run_update 'Model catalogs' --models; continue ;;
        e|E) run_update 'Extensions' --extensions; continue ;;
        c|C) printf '\n'; exit 0 ;;
    esac

    # Compare strings instead of evaluating user input as shell arithmetic.
    for index in "${!folders[@]}"; do
        if [ "$choice" = "$index" ]; then
            cd -- "${folders[$index]}"
            launch_pi "$@"
        fi
    done

    notice='Please enter one of the listed numbers or letters.'
done
