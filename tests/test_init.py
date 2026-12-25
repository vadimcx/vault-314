"""Exercise the entrypoint against disposable storage and a fake Pi installer."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class InitTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / 'home'
        self.agent = self.home / '.pi/agent'
        self.tools = self.home / 'tools'
        self.agent.mkdir(parents=True)
        self.tools.mkdir()
        self.defaults = self.root / 'defaults'
        self.config = self.defaults / 'config'
        shutil.copytree(ROOT / 'pi-defaults/config', self.config)
        self.manifest = self.defaults / 'packages.txt'
        self.manifest.write_text('npm:example@1\n')
        self.calls = self.home / 'calls'
        self.queue = self.agent / '.pi-failed-packages'
        self.pending = self.agent / '.pi-initializing'
        self.settings = self.agent / 'settings.json'
        self.entrypoint = self.root / 'pi-init'
        shutil.copyfile(ROOT / 'docker/init.sh', self.entrypoint)
        self.entrypoint.chmod(0o755)
        shutil.copyfile(ROOT / 'docker/pi-init.cjs', self.root / 'pi-init.cjs')
        pi = self.root / 'pi'
        pi.write_text('#!/bin/sh\n'
                      'echo "$*" >> "$HOME/calls"\n'
                      'echo "Installer output"\n'
                      'test "$2" != "${FAIL_SOURCE:-}"\n')
        pi.chmod(0o755)
        self.env = {'HOME': str(self.home), 'PATH': f'{self.root}:{os.environ["PATH"]}',
                    'PI_DEFAULTS_DIR': str(self.defaults), 'GIT_CONFIG_NOSYSTEM': '1'}

    def start(self, *cmd, success=True):
        result = subprocess.run([self.entrypoint, *(cmd or ['echo', 'started'])],
                                env=self.env, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        if not cmd:
            self.assertEqual(result.stdout, 'started\n' if success else '')
        return result

    def test_fresh_setup_installs_only_bundled_defaults_once(self):
        (self.config / 'auth.json').write_text('{}')
        for kind, file in [('skills', 'sample/SKILL.md'), ('extensions', 'nested/index.ts')]:
            source = self.defaults / f'custom-{kind}' / file
            source.parent.mkdir(parents=True)
            source.write_text(kind)
        result = self.start()
        self.assertIn('Installer output', result.stderr)
        for name in ['AGENTS.md', 'mcp.json', 'models.json', 'settings.json']:
            self.assertEqual((self.agent / name).read_bytes(), (self.config / name).read_bytes())
        self.assertFalse((self.agent / 'auth.json').exists())
        self.assertEqual((self.agent / 'skills/sample/SKILL.md').read_text(), 'skills')
        self.assertEqual((self.agent / 'extensions/nested/index.ts').read_text(), 'extensions')
        self.assertTrue((self.tools / 'browser').is_dir())
        self.settings.write_text('{"theme":"custom"}')
        (self.agent / 'models.json').unlink()
        self.manifest.write_text('npm:new\n')
        self.start()
        self.assertEqual(self.settings.read_text(), '{"theme":"custom"}')
        self.assertFalse((self.agent / 'models.json').exists())
        self.assertEqual(self.calls.read_text(), 'install npm:example@1\n')

    def test_restored_volume_is_untouched_with_or_without_marker(self):
        files = ['settings.json', 'auth.json', 'sessions/session.jsonl', 'skills/personal/SKILL.md']
        for name in files:
            target = self.agent / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('private content')
        for marked in (False, True):
            with self.subTest(marked=marked):
                if marked:
                    (self.agent / '.pi-initialized').touch()
                before = list(self.agent.rglob('*'))
                result = self.start()
                self.assertNotIn('private content', result.stderr)
                self.assertCountEqual(self.agent.rglob('*'), before)
                for name in files:
                    self.assertEqual((self.agent / name).read_text(), 'private content')
                self.assertFalse(self.calls.exists())

    def test_interrupted_setup_fills_only_missing_files(self):
        blocked = self.tools / 'bin'
        blocked.touch()
        self.start(success=False)
        self.assertTrue(self.pending.exists())
        blocked.unlink()
        self.settings.write_text('{"personal":true}')
        self.start()
        self.assertFalse(self.pending.exists())
        self.assertEqual(self.settings.read_text(), '{"personal":true}')
        self.assertTrue((self.agent / 'mcp.json').is_file())
        self.assertEqual(self.calls.read_text(), 'install npm:example@1\n')

    def test_invalid_or_linked_marker_cannot_trigger_setup(self):
        external = self.root / 'marker'
        external.write_text('first-setup\n')
        self.pending.write_text('bad\nfirst-setup\n')
        self.start()
        self.pending.unlink()
        self.pending.symlink_to(external)
        self.start()
        self.assertFalse(self.settings.exists())
        self.assertFalse(self.calls.exists())
        self.assertEqual(external.read_text(), 'first-setup\n')

    def test_setup_skips_links_and_conflicts(self):
        self.pending.write_text('first-setup\n')
        external = self.root / 'outside'
        external.mkdir()
        source = self.defaults / 'custom-skills/sample'
        source.mkdir(parents=True)
        (source / 'SKILL.md').write_text('sample')
        (source.parent / 'link').symlink_to(self.config / 'AGENTS.md')
        skills = self.agent / 'skills'
        skills.mkdir()
        (skills / 'sample').symlink_to(external)
        (self.agent / 'extensions').touch()
        (self.agent / 'mcp.json').mkdir()
        (self.agent / 'models.json').symlink_to(external / 'missing')
        self.start()
        self.assertEqual(list(external.iterdir()), [])
        self.assertFalse((skills / 'link').is_symlink())
        self.assertFalse((skills / 'link').exists())
        self.assertTrue((skills / 'sample').is_symlink())
        self.assertTrue((self.agent / 'extensions').is_file())
        self.assertTrue((self.agent / 'mcp.json').is_dir())
        self.assertTrue((self.agent / 'models.json').is_symlink())

    def test_invalid_bundle_stops_before_writes_without_leaking_contents(self):
        for path in ['config/settings.json', 'custom-skills/sample/bad.json', 'packages.txt']:
            with self.subTest(path=path):
                file = self.defaults / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text('private invalid content')
                result = self.start(success=False)
                self.assertNotIn('private invalid content', result.stderr)
                self.assertEqual(list(self.agent.iterdir()), [])
                self.assertFalse(self.calls.exists())
                file.unlink()

    def test_only_failures_retry_until_success_without_copying_defaults(self):
        self.manifest.write_text('# packages\n npm:broken \r\nnpm:good\n')
        self.env['FAIL_SOURCE'] = 'npm:broken'
        self.assertIn('Warning', self.start().stderr)
        self.assertEqual(self.queue.read_text(), 'npm:broken\n')
        self.settings.write_text('{"custom":true}')
        self.start()
        del self.env['FAIL_SOURCE']
        self.start()
        self.start()
        self.assertEqual(self.calls.read_text().splitlines(), [
            'install npm:broken', 'install npm:good', 'install npm:broken', 'install npm:broken'])
        self.assertFalse(self.queue.exists())
        self.assertEqual(self.settings.read_text(), '{"custom":true}')

    def test_retry_only_accepts_exact_current_declarations(self):
        self.env['FAIL_SOURCE'] = 'npm:example@1'
        self.start()
        self.manifest.write_text('npm:example@2\ngit:example.org/tools\n')
        self.queue.write_text('npm:example@1\nnpm:undeclared\ngit:example.org/tools\n')
        self.start()
        self.assertEqual(self.calls.read_text().splitlines(),
                         ['install npm:example@1', 'install git:example.org/tools'])
        self.assertFalse(self.queue.exists())

    def test_broken_manifest_during_retry_does_not_block_startup(self):
        self.env['FAIL_SOURCE'] = 'npm:example@1'
        self.start()
        self.manifest.write_text('invalid private data')
        result = self.start()
        self.assertIn('Warning', result.stderr)
        self.assertNotIn('private data', result.stderr)
        self.assertEqual(self.queue.read_text(), 'npm:example@1\n')
        self.assertEqual(self.calls.read_text(), 'install npm:example@1\n')

    def test_retry_ignores_linked_queue(self):
        self.start()
        self.queue.symlink_to(self.manifest)
        self.start()
        self.assertTrue(self.queue.is_symlink())
        self.assertEqual(self.manifest.read_text(), 'npm:example@1\n')
        self.assertEqual(self.calls.read_text(), 'install npm:example@1\n')

    def test_nonregular_settings_defer_installs_until_safe(self):
        self.pending.write_text('first-setup\n')
        external = self.root / 'external'
        self.settings.symlink_to(external)
        self.start()
        self.assertFalse(external.exists())
        external.write_text('private')
        self.start()
        self.assertEqual(external.read_text(), 'private')
        self.settings.unlink()
        self.settings.mkdir()
        self.start()
        self.assertFalse(self.calls.exists())
        self.settings.rmdir()
        self.start()
        self.assertEqual(self.calls.read_text(), 'install npm:example@1\n')

    def test_invalid_storage_stops_before_setup(self):
        for folder in (self.tools, self.agent):
            with self.subTest(folder=folder):
                folder.rmdir()
                folder.symlink_to(self.root)
                self.assertIn('AGENT_UID', self.start(success=False).stderr)
                self.assertFalse(self.calls.exists())
                folder.unlink()
                folder.mkdir()

    def test_sandbox_defaults_to_on_and_rejects_invalid_values(self):
        self.env['PLAYWRIGHT_MCP_SANDBOX'] = 'invalid'
        self.start(success=False)
        self.assertEqual(list(self.agent.iterdir()), [])
        del self.env['PLAYWRIGHT_MCP_SANDBOX']
        for value in (None, 'false', 'true'):
            with self.subTest(value=value):
                if value:
                    self.env['PLAYWRIGHT_MCP_SANDBOX'] = value
                result = self.start('printenv', 'PLAYWRIGHT_MCP_SANDBOX')
                self.assertEqual(result.stdout.strip(), value or 'true')

    def test_git_identity_is_optional_and_reapplied_on_each_start(self):
        config = self.home / '.gitconfig'
        self.start()
        self.assertFalse(config.exists())
        self.env.update(GIT_USER_NAME='Sample Author', GIT_USER_EMAIL='author@example.org')
        for _ in range(2):
            self.assertNotIn('author@example.org', self.start().stderr)
            for key, expected in [('name', 'Sample Author'), ('email', 'author@example.org')]:
                value = subprocess.check_output(['git', 'config', '--global', f'user.{key}'],
                                                env=self.env, text=True)
                self.assertEqual(value.strip(), expected)
            config.unlink()


if __name__ == '__main__':
    unittest.main()
