# SPDX-License-Identifier: BUSL-1.1
"""Use the exact upstream images without external networking or device credentials."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile
import time
import unittest
import uuid

from tests.test_opencode_service import CHART, HOST, MODEL, render_chart


@unittest.skipUnless(os.environ.get("MAGICSTICK_TEST_OPENCODE_IMAGES") == "1",
                     "requires the isolated native Linux Docker test")
class OpenCodeNativeTests(unittest.TestCase):
    def docker(self, *args, timeout=30, check=True):
        result = subprocess.run(["docker", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        if check:
            # Never render command arguments, headers, an upstream response or
            # container log text when this fixture fails.
            self.assertEqual(result.returncode, 0, "Docker " + args[0] + " failed")
        return result

    def probe(self, container, endpoint, *, port=8080, headers=None, body=None):
        arguments = ["wget", "-S", "-T", "4", "-O", "-"]
        for key, value in {"Host": HOST, **(headers or {})}.items():
            arguments += ["--header", key + ": " + value]
        if body is not None:
            arguments += ["--header", "Content-Type: application/json", "--post-data", json.dumps(body)]
        result = self.docker("exec", container, *arguments, f"http://127.0.0.1:{port}{endpoint}", check=False)
        statuses = re.findall(rb"HTTP/\S+\s+(\d{3})\b", result.stderr)
        return (int(statuses[-1]) if statuses else 0), result.stdout, result.stderr

    def wait(self, operation, limit=90):
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            if operation():
                return
            time.sleep(0.5)
        self.fail("Isolated OpenCode did not reach the expected condition.")

    def test_exact_images_loopback_ui_and_terminal_keep_credentials_private(self):
        self.assertEqual(platform.system(), "Linux")
        arch = {"x86_64": "amd64", "aarch64": "arm64"}[platform.machine()]
        lock = json.loads((CHART / "files/images.json").read_text())
        for spec in lock.values():
            raw = self.docker("buildx", "imagetools", "inspect", "--raw", spec["image"]).stdout
            self.assertEqual("sha256:" + hashlib.sha256(raw.rstrip(b"\n")).hexdigest(), spec["image"].split("@")[1])
            index = json.loads(raw)["manifests"]
            self.assertEqual([row["digest"] for row in index if row.get("platform", {}).get("os") == "linux"
                              and row.get("platform", {}).get("architecture") == arch], [spec["linux/" + arch]])
            self.docker("pull", "--platform", "linux/" + arch, spec["image"], timeout=360)
            self.assertEqual(self.docker("image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", spec["image"]).stdout.strip(),
                             ("linux/" + arch).encode())
        objects = render_chart()
        config = objects["ConfigMap"]["data"]
        pod = objects["Deployment"]["spec"]["template"]["spec"]
        name = "magicstick-opencode-test-" + uuid.uuid4().hex[:12]
        app, proxy = name + "-app", name + "-proxy"
        with tempfile.TemporaryDirectory(prefix="magicstick-opencode-") as directory:
            temp = Path(directory)
            temp.chmod(0o755)
            for entry in ("bootstrap", "config"):
                (temp / entry).mkdir()
            for file in ("prepare.sh", "start.sh"):
                (temp / "bootstrap" / file).write_text(config[file])
            for file in ("nginx.conf", "opencode.json"):
                (temp / "config" / file).write_text(config[file])

            def volume(local, container, mode="ro"):
                return ["--volume", f"{temp / local}:{container}:{mode}"]

            base = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
                    "--tmpfs", "/tmp:rw,mode=1777", "--memory", "2g", "--cpus", "2", "--pids-limit", "128"]
            scripts = volume("bootstrap", "/bootstrap")
            native = "/run/opencode-native"
            proxy_auth = "/run/opencode-proxy"
            volumes = {entry: name + "-" + entry for entry in ("workspace", "native", "proxy-auth")}
            def storage(entry, destination, mode="ro"):
                return ["--volume", f"{volumes[entry]}:{destination}:{mode}"]
            workspace = storage("workspace", "/state", "rw")
            try:
                for disk in volumes.values():
                    self.docker("volume", "create", disk)
                writable_auth = storage("native", native, "rw") + storage("proxy-auth", proxy_auth, "rw")
                # The kubelet applies fsGroup to these mounts in the real Pod.
                self.docker("run", "--rm", "--network", "none", *base, "--user", "0:0", "--cap-add", "CHOWN",
                            *workspace, *writable_auth, "--entrypoint", "/bin/chown", lock["opencode"]["image"],
                            "1000:1000", "/state", native, proxy_auth)
                self.docker("run", "--rm", "--network", "none", *base, "--user", "1000:1000", *workspace, *scripts,
                            *writable_auth, "--entrypoint", "/bin/sh", lock["opencode"]["image"], "/bootstrap/prepare.sh")
                # Only this fixture's dummy model credential enters the Pod.
                env = [piece for item in pod["containers"][0]["env"] for piece in
                       ("--env", item["name"] + "=" + item.get("value", "fixture-key-not-for-a-real-service"))]
                self.docker("run", "--detach", "--name", app, "--network", "none", *base, "--user", "1000:1000",
                            *workspace, *scripts, *storage("native", native), *env,
                            *volume("config/opencode.json", "/etc/opencode/opencode.json"),
                            "--entrypoint", "/bin/sh", lock["opencode"]["image"], "/bootstrap/start.sh")
                self.docker("run", "--detach", "--name", proxy, "--network", "container:" + app, *base,
                            "--user", "101:101", "--group-add", "1000",
                            *volume("config/nginx.conf", "/etc/magicstick-opencode/nginx.conf"), *storage("proxy-auth", proxy_auth),
                            "--entrypoint", "nginx", lock["proxy"]["image"], "-c", "/etc/magicstick-opencode/nginx.conf",
                            "-g", "daemon off;")
                self.wait(lambda: self.probe(proxy, "/api/info")[0] == 200)
                self.assertEqual(self.probe(proxy, "/api/info", port=4096)[0], 401)
                status, info, headers = self.probe(proxy, "/api/info")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(info)["version"], "2.4.6")
                self.assertNotIn(b"www-authenticate:", headers.lower())
                status, html, _ = self.probe(proxy, "/")
                self.assertEqual(status, 200)
                scripts_in_html = re.findall(rb'<script\b[^>]*\bsrc="(/_assets/[^"]+)"', html)
                self.assertTrue(scripts_in_html, "The image did not serve its embedded web entrypoint.")
                for script in scripts_in_html:
                    self.assertEqual(self.probe(proxy, script.decode("ascii"))[0], 200)
                self.assertEqual(self.probe(proxy, "/api/info", headers={"Host": "public.invalid"})[0], 421)
                self.assertEqual(self.probe(proxy, "/api/info", headers={"Authorization": "Basic fixture"})[0], 403)
                self.assertEqual(self.probe(proxy, "/auth/connect/fixture")[0], 404)
                self.assertEqual(self.probe(proxy, "/api/pty", headers={"Origin": "https://invalid.example"}, body={})[0], 403)
                with self.subTest(check="default model"):
                    config_status, config_response, _ = self.probe(proxy, "/api/config")
                    status, body, _ = self.probe(proxy, "/api/model/default")
                    self.assertEqual(status, 200)
                    model = json.loads(body).get("data") or {}
                    result = self.docker("logs", app)
                    log = result.stdout + result.stderr
                    valid = model.get("providerID") == "magicstick-litellm" and model.get("modelID") == MODEL
                    self.assertTrue(valid, "Expected exact LiteLLM model not selectable; "
                                    f"configStatus={config_status}; "
                                    f"configContainsModel={MODEL.encode() in config_response}; "
                                    f"configWarnings={log.count(b'configuration normalization diagnostic')}; "
                                    f"receivedSelection={bool(model)}.")

                with self.subTest(check="same-user credential boundary"):
                    # Check readability under the same runtime identity that
                    # owns shell processes, independently of native PTY bugs.
                    private = self.docker("exec", app, "test", "!", "-r", native + "/password", check=False)
                    self.assertEqual(private.returncode, 0, "Workspace execution identity can read the native authentication file.")

                # Disposable PTY: record ONLY boolean access results in an
                # isolated fixture, never read or write out the actual secret.
                command = ("umask 077; "
                           "if [ -n \"${OPENCODE_PASSWORD:-}\" ]; then touch native-env-readable; fi; "
                           "if [ -r /run/opencode-native/password ]; then touch native-file-readable; fi; "
                           "touch terminal-started; sleep 20")
                status, pty, _ = self.probe(proxy, "/api/pty", headers={"Origin": "https://" + HOST}, body={
                    "command": "/bin/sh", "args": ["-c", command], "cwd": "/state/workspace", "title": "CI workspace",
                })
                if status not in (200, 201):
                    result = self.docker("logs", app)
                    log = (result.stdout + result.stderr).lower()
                    flags = [label for label, marker in (("native-library", b"bun-pty"), ("permission", b"permission denied"),
                                                         ("missing-file", b"no such file"), ("process-limit", b"resource temporarily unavailable"),
                                                         ("missing-pty", b"opencode-pty")) if marker in log]
                    self.fail(f"The official terminal did not start (HTTP {status}, safe markers {flags}).")
                self.assertTrue(json.loads(pty)["data"]["id"])
                def marker(file):
                    return self.docker("exec", app, "test", "-f", "/state/workspace/" + file, check=False).returncode == 0
                self.wait(lambda: marker("terminal-started"), limit=20)
                self.assertFalse(marker("native-env-readable"), "OpenCode passed the native password to a terminal.")
                self.assertFalse(marker("native-file-readable"), "The terminal can read the native authentication file.")
            finally:
                self.docker("rm", "--force", proxy, app, check=False)
                self.docker("volume", "rm", *volumes.values(), check=False)
