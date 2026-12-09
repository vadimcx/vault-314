#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

fail() { printf '[start] %s\n' "$1" >&2; exit 1; }
compose=(docker compose --profile orca)
command -v docker >/dev/null || fail 'Docker is not installed or is not on PATH.'
docker compose version >/dev/null 2>&1 || fail 'Docker Compose is unavailable.'
command -v jq >/dev/null || fail 'The host menu requires jq to read Compose settings.'
docker info --format '{{.ServerVersion}}' >/dev/null || fail 'Cannot reach the Docker daemon.'

# Extract only public fields; the complete resolved configuration can contain credentials.
settings=$("${compose[@]}" config --format json | jq -er '
    [.services.pi.image, .services.orca.image, .volumes["pi-agent-data"].name,
     .services.pi.environment.PI_FORCE_INIT] | @tsv')
IFS=$'\t' read -r pi_image orca_image volume force <<<"$settings"

has_image() { docker image inspect "$1" >/dev/null 2>&1; }
running_orca() { "${compose[@]}" ps --status running --quiet orca; }

# Only inspect an existing volume, using a local image, no network, no host
# mounts and no init entrypoint. Treat legacy nonempty data like pi-init does.
needs_setup=false
probe_image=
pi_build=false; orca_build=false
if has_image "$orca_image"; then probe_image=$orca_image; else orca_build=true; fi
if has_image "$pi_image"; then probe_image=$pi_image; else pi_build=true; fi
if [[ $force == true ]] || ! docker volume inspect "$volume" >/dev/null 2>&1; then
    needs_setup=true
elif [[ -n $probe_image ]]; then
    state=$(docker run --rm --pull never --network none --read-only \
        --mount "type=volume,source=$volume,target=/data,readonly,volume-nocopy" \
        --entrypoint sh "$probe_image" -ec '
            cd /data
            if [ -e .pi-initialized ] || [ -L .pi-initialized ]; then echo ready
            elif [ -f .pi-initializing ]; then echo setup
            elif [ -n "$(find . -mindepth 1 -maxdepth 1 -printf x -quit)" ]; then echo ready
            else echo setup; fi')
    if [[ $state == setup ]]; then needs_setup=true; fi
fi

label() {
    if [[ $needs_setup == true ]]; then printf 'Set up and run %s' "$1"
    elif [[ $2 == true ]]; then printf 'Build and run %s' "$1"
    else printf 'Run %s' "$1"; fi
}

connection_info() {
    printf '%s\n' 'Orca is running in the background.' '' \
        'To connect a new desktop client, run:' \
        '  docker compose exec orca orca-ide pair --address 127.0.0.1' \
        'Then paste the private link into Orca Desktop → Add server.' '' \
        'You can close this terminal. Orca will keep running.'
}

# Test the actual listener inside the selected container, not the Docker host's
# port proxy or a possibly stale initialization message from a previous run.
ready() { docker exec "$1" bash -c ': >/dev/tcp/127.0.0.1/"$1"' -- "$2" >/dev/null 2>&1; }

follow_start() (
    local id=$1 existing=$2 timeout=${ORCA_START_TIMEOUT:-600} started port log_pid
    [[ $timeout =~ ^(0|[1-9][0-9]*)$ ]] || fail 'ORCA_START_TIMEOUT must be a nonnegative integer.'
    started=$(docker inspect -f '{{.State.StartedAt}}' "$id")
    port=$(docker inspect -f '{{range $port, $bindings := .HostConfig.PortBindings}}{{$port}}{{end}}' "$id")
    port=${port%/tcp}
    [[ $port =~ ^[0-9]+$ ]] || fail 'Cannot determine the Orca container port.'
    if ready "$id" "$port"; then
        if [[ $existing == false ]]; then docker logs --since "$started" "$id"; fi
        return 0
    fi

    docker logs --since "$started" --follow "$id" &
    log_pid=$!
    trap 'kill "$log_pid" 2>/dev/null || :; wait "$log_pid" 2>/dev/null || :' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    SECONDS=0
    while ! ready "$id" "$port"; do
        if [[ $(docker inspect -f '{{.State.Running}}' "$id") != true ]]; then
            wait "$log_pid" || :  # let the last lines reach the terminal
            fail 'Orca stopped during startup.'
        fi
        if (( SECONDS >= timeout )); then
            fail "Orca is not ready after ${timeout}s. Check 'docker compose logs orca'."
        fi
        sleep 1
    done
)

id=$(running_orca)
orca_label=$(label 'Orca server' "$orca_build")
if [[ -n $id ]]; then orca_label='Show Orca connection info'; fi
printf '%s\n' '' \
    '__     __  _    _   _  _    _____        _____   _  _  _' \
    '\ \   / / / \  | | | || |  |_   _|      |___ /  / || || |' \
    ' \ \ / / / _ \ | | | || |    | |  ____   |_ \  |  || || |_' \
    '  \ V / / ___ \| |_| || |___ | | |_____| ___) | |  ||__   _|' \
    '   \_/ /_/   \_\\___/ |_____||_|        |____/  |_|   |_|' '' \
    "1) $(label Pi "$pi_build")" "2) $orca_label"
while true; do
    printf 'Selection: '
    IFS= read -r choice || exit 0
    case $choice in
        1) if ! has_image "$pi_image"; then docker compose build pi; fi
           exec docker compose run --rm --pull never pi ;;
        2) break ;;
        *) printf 'Please enter 1 or 2 (Ctrl+C to quit).\n' ;;
    esac
done

# Recheck after user input: an already-running server must not be recreated.
id=$(running_orca)
if [[ -n $id ]]; then
    follow_start "$id" true
else
    if ! has_image "$orca_image"; then "${compose[@]}" build orca; fi
    "${compose[@]}" up -d --no-build --pull never orca
    id=$("${compose[@]}" ps --all --quiet orca)
    [[ -n $id ]] || fail 'Orca container not found after startup.'
    follow_start "$id" false
fi
connection_info
