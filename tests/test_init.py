"""Test initialization with temporary data and a mocked Pi executable."""

import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "docker" / "init.sh"
DEFAULT_FILE_SWITCHES = {
    "AGENTS.md": "PI_GLOBAL_AGENTS_ON_INIT",
    "mcp.json": "PI_DEFAULT_MCP_ON_INIT",
    "models.json": "PI_DEFAULT_MODELS_ON_INIT",
    "settings.json": "PI_DEFAULT_SETTINGS_ON_INIT",
}


class InitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / "home"
        self.agent = self.home / ".pi" / "agent"
        self.defaults = self.root / "pi-defaults"
        self.bin = self.root / "bin"
        for folder in (self.home, self.bin, self.defaults / "config",
                       self.defaults / "custom-extensions", self.defaults / "custom-skills" / "sample"):
            folder.mkdir(parents=True)
        (self.defaults / "config" / "settings.json").write_text(
            json.dumps({"theme": "default", "nested": {"a": 1, "b": 2}, "items": [1]}))
        (self.defaults / "config" / "mcp.json").write_text('{"servers":{"browser":{"enabled":true}}}')
        (self.defaults / "config" / "models.json").write_text('{"providers":{"example":{}}}\n')
        (self.defaults / "config" / "AGENTS.md").write_text("Default global instructions\n")
        (self.defaults / "custom-extensions" / "sample.ts").write_text("default extension\n")
        (self.defaults / "custom-skills" / "sample" / "SKILL.md").write_text("default skill\n")
        (self.defaults / "custom-skills" / "sample" / "support.txt").write_text("support\n")
        (self.defaults / "packages.txt").write_text("npm:example@1\n")
        pi = self.bin / "pi"
        pi.write_text(
            '#!/bin/sh\n'
            'printf "%s\\n" "$*" >> "$HOME/pi-calls"\n'
            'echo "Mock package installation output"\n'
            'if [ "$2" = "${MOCK_PI_FAIL_SOURCE:-}" ]; then exit 7; fi\n'
            'exit "${MOCK_PI_EXIT:-0}"\n'
        )
        pi.chmod(0o755)
        self.env = {**os.environ, "HOME": str(self.home),
                    "PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", ""),
                    "GIT_USER_NAME": "", "GIT_USER_EMAIL": "",
                    "PI_DEFAULTS_DIR": str(self.defaults),
                    "PI_FORCE_INIT": "true",
                    "PI_DEFAULT_PACKAGES_ON_INIT": "true",
                    "PI_CUSTOM_EXTENSIONS_ON_INIT": "true",
                    "PI_CUSTOM_SKILLS_ON_INIT": "true",
                    **{flag: "true" for flag in DEFAULT_FILE_SWITCHES.values()}}

    def run_init(self, *command):
        command = command or ("/bin/echo", "COMMAND_EXECUTED")
        return subprocess.run(["/bin/sh", str(SCRIPT), *command],
                              env=self.env, text=True, capture_output=True, timeout=15)

    def test_initialization_runs_once_on_new_volume(self):
        self.env["PI_FORCE_INIT"] = "false"
        first = self.run_init()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue((self.agent / ".pi-initialized").is_file())
        settings = self.agent / "settings.json"
        settings.write_text('{"custom":true}\n')
        second = self.run_init()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("skipping initialization", second.stderr)
        self.assertEqual(settings.read_text(), '{"custom":true}\n')
        self.assertEqual((self.home / "pi-calls").read_text().splitlines(),
                         ["install npm:example@1"])
        self.env["PI_FORCE_INIT"] = "true"
        updated = self.run_init()
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertEqual(settings.read_bytes(), (self.defaults / "config" / "settings.json").read_bytes())
        self.assertEqual(len((self.home / "pi-calls").read_text().splitlines()), 2)

    def test_git_defaults_apply_on_fresh_and_restored_pi_storage(self):
        self.env.update(PI_FORCE_INIT="false", GIT_USER_NAME="Sample Author",
                        GIT_USER_EMAIL="author@example.org")
        config = self.home / ".gitconfig"
        repo = self.root / "project"
        env = {"HOME": str(self.home), "PATH": self.env["PATH"], "GIT_CONFIG_NOSYSTEM": "1"}

        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), *args], env=env, text=True).strip()

        repo.mkdir()
        git("init", "-q")
        for start in ("fresh", "restored"):
            with self.subTest(start=start):
                result = self.run_init()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("author@example.org", result.stdout + result.stderr)
                self.assertEqual(git("config", "user.name"), "Sample Author")
                self.assertEqual(git("config", "user.email"), "author@example.org")
                if start == "fresh":
                    config.unlink()  # Recreated container home, retained Pi storage.

        git("config", "--local", "user.name", "Project Author")
        self.env.update(GIT_USER_NAME="New Default", GIT_USER_EMAIL="")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("config", "--global", "user.name"), "New Default")
        self.assertEqual(git("config", "user.name"), "Project Author")
        self.assertEqual(git("config", "user.email"), "author@example.org")

    def test_empty_git_defaults_leave_config_untouched(self):
        config = self.home / ".gitconfig"
        config.write_text("[user]\n    name = Keep Me\n")
        before = config.read_bytes()
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(config.read_bytes(), before)

    def test_stdout_belongs_to_requested_command(self):
        self.env["PI_FORCE_INIT"] = "false"
        for start in ("fresh", "existing"):
            with self.subTest(start=start):
                result = self.run_init("/bin/echo", '{"ok":true}')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, '{"ok":true}\n')
                self.assertIn("[pi-init]", result.stderr)
                if start == "fresh":
                    self.assertIn("Mock package installation output", result.stderr)

    def test_invalid_first_setup_writes_nothing(self):
        self.env["PI_FORCE_INIT"] = "false"
        (self.defaults / "config" / "settings.json").write_text("invalid JSON")
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(list(self.home.iterdir()), [])

    def test_failed_first_initialization_is_retried(self):
        self.env["PI_FORCE_INIT"] = "false"
        # Fail after preflight and marker creation, while preparing tools.
        blocked = self.home / "tools" / "bin"
        blocked.parent.mkdir()
        blocked.write_text("not a directory")
        first = self.run_init()
        self.assertNotEqual(first.returncode, 0)
        self.assertTrue((self.agent / ".pi-initializing").is_file())
        self.assertFalse((self.agent / ".pi-initialized").exists())
        blocked.unlink()
        second = self.run_init()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual((self.agent / "settings.json").read_bytes(),
                         (self.defaults / "config" / "settings.json").read_bytes())
        self.assertTrue((self.agent / ".pi-initialized").is_file())
        self.assertFalse((self.agent / ".pi-initializing").exists())

    def test_failed_forced_update_never_turns_restored_data_into_first_setup(self):
        self.agent.mkdir(parents=True)
        settings = self.agent / "settings.json"
        settings.write_text('{"personal":true}\n')
        for marked in (False, True):
            with self.subTest(marked=marked):
                if marked:
                    (self.agent / ".pi-initialized").touch()
                self.env.update(PI_FORCE_INIT="true", PI_DEFAULT_SETTINGS_ON_INIT="false")
                (self.defaults / "packages.txt").write_text("invalid:source\n")
                failed = self.run_init()
                self.assertNotEqual(failed.returncode, 0)
                self.assertFalse((self.agent / ".pi-initializing").exists())
                self.assertFalse(list(self.agent.glob(".pi-failed-packages.*")))

                self.env.update(PI_FORCE_INIT="false", PI_DEFAULT_SETTINGS_ON_INIT="true")
                (self.defaults / "packages.txt").write_text("npm:example@1\n")
                normal = self.run_init()
                self.assertEqual(normal.returncode, 0, normal.stderr)
                self.assertIn("COMMAND_EXECUTED", normal.stdout)
                self.assertEqual(settings.read_text(), '{"personal":true}\n')
                self.assertFalse((self.home / "pi-calls").exists())

    def test_legacy_or_symlink_pending_marker_does_not_authorize_overwrites(self):
        self.env["PI_FORCE_INIT"] = "false"
        self.agent.mkdir(parents=True)
        settings = self.agent / "settings.json"
        settings.write_text('{"personal":true}\n')
        pending = self.agent / ".pi-initializing"
        pending.touch()
        for symlink in (False, True):
            with self.subTest(symlink=symlink):
                if symlink:
                    external = self.root / "external-marker"
                    external.write_text("first-setup\n")
                    pending.unlink()
                    pending.symlink_to(external)
                result = self.run_init()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(settings.read_text(), '{"personal":true}\n')
                self.assertFalse((self.agent / ".pi-initialized").exists())
                self.assertFalse((self.home / "pi-calls").exists())

    def test_existing_unmarked_volume_is_not_modified(self):
        self.env["PI_FORCE_INIT"] = "false"
        self.agent.mkdir(parents=True)
        (self.agent / "settings.json").write_text('{"personal":true}\n')
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Existing agent data detected", result.stderr)
        self.assertEqual((self.agent / "settings.json").read_text(), '{"personal":true}\n')
        self.assertEqual([p.name for p in self.agent.iterdir()], ["settings.json"])
        self.assertFalse((self.home / "pi-calls").exists())

    def test_invalid_force_switch_fails_before_initialization(self):
        self.env["PI_FORCE_INIT"] = "invalid"
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Invalid PI_FORCE_INIT", result.stderr)
        self.assertFalse(self.agent.exists())

    def test_browser_sandbox_defaults_on_and_validates_before_initialization(self):
        self.env["PI_FORCE_INIT"] = "false"
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        self.env["PLAYWRIGHT_MCP_SANDBOX"] = "invalid"
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Invalid PLAYWRIGHT_MCP_SANDBOX", result.stderr)
        self.assertFalse(self.agent.exists())

        for value in (None, "false", "true"):
            with self.subTest(value=value):
                if value is None:
                    self.env.pop("PLAYWRIGHT_MCP_SANDBOX")
                else:
                    self.env["PLAYWRIGHT_MCP_SANDBOX"] = value
                result = self.run_init("printenv", "PLAYWRIGHT_MCP_SANDBOX")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), value or "true")

    def test_entrypoint_is_directly_executable(self):
        entrypoint = self.root / "pi-init"
        shutil.copyfile(SCRIPT, entrypoint)
        shutil.copyfile(SCRIPT.with_name("pi-init.cjs"), self.root / "pi-init.cjs")
        entrypoint.chmod(0o755)
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        result = subprocess.run([str(entrypoint), "/bin/echo", "COMMAND_EXECUTED"],
                                env=self.env, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("COMMAND_EXECUTED", result.stdout)

    def test_empty_bundled_skills_preserve_installed_skills(self):
        shutil.rmtree(self.defaults / "custom-skills" / "sample")
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        self.env["PI_FORCE_INIT"] = "false"
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        skills = self.agent / "skills"
        self.assertEqual(list(skills.iterdir()), [])

        installed = skills / "personal" / "SKILL.md"
        installed.parent.mkdir()
        installed.write_text("Personal skill\n")
        self.env["PI_FORCE_INIT"] = "true"
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(installed.read_text(), "Personal skill\n")

    def test_global_instructions_added_and_existing_instructions_overwritten(self):
        template = SCRIPT.parents[1] / "pi-defaults" / "config" / "AGENTS.md"
        (self.defaults / "config" / "AGENTS.md").write_text(template.read_text())
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        live = self.agent / "AGENTS.md"
        self.assertEqual(live.read_text(), template.read_text())
        live.write_text("My custom global instructions\n")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(live.read_text(), template.read_text())

    def test_fresh_initialization_and_existing_package(self):
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("COMMAND_EXECUTED", result.stdout)
        self.assertEqual((self.agent / "extensions" / "sample.ts").read_text(), "default extension\n")
        self.assertTrue((self.home / "tools" / "browser").is_dir())
        self.assertEqual((self.home / "pi-calls").read_text(), "install npm:example@1\n")
        settings = json.loads((self.agent / "settings.json").read_text())
        settings["packages"] = ["npm:example@1"]
        (self.agent / "settings.json").write_text(json.dumps(settings))
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / "pi-calls").read_text().splitlines(),
                         ["install npm:example@1", "install npm:example@1"])

    def test_existing_filtered_package_is_refreshed_when_settings_copy_is_disabled(self):
        self.env["PI_DEFAULT_SETTINGS_ON_INIT"] = "false"
        self.agent.mkdir(parents=True)
        package = {"source": "npm:example@1", "extensions": ["sample.ts"], "skills": []}
        (self.agent / "settings.json").write_text(json.dumps({"packages": [package]}))
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / "pi-calls").read_text(), "install npm:example@1\n")
        settings = json.loads((self.agent / "settings.json").read_text())
        self.assertEqual(settings["packages"], [package])

    def test_only_declared_packages_are_refreshed(self):
        self.agent.mkdir(parents=True)
        (self.agent / "settings.json").write_text(json.dumps({
            "packages": ["npm:example@latest", "git:github.com/example/tools", "npm:unrelated@latest"]}))
        (self.defaults / "packages.txt").write_text(
            "# Defaults\n\n npm:example@latest \r\ngit:github.com/example/tools\n")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / "pi-calls").read_text().splitlines(),
                         ["install npm:example@latest", "install git:github.com/example/tools"])

    def test_restored_data_preserved_with_settings_copy_disabled_and_repeated_start(self):
        self.env["PI_DEFAULT_SETTINGS_ON_INIT"] = "false"
        (self.agent / "extensions").mkdir(parents=True)
        (self.agent / "skills" / "sample").mkdir(parents=True)
        (self.agent / "extensions" / "sample.ts").write_text("custom extension\n")
        (self.agent / "skills" / "sample" / "SKILL.md").write_text("custom skill\n")
        (self.agent / "settings.json").write_text(json.dumps({
            "theme": "custom", "nested": {"a": 99}, "items": [9], "packages": ["npm:example@1"]}))
        for _ in range(2):
            result = self.run_init()
            self.assertEqual(result.returncode, 0, result.stderr)
        settings = json.loads((self.agent / "settings.json").read_text())
        self.assertEqual(settings["theme"], "custom")
        self.assertEqual(settings["nested"], {"a": 99})
        self.assertEqual(settings["items"], [9])
        self.assertEqual((self.agent / "extensions" / "sample.ts").read_text(), "default extension\n")
        self.assertEqual((self.agent / "skills" / "sample" / "SKILL.md").read_text(), "default skill\n")
        self.assertEqual((self.agent / "skills" / "sample" / "support.txt").read_text(), "support\n")
        self.assertEqual(settings["packages"], ["npm:example@1"])
        self.assertEqual((self.home / "pi-calls").read_text().splitlines(),
                         ["install npm:example@1", "install npm:example@1"])

    def test_default_files_can_each_be_disabled_on_fresh_start(self):
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        for selected, flag in DEFAULT_FILE_SWITCHES.items():
            with self.subTest(file=selected):
                for name in DEFAULT_FILE_SWITCHES:
                    (self.agent / name).unlink(missing_ok=True)
                self.env[flag] = "false"
                result = self.run_init()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse((self.agent / selected).exists())
                for name in DEFAULT_FILE_SWITCHES:
                    if name != selected:
                        self.assertEqual((self.agent / name).read_bytes(),
                                         (self.defaults / "config" / name).read_bytes())
                self.env[flag] = "true"

    def test_default_files_are_independent_and_overwrite_whole_contents(self):
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        self.agent.mkdir(parents=True)
        custom = '{"custom":true,"items":[9]}\n'
        for selected, flag in DEFAULT_FILE_SWITCHES.items():
            with self.subTest(file=selected):
                for name in DEFAULT_FILE_SWITCHES:
                    (self.agent / name).write_text(custom)
                    (self.agent / name).chmod(0o600)
                self.env[flag] = "false"
                for _ in range(2):
                    result = self.run_init()
                    self.assertEqual(result.returncode, 0, result.stderr)
                for name in DEFAULT_FILE_SWITCHES:
                    expected = custom if name == selected else (self.defaults / "config" / name).read_text()
                    self.assertEqual((self.agent / name).read_text(), expected)
                    self.assertEqual((self.agent / name).stat().st_mode & 0o777, 0o600)
                self.env[flag] = "true"
        self.assertFalse(list(self.agent.rglob(".pi-copy-*.tmp")))

    def test_default_file_switches_default_to_true(self):
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        self.agent.mkdir(parents=True)
        for name, flag in DEFAULT_FILE_SWITCHES.items():
            self.env.pop(flag)
            (self.agent / name).write_text("old contents, even invalid JSON\n")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in DEFAULT_FILE_SWITCHES:
            self.assertEqual((self.agent / name).read_bytes(),
                             (self.defaults / "config" / name).read_bytes())

    def test_invalid_default_file_switches_fail_before_initialization(self):
        for flag in DEFAULT_FILE_SWITCHES.values():
            with self.subTest(flag=flag):
                self.env[flag] = "invalid"
                result = self.run_init()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"Invalid {flag}", result.stderr)
                self.assertFalse(self.agent.exists())
                self.assertNotIn("COMMAND_EXECUTED", result.stdout)
                self.env[flag] = "true"

    def test_default_file_copy_preserves_credentials_sessions_and_unlisted_files(self):
        self.agent.mkdir(parents=True)
        preserved = {"auth.json": '{"token":"secret-auth-value"}\n',
                     "sessions/session.jsonl": "secret-session-value\n", "personal.txt": "personal\n"}
        for name, contents in preserved.items():
            target = self.agent / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(contents)
        (self.defaults / "config" / "auth.json").write_text('{"token":"template"}\n')
        (self.defaults / "config" / "unknown.txt").write_text("unlisted\n")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        for name, contents in preserved.items():
            self.assertEqual((self.agent / name).read_text(), contents)
        self.assertFalse((self.agent / "unknown.txt").exists())
        self.assertNotIn("secret-auth-value", result.stdout + result.stderr)
        self.assertNotIn("secret-session-value", result.stdout + result.stderr)

    def test_default_file_symlinks_and_directories_are_preserved(self):
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        self.agent.mkdir(parents=True)
        external = self.root / "external.json"
        external.write_text('{"private":true}\n')
        (self.agent / "settings.json").symlink_to(external)
        missing = self.root / "missing.json"
        (self.agent / "models.json").symlink_to(missing)
        (self.agent / "AGENTS.md").mkdir()
        (self.agent / "AGENTS.md" / "keep.txt").write_text("keep\n")
        source = self.defaults / "config" / "mcp.json"
        source.unlink()
        source.symlink_to(external)
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.agent / "settings.json").is_symlink())
        self.assertEqual(external.read_text(), '{"private":true}\n')
        self.assertTrue((self.agent / "models.json").is_symlink())
        self.assertFalse(missing.exists())
        self.assertEqual((self.agent / "AGENTS.md" / "keep.txt").read_text(), "keep\n")
        self.assertFalse((self.agent / "mcp.json").exists())

    def test_skills_overwrite_recursively_including_entire_json_and_preserve_unrelated_files(self):
        source = self.defaults / "custom-skills" / "sample"
        live = self.agent / "skills" / "sample"
        (source / "nested").mkdir()
        (source / "nested" / "config.json").write_text('{"nested":{"a":1,"b":2},"items":[1]}\n')
        (live / "nested").mkdir(parents=True)
        target = live / "nested" / "config.json"
        target.write_text('{"nested":{"a":99},"items":[9],"custom":true}\n')
        target.chmod(0o600)
        (live / "SKILL.md").write_text("custom skill\n")
        (live / "personal.txt").write_text("keep\n")
        for _ in range(2):
            result = self.run_init()
            self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("SKILL.md", "support.txt", "nested/config.json"):
            self.assertEqual((live / name).read_bytes(), (source / name).read_bytes())
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertEqual((live / "personal.txt").read_text(), "keep\n")
        self.assertFalse(list(self.agent.rglob(".pi-copy-*.tmp")))

    def test_skills_can_be_disabled_on_fresh_start_independently(self):
        self.env["PI_CUSTOM_SKILLS_ON_INIT"] = "false"
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Skipping custom skill installation and overwrites", result.stderr)
        self.assertEqual(list((self.agent / "skills").iterdir()), [])
        self.assertTrue((self.agent / "extensions" / "sample.ts").exists())
        self.assertTrue((self.agent / "settings.json").exists())
        self.assertEqual((self.home / "pi-calls").read_text(), "install npm:example@1\n")

    def test_disabled_skills_preserve_existing_files_and_skip_missing_files_and_invalid_templates(self):
        self.env["PI_CUSTOM_SKILLS_ON_INIT"] = "false"
        live = self.agent / "skills" / "sample"
        live.mkdir(parents=True)
        (live / "SKILL.md").write_text("custom skill\n")
        (live / "config.json").write_text('{"custom":true}\n')
        (self.defaults / "custom-skills" / "sample" / "config.json").write_text("invalid JSON")
        for _ in range(2):
            result = self.run_init()
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((live / "SKILL.md").read_text(), "custom skill\n")
        self.assertEqual((live / "config.json").read_text(), '{"custom":true}\n')
        self.assertFalse((live / "support.txt").exists())

    def test_skill_installation_defaults_to_true(self):
        self.env.pop("PI_CUSTOM_SKILLS_ON_INIT")
        live = self.agent / "skills" / "sample"
        live.mkdir(parents=True)
        (live / "SKILL.md").write_text("old skill\n")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((live / "SKILL.md").read_text(), "default skill\n")
        self.assertEqual((live / "support.txt").read_text(), "support\n")

    def test_invalid_skill_switch_fails_before_initialization(self):
        self.env["PI_CUSTOM_SKILLS_ON_INIT"] = "invalid"
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Invalid PI_CUSTOM_SKILLS_ON_INIT", result.stderr)
        self.assertFalse(self.agent.exists())
        self.assertNotIn("COMMAND_EXECUTED", result.stdout)
        self.assertFalse((self.home / "pi-calls").exists())

    def test_skills_preserve_symlinks_and_file_directory_conflicts(self):
        source = self.defaults / "custom-skills" / "sample"
        live = self.agent / "skills" / "sample"
        live.mkdir(parents=True)
        external = self.root / "external"
        external.mkdir()
        private = external / "private.txt"
        private.write_text("private\n")
        (source / "linked.txt").symlink_to(private)
        (source / "nested").mkdir()
        (source / "nested" / "new.txt").write_text("new\n")
        (live / "nested").symlink_to(external, target_is_directory=True)
        missing = self.root / "missing"
        (live / "SKILL.md").symlink_to(missing)
        (live / "support.txt").mkdir()
        (live / "support.txt" / "keep.txt").write_text("keep\n")
        (source / "conflict").mkdir()
        (source / "conflict" / "new.txt").write_text("new\n")
        (live / "conflict").write_text("keep file\n")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((live / "linked.txt").exists())
        self.assertTrue((live / "nested").is_symlink())
        self.assertEqual(list(external.iterdir()), [private])
        self.assertEqual(private.read_text(), "private\n")
        self.assertTrue((live / "SKILL.md").is_symlink())
        self.assertFalse(missing.exists())
        self.assertEqual((live / "support.txt" / "keep.txt").read_text(), "keep\n")
        self.assertEqual((live / "conflict").read_text(), "keep file\n")

    def test_invalid_skill_json_does_not_replace_existing_file_or_expose_contents(self):
        source = self.defaults / "custom-skills" / "sample" / "config.json"
        source.write_text("invalid JSON: secret-template-value")
        target = self.agent / "skills" / "sample" / "config.json"
        target.parent.mkdir(parents=True)
        target.write_text('{"keep":true}\n')
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.read_text(), '{"keep":true}\n')
        self.assertIn("Cannot read valid JSON:", result.stderr)
        self.assertNotIn("secret-template-value", result.stdout + result.stderr)
        self.assertNotIn("COMMAND_EXECUTED", result.stdout)
        self.assertFalse(list(self.agent.rglob(".pi-copy-*.tmp")))

    def test_restored_top_level_conflicts_do_not_block_initialization(self):
        self.agent.mkdir(parents=True)
        extensions = self.agent / "extensions"
        extensions.write_text("keep\n")
        external = self.root / "external"
        external.mkdir()
        skills = self.agent / "skills"
        skills.symlink_to(external, target_is_directory=True)
        for enabled in ("true", "false"):
            with self.subTest(enabled=enabled):
                self.env["PI_CUSTOM_EXTENSIONS_ON_INIT"] = enabled
                self.env["PI_CUSTOM_SKILLS_ON_INIT"] = enabled
                result = self.run_init()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("COMMAND_EXECUTED", result.stdout)
                self.assertEqual(extensions.read_text(), "keep\n")
                self.assertEqual(skills.readlink(), external)
                self.assertEqual(list(external.iterdir()), [])

    def test_all_install_switches_can_be_disabled_on_fresh_start(self):
        for flag in ("PI_DEFAULT_PACKAGES_ON_INIT", "PI_CUSTOM_EXTENSIONS_ON_INIT",
                     "PI_CUSTOM_SKILLS_ON_INIT", *DEFAULT_FILE_SWITCHES.values()):
            self.env[flag] = "false"
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("COMMAND_EXECUTED", result.stdout)
        self.assertEqual(list((self.agent / "skills").iterdir()), [])
        self.assertEqual(list((self.agent / "extensions").iterdir()), [])
        for name in DEFAULT_FILE_SWITCHES:
            self.assertFalse((self.agent / name).exists())
        self.assertFalse((self.home / "pi-calls").exists())

    def test_custom_extensions_can_be_disabled_on_fresh_start(self):
        self.env["PI_CUSTOM_EXTENSIONS_ON_INIT"] = "false"
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Skipping custom extension installation and overwrites", result.stderr)
        self.assertFalse((self.agent / "extensions" / "sample.ts").exists())
        self.assertTrue((self.agent / "skills" / "sample" / "SKILL.md").exists())
        self.assertTrue((self.agent / "settings.json").exists())
        self.assertEqual((self.home / "pi-calls").read_text(), "install npm:example@1\n")

    def test_disabled_custom_extensions_preserve_files_and_do_not_add_missing_files(self):
        self.env["PI_CUSTOM_EXTENSIONS_ON_INIT"] = "false"
        live = self.agent / "extensions"
        live.mkdir(parents=True)
        (live / "sample.ts").write_text("my extension\n")
        (live / "extra.ts").write_text("my extra extension\n")
        (self.defaults / "custom-extensions" / "new.ts").write_text("new extension\n")
        for _ in range(2):
            result = self.run_init()
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((live / "sample.ts").read_text(), "my extension\n")
        self.assertEqual((live / "extra.ts").read_text(), "my extra extension\n")
        self.assertFalse((live / "new.ts").exists())

    def test_custom_extensions_overwrite_recursively_but_preserve_unrelated_files(self):
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        source = self.defaults / "custom-extensions" / "nested"
        live = self.agent / "extensions" / "nested"
        source.mkdir()
        live.mkdir(parents=True)
        (source / "index.ts").write_text("updated nested extension\n")
        (source / "config.json").write_text('{"items":[1],"enabled":true}\n')
        (source / "new.ts").write_text("new nested file\n")
        (live / "index.ts").write_text("old nested extension\n")
        (live / "config.json").write_text('{"items":[9],"custom":true}\n')
        (live / "extra.ts").write_text("unrelated extension\n")
        for _ in range(2):
            result = self.run_init()
            self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("index.ts", "config.json", "new.ts"):
            self.assertEqual((live / name).read_text(), (source / name).read_text())
        self.assertEqual((live / "extra.ts").read_text(), "unrelated extension\n")
        self.assertFalse((self.home / "pi-calls").exists())
        self.assertFalse(list(self.agent.rglob(".pi-copy-*.tmp")))

    def test_custom_extension_installation_defaults_to_true(self):
        self.env.pop("PI_CUSTOM_EXTENSIONS_ON_INIT")
        live = self.agent / "extensions"
        live.mkdir(parents=True)
        (live / "sample.ts").write_text("old extension\n")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((live / "sample.ts").read_text(), "default extension\n")

    def test_invalid_custom_extension_option_fails_before_initialization(self):
        self.env["PI_CUSTOM_EXTENSIONS_ON_INIT"] = "invalid"
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Invalid PI_CUSTOM_EXTENSIONS_ON_INIT", result.stderr)
        self.assertFalse(self.agent.exists())
        self.assertNotIn("COMMAND_EXECUTED", result.stdout)
        self.assertFalse((self.home / "pi-calls").exists())

    def test_failed_package_install_warns_and_continues_with_other_packages(self):
        (self.defaults / "packages.txt").write_text("npm:example@1\nnpm:other@1\n")
        self.env["MOCK_PI_EXIT"] = "7"
        result = self.run_init()
        self.assertEqual(result.returncode, 0)
        self.assertIn("Warning: failed to install or update npm:example@1 (exit 7)", result.stderr)
        self.assertIn("COMMAND_EXECUTED", result.stdout)
        self.assertEqual((self.home / "pi-calls").read_text().splitlines(),
                         ["install npm:example@1", "install npm:other@1"])

    def test_failed_packages_warn_on_restart_and_retry_without_recopying_defaults(self):
        self.env.update(PI_FORCE_INIT="false", MOCK_PI_FAIL_SOURCE="npm:other@1")
        (self.defaults / "packages.txt").write_text("npm:example@1\n npm:other@1 \r\n")
        first = self.run_init()
        self.assertEqual(first.returncode, 0, first.stderr)
        hint = "same docker compose options as at launch (--env-file or -p, if used), followed by: run --rm pi pi-retry-packages"
        self.assertIn(hint, first.stderr)
        failures = self.agent / ".pi-failed-packages"
        self.assertEqual(failures.read_text(), "npm:other@1\n")
        self.assertEqual(failures.stat().st_mode & 0o777, 0o600)
        settings = self.agent / "settings.json"
        settings.write_text('{"personal":true}\n')
        (self.agent / "AGENTS.md").write_text("My instructions\n")
        calls = self.home / "pi-calls"
        calls.write_text("")

        normal = self.run_init()
        self.assertEqual(normal.returncode, 0, normal.stderr)
        self.assertIn(hint, normal.stderr)
        self.assertEqual(calls.read_text(), "")

        self.env.update(PI_FORCE_INIT="true", PI_DEFAULT_PACKAGES_ON_INIT="false")
        del self.env["MOCK_PI_FAIL_SOURCE"]
        retry = self.run_init("pi-retry-packages")
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(calls.read_text(), "install npm:other@1\n")
        self.assertFalse(failures.exists())
        self.assertEqual(settings.read_text(), '{"personal":true}\n')
        self.assertEqual((self.agent / "AGENTS.md").read_text(), "My instructions\n")

    def test_retry_uses_only_current_declarations_and_keeps_remaining_failures(self):
        self.env["MOCK_PI_EXIT"] = "7"
        manifest = self.defaults / "packages.txt"
        manifest.write_text("npm:example@1\nnpm:other@1\ngit:github.com/example/tools\n")
        self.assertEqual(self.run_init().returncode, 0)
        failures = self.agent / ".pi-failed-packages"
        with failures.open("a") as f:
            f.write("npm:undeclared@1\n")
        manifest.write_text("npm:example@2\nnpm:other@1\ngit:github.com/example/tools\n")
        calls = self.home / "pi-calls"
        calls.write_text("")
        self.env.update(MOCK_PI_EXIT="0", MOCK_PI_FAIL_SOURCE="npm:other@1")
        retry = self.run_init("pi-retry-packages")
        self.assertNotEqual(retry.returncode, 0)
        self.assertEqual(calls.read_text().splitlines(),
                         ["install npm:other@1", "install git:github.com/example/tools"])
        self.assertEqual(failures.read_text(), "npm:other@1\n")
        del self.env["MOCK_PI_FAIL_SOURCE"]
        self.assertEqual(self.run_init().returncode, 0)
        self.assertFalse(failures.exists())

    def test_nonregular_settings_defer_packages_until_safe_retry(self):
        self.agent.mkdir(parents=True)
        settings = self.agent / "settings.json"
        external = self.root / "personal.json"
        external.write_text('{"personal":true}\n')
        settings.symlink_to(external)
        sources = "npm:example@1\nnpm:other@1\n"
        (self.defaults / "packages.txt").write_text(sources)
        failures = self.agent / ".pi-failed-packages"
        calls = self.home / "pi-calls"

        initial = self.run_init()
        self.assertEqual(initial.returncode, 0, initial.stderr)
        self.assertIn("COMMAND_EXECUTED", initial.stdout)
        self.assertIn("skipping package installation", initial.stderr)
        self.assertTrue(settings.is_symlink())
        self.assertEqual(external.read_text(), '{"personal":true}\n')
        self.assertEqual(failures.read_text(), sources)
        self.assertFalse(calls.exists())

        for kind in ("symlink", "dangling", "directory"):
            with self.subTest(settings=kind):
                if kind == "dangling":
                    settings.unlink()
                    settings.symlink_to(self.root / "missing.json")
                elif kind == "directory":
                    settings.unlink()
                    settings.mkdir()
                retry = self.run_init("pi-retry-packages")
                self.assertNotEqual(retry.returncode, 0, retry.stderr)
                self.assertIn("skipping package installation", retry.stderr)
                self.assertEqual(failures.read_text(), sources)
                self.assertFalse(calls.exists())
                self.assertFalse((self.root / "missing.json").exists())

        settings.rmdir()
        settings.write_text('{}\n')
        retry = self.run_init("pi-retry-packages")
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(calls.read_text().splitlines(), ["install npm:example@1", "install npm:other@1"])
        self.assertFalse(failures.exists())

    def test_retry_without_failures_does_not_initialize_an_empty_volume(self):
        result = self.run_init("pi-retry-packages")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.agent.exists())
        self.assertFalse((self.home / "pi-calls").exists())

    def test_retry_rejects_symlink_without_modifying_target(self):
        self.agent.mkdir(parents=True)
        external = self.root / "external-list"
        external.write_text("npm:example@1\n")
        failures = self.agent / ".pi-failed-packages"
        failures.symlink_to(external)
        result = self.run_init("pi-retry-packages")
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(failures.is_symlink())
        self.assertEqual(external.read_text(), "npm:example@1\n")
        self.assertFalse((self.home / "pi-calls").exists())

    def test_package_installation_can_be_disabled(self):
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Skipping automatic installation", result.stderr)
        self.assertTrue((self.agent / "settings.json").exists())
        self.assertFalse((self.home / "pi-calls").exists())

    def test_package_updates_can_be_disabled_for_existing_packages(self):
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        self.env["PI_DEFAULT_SETTINGS_ON_INIT"] = "false"
        self.agent.mkdir(parents=True)
        packages = ["npm:example@1"]
        (self.agent / "settings.json").write_text(json.dumps({"packages": packages}))
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.home / "pi-calls").exists())
        self.assertEqual(json.loads((self.agent / "settings.json").read_text())["packages"], packages)

    def test_invalid_option_and_invalid_json_template_fail_without_reset(self):
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "invalid"
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Invalid PI_DEFAULT_PACKAGES_ON_INIT", result.stderr)
        self.assertFalse(self.agent.exists())
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "true"
        self.agent.mkdir(parents=True)
        settings = self.agent / "settings.json"
        settings.write_text('{"keep":"existing settings"}\n')
        (self.defaults / "config" / "settings.json").write_text("not json: secret-value")
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(settings.read_text(), '{"keep":"existing settings"}\n')
        self.assertIn("Cannot read valid JSON:", result.stderr)
        self.assertNotIn("secret-value", result.stdout + result.stderr)
        self.assertNotIn("COMMAND_EXECUTED", result.stdout)
        self.assertFalse(list(self.agent.rglob(".pi-copy-*.tmp")))

    def test_invalid_package_list_stops_before_defaults_or_first_install(self):
        self.agent.mkdir(parents=True)
        settings = self.agent / "settings.json"
        settings.write_text('{"personal":true}')
        for invalid in ("unsupported:example", "npm:", "git:", "npm:bad name"):
            with self.subTest(source=invalid):
                (self.defaults / "packages.txt").write_text(f"npm:good@1\n{invalid}\n")
                result = self.run_init()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Invalid package source", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(settings.read_text(), '{"personal":true}')
                self.assertEqual(list(self.agent.iterdir()), [settings])
                self.assertFalse((self.home / "pi-calls").exists())

    def test_late_json_error_preserves_earlier_targets_and_retry_state(self):
        (self.agent / "extensions").mkdir(parents=True)
        extension = self.agent / "extensions" / "sample.ts"
        extension.write_text("personal extension")
        failures = self.agent / ".pi-failed-packages"
        failures.write_text("npm:example@1\n")
        for path in ("custom-skills/sample/bad.json", "config/settings.json"):
            with self.subTest(path=path):
                template = self.defaults / path
                template.write_text("not-json-private")
                result = self.run_init()
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("not-json-private", result.stderr)
                self.assertEqual(extension.read_text(), "personal extension")
                self.assertEqual(failures.read_text(), "npm:example@1\n")
                self.assertFalse((self.agent / "skills").exists())
                self.assertFalse((self.agent / "AGENTS.md").exists())
                self.assertFalse((self.home / "pi-calls").exists())
                template.unlink()

    def test_disabled_steps_ignore_invalid_sources(self):
        self.env.update(PI_DEFAULT_PACKAGES_ON_INIT="false", PI_DEFAULT_MCP_ON_INIT="false")
        (self.defaults / "packages.txt").write_text("bad source")
        (self.defaults / "config" / "mcp.json").write_text("invalid JSON")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.agent / "mcp.json").exists())
        self.assertTrue((self.agent / "settings.json").exists())

    def test_inaccessible_tools_volume_fails_before_configuration_changes(self):
        self.agent.mkdir(parents=True)
        settings = self.agent / "settings.json"
        settings.write_text('{"personal":true}')
        tools = self.home / "tools"
        tools.mkdir(mode=0o500)
        self.addCleanup(tools.chmod, 0o700)
        if os.access(tools, os.W_OK):
            self.skipTest("This user can write to read-only directories")
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("AGENT_UID", result.stderr)
        self.assertEqual(settings.read_text(), '{"personal":true}')
        self.assertFalse((self.home / "pi-calls").exists())

    def test_existing_symlink_is_not_modified(self):
        (self.agent / "extensions").mkdir(parents=True)
        external = self.root / "external"
        external.write_text("private\n")
        (self.agent / "extensions" / "sample.ts").symlink_to(external)
        self.env["PI_DEFAULT_PACKAGES_ON_INIT"] = "false"
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(external.read_text(), "private\n")
        self.assertTrue((self.agent / "extensions" / "sample.ts").is_symlink())

    def test_custom_extensions_skip_source_and_dangling_target_symlinks(self):
        source = self.defaults / "custom-extensions"
        live = self.agent / "extensions"
        live.mkdir(parents=True)
        external = self.root / "external.ts"
        external.write_text("private\n")
        (source / "linked.ts").symlink_to(external)
        missing = self.root / "missing.ts"
        (live / "sample.ts").symlink_to(missing)
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((live / "linked.ts").exists())
        self.assertTrue((live / "sample.ts").is_symlink())
        self.assertFalse(missing.exists())
        self.assertEqual(external.read_text(), "private\n")

    def test_custom_extensions_do_not_follow_target_directory_symlinks(self):
        source = self.defaults / "custom-extensions" / "nested"
        source.mkdir()
        (source / "index.ts").write_text("extension\n")
        live = self.agent / "extensions"
        live.mkdir(parents=True)
        external = self.root / "external-directory"
        external.mkdir()
        (live / "nested").symlink_to(external, target_is_directory=True)
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((live / "nested").is_symlink())
        self.assertEqual(list(external.iterdir()), [])

    def test_custom_extensions_preserve_file_directory_conflicts(self):
        source = self.defaults / "custom-extensions"
        (source / "nested").mkdir()
        (source / "nested" / "index.ts").write_text("extension\n")
        live = self.agent / "extensions"
        (live / "sample.ts").mkdir(parents=True)
        (live / "sample.ts" / "keep.txt").write_text("keep directory contents\n")
        (live / "nested").write_text("keep file\n")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((live / "sample.ts" / "keep.txt").read_text(), "keep directory contents\n")
        self.assertEqual((live / "nested").read_text(), "keep file\n")


if __name__ == "__main__":
    unittest.main()
