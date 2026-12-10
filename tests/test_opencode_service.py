# SPDX-License-Identifier: BUSL-1.1
"""Verify the standalone OpenCode route, model grant, storage and lifecycle."""
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
OPERATOR = ROOT / "magic-cluster/platform/magicstick-operator"
CHART = ROOT / "magic-cluster/apps/instances/opencode"
NAME = "opencode-fixture"
HOST = "fixture.code.magicstick.local"
UID = "4444aaaa-abcd-4123-a10f-123456789abc"
MODEL = "catalog/selected.v1"
SOURCE = {"kind": "GitRepository", "name": "flux-system", "namespace": "flux-system"}
ACCESS = {"authentication": "sso", "role": "user", "exposure": "local",
          "sharing": {"mode": "selected", "users": ["fixture-user"], "groups": []}}


def load_test_file(name, filename):
    spec = importlib.util.spec_from_file_location(name, filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def instance_values(uid=UID, host=HOST, name=NAME):
    return {"instance": {"name": name, "namespace": "ai", "uid": uid, "localHost": host,
              "litellmKey": {"name": name + "-litellm", "key": "LITELLM_API_KEY", "revision": "fixture"},
              "values": {"model": MODEL}}}


def render_chart(uid=UID, host=HOST, name=NAME, *, tool_permissions=None):
    values = instance_values(uid, host, name)
    if tool_permissions is not None:
        values["instance"]["values"]["toolPermissions"] = tool_permissions
    result = subprocess.run(["helm", "template", name, str(CHART), "-f", "-"],
                            input=yaml.safe_dump(values),
                            text=True, capture_output=True, check=True)
    return {item["kind"] + ("Terminal" if item["metadata"]["name"] == name + "-terminal" else ""): item
            for item in yaml.safe_load_all(result.stdout)}


class OpenCodeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        helpers = load_test_file("opencode_controller", OPERATOR / "controller/test_controller.py")
        cls.controller = helpers.load_controller()
        cls.catalog = json.loads(yaml.safe_load((OPERATOR / "app-catalog.yaml").read_text())["data"]["applications.json"])
        cls.definition = cls.catalog["applications"]["opencode"]
        sys.path.insert(0, str(ROOT / "dashboard/apps/api"))
        cls.addClassCleanup(sys.path.remove, str(ROOT / "dashboard/apps/api"))
        sys.path.insert(0, str(ROOT / "core"))
        cls.addClassCleanup(sys.path.remove, str(ROOT / "core"))
        cls.api = load_test_file("opencode_dashboard", ROOT / "magic-cluster/apps/dashboard/test_dashboard_api.py").load_server()

    def setUp(self):
        self.instance = {"metadata": {"name": NAME, "namespace": "ai-system", "uid": UID, "generation": 3,
                                      "resourceVersion": "91", "finalizers": [self.controller["APPINSTANCE_FINALIZER"]]},
                         "spec": {"application": "opencode", "enabled": True, "targetNamespace": "ai",
                                  "access": copy.deepcopy(ACCESS), "values": {"model": MODEL, "name": "ignored-direct-override"}}}
        self.models = [{"id": MODEL, "name": "display-only", "type": "chat"},
                       {"id": "embedding-only", "type": "embedding"}]

    def test_optional_module_has_no_operator_dependency(self):
        modules = json.loads(yaml.safe_load((OPERATOR / "module-catalog.yaml").read_text())["data"]["modules.json"])["modules"]
        self.assertFalse(modules["opencode"]["default"])
        self.assertEqual(self.definition["requiredModules"], ["opencode", "litellm", "model-catalog"])
        self.assertEqual(self.definition["requiredCrds"], [])
        self.assertEqual(yaml.safe_load((ROOT / modules["opencode"]["path"] / "kustomization.yaml").read_text())["resources"], [])
        self.assertEqual(self.definition["route"]["hostnameLabel"], "code")
        self.assertNotIn("kubeopencode", self.catalog["applications"])
        self.assertNotIn("kubeopencode", modules)
        for directory in (ROOT / "magic-cluster/apps/ai", ROOT / "magic-cluster/apps/instances"):
            self.assertFalse(any(path.is_file() for path in (directory / "kubeopencode").rglob("*")))

    def test_routes_local_to_uid_bound_sso_without_token_forwarding(self):
        for policy in (ACCESS["sharing"], {"mode": "selected", "groups": ["team"]}, {"mode": "all"}):
            with self.subTest(policy=policy):
                self.instance["spec"]["access"]["sharing"] = policy
                self.assert_routes_local_and_guarded()

    def assert_routes_local_and_guarded(self):
        resources, access = self.controller["app_instance_access_resources"](self.instance, self.definition)
        routes = [item["spec"] for item in resources if item["kind"] == "HTTPRoute"]
        self.assertEqual(len(routes), 2)  # app and its exact OAuth callback, never a public copy
        self.assertTrue(all(route["hostnames"] == [HOST] for route in routes))
        self.assertEqual(access["localURL"], "https://" + HOST + "/")
        self.assertEqual(access["publicURL"], "")
        self.assertEqual(routes[0]["rules"][0]["backendRefs"], [{"name": NAME, "namespace": "ai", "port": 4096}])
        self.assertEqual(routes[0]["rules"][0]["filters"][0]["requestHeaderModifier"]["remove"], ["Cookie"])
        [policy] = [item["spec"] for item in resources if item["kind"] == "SecurityPolicy"]
        self.assertFalse(policy["oidc"]["forwardAccessToken"])
        self.assertFalse(policy["extAuth"]["failOpen"])
        self.assertEqual(policy["extAuth"]["http"]["path"], "/internal/instance-access/" + NAME + "/" + UID)

    def test_invalid_access_neither_registers_a_callback_nor_creates_a_route(self):
        for field, value in (("authentication", "none"), ("exposure", "localAndPublic"), ("sharing", None),
                             ("sharing", {"mode": "all", "groups": ["one-group"]}),
                             ("sharing", {"mode": "selected", "groups": ["invalid group"]})):
            instance = copy.deepcopy(self.instance)
            instance["spec"]["access"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "local SSO"):
                self.controller["app_instance_access_resources"](instance, self.definition)
            ensured, status = Mock(), Mock()
            with patch.dict(self.controller, {"ensure_module_activation": ensured, "patch_instance_status": status}):
                phase, _ = self.controller["reconcile_instance"](instance, {}, self.catalog, SOURCE)
            self.assertEqual(phase, "Degraded")
            ensured.assert_not_called()
        with patch.dict(self.controller, {"get_json": lambda _: {"data": {"callbacks.json": '{"entries":[],"version":1}'}},
                                          "patch_json": Mock()}) as configured:
            configured["reconcile_callback_registry"]([instance], self.catalog)
            configured["patch_json"].assert_not_called()

    def test_use_exact_chat_alias_without_default_or_admin_secret(self):
        with patch.dict(self.controller, {"model_catalog_models": lambda ns: self.models}):
            release, _ = self.controller["app_instance_helmrelease"](self.instance, self.definition, SOURCE)
            instance_values = release["spec"]["values"]["instance"]
            self.assertEqual(instance_values["values"]["model"], MODEL)
            self.assertEqual(instance_values["uid"], UID)
            self.assertEqual(instance_values["litellmKey"]["name"], NAME + "-litellm")
            for bad in ("display-only", "embedding-only", "not-listed", "all-proxy-models", ""):
                self.instance["spec"]["values"]["model"] = bad
                with self.subTest(bad=bad), self.assertRaises(self.controller["InvalidAppModelContext"]):
                    self.controller["app_instance_helmrelease"](self.instance, self.definition, SOURCE)

    def test_api_accepts_standard_local_sharing_but_denies_public_anonymous_and_invalid_settings(self):
        payload = {"name": "fixture", "model": MODEL, "access": copy.deepcopy(ACCESS)}
        with patch.dict(self.api, {"generated_model_catalog": lambda: {"models": self.models}}):
            self.assertEqual(self.api["app_instance_payload"]("opencode", payload)["spec"]["access"], ACCESS)
            for sharing in ({"mode": "all"}, {"mode": "selected", "groups": ["team"]}):
                access = {**ACCESS, "sharing": sharing}
                self.assertEqual(self.api["app_instance_payload"]("opencode", {**payload, "access": access})["spec"]["access"], access)
            for field, value in (("model", "display-only"), ("model", "embedding-only"), ("namespace", "foreign"),
                                 ("access", {**ACCESS, "authentication": "none"}), ("access", {**ACCESS, "exposure": "localAndPublic"}),
                                 ("access", {**ACCESS, "sharing": {"mode": "all", "groups": ["team"]}}),
                                 ("access", {**ACCESS, "sharing": {"mode": "selected", "groups": ["bad group"]}}),
                                 ("storage", {"existingClaim": "somebody-elses-data"}), ("ingress", {"enabled": True})):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    self.api["app_instance_payload"]("opencode", {**payload, field: value})

    @unittest.skipUnless(shutil.which("helm"), "Helm is needed for the OpenCode chart")
    def test_workspace_tool_policy_does_not_replay_project_grants(self):
        desired = {"inspect": "ask", "edit": "deny"}
        self.instance["spec"]["values"].update(toolPermissions=desired, toolPermissionManagers=["fixture-user"])
        with patch.dict(self.controller, {"model_catalog_models": lambda ns: self.models}):
            release, _ = self.controller["app_instance_helmrelease"](self.instance, self.definition, SOURCE)
            resolved = release["spec"]["values"]["instance"]["values"]
            self.assertEqual(resolved["toolPermissions"], desired)
            self.assertNotIn("toolPermissionManagers", resolved, "User identity metadata must not reach the runtime.")
            self.instance["spec"]["values"]["toolPermissions"] = {**desired, "shell": "allow"}
            with self.assertRaises(self.controller["InvalidAppModelContext"]):
                self.controller["app_instance_helmrelease"](self.instance, self.definition, SOURCE)

        legacy = render_chart()
        self.assertNotIn("permissions", json.loads(legacy["ConfigMap"]["data"]["opencode.json"]))
        rendered = render_chart(tool_permissions=desired)
        config = json.loads(rendered["ConfigMap"]["data"]["opencode.json"])
        rules = {(rule["action"], rule["resource"], rule["effect"]) for rule in config["permissions"]}
        policies = {(rule["action"], rule["resource"], rule["effect"]) for rule in config["policies"]}
        for action in ("read", "grep", "glob"):
            self.assertIn((action, "*", "ask"), rules)
            self.assertIn(("experimental.tool.auto", action + ":*", "deny"), policies)
            self.assertIn(("experimental.permission.save", action + ":*", "deny"), policies)
        self.assertIn(("tool.use", "edit:*", "deny"), policies)
        self.assertIn(("tool.use", "shell:*", "deny"), policies)
        self.assertIn(("tool.use", "external_directory:*", "deny"), policies)
        self.assertIn(("experimental.permission.save", "edit:*", "deny"), policies)
        allowed = render_chart(tool_permissions={"inspect": "ask", "edit": "allow"})
        self.assertNotEqual(rendered["Deployment"]["spec"]["template"]["metadata"]["annotations"]["checksum/config"],
                            allowed["Deployment"]["spec"]["template"]["metadata"]["annotations"]["checksum/config"])
        with self.assertRaises(subprocess.CalledProcessError):
            render_chart(tool_permissions={**desired, "shell": "allow"})

    def test_power_write_is_revision_fenced_and_cannot_start_before_stop(self):
        write = Mock()
        with patch.dict(self.api, {"app_instance": lambda _: self.instance, "request_json": write,
                                   "generated_model_catalog": lambda: {"models": self.models}}):
            command = self.api["opencode_instance_power"]
            with self.assertRaises(self.api["RequestError"]):
                command(NAME, {"enabled": False, "expectedRevision": "89"})
            write.assert_not_called()
            command(NAME, {"enabled": False, "expectedRevision": "91"})
            self.assertEqual(write.call_args.args[2], {"metadata": {"resourceVersion": "91"}, "spec": {"enabled": False}})
            self.instance["spec"]["enabled"] = False
            write.reset_mock()
            with self.assertRaises(self.api["RequestError"]):
                command(NAME, {"enabled": True, "expectedRevision": "91"})
            write.assert_not_called()
            self.instance["status"] = {"phase": "Suspended", "observedGeneration": 3}
            command(NAME, {"enabled": True, "expectedRevision": "91"})
            self.assertEqual(write.call_args.args[2]["spec"], {"enabled": True})

    def test_stop_with_live_pod_never_claims_suspended_and_revokes_owned_key_afterward(self):
        release = {"metadata": {"uid": "helm-uid", "resourceVersion": "7", "labels": {"appliance.magicstick.dev/owner-uid": UID}}}
        order = []
        destroyed = Mock(side_effect=lambda *a, **k: order.append("release"))
        revoke = Mock()
        with patch.dict(self.controller, {
            "sync_app_instance_access": lambda *a, **k: order.append("routes") or {},
            "get_applied_resource": Mock(side_effect=[release, None, None]),
            "list_items": Mock(side_effect=[[{"metadata": {"name": "still-terminating"}}], []]),
            "delete_json": destroyed, "reconcile_service_key": revoke, "patch_instance_status": Mock(),
        }):
            stop = self.controller["stop_opencode_instance"]
            self.assertEqual(stop(self.instance, self.definition)[0], "Reconciling")
            self.assertEqual(order, ["routes", "release"])
            self.assertEqual(destroyed.call_args.args[1]["preconditions"], {"uid": "helm-uid", "resourceVersion": "7"})
            self.assertEqual(stop(self.instance, self.definition)[0], "Reconciling")
            revoke.assert_not_called()
            self.assertEqual(stop(self.instance, self.definition)[0], "Suspended")
            revoke.assert_called_once_with(self.instance, self.definition, delete=True)

    @unittest.skipUnless(shutil.which("helm"), "Helm is needed for the OpenCode chart")
    def test_chart_uid_retention_nonroot_runtime_and_exact_egress(self):
        objects = render_chart()
        self.assertEqual(set(objects), {"Deployment", "Service", "PersistentVolumeClaim", "ConfigMap", "NetworkPolicy",
                                        "DeploymentTerminal", "ServiceTerminal", "NetworkPolicyTerminal"})
        claim = objects["PersistentVolumeClaim"]
        self.assertEqual(claim["metadata"]["annotations"]["helm.sh/resource-policy"], "keep")
        self.assertNotEqual(claim["metadata"]["name"], render_chart("4444aaaa-abcd-4123-a10f-123456789abd")["PersistentVolumeClaim"]["metadata"]["name"])
        self.assertEqual(claim["spec"]["resources"]["requests"]["storage"], "5Gi")
        deployment = objects["Deployment"]["spec"]
        self.assertEqual((deployment["replicas"], deployment["strategy"]["type"]), (1, "Recreate"))
        pod = deployment["template"]["spec"]
        self.assertFalse(pod["automountServiceAccountToken"])
        self.assertTrue(pod["securityContext"]["runAsNonRoot"])
        self.assertTrue(all("hostPath" not in v and "secret" not in v for v in pod["volumes"]))
        lock = json.loads((CHART / "files/images.json").read_text())
        self.assertEqual([container["image"] for container in pod["containers"]], [lock["opencode"]["image"], lock["proxy"]["image"]])
        for container in pod["containers"] + pod["initContainers"]:
            self.assertFalse(container["securityContext"]["allowPrivilegeEscalation"])
            self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
        data = objects["ConfigMap"]["data"]
        config = json.loads(data["opencode.json"])
        [provider] = config["providers"].values()
        self.assertEqual(provider["models"]["coding"]["modelID"], MODEL)
        self.assertEqual(provider["env"], ["LITELLM_API_KEY"])
        self.assertEqual(objects["Service"]["spec"]["ports"], [{"name": "http", "port": 4096, "targetPort": "proxy"}])
        self.assertEqual(objects["Service"]["spec"]["type"], "ClusterIP")
        policy = objects["NetworkPolicy"]["spec"]
        self.assertEqual(policy["podSelector"]["matchLabels"], objects["Service"]["spec"]["selector"])
        self.assertEqual(policy["ingress"][0]["ports"], [{"protocol": "TCP", "port": 8080}])
        self.assertEqual(len(policy["egress"]), 3)
        self.assertEqual(policy["egress"][1]["to"], [{"podSelector": {"matchLabels": {"app": "litellm"}}}])
        self.assertEqual(policy["egress"][1]["ports"], [{"protocol": "TCP", "port": 4000}])
        terminal = objects["DeploymentTerminal"]["spec"]
        terminal_pod = terminal["template"]["spec"]
        terminal_container, = terminal_pod["containers"]
        server_labels = deployment["selector"]["matchLabels"]
        terminal_labels = terminal["selector"]["matchLabels"]
        terminal_service = objects["ServiceTerminal"]["spec"]
        terminal_policy = objects["NetworkPolicyTerminal"]["spec"]
        self.assertNotEqual(server_labels, terminal_labels)
        self.assertEqual(terminal_service["selector"], terminal_labels)
        self.assertEqual(terminal_policy["podSelector"]["matchLabels"], terminal_labels)
        self.assertEqual(terminal_policy["ingress"][0]["from"], [{"podSelector": {"matchLabels": server_labels}}])
        self.assertEqual(terminal_policy["egress"], [])
        self.assertEqual(policy["egress"][2]["to"], [{"podSelector": {"matchLabels": terminal_labels}}])
        self.assertEqual(policy["egress"][2]["ports"], [{"protocol": "TCP", "port": 7681}])
        self.assertEqual(terminal_container["image"], lock["terminal"]["image"])
        self.assertEqual(terminal_container["workingDir"], "/workspace")
        self.assertTrue(terminal_container["args"][0].strip().endswith("-- /bin/sh"))
        self.assertEqual(terminal_container["volumeMounts"], [
            {"name": "workspace", "mountPath": "/workspace", "subPath": "workspace"},
            {"name": "tmp", "mountPath": "/tmp"},
        ])
        self.assertEqual(terminal_pod["volumes"][0]["persistentVolumeClaim"]["claimName"], claim["metadata"]["name"])
        self.assertFalse(terminal_pod["automountServiceAccountToken"])
        self.assertNotEqual(terminal_pod["securityContext"]["runAsUser"], pod["securityContext"]["runAsUser"])
        self.assertTrue(terminal_container["securityContext"]["readOnlyRootFilesystem"])
        self.assertEqual(terminal_container["securityContext"]["capabilities"]["drop"], ["ALL"])
        self.assertNotIn("LITELLM_API_KEY", str(terminal_pod))
        self.assertNotIn("native-auth", str(terminal_pod))
