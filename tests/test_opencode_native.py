# SPDX-License-Identifier: BUSL-1.1
"""Install and exercise the stock images on an explicitly selected local K3s."""
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import time
import unittest
from urllib.parse import urlsplit
import uuid

import yaml

from tests.test_opencode_service import CHART, MODEL, instance_values, render_chart


FIXTURE_KEY = "opencode-isolated-fixture-not-a-real-key"
FIXTURE_TEXT = b"Magic Stick local model stream works."
FIXTURE_IMAGE = ("docker.io/library/node:24-alpine@"
                 "sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54")
ROLE_LABEL = "appliance.magicstick.dev/opencode-role"
OWNER_LABEL = "appliance.magicstick.dev/owner-uid"
NAMESPACE = "ai"


@unittest.skipUnless(os.environ.get("MAGICSTICK_TEST_OPENCODE_IMAGES") == "1",
                     "requires the explicitly selected disposable OpenCode Kubernetes installation")
class OpenCodeNativeTests(unittest.TestCase):
    def command(self, *args, data=None, timeout=30, check=True):
        result = subprocess.run(args, input=data, capture_output=True, timeout=timeout)
        if check:
            # Never include command arguments, process output, headers or logs.
            self.assertEqual(result.returncode, 0, f"{args[0]} test step failed ({result.returncode})")
        return result

    def kube(self, *args, cluster_scope=False, **kwargs):
        namespace = [] if cluster_scope else ["--namespace", self.namespace]
        return self.command("kubectl", "--context", self.context, *namespace, *args, **kwargs)

    def helm(self, *args, **kwargs):
        return self.command("helm", "--kube-context", self.context, "--namespace", self.namespace, *args, **kwargs)

    def kube_json(self, *args, **kwargs):
        return json.loads(self.kube(*args, "-o", "json", **kwargs).stdout)

    def apply(self, entries, *, cluster_scope=False):
        content = yaml.safe_dump_all(entries).encode()
        self.kube("create", "-f", "-", data=content, cluster_scope=cluster_scope, timeout=45)

    def scoped_namespace(self, *, shared_cluster_fixture=False):
        self.context = os.environ.get("MAGICSTICK_OPENCODE_TEST_CONTEXT", "")
        self.assertIn(self.context, {"rancher-desktop", "k3d-magicstick-opencode"})
        endpoint = self.kube("config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}",
                             cluster_scope=True).stdout.decode()
        url = urlsplit(endpoint)
        self.assertEqual((url.scheme, url.hostname), ("https", "127.0.0.1"))
        [node] = self.kube_json("get", "nodes", cluster_scope=True)["items"]
        expected_node = "lima-rancher-desktop" if self.context == "rancher-desktop" else "k3d-magicstick-opencode-server-0"
        self.assertEqual(node["metadata"]["name"], expected_node)
        info = node["status"]["nodeInfo"]
        self.assertEqual(info["operatingSystem"], "linux")
        self.assertIn(info["architecture"], {"amd64", "arm64"})
        self.arch = info["architecture"]
        self.assertEqual(self.arch, os.environ.get("MAGICSTICK_TEST_ARCH", self.arch))
        nonce = uuid.uuid4().hex[:12]
        self.namespace = "opencode-tools-" + nonce if shared_cluster_fixture else NAMESPACE
        existing = self.kube("get", "namespace", self.namespace, "--ignore-not-found", "-o", "name", cluster_scope=True)
        self.assertFalse(existing.stdout, "Refusing to use a pre-existing workspace namespace.")
        self.apply([{"apiVersion": "v1", "kind": "Namespace", "metadata": {
            "name": self.namespace, "labels": {"appliance.magicstick.dev/opencode-test": nonce},
        }}], cluster_scope=True)
        namespace = self.kube_json("get", "namespace", self.namespace, cluster_scope=True)
        self.addCleanup(self.cleanup_namespace, namespace["metadata"]["uid"], nonce)

    def cleanup_namespace(self, uid, nonce):
        namespace = self.kube_json("get", "namespace", self.namespace, cluster_scope=True)
        self.assertEqual(namespace["metadata"]["uid"], uid)
        self.assertEqual(namespace["metadata"]["labels"]["appliance.magicstick.dev/opencode-test"], nonce)
        self.kube("delete", "namespace", self.namespace, "--wait=true", "--timeout=120s", cluster_scope=True, timeout=125)
        print(f"Removed the owned test namespace {self.namespace}.", flush=True)

    def create_provider_fixture(self):
        labels = {"app": "litellm"}
        self.apply([
            {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "provider-fixture"},
             "data": {"fixture.cjs": (Path(__file__).parent / "fixtures/opencode_provider.cjs").read_text()}},
            {"apiVersion": "v1", "kind": "Service", "metadata": {"name": "litellm"},
             "spec": {"selector": labels, "ports": [{"port": 4000, "targetPort": 4000}]}},
            {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": "provider-fixture"},
             "spec": {"selector": {"matchLabels": labels}, "template": {"metadata": {"labels": labels}, "spec": {
                 "automountServiceAccountToken": False, "enableServiceLinks": False,
                 "securityContext": {"runAsUser": 1000, "runAsNonRoot": True, "seccompProfile": {"type": "RuntimeDefault"}},
                 "containers": [{
                     "name": "fixture", "image": FIXTURE_IMAGE, "command": ["node", "/fixture/fixture.cjs"],
                     "env": [{"name": "FIXTURE_MODEL", "value": MODEL}, {"name": "FIXTURE_KEY", "value": FIXTURE_KEY}],
                     "ports": [{"containerPort": 4000}],
                     "readinessProbe": {"httpGet": {"path": "/health", "port": 4000}},
                     "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                         "capabilities": {"drop": ["ALL"]}},
                     "volumeMounts": [{"name": "script", "mountPath": "/fixture", "readOnly": True}],
                 }],
                 "volumes": [{"name": "script", "configMap": {"name": "provider-fixture"}}],
             }}}},
        ])
        self.rollout("provider-fixture")

    def rollout(self, name):
        result = self.kube("rollout", "status", f"deployment/{name}", "--timeout=180s", timeout=185, check=False)
        if result.returncode:
            pods = self.kube_json("get", "pods")["items"]
            states = [f'{item["name"]}:{next(iter(item["state"]), "unknown")}'
                      f'/{item["state"].get("waiting", {}).get("reason", "-")}'
                      f'/ready={item.get("ready")}'
                      for pod in pods for category in ("initContainerStatuses", "containerStatuses")
                      for item in (pod.get("status", {}).get(category) or [])]
            self.fail(f"Deployment {name} did not become ready: {', '.join(states)}.")

    def install(self, name, uid, host, tool_permissions=None):
        self.apply([{"apiVersion": "v1", "kind": "Secret", "metadata": {"name": f"{name}-litellm"},
                     "stringData": {"LITELLM_API_KEY": FIXTURE_KEY}}])
        values = self.chart_values(uid, host, name, tool_permissions)
        if self.namespace == NAMESPACE:
            self.helm("install", name, str(CHART), "-f", "-", data=values, timeout=45)
        else:
            self.apply_scoped_chart(name, values, creating=True)
        self.rollout(name)
        self.rollout(f"{name}-terminal")

    @staticmethod
    def chart_values(uid, host, name, tool_permissions):
        values = instance_values(uid, host, name)
        if tool_permissions is not None:
            values["instance"]["values"]["toolPermissions"] = tool_permissions
        return yaml.safe_dump(values).encode()

    def apply_scoped_chart(self, name, values, *, creating=False):
        # A local cluster may already host a real Appliance. Only relocate the
        # rendered test resources and their two internal service names. Never
        # change the public chart's namespace contract or the running Appliance.
        self.assertRegex(self.namespace, r"^opencode-tools-[0-9a-f]{12}$")
        rendered = self.command("helm", "template", name, str(CHART), "-f", "-", data=values)
        items = list(yaml.safe_load_all(rendered.stdout))
        for item in items:
            self.assertIn(item["kind"], {"ConfigMap", "Deployment", "NetworkPolicy", "PersistentVolumeClaim", "Service"})
            self.assertEqual(item["metadata"]["namespace"], "ai")
            item["metadata"]["namespace"] = self.namespace
            if item["kind"] == "ConfigMap":
                config = json.loads(item["data"]["opencode.json"])
                provider = config["providers"]["magicstick-litellm"]["settings"]
                self.assertEqual(provider["baseURL"], "http://litellm.ai.svc.cluster.local:4000/v1")
                provider["baseURL"] = f"http://litellm.{self.namespace}.svc.cluster.local:4000/v1"
                item["data"]["opencode.json"] = json.dumps(config)
                self.assertIn(f"{name}-terminal.ai.svc.cluster.local", item["data"]["nginx.conf"])
                item["data"]["nginx.conf"] = item["data"]["nginx.conf"].replace(
                    f"{name}-terminal.ai.svc.cluster.local", f"{name}-terminal.{self.namespace}.svc.cluster.local")
        self.kube("create" if creating else "apply", "-f", "-", data=yaml.safe_dump_all(items).encode(), timeout=45)

    def wait_for_removal(self, uid):
        labels = f"{OWNER_LABEL}={uid}"
        pods = self.kube("get", "pods", "-l", labels, "-o", "name").stdout.splitlines()
        if pods:
            # Helm can return when the Deployments are gone while their
            # dependent Pods are still in their normal termination grace period.
            self.kube("wait", "--for=delete", "pods", "-l", labels, "--timeout=80s", timeout=85)
        remaining = self.kube("get", "pods", "-l", labels, "-o", "name").stdout.splitlines()
        self.assertEqual(len(remaining), 0, "One or more owned Pods remain after uninstall.")

    def pod(self, uid, role):
        [pod] = [pod for pod in self.kube_json("get", "pods", "-l", f"{OWNER_LABEL}={uid},{ROLE_LABEL}={role}")["items"]
                 if not pod["metadata"].get("deletionTimestamp")]
        return pod

    def stock_image_ids(self, pod, roles):
        lock = json.loads((CHART / "files/images.json").read_text())
        statuses = pod["status"]["containerStatuses"]
        self.assertEqual({status["name"] for status in statuses}, set(roles))
        for status in statuses:
            spec = lock[roles[status["name"]]]
            index = spec["image"].split("@")[1]
            image_id = status["imageID"].rsplit("@", 1)[-1].removeprefix("docker-pullable://")
            self.assertIn(image_id, {index, spec[f"linux/{self.arch}"]}, "Unexpected running OCI image digest.")
            self.assertTrue(status["ready"])

    @contextmanager
    def forwarded(self, pod):
        with subprocess.Popen(["kubectl", "--context", self.context, "-n", self.namespace, "port-forward",
                               "--address", "127.0.0.1", "pod/" + pod, ":8080"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    self.assertTrue(selector.select(15), "Loopback port-forward did not start.")
                    line = process.stdout.readline()
                match = re.match(rb"Forwarding from 127\.0\.0\.1:(\d+) -> 8080", line)
                self.assertIsNotNone(match, "Could not open loopback test port.")
                yield int(match.group(1))
            finally:
                process.terminate()
                process.wait(timeout=10)

    def http(self, port, host, path, *, body=None, headers=None, method=None, timeout=12):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        try:
            hdrs = {"Host": host, **(headers or {})}
            if body is not None:
                hdrs |= {"Content-Type": "application/json", "Origin": "https://" + host}
            connection.request(method or ("POST" if body is not None else "GET"), path,
                               None if body is None else json.dumps(body), hdrs)
            response = connection.getresponse()
            return response.status, response.read(), {key.lower(): val for key, val in response.getheaders()}
        finally:
            connection.close()

    def data(self, port, host, path, **kwargs):
        status, content, _ = self.http(port, host, path, **kwargs)
        self.assertEqual(status, 200, f"Unexpected response for {path.split('?')[0]}")
        return json.loads(content)["data"]

    def terminal(self, port, host):
        import websocket

        with self.assertRaises(websocket.WebSocketBadStatusException) as reject:
            websocket.create_connection(f"ws://127.0.0.1:{port}/terminal/ws",
                                        host=host, origin="https://wrong.invalid", subprotocols=["tty"], timeout=8)
        self.assertEqual(reject.exception.status_code, 403)
        with_connection = websocket.create_connection(f"ws://127.0.0.1:{port}/terminal/ws",
                                                      host=host, origin="https://" + host, subprotocols=["tty"], timeout=8)
        try:
            with_connection.send_binary(json.dumps({"AuthToken": "", "columns": 80, "rows": 24}).encode())
            command = (
                "test \"$(id -u)\" = 1001 && "
                "test \"$(id -G)\" = 1000 && "
                "test -z \"${OPENCODE_PASSWORD:-}${LITELLM_API_KEY:-}\" && "
                "test ! -e /run/opencode-native/password && "
                "test ! -e /run/secrets/kubernetes.io/serviceaccount/token && "
                "printf 'isolated-shared-workspace' > terminal-proof.txt && "
                "printf 'terminal-proof-%s\\n' ready\r"
            )
            with_connection.send_binary(b"0" + command.encode())
            output = b""
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline and b"terminal-proof-ready" not in output:
                part = with_connection.recv()
                if isinstance(part, bytes) and part.startswith(b"0"):
                    output += part[1:]
            self.assertIn(b"terminal-proof-ready", output[-512:], "Terminal did not execute in its isolated workspace.")
        finally:
            with_connection.close()

    def session_stream(self, port, host, session):
        stream = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        try:
            stream.request("GET", "/api/event", headers={"Host": host, "Accept": "text/event-stream"})
            events = stream.getresponse()
            self.assertEqual(events.status, 200)
            self.assertIn("text/event-stream", events.getheader("Content-Type", ""))
            self.data(port, host, f"/api/session/{session}/prompt", body={"text": "Say hello to the local fixture."})
            data = b""
            until = time.monotonic() + 30
            while time.monotonic() < until:
                line = events.readline(32_768)
                if not line:
                    break
                if line.startswith(b"data:"):
                    data = (data + line)[-65_536:]
                    if FIXTURE_TEXT in data:
                        return
            self.fail("Expected local provider text was not streamed back into the session.")
        finally:
            stream.close()

    def tool_stats(self):
        return json.loads(self.kube("exec", "deploy/provider-fixture", "--", "node", "-e",
                                    'fetch("http://127.0.0.1:4000/health").then(r=>r.text()).then(console.log)').stdout)

    def until(self, probe, description, timeout=30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = probe()
            if value:
                return value
            time.sleep(0.35)
        self.fail(description)

    def request_read(self, port, host):
        session = self.data(port, host, "/api/session", body={"title": "Workspace tool fixture"})["id"]
        self.data(port, host, f"/api/session/{session}/prompt",
                  body={"text": "magicstick fixture verify workspace read"})
        return session

    def pending_read(self, port, host, session):
        status, content, _ = self.http(port, host, "/api/permission/request")
        self.assertEqual(status, 200)
        result = json.loads(content)
        requests = result["data"] if isinstance(result, dict) else result
        return next((item for item in requests if item["sessionID"] == session and item["action"] == "read"), None)

    def test_workspace_tool_grant_prompt_and_revocation(self):
        self.scoped_namespace(shared_cluster_fixture=True)
        self.create_provider_fixture()
        uid, name, host = str(uuid.uuid4()), "opencode-tool-policy", "tools.code.test.local"
        self.install(name, uid, host, {"inspect": "allow", "edit": "deny"})
        pod = self.pod(uid, "server")
        self.stock_image_ids(pod, {"opencode": "opencode", "proxy": "proxy"})
        with self.forwarded(pod["metadata"]["name"]) as port:
            self.terminal(port, host)
            session = self.request_read(port, host)
            self.until(lambda: self.tool_stats()["successfulReads"] == 1, "The allowed read did not return workspace data.")
            self.assertIsNone(self.pending_read(port, host, session))

        def apply_inspection(mode):
            previous = self.pod(uid, "server")["metadata"]["uid"]
            values = self.chart_values(uid, host, name, {"inspect": mode, "edit": "deny"})
            self.apply_scoped_chart(name, values)
            self.rollout(name)
            next_pod = self.pod(uid, "server")
            self.assertNotEqual(next_pod["metadata"]["uid"], previous, "The new rule was not applied to a replacement Pod.")
            return next_pod["metadata"]["name"]

        with self.forwarded(apply_inspection("ask")) as port:
            session = self.request_read(port, host)
            ask = self.until(lambda: self.pending_read(port, host, session), "The managed read did not ask for a decision.")
            self.assertFalse(ask.get("save"), "Persistent native approval must not override managed rules.")
            self.assertEqual(self.tool_stats()["successfulReads"], 1)
            status, _, _ = self.http(port, host, f"/api/session/{session}/permission/{ask['id']}/reply",
                                     body={"decision": "once"})
            self.assertIn(status, {200, 204})
            self.until(lambda: self.tool_stats()["successfulReads"] == 2, "One-time approval did not allow the read.")
            again = self.request_read(port, host)
            self.until(lambda: self.pending_read(port, host, again), "One-time approval incorrectly carried over.")
            self.assertEqual(self.tool_stats()["successfulReads"], 2)

        with self.forwarded(apply_inspection("deny")) as port:
            baseline = self.tool_stats()
            session = self.request_read(port, host)
            # A denied tool can be removed before the model calls it. Test
            # OpenCode's evaluation directly, not whether the fixture sees a
            # follow-up tool message that may appropriately never be sent.
            decision = self.data(port, host, f"/api/session/{session}/permission",
                                 body={"action": "read", "resources": ["terminal-proof.txt"]})
            self.assertEqual(decision["effect"], "deny")
            self.until(lambda: self.tool_stats()["readProbes"] > baseline["readProbes"], "The model did not receive the denied-read probe.")
            self.assertEqual(self.tool_stats()["successfulReads"], 2, "A revoked read returned workspace data.")
            self.assertIsNone(self.pending_read(port, host, session))

    def test_exact_images_install_model_stream_terminal_and_retention(self):
        self.scoped_namespace()
        self.create_provider_fixture()
        uid, name, host = str(uuid.uuid4()), "opencode-native", "native.code.test.local"
        self.install(name, uid, host)
        server = self.pod(uid, "server")
        terminal = self.pod(uid, "terminal")
        self.stock_image_ids(server, {"opencode": "opencode", "proxy": "proxy"})
        self.stock_image_ids(terminal, {"terminal": "terminal"})
        name_server = server["metadata"]["name"]
        # Native Basic auth remains enabled; only the internal proxy supplies it.
        native = self.kube("exec", name_server, "-c", "proxy", "--", "wget", "-S", "-T", "4", "-O", "-",
                           "http://127.0.0.1:4096/api/info", check=False)
        self.assertIn(b"401", native.stderr)
        # Check live NetworkPolicy against the fixture, using only two owned Pod IPs.
        terminal_ip = terminal["status"]["podIP"]
        provider_ip = self.kube_json("get", "svc", "litellm")["spec"]["clusterIP"]
        terminal_network = self.kube("exec", terminal["metadata"]["name"], "-c", "terminal", "--",
                                     "timeout", "3", "/bin/bash", "-c", 'exec 3<>/dev/tcp/"$1"/4000', "probe", provider_ip,
                                     check=False)
        self.assertIn(terminal_network.returncode, {1, 124}, "Terminal reached the model provider.")
        ingress = self.kube("exec", "deploy/provider-fixture", "--", "node", "-e",
                            "const s=require('node:net').connect(7681,process.argv[1]);"
                            "s.setTimeout(2200,()=>process.exit(17));"
                            "s.on('error',()=>process.exit(17));s.on('connect',()=>process.exit(0));", terminal_ip, check=False)
        self.assertEqual(ingress.returncode, 17, "Another application Pod could reach the terminal.")
        with self.forwarded(name_server) as port:
            status, info, headers = self.http(port, host, "/api/info")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(info)["version"], "2.4.6")
            self.assertNotIn("www-authenticate", headers)
            self.assertNotIn("set-cookie", headers)
            status, config, _ = self.http(port, host, "/api/config")
            self.assertEqual(status, 200)
            self.assertTrue(FIXTURE_KEY.encode() not in config, "The model key must not reach the browser.")
            status, html, _ = self.http(port, host, "/")
            self.assertEqual(status, 200)
            scripts = re.findall(rb'<script\b[^>]*\bsrc="(/_assets/[^"]+)"', html)
            self.assertTrue(scripts)
            for asset in scripts:
                self.assertEqual(self.http(port, host, asset.decode("ascii"))[0], 200)
            self.assertEqual(self.http(port, "bad.invalid", "/api/info")[0], 421)
            for path in ("/auth/connect/fixture", "/api/pty", "/api/shell", "/api/experimental/persistent-pty/nope",
                         "/api/experimental/machine/file/list", "/api/experimental/fs/write"):
                self.assertEqual(self.http(port, host, path)[0], 404)
            selected = self.data(port, host, "/api/model/default?location%5Bdirectory%5D=%2Fstate%2Fworkspace")
            self.assertEqual((selected["providerID"], selected["id"], selected["modelID"]),
                             ("magicstick-litellm", "coding", MODEL))
            models = self.data(port, host, "/api/model")
            self.assertEqual([(model["providerID"], model["modelID"]) for model in models], [("magicstick-litellm", MODEL)])
            for path in ("/api/model/default?location%5Bdirectory%5D=%2Ftmp",
                         "/api/model/default?location%5BworkspaceID%5D=other",
                         "/api/model/default?location[directory]=/state/workspace&location[directory]=/tmp"):
                self.assertEqual(self.http(port, host, path)[0], 403)
            session = self.data(port, host, "/api/session", body={"title": "Local isolated session"})["id"]
            self.session_stream(port, host, session)
            self.assertEqual(self.http(port, host, "/terminal/")[0], 200)
            self.terminal(port, host)
            self.assertEqual(self.http(port, host, "/api/fs/read/terminal-proof.txt")[:2],
                             (200, b"isolated-shared-workspace"))
        stats = json.loads(self.kube("exec", "deploy/provider-fixture", "--", "node", "-e",
                                    'fetch("http://127.0.0.1:4000/health").then(r=>r.text()).then(console.log)').stdout)
        self.assertGreater(stats["streamed"], 0)
        self.assertEqual(stats["rejected"], 0)
        claim = render_chart(uid, host, name)["PersistentVolumeClaim"]["metadata"]["name"]
        claim_uid = self.kube_json("get", "pvc", claim)["metadata"]["uid"]
        old_pod_uid = server["metadata"]["uid"]
        self.kube("delete", "pod", name_server, "--timeout=50s", timeout=55)
        self.rollout(name)
        replacement = self.pod(uid, "server")
        self.assertNotEqual(replacement["metadata"]["uid"], old_pod_uid)
        with self.forwarded(replacement["metadata"]["name"]) as port:
            self.assertEqual(self.data(port, host, f"/api/session/{session}")["id"], session)
            self.assertEqual(self.http(port, host, "/api/fs/read/terminal-proof.txt")[:2],
                             (200, b"isolated-shared-workspace"))
        self.helm("uninstall", name, "--wait", "--timeout", "60s", timeout=65)
        self.wait_for_removal(uid)
        self.kube("delete", "secret", f"{name}-litellm")
        self.assertEqual(self.kube_json("get", "pvc", claim)["metadata"]["uid"], claim_uid)
        # Re-using the display name must not reattach the retained workspace.
        fresh_uid = str(uuid.uuid4())
        self.install(name, fresh_uid, host)
        fresh = self.pod(fresh_uid, "server")
        with self.forwarded(fresh["metadata"]["name"]) as port:
            self.assertEqual(self.http(port, host, "/api/fs/read/terminal-proof.txt")[0], 404)
            self.assertEqual(self.http(port, host, f"/api/session/{session}")[0], 404)
        self.helm("uninstall", name, "--wait", "--timeout", "60s", timeout=65)
        self.wait_for_removal(fresh_uid)


if __name__ == "__main__":
    unittest.main()
