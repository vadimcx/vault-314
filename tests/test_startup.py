"""Test the launcher without Docker, API calls or persistent volumes.

Run: python3 -m unittest discover -s tests -v
"""

import errno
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
            "PI_TEST_EXIT_CODE": "0",
            "PI_TEST_UPDATE_EXIT_CODE": "0",
        }

    def launch(self, args=(), choices=None, cwd=None):
        command = [shutil.which("bash"), str(SCRIPT), *args]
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
        sent = False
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
                if not sent and b"Selection: " in output:
                    os.write(master, choices.encode())
                    sent = True
            return process.wait(timeout=1), output.decode(errors="replace")
        finally:
            os.close(master)
            if process.poll() is None:
                process.kill()
            process.wait()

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
            "Selection: 2 Initializing vault-314 ...PI_CWD="
            + str(self.workdir / "My Project"),
            output,
        )
        self.assertIn("|____/  |_|   |_|", output)
        self.assertIn(" Dirs ", output)
        self.assertRegex(output, r"(?m)^  │ +0\) / +1\) Alpha +│\r?\n  │ +2\) My Project +│\r?$")
        self.assertNotIn("\x1b", output)
        self.assertIn(" Actions ", output)
        self.assertIn("r) Resume a session", output)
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
