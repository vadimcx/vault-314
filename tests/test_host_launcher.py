"""Exercise the two-option host launcher without images, a daemon or host volumes."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONFIG = '{"services":{"pi":{"image":"pi:test","environment":{"PI_FORCE_INIT":"%s","API_KEY":"hidden-value"}},"orca":{"image":"orca:test"}},"volumes":{"pi-agent-data":{"name":"custom_agent"}}}'
MOCK = r'''#!/usr/bin/env bash
set -eu
printf '%s\n' "$*" >> "$TMP/calls"
[[ $PWD == "$ROOT" ]] || exit 99
case "$*" in
    'compose version') exit "${COMPOSE_STATUS:-0}" ;;
    'info --format {{.ServerVersion}}') exit "${DAEMON_STATUS:-0}" ;;
    'compose --profile orca config --format json') echo "$CONFIG" ;;
    'image inspect pi:test') exit "${NO_PI:-0}" ;;
    'image inspect orca:test') exit "${NO_ORCA:-0}" ;;
    'volume inspect custom_agent') [[ -d $TMP/data ]] ;;
    'run --rm --pull never --network none --read-only --mount type=volume,source=custom_agent,target=/data,readonly,volume-nocopy --entrypoint sh '* )
        script=${!#}; sh -ec "${script/cd \/data/cd \"\$TMP\/data\"}" ;;
    'compose --profile orca ps --status running --quiet orca') echo "${EXISTING:-}" ;;
    'compose build pi'|'compose --profile orca build orca') echo 'Build output'; exit "${BUILD_STATUS:-0}" ;;
    'compose run --rm --pull never pi') exit 17 ;;
    'compose --profile orca up -d --no-build --pull never orca') echo 'Start output' ;;
    'compose --profile orca ps --all --quiet orca') echo id ;;
    'inspect -f {{.State.StartedAt}} id') echo '2026-01-02T03:04:05.123456789Z' ;;
    'inspect -f '*'.HostConfig.PortBindings'*' id') echo '7878/tcp' ;;
    'inspect -f {{.State.Running}} id') echo "${RUNNING:-true}" ;;
    'exec id bash -c '*'/dev/tcp/127.0.0.1/'*' -- 7878')
        [[ ${READY:-yes} == yes || ( ${READY:-} == afterlog && -e $TMP/logged ) ]] ;;
    'logs --since 2026-01-02T03:04:05.123456789Z '*id)
        echo 'Current startup log'; : > "$TMP/logged"
        if [[ $* == *--follow* && ${RUNNING:-true} == true ]]; then exec sleep 15; fi ;;
    *) echo "Unexpected mock call: $*" >&2; exit 99 ;;
esac
'''


class HostLauncherTests(unittest.TestCase):
    def run_menu(self, choices='', *, files=(), force='false', docker=True, **extra):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            if files is not None:
                (folder / 'data').mkdir()
                for name in files:
                    (folder / 'data' / name).touch()
            for cli in ('bash', 'sh', 'jq', 'dirname', 'find', 'sleep'):
                (folder / cli).symlink_to(shutil.which(cli))
            if docker:
                (folder / 'docker').write_text(MOCK)
                (folder / 'docker').chmod(0o755)
            env = {**os.environ, 'PATH': tmp, 'TMP': tmp, 'ROOT': str(ROOT),
                   'CONFIG': CONFIG % force, 'ORCA_START_TIMEOUT': '3', **extra}
            r = subprocess.run([ROOT / 'start.sh'], cwd=tmp, env=env, input=choices,
                               text=True, capture_output=True, timeout=6)
            calls = folder / 'calls'
            self.assertNotIn('hidden-value', r.stdout + r.stderr)
            return r, calls.read_text() if calls.exists() else ''

    def test_setup_labels_and_readonly_preflight(self):
        for files, force, setup in [(None, 'false', True), ([], 'false', True),
                                    (['.pi-initializing'], 'false', True),
                                    (['settings.json'], 'false', False),
                                    (['.pi-initialized'], 'false', False),
                                    (['.pi-initialized'], 'true', True)]:
            with self.subTest(files=files, force=force):
                r, calls = self.run_menu(files=files, force=force)
                self.assertEqual(r.returncode, 0, r.stderr)
                verb = 'Set up and run' if setup else 'Run'
                self.assertIn(f'1) {verb} Pi\n2) {verb} Orca server', r.stdout)
                self.assertNotIn('3)', r.stdout)
                self.assertNotIn(' build ', calls)
                self.assertNotIn('compose run ', calls)
                self.assertNotIn(' up ', calls)
                if files is None:
                    self.assertNotIn('--mount', calls)

    def test_build_only_selected_missing_image(self):
        r, calls = self.run_menu('1\n', files=['auth.json'], NO_PI='1')
        self.assertIn('1) Build and run Pi\n2) Run Orca server', r.stdout)
        self.assertIn('Build output', r.stdout)
        self.assertIn('compose build pi\n', calls)
        self.assertNotIn(' build orca', calls)
        self.assertEqual(r.returncode, 17, r.stderr)
        r, calls = self.run_menu('1\n', files=['auth.json'], NO_ORCA='1')
        self.assertIn('1) Run Pi\n2) Build and run Orca server', r.stdout)
        self.assertNotIn(' build ', calls)
        self.assertEqual(r.returncode, 17, r.stderr)

    def test_failed_build_does_not_launch(self):
        r, calls = self.run_menu('2\n', files=None, NO_ORCA='1', BUILD_STATUS='2')
        self.assertEqual(r.returncode, 2)
        self.assertIn(' build orca', calls)
        self.assertNotIn(' up ', calls)
        self.assertNotIn('pair --address', r.stdout)

    def test_new_server_streams_until_ready_then_returns_to_shell(self):
        r, calls = self.run_menu('2\n', files=None, NO_PI='1', NO_ORCA='1', READY='afterlog')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(' build orca', calls)
        self.assertNotIn(' build pi', calls)
        self.assertIn(' up -d ', calls)
        self.assertIn('--follow id', calls)
        self.assertLess(r.stdout.index('Current startup log'), r.stdout.index('pair --address'))
        self.assertIn('You can close this terminal', r.stdout)
        self.assertEqual(r.stdout.count('Selection:'), 1)
        self.assertNotIn('orca-ide pair', calls)

    def test_already_running_is_info_only(self):
        r, calls = self.run_menu('2\n', EXISTING='id')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('2) Show Orca connection info', r.stdout)
        self.assertIn('docker compose exec orca orca-ide pair --address 127.0.0.1', r.stdout)
        for action in [' build ', ' up ', 'logs --since', 'orca-ide pair']:
            self.assertNotIn(action, calls)

    def test_fast_start_still_prints_current_logs(self):
        r, calls = self.run_menu('2\n')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Current startup log', r.stdout)
        self.assertNotIn('--follow id', calls)

    def test_stopped_or_timed_out_does_not_claim_success(self):
        for running, error in [('false', 'Orca stopped'), ('true', 'not ready after 0s')]:
            with self.subTest(running=running):
                r, calls = self.run_menu('2\n', READY='no', RUNNING=running, ORCA_START_TIMEOUT='0')
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn(error, r.stderr)
                self.assertNotIn('pair --address', r.stdout)
                if running == 'false':
                    self.assertIn('Current startup log', r.stdout)
                self.assertNotIn(' stop ', calls)

    def test_invalid_input_and_eof(self):
        r, calls = self.run_menu('4\n')
        self.assertEqual(r.returncode, 0)
        self.assertIn('Please enter 1 or 2', r.stdout)
        self.assertNotIn(' build ', calls)

    def test_missing_docker_compose_and_daemon(self):
        for kwargs, error in [({'docker': False}, 'Docker is not installed'),
                              ({'COMPOSE_STATUS': '1'}, 'Docker Compose is unavailable'),
                              ({'DAEMON_STATUS': '1'}, 'Cannot reach the Docker daemon')]:
            with self.subTest(error=error):
                r, _ = self.run_menu(**kwargs)
                self.assertEqual(r.returncode, 1)
                self.assertIn(error, r.stderr)
