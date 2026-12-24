"""Check the bundled policy and Compose selection without starting containers."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROFILE = "docker/seccomp/playwright.json"


class SeccompTests(unittest.TestCase):
    def test_bundled_policy(self):
        policy = json.loads((ROOT / PROFILE).read_text())
        self.assertEqual(policy["defaultAction"], "SCMP_ACT_ERRNO")
        arches = {entry["architecture"] for entry in policy["archMap"]}
        self.assertTrue({"SCMP_ARCH_AARCH64", "SCMP_ARCH_X86_64"} <= arches)
        rule = policy["syscalls"][0]
        self.assertEqual(rule["action"], "SCMP_ACT_ALLOW")
        self.assertEqual(set(rule["names"]), {"clone", "setns", "unshare", "chroot"})
        # Docker drops all capabilities; this rule must not require CAP_SYS_CHROOT.
        self.assertNotIn("includes", rule)
        # glibc needs ENOSYS to fall back to clone when clone3 isn't permitted.
        self.assertTrue(any(r["names"] == ["clone3"] and r.get("errnoRet") == 38
                            for r in policy["syscalls"]))

    def render(self, **overrides):
        if shutil.which("docker"):
            command = ["docker", "compose"]
        elif shutil.which("docker-compose"):
            command = ["docker-compose"]
        else:
            self.skipTest("Docker Compose CLI not installed")
        # Use only the public template; never print rendered API keys.
        env = {k: os.environ[k] for k in ("PATH", "HOME", "SystemRoot") if k in os.environ}
        return subprocess.run([*command, "--env-file", ".env.example", "config", "--format", "json"],
                              cwd=ROOT, env={**env, **overrides}, timeout=15,
                              text=True, capture_output=True)

    def test_git_identity_is_optional_and_runtime_only(self):
        for name, email in (("", ""), ("Sample Author", "author@example.org")):
            with self.subTest(name=name):
                identity = {"GIT_USER_NAME": name, "GIT_USER_EMAIL": email}
                result = self.render(**(identity if name else {}))
                self.assertEqual(result.returncode, 0, result.stderr)
                pi = json.loads(result.stdout)["services"]["pi"]
                for key, value in identity.items():
                    self.assertEqual(pi["environment"][key], value)
                    self.assertNotIn(key, pi["build"]["args"])

    def test_pi_storage_names_and_paths(self):
        for overrides, expected in (
            ({}, {"pi-data": "pi-data", "tools": "tools"}),
            ({"COMPOSE_PROJECT_NAME": "demo", "AGENT_VOLUME": "", "TOOLS_VOLUME": ""},
             {"pi-data": "demo-pi-data", "tools": "demo-tools"}),
        ):
            with self.subTest(overrides=overrides):
                result = self.render(**overrides)
                self.assertEqual(result.returncode, 0, result.stderr)
                config = json.loads(result.stdout)
                self.assertEqual({k: v["name"] for k, v in config["volumes"].items()}, expected)
                pi = config["services"]["pi"]
                mounts = {v["source"]: v["target"] for v in pi["volumes"] if v["type"] == "volume"}
                self.assertEqual(mounts, {"pi-data": "/home/vault/.pi/agent", "tools": "/home/vault/tools"})
                self.assertEqual(pi["environment"]["UV_CACHE_DIR"], mounts["tools"] + "/cache/uv")
                self.assertEqual(pi["environment"]["NPM_CONFIG_CACHE"], mounts["tools"] + "/cache/npm")
                binds = [v for v in pi["volumes"] if v["type"] == "bind"]
                self.assertEqual({v["target"]: v.get("read_only", False) for v in binds},
                                 {"/workdir": False, "/readonly": True})

    def test_compose_profiles_preserve_hardening(self):
        for profile, sandbox in ((None, None), ("", ""), ("default", "true"),
                                 ("default", "false"), ("playwright", "true"), ("playwright", "false")):
            with self.subTest(profile=profile, sandbox=sandbox):
                overrides = {} if profile is None else {
                    "BROWSER_SECCOMP_PROFILE": profile, "PLAYWRIGHT_MCP_SANDBOX": sandbox,
                }
                result = self.render(**overrides)
                self.assertEqual(result.returncode, 0, result.stderr)
                services = json.loads(result.stdout)["services"]
                self.assertEqual(list(services), ["pi"])
                pi = services["pi"]
                self.assertEqual(pi["environment"]["PLAYWRIGHT_MCP_SANDBOX"], sandbox or "true")
                self.assertEqual(pi["cap_drop"], ["ALL"])
                self.assertFalse(pi.get("cap_add"))
                self.assertFalse(pi.get("privileged"))
                options = ["no-new-privileges:true"]
                if profile == "playwright":
                    options.append(f"seccomp=./{PROFILE}")
                self.assertCountEqual(pi["security_opt"], options)

    def test_unknown_profile_is_rejected(self):
        self.assertNotEqual(self.render(BROWSER_SECCOMP_PROFILE="unknown").returncode, 0)
