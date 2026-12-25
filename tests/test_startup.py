"""Test the launcher without Docker, API calls or persistent volumes.

Run: python3 -m unittest discover -s tests -v
"""

import errno
import json
import os
from pathlib import Path
import pty
import select
import shutil
import subprocess
import tempfile
import time
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "docker" / "startup.sh"


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.workdir = self.root / "workdir"
        self.workdir.mkdir()
        (self.workdir / "Alpha").mkdir()
        (self.workdir / "My Project").mkdir()
        (self.workdir / ".hidden").mkdir()
        (self.workdir / "Alias").symlink_to(self.workdir / "Alpha")
        (self.workdir / "not-a-directory").write_text("test")
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        self.script = bin_dir / "pi-startup"
        shutil.copyfile(SCRIPT, self.script)
        shutil.copyfile(SCRIPT.with_name("browser-status.cjs"), bin_dir / "browser-status.cjs")
        self.options = self.root / "checks.json"
        self.options.write_text("{}")
        self.network_calls = self.root / "network-calls"
        shutil.copyfile(Path(__file__).with_name("startup-fixture.cjs"), bin_dir / "fixture.cjs")
        self.checker = bin_dir / "system-checks.cjs"
        self.checker.write_text('require("./fixture.cjs");\n' + SCRIPT.with_name(self.checker.name).read_text())
        self.defaults = SCRIPT.parents[1] / "pi-defaults"
        self.mcp = self.root / ".pi/agent/mcp.json"
        self.mcp.parent.mkdir(parents=True)
        pi = bin_dir / "pi"
        pi.write_text(
            '#!/bin/sh\n'
            'if [ "${1:-}" = update ]; then\n'
            '  printf "UPDATE_CWD=%s\\n" "$PWD"\n'
            '  for arg in "$@"; do printf "UPDATE_ARG=%s\\n" "$arg"; done\n'
            '  exit "${PI_TEST_UPDATE_EXIT_CODE:-0}"\n'
            'fi\n'
            'printf "PI_CWD=%s\\n" "$PWD"\n'
            'for arg in "$@"; do printf "PI_ARG=%s\\n" "$arg"; done\n'
            'exit "${PI_TEST_EXIT_CODE:-0}"\n'
        )
        pi.chmod(0o755)
        self.env = {
            "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
            "TERM": "dumb",
            "NO_COLOR": "",
            "HOME": str(self.root),
            "PI_WORKDIR": str(self.workdir),
            "PI_DEFAULTS_DIR": str(self.defaults),
            "PLAYWRIGHT_MCP_SANDBOX": "true",
            "PI_TEST_EXIT_CODE": "0",
            "PI_TEST_UPDATE_EXIT_CODE": "0",
        }

    def launch(self, args=(), choices=None, cwd=None):
        command = [shutil.which("bash"), str(self.script), *args]
        cwd = cwd or self.workdir
        if choices is None:
            result = subprocess.run(
                command, cwd=cwd, env=self.env, input="", text=True,
                capture_output=True, timeout=5,
            )
            return result.returncode, result.stdout + result.stderr

        master, slave = pty.openpty()
        process = subprocess.Popen(
            command, cwd=cwd, env=self.env, stdin=slave, stdout=slave,
            stderr=slave, close_fds=True,
        )
        os.close(slave)
        output = bytearray()
        replies = iter(choices.splitlines(keepends=True))
        prompt_start = 0
        deadline = time.monotonic() + 5
        try:
            while True:
                if time.monotonic() > deadline:
                    self.fail("Launcher timed out: " + output.decode(errors="replace"))
                ready, _, _ = select.select([master], [], [], 0.1)
                if not ready:
                    continue
                try:
                    chunk = os.read(master, 65536)
                except OSError as error:
                    if error.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                output.extend(chunk)
                # Send one reply at a time: the two prompts use different terminal modes.
                if any(output.find(prompt, prompt_start) >= 0 for prompt in
                       (b"Selection: ", b"Directory name (Enter to cancel): ")):
                    prompt_start = len(output)
                    os.write(master, next(replies, "").encode())
            return process.wait(timeout=1), output.decode(errors="replace")
        finally:
            os.close(master)
            if process.poll() is None:
                process.kill()
            process.wait()

    def menu(self, choices="c\n", expected_status=0):
        status, output = self.launch(choices=choices)
        self.assertEqual(status, expected_status, output)
        return output

    def mock_browser(self, failure=""):
        shutil.copyfile(self.defaults / "config/mcp.json", self.mcp)
        for executable in (self.script.parent / "playwright-mcp", self.root / "chromium"):
            executable.touch()
            executable.chmod(0o755)
        module = self.script.parent / "node_modules/playwright/index.js"
        module.parent.mkdir(parents=True, exist_ok=True)
        module.write_text(
            'const fs = require("node:fs");\n'
            'const log = process.env.HOME + "/browser-calls";\n'
            'exports.chromium = { executablePath: () => process.env.HOME + "/chromium",\n'
            '  async launchPersistentContext(profile, options) {\n'
            '  fs.appendFileSync(log, JSON.stringify({profile, options}) + "\\n");\n'
            f'  const failure = {json.dumps(failure)};\n'
            '  if (failure) throw new Error(failure);\n'
            '  return { close: async () => fs.appendFileSync(log, "closed\\n") };\n'
            '} };\n'
        )
        return self.root / "browser-calls"

    def test_browser_probe_uses_sandbox_and_temporary_profile_once(self):
        log = self.mock_browser()
        output = self.menu("m\nc\n")
        self.assertEqual(output.count("0 issues"), 2)
        self.assertEqual(len(self.network_calls.read_text().splitlines()), 1)
        launch, closed = log.read_text().splitlines()
        call = json.loads(launch)
        self.assertEqual(call["profile"], "")
        self.assertIs(call["options"]["chromiumSandbox"], True)
        self.assertIs(call["options"]["headless"], True)
        self.assertEqual(closed, "closed")

    def test_browser_failure_does_not_retry_or_block_pi(self):
        for error, message in [
            ('Check failed: sys_chroot("/proc/self/fdinfo/") == 0\n'
             'Zygote process exited prematurely (namespace sandbox)', "blocked (chroot)"),
            ("Zygote process exited prematurely (namespace sandbox)", "blocked (namespace)"),
            ("Chromium sandboxing failed!", "blocked"),
            ("No usable sandbox!", "blocked"),
            ("missing executable", "failed"),
        ]:
            with self.subTest(error=error):
                log = self.mock_browser(error + " private details")
                output = self.menu("0\n")
                self.assertIn("Browser sandbox: " + message, output)
                self.assertNotIn("0 issues", output)
                self.assertNotIn("private details", output)
                self.assertIn("PI_CWD=", output)
                self.assertEqual(len(log.read_text().splitlines()), 1)
                log.unlink()

    def test_disabled_custom_or_invalid_config_skips_browser_probe(self):
        log = self.mock_browser()
        self.env["PLAYWRIGHT_MCP_SANDBOX"] = "false"
        self.assertIn("0 issues (1 skipped)", self.menu())
        self.env["PLAYWRIGHT_MCP_SANDBOX"] = "true"
        for config in [{"enabled": False}, {"command": "custom"}]:
            self.mcp.write_text(json.dumps({"mcpServers": {"playwright": config}}))
            self.assertIn("0 issues (2 skipped)", self.menu())
        self.mcp.unlink()
        self.assertIn("Playwright: MCP missing", self.menu())
        self.mcp.write_text("invalid private data")
        output = self.menu()
        self.assertIn("Playwright: invalid configuration", output)
        self.assertNotIn("private data", output)
        self.assertFalse(log.exists())

    def test_playwright_failure_skips_sandbox(self):
        log = self.mock_browser()
        binary = self.root / "chromium"
        binary.chmod(0o644)
        self.assertIn("Playwright: Chromium not executable", self.menu())
        binary.unlink()
        output = self.menu()
        self.assertNotIn("0 issues", output)
        self.assertNotIn("skipped", output)
        self.assertIn("Playwright: Chromium missing", output)
        self.assertNotIn("Browser sandbox:", output)
        (self.script.parent / "playwright-mcp").unlink()
        self.assertIn("Playwright: MCP missing", self.menu())
        self.assertFalse(log.exists())

    def test_connectivity_fallback_and_failures(self):
        self.mock_browser()
        self.options.write_text(json.dumps({"fallback": True}))
        self.assertIn("0 issues", self.menu())
        self.assertEqual(self.network_calls.read_text().splitlines(), [
            "HEAD https://registry.npmjs.org/-/ping", "HEAD https://pypi.org/simple/"])
        for problem in ("timeout", "offline"):
            with self.subTest(problem=problem):
                self.options.write_text(json.dumps({problem: True}))
                output = self.menu("0\n")
                self.assertIn("Network: " + problem, output)
                self.assertNotIn("private", output)
                self.assertNotIn("0 issues", output)
                self.assertIn("PI_CWD=", output)

    def test_optional_reference_mount_must_be_read_only_when_present(self):
        self.mock_browser()
        self.options.write_text(json.dumps({"missing": "/readonly"}))
        self.assertIn("0 issues", self.menu())
        self.options.write_text(json.dumps({"writable": True}))
        self.assertIn("Workspace: /readonly mounted writable", self.menu())

    def test_mount_and_security_checks(self):
        self.mock_browser()
        self.options.write_text(json.dumps({"missing": str(self.root / "tools"),
                                            "readonly": str(self.workdir), "seccomp": 0}))
        output = self.menu()
        self.assertNotIn("0 issues", output)
        self.assertIn("Volumes: tools not mounted", output)
        self.assertIn("Workspace: /workdir not writable", output)
        self.assertIn("Security: reduced", output)
        self.options.write_text(json.dumps({"missing": str(self.root / ".pi" / "agent")}))
        self.assertIn("Volumes: pi-data not mounted", self.menu())

    def test_storage_thresholds_and_colors(self):
        self.mock_browser()
        self.env["TERM"] = "xterm-256color"
        del self.env["NO_COLOR"]
        for free, severity, color in [(1024, None, 32), (1023, "low", 33),
                                      (250, "low", 33), (249, "critical", 31)]:
            with self.subTest(free=free):
                self.options.write_text(json.dumps({"free": free}))
                output = self.menu()
                message = f"Storage: {severity} ({free} MiB free)" if severity else "0 issues"
                self.assertIn(f"\x1b[{color}m{message}\x1b[0m", output)
                if severity:
                    self.assertNotIn("0 issues", output)

    def test_checker_failure_does_not_block_menu(self):
        self.checker.write_text('throw new Error("private details");')
        output = self.menu("1\n")
        self.assertIn("unavailable", output)
        self.assertNotIn("private details", output)
        self.assertIn("PI_CWD=", output)

    def test_direct_and_noninteractive_starts_skip_menu_and_probes(self):
        log = self.mock_browser()
        project = self.workdir / "Alpha"
        for options, expected in [
            ({}, f"PI_CWD={self.workdir}"),
            ({"choices": "", "cwd": project}, f"PI_CWD={project}"),
            ({"choices": "", "args": ("pi", "--version")}, "PI_ARG=--version"),
            ({"choices": "", "args": ("/bin/pwd",)}, str(self.workdir)),
        ]:
            with self.subTest(options=options):
                status, output = self.launch(**options)
                self.assertEqual(status, 0, output)
                self.assertIn(expected, output.splitlines())
                self.assertNotIn("Selection:", output)
                self.assertFalse(self.network_calls.exists())
                self.assertFalse(log.exists())

    def test_select_project_and_preserve_pi_exit_status(self):
        long_name = "Z" * 80
        (self.workdir / long_name).mkdir()
        self.env["PI_TEST_EXIT_CODE"] = "42"
        for choice, name in [("2", "My Project"), ("3", long_name)]:
            with self.subTest(name=name):
                output = self.menu(choice + "\n", expected_status=42)
                self.assertIn(f"PI_CWD={self.workdir / name}", output)
                for excluded in ("Alias", ".hidden", "not-a-directory"):
                    self.assertNotIn(excluded, output)

    def test_menu_escapes_terminal_controls_in_project_names(self):
        (self.workdir / "Danger\x1b[2J").mkdir()
        output = self.menu()
        self.assertIn("Danger", output)
        self.assertNotIn("\x1b", output)

    def test_invalid_choice_reprompts_without_shell_evaluation(self):
        marker = self.root / "must-not-exist"
        output = self.menu(f"$(touch {marker})\n99\n1\n")
        self.assertIn("Please enter one of the listed numbers", output)
        self.assertIn(f"PI_CWD={self.workdir / 'Alpha'}", output)
        self.assertFalse(marker.exists())

    def test_start_or_resume_from_workspace(self):
        for choice in ("0", "r"):
            with self.subTest(choice=choice):
                output = self.menu(choice + "\n")
                self.assertIn(f"PI_CWD={self.workdir}\n", output.replace("\r", ""))
                self.assertEqual("PI_ARG=--resume" in output, choice == "r")

    def test_new_dir_creates_folder_and_starts_pi_there(self):
        folder = self.workdir / "New Project"
        output = self.menu("d\nNew Project\n")
        self.assertTrue(folder.is_dir())
        self.assertIn(f"PI_CWD={folder}", output)
        self.assertNotIn("PI_ARG=", output)

    def test_new_dir_rejects_blank_paths_hidden_and_existing_entries(self):
        invalid = ["  ", "../outside", "Alpha/nested", ".secret"]
        existing = ["Alpha", "Alias", "not-a-directory"]
        output = self.menu("".join(f"d\n{name}\n" for name in invalid + existing) + "c\n")
        self.assertNotIn("PI_CWD=", output)
        for name in invalid:
            self.assertFalse((self.workdir / name).exists())

    def test_empty_workspace_allows_repeated_updates_and_cancel(self):
        shutil.rmtree(self.workdir)
        self.workdir.mkdir()
        output = self.menu("m\ne\nM\nE\nC\n")
        self.assertIn("No work folders found", output)
        self.assertIn("m) Update model catalogs", output)
        self.assertIn("e) Update extensions", output)
        self.assertEqual(output.count("UPDATE_ARG=--models"), 2)
        self.assertEqual(output.count("UPDATE_ARG=--extensions"), 2)
        self.assertNotIn("PI_CWD=", output)

    def test_global_updates_return_to_menu_on_success_or_failure(self):
        for choice, target in [("m", "--models"), ("e", "--extensions")]:
            for code, message in [("0", "update completed"), ("7", "update failed (exit 7)")]:
                with self.subTest(choice=choice, code=code):
                    self.env["PI_TEST_UPDATE_EXIT_CODE"] = code
                    output = self.menu(choice + "\n1\n")
                    self.assertIn(f"UPDATE_CWD={self.root}", output.splitlines())
                    self.assertEqual(output.count("UPDATE_ARG=--"), 1)
                    self.assertIn(f"UPDATE_ARG={target}", output)
                    self.assertIn(message, output)
                    self.assertIn(f"PI_CWD={self.workdir / 'Alpha'}", output)


if __name__ == "__main__":
    unittest.main()
