"""Test Orca defaults against a fake local runtime."""

import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "docker" / "orca-defaults.cjs"


class FakeRuntime:
    def __init__(self, root, settings=None, servers=None):
        self.settings = settings or {}
        self.servers = servers or []
        self.profiles = [{"id": "default", "label": "Default"}]
        self.default_profile = "default"
        self.requests = []
        self.fail_method = None
        self.socket_path = root / "runtime.sock"
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(self.socket_path))
        self.server.listen()
        self.running = True
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        while self.running:
            try:
                connection, _ = self.server.accept()
            except OSError:
                return
            with connection:
                data = b""
                while b"\n" not in data:
                    chunk = connection.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                if not data:
                    continue
                request = json.loads(data.split(b"\n", 1)[0])
                self.requests.append(request)
                method = request["method"]
                if method == self.fail_method:
                    response = {"id": request["id"], "ok": False,
                                "error": {"code": "test_failure", "message": "Injected failure"}}
                elif method == "status.get":
                    response = {"id": request["id"], "ok": True, "result": {"runtimeId": "test-runtime"}}
                elif method == "settings.get":
                    response = {"id": request["id"], "ok": True, "result": {"settings": self.settings}}
                elif method == "settings.update":
                    self.settings.update(request["params"])
                    response = {"id": request["id"], "ok": True, "result": {"settings": self.settings}}
                elif method == "mcpServers.list":
                    response = {"id": request["id"], "ok": True, "result": {"servers": self.servers}}
                elif method == "mcpServers.add":
                    name = request["params"]["name"]
                    self.servers.append({"id": name, "server": {"name": name}})
                    response = {"id": request["id"], "ok": True,
                                "result": {"server": {"name": name}}}
                elif method == "browser.profileList":
                    response = {"id": request["id"], "ok": True,
                                "result": {"profiles": self.profiles,
                                           "defaultProfileId": self.default_profile}}
                elif method == "browser.profileCreate":
                    profile = {"id": "generated", "label": request["params"]["label"]}
                    self.profiles.append(profile)
                    response = {"id": request["id"], "ok": True, "result": {"profile": profile}}
                elif method == "browser.profileSetDefault":
                    self.default_profile = request["params"]["profileId"]
                    response = {"id": request["id"], "ok": True, "result": {}}
                else:
                    response = {"id": request["id"], "ok": False,
                                "error": {"code": "unknown_method", "message": method}}
                response["_meta"] = {"runtimeId": "test-runtime"}
                connection.sendall(json.dumps(response).encode() + b"\n")

    def stop(self):
        self.running = False
        self.server.close()
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.connect(str(self.socket_path))
        except OSError:
            pass
        self.thread.join(timeout=2)


class OrcaDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / "orca" / "state"
        self.state.mkdir(parents=True)
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("ORCA_")}
        self.env.update({
            "ORCA_USER_DATA_PATH": str(self.state),
            "ORCA_DEFAULT_AGENT": "pi",
            "ORCA_ENABLED_AGENTS": "pi",
            "ORCA_AGENT_SURFACE": "chat",
            "ORCA_AGENT_STATUS_HOOKS": "true",
            "ORCA_BROWSER_DEFAULT_PROFILE": "",
            "ORCA_MCP_SERVERS_JSON": "[]",
            "ORCA_DEFAULTS_WAIT_MS": "1000",
        })

    def start_runtime(self, fresh=True):
        if fresh:
            prepared = self.run_defaults("--prepare")
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            self.assertTrue(self.marker.is_file())
        self.runtime = FakeRuntime(self.state)
        self.addCleanup(self.runtime.stop)
        (self.state / "orca-runtime.json").write_text(json.dumps({
            "runtimeId": "test-runtime",
            "authToken": "test-token",
            "transports": [{"kind": "unix", "endpoint": str(self.runtime.socket_path)}],
        }))

    @property
    def marker(self):
        return self.state.parent / ".orca-defaults.json"

    def run_defaults(self, *args):
        return subprocess.run(["node", str(SCRIPT), *args], env=self.env, text=True,
                              capture_output=True, timeout=8)

    def test_fresh_defaults_are_applied_once(self):
        self.start_runtime()
        self.env["ORCA_MCP_SERVERS_JSON"] = json.dumps([{"name": "local", "source": "tool serve"}])
        first = self.run_defaults()
        self.assertEqual(first.returncode, 0, first.stderr)
        patch = next(request["params"] for request in self.runtime.requests
                     if request["method"] == "settings.update")
        self.assertEqual(patch["defaultTuiAgent"], "pi")
        self.assertEqual(patch["agentDefaultSurface"], "chat")
        self.assertTrue(patch["agentStatusHooksEnabled"])
        self.assertNotIn("pi", patch["disabledTuiAgents"])
        self.assertIn("claude", patch["disabledTuiAgents"])
        adds = [request["params"] for request in self.runtime.requests
                if request["method"] == "mcpServers.add"]
        self.assertEqual(adds, [{"name": "local", "source": "tool serve"}])
        self.assertEqual(json.loads(self.marker.read_text())["settingsDone"], True)

        self.runtime.requests.clear()
        self.runtime.settings["defaultTuiAgent"] = "codex"
        second = self.run_defaults()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.runtime.requests, [])
        self.assertEqual(self.runtime.settings["defaultTuiAgent"], "codex")

    def test_existing_profile_is_preserved_without_explicit_force(self):
        # Includes restores without a socket or runtime metadata at start.
        (self.state / "profiles").mkdir()
        prepared = self.run_defaults("--prepare")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.assertFalse(self.marker.exists())
        self.start_runtime(fresh=False)
        self.runtime.settings.update(defaultTuiAgent="codex", disabledTuiAgents=["pi"],
                                     agentDefaultSurface="terminal", agentStatusHooksEnabled=False)
        before = self.runtime.settings.copy()
        self.runtime.default_profile = "personal"
        self.env["ORCA_BROWSER_DEFAULT_PROFILE"] = "default"
        self.env["ORCA_MCP_SERVERS_JSON"] = '[{"name":"new","source":"new command"}]'
        result = self.run_defaults()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.runtime.requests, [])
        self.assertEqual(self.runtime.settings, before)
        self.assertEqual(self.runtime.default_profile, "personal")
        self.assertFalse(self.marker.exists())

    def test_existing_mcp_name_is_not_duplicated(self):
        self.start_runtime(fresh=False)
        self.runtime.servers.append({"id": "existing", "server": {"name": "local"}})
        self.env["ORCA_MCP_SERVERS_JSON"] = json.dumps([
            {"name": "local", "source": "different command"},
            {"name": "new", "source": "new command"},
        ])
        result = self.run_defaults("--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        adds = [request["params"] for request in self.runtime.requests
                if request["method"] == "mcpServers.add"]
        self.assertEqual(adds, [{"name": "new", "source": "new command"}])

    def test_force_reapplies_settings(self):
        self.start_runtime(fresh=False)
        self.runtime.settings.update(defaultTuiAgent="codex", disabledTuiAgents=[])
        self.marker.write_text('{"version":1,"settingsDone":true,"browserDone":true}\n')
        result = self.run_defaults("--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.runtime.settings["defaultTuiAgent"], "pi")
        self.assertIn("codex", self.runtime.settings["disabledTuiAgents"])

    def test_invalid_configuration_does_not_contact_orca(self):
        self.start_runtime()
        cases = (
            ("ORCA_AGENT_SURFACE", "invalid"),
            ("ORCA_MCP_SERVERS_JSON", "not-json"),
            ("ORCA_ENABLED_AGENTS", "codex"),
        )
        for key, value in cases:
            with self.subTest(key=key):
                original = self.env[key]
                self.env[key] = value
                result = self.run_defaults()
                self.env[key] = original
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(key, result.stderr)
                self.assertEqual(self.runtime.requests, [])

    def test_rpc_failure_leaves_settings_unfinished(self):
        self.start_runtime()
        self.runtime.fail_method = "settings.update"
        result = self.run_defaults()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("settingsDone", json.loads(self.marker.read_text()))
        self.assertNotIn("Injected failure", result.stderr)

    def test_browser_unavailable_defers_only_browser(self):
        self.start_runtime()
        self.env["ORCA_BROWSER_DEFAULT_PROFILE"] = "work"
        self.runtime.fail_method = "browser.profileList"
        result = self.run_defaults()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Browser profile deferred", result.stderr)
        self.assertNotIn("browserDone", json.loads(self.marker.read_text()))
        self.runtime.fail_method = None
        self.runtime.requests.clear()
        self.runtime.settings["agentDefaultSurface"] = "terminal"
        result = self.run_defaults()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.runtime.settings["agentDefaultSurface"], "terminal")
        self.assertEqual(self.runtime.default_profile, "generated")
        self.assertTrue(json.loads(self.marker.read_text())["browserDone"])
        self.assertEqual([r["method"] for r in self.runtime.requests],
                         ["status.get", "browser.profileList", "browser.profileCreate",
                          "browser.profileSetDefault"])

    def test_deferred_force_retries_only_browser_over_existing_profile(self):
        self.start_runtime()
        self.env["ORCA_BROWSER_DEFAULT_PROFILE"] = "default"
        self.assertEqual(self.run_defaults().returncode, 0)
        self.runtime.default_profile = "personal"
        self.env["ORCA_BROWSER_DEFAULT_PROFILE"] = "work"
        self.runtime.fail_method = "browser.profileSetDefault"
        result = self.run_defaults("--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Browser profile deferred", result.stderr)
        self.assertFalse(json.loads(self.marker.read_text()).get("browserDone"))

        self.runtime.fail_method = None
        self.runtime.requests.clear()
        result = self.run_defaults()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.runtime.default_profile, "generated")
        self.assertEqual([r["method"] for r in self.runtime.requests],
                         ["status.get", "browser.profileList", "browser.profileSetDefault"])
        self.runtime.requests.clear()
        self.assertEqual(self.run_defaults().returncode, 0)
        self.assertEqual(self.runtime.requests, [])

    def test_deferred_force_does_not_authorize_a_different_profile(self):
        self.start_runtime(fresh=False)
        self.runtime.default_profile = "personal"
        self.env["ORCA_BROWSER_DEFAULT_PROFILE"] = "work"
        self.runtime.fail_method = "browser.profileList"
        result = self.run_defaults("--force")
        self.assertIn("Browser profile deferred", result.stderr)

        self.runtime.fail_method = None
        self.env["ORCA_BROWSER_DEFAULT_PROFILE"] = "different"
        result = self.run_defaults()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.runtime.default_profile, "personal")
        self.assertNotIn("forcedBrowserProfile", json.loads(self.marker.read_text()))

    def test_builtin_browser_default_is_not_duplicated(self):
        self.start_runtime()
        self.env["ORCA_BROWSER_DEFAULT_PROFILE"] = "default"
        result = self.run_defaults()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(self.marker.read_text())["browserDone"])
        self.assertEqual([r["method"] for r in self.runtime.requests if r["method"].startswith("browser.")],
                         ["browser.profileList"])

    def test_help_needs_no_runtime(self):
        result = self.run_defaults("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Usage: orca-defaults", result.stdout)


if __name__ == "__main__":
    unittest.main()
