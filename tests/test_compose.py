"""Render the public Compose template without a Docker daemon or private .env."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ComposeTests(unittest.TestCase):
    def render(self, **overrides):
        if shutil.which("docker"):
            command = ["docker", "compose"]
        elif shutil.which("docker-compose"):
            command = ["docker-compose"]
        else:
            self.skipTest("Docker Compose CLI not installed")
        env = {k: os.environ[k] for k in ("PATH", "HOME", "SystemRoot") if k in os.environ}
        result = subprocess.run(
            [*command, "--env-file", ".env.example", "config", "--format", "json"],
            cwd=ROOT, env={**env, **overrides}, timeout=15, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_single_hardened_server(self):
        config = self.render()
        self.assertEqual(config["name"], "vault-314")
        services = config["services"]
        self.assertEqual(list(services), ["orca-workspace"])
        server = services["orca-workspace"]
        self.assertTrue(server["init"])
        self.assertEqual(server["cap_drop"], ["ALL"])
        self.assertFalse(server.get("cap_add"))
        self.assertFalse(server.get("privileged"))
        self.assertEqual(server["security_opt"], ["no-new-privileges:true"])
        tag = server["build"]["args"]["ORCA_VERSION"]
        sums = (ROOT / "docker" / f"orca-{tag}.sha256").read_text().splitlines()
        self.assertCountEqual([line.split()[1] for line in sums],
                              ["orca-server-linux-x64.tar.gz", "orca-server-linux-arm64.tar.gz"])
        for line in sums:
            self.assertRegex(line, r"^[0-9a-f]{64}  ")

    def test_personal_orca_defaults(self):
        server = self.render()["services"]["orca-workspace"]
        expected = {
            "ORCA_TELEMETRY_DISABLED": "1",
            "ORCA_FORCE_INIT": "false",
            "ORCA_DEFAULT_AGENT": "pi",
            "ORCA_ENABLED_AGENTS": "pi",
            "ORCA_AGENT_SURFACE": "chat",
            "ORCA_AGENT_STATUS_HOOKS": "true",
            "ORCA_BROWSER_DEFAULT_PROFILE": "default",
            "ORCA_MCP_SERVERS_JSON": "[]",
        }
        self.assertEqual({key: server["environment"][key] for key in expected}, expected)

    def test_git_identity_is_optional_and_runtime_only(self):
        for name, email in (("", ""), ("Sample Author", "author@example.org")):
            with self.subTest(name=name):
                identity = {"GIT_USER_NAME": name, "GIT_USER_EMAIL": email}
                server = self.render(**identity if name else {})["services"]["orca-workspace"]
                for key, value in identity.items():
                    self.assertEqual(server["environment"][key], value)
                    self.assertNotIn(key, server["build"]["args"])

    def test_local_pairing_and_readiness_use_server_port(self):
        for port in ("6768", "7001"):
            with self.subTest(port=port):
                config = self.render(**({} if port == "6768" else {"ORCA_PORT": port}))
                server = config["services"]["orca-workspace"]
                published, = server["ports"]
                self.assertEqual(published["host_ip"], "127.0.0.1")
                self.assertEqual(str(published["published"]), port)
                self.assertEqual(published["target"], int(port))
                self.assertEqual(server["command"], [
                    "orca-ide", "serve", "--bind", "0.0.0.0", "--port", port,
                    "--pairing-address", "127.0.0.1", "--no-pairing", "--refuse-public"])
                self.assertIn(f"/dev/tcp/127.0.0.1/{port}", server["healthcheck"]["test"][-1])

    def test_example_volume_names(self):
        names = {key: value["name"] for key, value in self.render()["volumes"].items()}
        self.assertEqual(names, {"pi-data": "pi-data", "tools": "tools", "orca-data": "orca-data"})

    def test_blank_volume_names_scope_only_pi_and_tools(self):
        config = self.render(COMPOSE_PROJECT_NAME="another-install",
                             AGENT_VOLUME="", TOOLS_VOLUME="", ORCA_VOLUME="")
        names = {key: value["name"] for key, value in config["volumes"].items()}
        self.assertEqual(names, {"pi-data": "another-install-pi-data",
                                 "tools": "another-install-tools", "orca-data": "orca-data"})

    def test_persistent_storage_and_host_access(self):
        config = self.render(AGENT_VOLUME="agent-test", TOOLS_VOLUME="tools-test",
                             ORCA_VOLUME="orca-test")
        server = config["services"]["orca-workspace"]
        mounts = server["volumes"]
        self.assertEqual(server["environment"]["UV_CACHE_DIR"], "/home/vault/tools/cache/uv")
        self.assertEqual(server["environment"]["NPM_CONFIG_CACHE"], "/home/vault/tools/cache/npm")
        names = config["volumes"]
        self.assertEqual({m["target"]: names[m["source"]]["name"]
                          for m in mounts if m["type"] == "volume"}, {
            "/home/vault/.pi/agent": "agent-test",
            "/home/vault/tools": "tools-test",
            "/home/vault/orca": "orca-test",
        })
        self.assertEqual({m["target"]: m.get("read_only", False)
                          for m in mounts if m["type"] == "bind"}, {
            "/workdir": False, "/exchange": False, "/readonly": True,
        })
        for mount in mounts:
            if mount["type"] == "bind":
                self.assertFalse(mount["bind"]["create_host_path"])
