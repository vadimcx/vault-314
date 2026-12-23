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
        clear = bin_dir / "clear"
        clear.write_text('#!/bin/sh\nprintf "CLEAR_ARG=%s\\n" "$1"\n')
        clear.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
            "TERM": "xterm-256color",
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
        status, output = self.launch(choices="m\nc\n")
        self.assertEqual(status, 0)
        self.assertEqual(output.count("0 issues"), 2)
        self.assertRegex(output, r"(?m)^  ├─{17} Environment Status ─{17}┤\r?\n"
                                 r"  │   0 issues +│\r?\n  ╰─{54}╯\r?$")
        self.assertNotIn("Browser sandbox:", output)
        self.assertNotIn("Network:", output)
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
                status, output = self.launch(choices="0\n")
                self.assertEqual(status, 0)
                self.assertIn("Browser sandbox: " + message, output)
                self.assertNotIn("private details", output)
                self.assertIn("PI_CWD=", output)
                self.assertEqual(len(log.read_text().splitlines()), 1)
                log.unlink()

    def test_no_browser_probe_for_disabled_custom_or_noninteractive_starts(self):
        log = self.mock_browser()
        self.launch()
        self.launch(args=("pi", "--version"), choices="")
        self.launch(cwd=self.workdir / "Alpha", choices="")
        self.assertFalse(self.network_calls.exists())
        self.env["PLAYWRIGHT_MCP_SANDBOX"] = "false"
        self.assertIn("0 issues (1 skipped)", self.launch(choices="c\n")[1])
        self.env["PLAYWRIGHT_MCP_SANDBOX"] = "true"
        for config in [{"enabled": False}, {"command": "custom"}]:
            self.mcp.write_text(json.dumps({"mcpServers": {"playwright": config}}))
            self.assertIn("0 issues (2 skipped)", self.launch(choices="c\n")[1])
        self.mcp.unlink()
        self.assertIn("Playwright: MCP missing", self.launch(choices="c\n")[1])
        self.mcp.write_text("invalid private data")
        output = self.launch(choices="c\n")[1]
        self.assertIn("Playwright: invalid configuration", output)
        self.assertNotIn("private data", output)
        self.assertFalse(log.exists())

    def test_playwright_failure_skips_sandbox(self):
        log = self.mock_browser()
        binary = self.root / "chromium"
        binary.chmod(0o644)
        self.assertIn("Playwright: Chromium not executable", self.launch(choices="c\n")[1])
        binary.unlink()
        output = self.launch(choices="c\n")[1]
        self.assertNotIn("0 issues", output)
        self.assertNotIn("skipped", output)
        self.assertIn("Playwright: Chromium missing", output)
        self.assertNotIn("Browser sandbox:", output)
        (self.script.parent / "playwright-mcp").unlink()
        self.assertIn("Playwright: MCP missing", self.launch(choices="c\n")[1])
        self.assertFalse(log.exists())

    def test_problems_replace_success_summary(self):
        self.mock_browser("Zygote process exited prematurely (namespace sandbox)")
        self.options.write_text(json.dumps({"offline": True}))
        status, output = self.launch(choices="0\n")
        self.assertEqual(status, 0)
        self.assertRegex(output, r"├─+ Environment Status ─+┤\r?\n"
                                 r"  │ +Network: offline +│\r?\n"
                                 r"  │ +Browser sandbox: blocked \(namespace\) +│\r?\n  ╰─+╯")
        self.assertNotIn("private", output)
        self.assertIn("PI_CWD=", output)

    def test_connectivity_fallback_and_timeout(self):
        self.mock_browser()
        self.options.write_text(json.dumps({"fallback": True}))
        self.assertIn("0 issues", self.launch(choices="c\n")[1])
        self.assertEqual(self.network_calls.read_text().splitlines(), [
            "HEAD https://registry.npmjs.org/-/ping", "HEAD https://pypi.org/simple/"])
        self.options.write_text(json.dumps({"timeout": True}))
        self.assertIn("Network: timeout", self.launch(choices="c\n")[1])

    def test_mount_and_security_checks(self):
        self.mock_browser()
        self.options.write_text(json.dumps({"missing": str(self.root / "tools"),
                                            "writable": True, "seccomp": 0}))
        output = self.launch(choices="c\n")[1]
        self.assertNotIn("0 issues", output)
        self.assertIn("Volumes: tools not mounted", output)
        self.assertIn("Workspace: /readonly mounted writable", output)
        self.assertIn("Security: reduced", output)
        self.options.write_text(json.dumps({"missing": str(self.root / ".pi" / "agent")}))
        self.assertIn("Volumes: pi-data not mounted", self.launch(choices="c\n")[1])
        self.options.write_text(json.dumps({"readonly": str(self.workdir)}))
        self.assertIn("Workspace: /workdir not writable", self.launch(choices="c\n")[1])

    def test_storage_thresholds_and_colors(self):
        self.mock_browser()
        del self.env["NO_COLOR"]
        for free, severity, color in [(1024, None, 32), (1023, "low", 33),
                                      (250, "low", 33), (249, "critical", 31)]:
            with self.subTest(free=free):
                self.options.write_text(json.dumps({"free": free}))
                output = self.launch(choices="c\n")[1]
                message = f"Storage: {severity} ({free} MiB free)" if severity else "0 issues"
                self.assertIn(f"\x1b[{color}m{message}\x1b[0m", output)
                if severity:
                    self.assertNotIn("0 issues", output)

    def test_checker_failure_does_not_block_menu(self):
        self.checker.write_text('throw new Error("private details");')
        status, output = self.launch(choices="1\n")
        self.assertEqual(status, 0)
        self.assertIn("unavailable", output)
        self.assertNotIn("private details", output)
        self.assertIn("PI_CWD=", output)

    def test_clears_before_each_menu(self):
        status, output = self.launch(choices="m\nc\n")
        self.assertEqual(status, 0)
        menus = output.split("CLEAR_ARG=-x")
        self.assertEqual(len(menus), 3, output)
        before, first, second = menus
        self.assertEqual(before, "")
        self.assertEqual(first.count(" Dirs "), 1)
        self.assertIn("Model catalogs update completed.", first)
        self.assertEqual(second.count(" Dirs "), 1)

    def test_select_project_with_spaces(self):
        status, output = self.launch(choices="2\n")
        self.assertEqual(status, 0)
        self.assertIn(
            "Selection: 2 Initializing ...PI_CWD="
            + str(self.workdir / "My Project"),
            output,
        )
        self.assertIn("|____/  |_|   |_|", output)
        self.assertIn(" Dirs ", output)
        self.assertRegex(output, r"(?m)^  │ +0\) / +1\) Alpha +│\r?\n  │ +2\) My Project +│\r?$")
        self.assertNotIn("\x1b", output)
        self.assertIn(" Actions ", output)
        self.assertRegex(output, r"r\) Resume a session +│\r?\n  │ +d\) New dir")
        self.assertIn("m) Update model catalogs", output)
        self.assertIn("e) Update extensions (installed Pi packages)", output)
        self.assertIn("c) Cancel", output)
        self.assertIn("Selection:", output)
        self.assertNotIn("Alias", output)
        self.assertNotIn(".hidden", output)
        self.assertNotIn("not-a-directory", output)

    def test_long_folder_names_fit_the_menu_and_remain_selectable(self):
        folder = self.workdir / ("Z" * 80)
        folder.mkdir()
        status, output = self.launch(choices="3\n")
        self.assertEqual(status, 0)
        frame = [line for line in output.splitlines() if line.startswith(("  ┌", "  │", "  ├", "  ╰"))]
        self.assertEqual(len({len(line) for line in frame}), 1)
        self.assertIn("...", output)
        self.assertIn("PI_CWD=" + str(folder), output)

    def test_four_folders_fill_two_rows(self):
        last = self.workdir / "Zulu"
        last.mkdir()
        status, output = self.launch(choices="3\n")
        self.assertEqual(status, 0)
        self.assertRegex(output, r"(?m)^  │ +2\) My Project +3\) Zulu +│\r?$")
        self.assertIn("PI_CWD=" + str(last), output)

    def test_menu_escapes_terminal_controls_in_project_names(self):
        (self.workdir / "Danger\x1b[2J").mkdir()
        status, output = self.launch(choices="c\n")
        self.assertEqual(status, 0)
        self.assertIn("Danger", output)
        self.assertNotIn("\x1b", output)

    def test_invalid_choice_reprompts_without_shell_evaluation(self):
        marker = self.root / "must-not-exist"
        status, output = self.launch(choices=f"$(touch {marker})\n99\n1\n")
        self.assertEqual(status, 0)
        last_menu = output.rsplit("CLEAR_ARG=-x", 1)[-1]
        self.assertIn("Please enter one of the listed numbers", last_menu)
        self.assertIn("PI_CWD=" + str(self.workdir / "Alpha"), output)
        self.assertFalse(marker.exists())

    def test_keep_workdir(self):
        status, output = self.launch(choices="0\n")
        self.assertEqual(status, 0)
        self.assertIn("PI_CWD=" + str(self.workdir), output)

    def test_resume_opens_session_picker(self):
        status, output = self.launch(choices="r\n")
        self.assertEqual(status, 0)
        self.assertIn("PI_ARG=--resume", output)
        self.assertIn("PI_CWD=" + str(self.workdir), output)

    def test_new_dir_creates_folder_and_starts_pi_there(self):
        folder = self.workdir / "New Project"
        status, output = self.launch(choices="d\nNew Project\n")
        self.assertEqual(status, 0)
        self.assertIn("Directory name", output)
        self.assertTrue(folder.is_dir())
        self.assertIn("PI_CWD=" + str(folder), output)
        self.assertNotIn("PI_ARG=", output)

    def test_new_dir_blank_name_returns_to_menu(self):
        status, output = self.launch(choices="D\n  \nc\n")
        self.assertEqual(status, 0)
        self.assertEqual(output.count(" Dirs "), 2)
        self.assertNotIn("PI_CWD=", output)
        self.assertFalse((self.workdir / "  ").exists())

    def test_new_dir_rejects_paths_hidden_and_existing_entries(self):
        names = ["../outside", "Alpha/nested", ".secret", "Alpha", "Alias", "not-a-directory"]
        status, output = self.launch(choices="".join(f"d\n{name}\n" for name in names) + "c\n")
        self.assertEqual(status, 0)
        self.assertEqual(output.count(" Dirs "), len(names) + 1)
        self.assertNotIn("PI_CWD=", output)
        for name in names[:3]:
            self.assertFalse((self.workdir / name).exists())

    def test_cancel_does_not_start_pi(self):
        status, output = self.launch(choices="c\n")
        self.assertEqual(status, 0)
        self.assertNotIn("PI_CWD=", output)

    def test_explicit_workdir_skips_menu(self):
        cwd = self.workdir / "Alpha"
        status, output = self.launch(choices="", cwd=cwd)
        self.assertEqual(status, 0)
        self.assertNotIn("Selection:", output)
        self.assertIn("PI_CWD=" + str(cwd), output)

    def test_explicit_pi_arguments_skip_menu(self):
        status, output = self.launch(args=("pi", "--version"), choices="")
        self.assertEqual(status, 0)
        self.assertNotIn("Selection:", output)
        self.assertIn("PI_ARG=--version", output)

    def test_other_commands_skip_menu(self):
        status, output = self.launch(args=("/bin/pwd",), choices="")
        self.assertEqual(status, 0)
        self.assertNotIn("Selection:", output)
        self.assertIn(str(self.workdir), output)

    def test_noninteractive_start_skips_menu(self):
        status, output = self.launch()
        self.assertEqual(status, 0)
        self.assertNotIn("Selection:", output)
        self.assertNotIn("CLEAR_ARG=", output)
        self.assertIn("PI_CWD=" + str(self.workdir), output)

    def test_empty_workdir_still_offers_menu(self):
        shutil.rmtree(self.workdir)
        self.workdir.mkdir()
        status, output = self.launch(choices="0\n")
        self.assertEqual(status, 0)
        self.assertIn("Selection:", output)
        self.assertIn("0) /", output)
        self.assertIn("No work folders found", output)
        self.assertIn("m) Update model catalogs", output)
        self.assertIn("e) Update extensions", output)
        self.assertIn("PI_CWD=" + str(self.workdir), output)

    def test_model_update_returns_to_menu_before_starting_project(self):
        status, output = self.launch(choices="m\n2\n")
        self.assertEqual(status, 0)
        self.assertIn("UPDATE_ARG=--models", output)
        self.assertNotIn("UPDATE_ARG=--extensions", output)
        self.assertIn("Model catalogs update completed.", output)
        self.assertEqual(output.count(" Dirs "), 2)
        self.assertIn("PI_CWD=" + str(self.workdir / "My Project"), output)
        self.assertIn("UPDATE_CWD=" + str(self.root), output)

    def test_extension_update_returns_to_menu_without_starting_pi(self):
        status, output = self.launch(choices="e\nc\n")
        self.assertEqual(status, 0)
        self.assertIn("UPDATE_ARG=--extensions", output)
        self.assertNotIn("UPDATE_ARG=--models", output)
        self.assertIn("Extensions update completed.", output)
        self.assertEqual(output.count(" Dirs "), 2)
        self.assertNotIn("PI_CWD=", output)

    def test_repeated_updates_without_projects(self):
        shutil.rmtree(self.workdir)
        self.workdir.mkdir()
        status, output = self.launch(choices="99\nm\ne\nM\nE\nC\n")
        self.assertEqual(status, 0)
        self.assertEqual(output.count("UPDATE_ARG=--models"), 2)
        self.assertEqual(output.count("UPDATE_ARG=--extensions"), 2)
        self.assertEqual(output.count(" Dirs "), 6)
        self.assertNotIn("PI_CWD=", output)

    def test_failed_updates_return_to_menu(self):
        self.env["PI_TEST_UPDATE_EXIT_CODE"] = "7"
        for choice, label in (("m", "Model catalogs"), ("e", "Extensions")):
            with self.subTest(choice=choice):
                status, output = self.launch(choices=choice + "\n1\n")
                self.assertEqual(status, 0)
                self.assertIn(label + " update failed (exit 7).", output)
                self.assertNotIn("update completed.", output)
                self.assertEqual(output.count(" Dirs "), 2)
                self.assertIn("PI_CWD=" + str(self.workdir / "Alpha"), output)

    def test_pi_exit_status_is_preserved(self):
        self.env["PI_TEST_EXIT_CODE"] = "42"
        status, _ = self.launch(choices="1\n")
        self.assertEqual(status, 42)


if __name__ == "__main__":
    unittest.main()
