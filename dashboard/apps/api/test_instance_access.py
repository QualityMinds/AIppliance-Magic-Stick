# SPDX-License-Identifier: BUSL-1.1
"""Contract/security regression tests with ephemeral licenses and identities."""
import copy
import base64
import importlib.util
import io
import json
from pathlib import Path
import sys
import threading
import time
import types
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import yaml

from instance_access import InstanceAccess, restricted, redact_hidden
from licensing import LicenseError, installed_capabilities

ROOT = Path(__file__).resolve().parents[3]
source = importlib.util.spec_from_file_location("sharing_test", ROOT / "core/magicstick_core/sharing.py")
sharing_core = importlib.util.module_from_spec(source)
source.loader.exec_module(sharing_core)


def instance(name="hermes-private", sharing=None):
    return {"apiVersion": "appliance.magicstick.dev/v1alpha1", "kind": "AppInstance",
            "metadata": {"name": name, "uid": "test-uid", "resourceVersion": "4"},
            "spec": {"application": "hermes", "values": {"name": name.removeprefix("hermes-")},
                     "access": {"authentication": "sso", "role": "user", "sharing": sharing or {"mode": "selected", "users": ["alice"], "groups": ["team"]}}},
            "status": {"phase": "Ready", "accessGuardReady": True, "localURL": "https://" + name.removeprefix("hermes-") + ".hermes.example.local/"}}


class SharingTests(unittest.TestCase):
    def setUp(self):
        self.modules = patch.dict(sys.modules, {
            "magicstick_core": types.SimpleNamespace(),
            "magicstick_core.sharing": sharing_core,
        })
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.users = {name: {"id": name, "username": name, "enabled": True} for name in ("alice", "bob", "carol", "admin")}
        self.groups = {"team": {"id": "team", "name": "Team"}, "child": {"id": "child", "name": "Subteam", "parentId": "team"}}
        self.membership = {"bob": [{"id": "child"}]}
        self.roles = {name: ["magicstick-viewer"] for name in self.users}
        self.roles["admin"] = ["magicstick-admin"]
        self.writes = []

        def identity(method, path):
            kind, _, identifier = path.strip("/").partition("/")
            if "?" in kind:
                kind = kind.split("?")[0]
                return list((self.users if kind == "users" else self.groups).values())
            return copy.deepcopy((self.users if kind == "users" else self.groups)[identifier])

        def admin(principal):
            if principal["subject"] != "admin" or not self.users["admin"]["enabled"]:
                raise LicenseError("forbidden", "Live administrator required.", 403)

        def write(method, path, body):
            self.writes.append((method, path, body))
            result = copy.deepcopy(body)
            result["metadata"]["resourceVersion"] = "5"
            result["status"] = {"accessGuardReady": True}
            return result

        self.service = InstanceAccess(user=lambda name: copy.deepcopy(self.users[name]),
            groups=lambda name: copy.deepcopy(self.membership.get(name, [])), roles=lambda name: self.roles[name],
            identity=identity, admin=admin, request=write, namespace="test")
        self.private = instance()
        self.public = instance("hermes-public", {"mode": "all"})

    def principal(self, name):
        return {"subject": name, "username": name, "roles": self.roles[name]}

    def test_logout_revokes_an_otherwise_unexpired_cached_token(self):
        manifest = yaml.safe_load((ROOT / "magic-cluster/apps/dashboard/dashboard-api.yaml").read_text())
        code = manifest["data"]["server.py"].replace("SSL_CONTEXT = ssl.create_default_context(cafile=SA_CA_PATH)", "SSL_CONTEXT = None")
        server = {"__name__": "session_revocation_test"}
        exec(compile(code, "server.py", "exec"), server)
        payload = {"iss": server["OIDC_EXPECTED_ISSUER"], "azp": "magicstick-human-gateway-local",
                   "exp": time.time() + 300, "sub": "alice", "realm_access": {"roles": ["magicstick-user"]}}
        encoded = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
        token = "synthetic." + encoded + ".signature"
        denied = urllib.error.HTTPError("https://example.local", 401, "revoked", {}, None)
        with patch("urllib.request.urlopen", side_effect=[io.BytesIO(b'{"sub":"alice"}'), denied]):
            self.assertEqual(server["authenticated_principal"]("Bearer " + token)["subject"], "alice")
            with self.assertRaises(server["AuthError"]):
                server["authenticated_principal"]("Bearer " + token)

    def test_sharing_is_available_without_license_service_but_acl_remains_enforced(self):
        with patch("licensing.LicenseService.status", side_effect=AssertionError("Sharing must not read licensing")):
            self.assertTrue(self.service.can_use(self.private, self.principal("alice")))
            self.assertFalse(self.service.can_use(self.private, self.principal("carol")))
            self.assertTrue(self.service.can_use(self.public, self.principal("alice")))
            self.assertEqual(self.private["spec"]["access"]["sharing"]["mode"], "selected")

    def test_direct_users_groups_ancestors_and_no_admin_use_bypass(self):
        for name, allowed in (("alice", True), ("bob", True), ("carol", False), ("admin", False)):
            with self.subTest(name=name):
                self.assertEqual(self.service.can_use(self.private, self.principal(name)), allowed)

    def test_opencode_sharing_supports_users_groups_and_all_with_a_live_minimum_role(self):
        private = copy.deepcopy(self.private)
        private["spec"].update(application="opencode", targetNamespace="ai")
        access = private["spec"]["access"]
        access.update(exposure="local", sharing={"mode": "selected", "users": ["alice"], "groups": []})
        self.assertTrue(self.service.can_use(private, self.principal("alice")))
        for user in ("bob", "admin"):
            self.assertFalse(self.service.can_use(private, self.principal(user)))
        self.assertEqual(self.service.visible([private], self.principal("admin")), [private])
        self.assertTrue(self.service.describe(self.principal("admin"), private)["sharedWorkspace"])
        access["role"] = "viewer"
        for change, expected in (({"mode": "selected", "groups": ["team"]}, {"bob"}),
                                 ({"mode": "all"}, set(self.users))):
            with self.subTest(change=change):
                result = self.service.update(self.principal("admin"), private, {"sharing": change, "expectedRevision": "4"})
                scoped = self.writes[-1][2]
                self.assertEqual(scoped["spec"]["access"], {**access, "sharing": result["sharing"]})
                self.assertTrue(restricted(scoped))
                self.assertEqual({name for name in self.users if self.service.can_use(scoped, self.principal(name))}, expected)
        principal = self.principal("alice")
        self.roles["alice"] = ["magicstick-user"]
        self.assertFalse(self.service.can_use(scoped, principal))
        self.users["bob"]["enabled"] = False
        self.assertFalse(self.service.can_use(scoped, self.principal("bob")))
        self.service.update(self.principal("admin"), private, {"sharing": {"mode": "selected", "users": []}, "expectedRevision": "4"})
        self.assertFalse(self.service.can_use(self.writes[-1][2], self.principal("carol")))

    def test_opencode_invalid_direct_policy_stays_restricted_and_denied(self):
        for access in (None, {"authentication": "none", "exposure": "local", "sharing": {"mode": "selected", "users": ["alice"]}},
                       {"authentication": "sso", "exposure": "localAndPublic", "sharing": {"mode": "selected", "users": ["alice"]}},
                       {"authentication": "sso", "exposure": "local"},
                       {"authentication": "sso", "exposure": "local", "sharing": {"mode": "all", "groups": ["team"]}},
                       {"authentication": "sso", "exposure": "local", "sharing": {"mode": ["all"]}}):
            private = {"spec": {"application": "opencode", "access": access}}
            self.assertTrue(restricted(private))
            self.assertFalse(self.service.can_use(private, self.principal("alice")))
        self.membership["bob"] = []
        self.assertFalse(self.service.can_use(self.private, self.principal("bob")))
        self.users["alice"]["enabled"] = False
        self.assertFalse(self.service.can_use(self.private, self.principal("alice")))

    def test_opencode_tool_permission_delegation_and_revision_bound_revocation(self):
        resource = instance("opencode-fixture", {"mode": "selected", "users": ["alice", "bob"], "groups": []})
        resource["spec"].update(application="opencode", targetNamespace="ai", values={"model": "chosen-model"})
        resource["spec"]["access"]["exposure"] = "local"
        self.roles["alice"] = ["magicstick-user"]
        binding = {"uid": "test-uid", "expectedRevision": "4"}
        permission = {"inspect": "ask", "edit": "allow"}
        anonymous_to_workspace = self.principal("carol")
        alice, bob, admin = map(self.principal, ("alice", "bob", "admin"))
        with self.assertRaises(LicenseError) as forbidden:
            self.service.opencode_tools(anonymous_to_workspace, resource)
        self.assertEqual(forbidden.exception.status, 404)
        self.assertFalse(self.service.opencode_tools(alice, resource)["canEdit"])
        for principal in (alice, admin):
            with self.assertRaises(LicenseError) as forbidden:
                self.service.opencode_tools(principal, resource, {**binding, "permissions": permission})
            self.assertEqual(forbidden.exception.status, 403)
        with self.assertRaises(ValueError):
            self.service.opencode_tools(admin, resource, {**binding, "managers": ["carol"]})
        self.assertFalse(self.writes)

        self.service.opencode_tools(admin, resource, {**binding, "managers": ["alice"]})
        method, path, delegated = self.writes[-1]
        self.assertEqual((method, path), ("PUT", "/apis/appliance.magicstick.dev/v1alpha1/namespaces/test/appinstances/opencode-fixture"))
        self.assertEqual(delegated["spec"]["values"], {"model": "chosen-model", "toolPermissionManagers": ["alice"]})
        self.assertEqual(delegated["spec"]["access"], resource["spec"]["access"])
        delegated["metadata"]["resourceVersion"] = "5"
        binding["expectedRevision"] = "5"
        for wrong in ({"uid": "another-instance"}, {"expectedRevision": "4"}):
            with self.assertRaises(LicenseError) as conflict:
                self.service.opencode_tools(alice, delegated, {**binding, "permissions": permission, **wrong})
            self.assertEqual(conflict.exception.status, 409)
        for wrong in ({"inspect": "allow", "edit": "allow", "shell": "allow"}, {"inspect": [], "edit": "deny"}):
            with self.assertRaises(ValueError):
                self.service.opencode_tools(alice, delegated, {**binding, "permissions": wrong})
        self.assertFalse(self.service.opencode_tools(bob, delegated)["eligibleManagers"])
        self.assertEqual(len(self.writes), 1)

        result = self.service.opencode_tools(alice, delegated, {**binding, "permissions": permission})
        self.assertTrue(result["managed"])
        self.assertEqual(result["permissions"], permission)
        permitted = self.writes[-1][2]
        result = self.service.opencode_tools(alice, permitted, {**binding, "permissions": {**permission, "edit": "deny"}})
        self.assertEqual(result["permissions"]["edit"], "deny")
        denied = self.writes[-1][2]
        self.assertEqual(self.service.opencode_tools(bob, denied)["permissions"]["edit"], "deny")
        self.service.opencode_tools(alice, denied, {**binding, "managers": ["bob"]})
        transferred = self.writes[-1][2]
        self.assertFalse(self.service.opencode_tools(alice, transferred)["canEdit"])
        self.assertTrue(self.service.opencode_tools(bob, transferred)["canEdit"])
        transferred["status"] = {"accessGuardReady": True}
        self.service.update(admin, transferred, {"sharing": {"mode": "selected", "users": ["alice"], "groups": []}, "expectedRevision": "5"})
        self.assertEqual(self.writes[-1][2]["spec"]["values"]["toolPermissionManagers"], [])
        self.assertEqual(self.writes[-1][2]["spec"]["values"]["toolPermissions"]["edit"], "deny")

    def test_opencode_group_or_role_access_does_not_delegate_tools_implicitly(self):
        private = instance("opencode-fixture", {"mode": "selected", "groups": ["team"]})
        private["spec"].update(application="opencode", targetNamespace="ai", values={"model": "chosen-model"})
        private["spec"]["access"].update(exposure="local", role="viewer")
        admin, bob, carol = map(self.principal, ("admin", "bob", "carol"))
        changes = {"uid": "test-uid", "expectedRevision": "4"}
        self.assertTrue(self.service.opencode_tools(admin, private)["canSearchManagers"])
        self.assertFalse(self.service.opencode_tools(bob, private)["canEdit"])
        self.assertFalse(self.service.opencode_tools(bob, private)["canSearchManagers"])
        with self.assertRaisesRegex(ValueError, "already have access"):
            self.service.opencode_tools(admin, private, {**changes, "managers": ["carol"]})
        self.assertFalse(self.writes)
        self.service.opencode_tools(admin, private, {**changes, "managers": ["bob"]})
        elected = copy.deepcopy(self.writes[-1][2])
        self.assertTrue(self.service.opencode_tools(bob, elected)["canEdit"])
        self.membership["bob"] = []
        with self.assertRaises(LicenseError):
            self.service.opencode_tools(bob, elected)
        elected["status"] = {"accessGuardReady": True}
        self.service.update(admin, elected, {"sharing": {"mode": "all"}, "expectedRevision": "4"})
        role_based = self.writes[-1][2]
        self.assertTrue(self.service.opencode_tools(bob, role_based)["canEdit"])
        self.assertFalse(self.service.opencode_tools(carol, role_based)["canEdit"])
        with self.assertRaisesRegex(ValueError, "Only an administrator"):
            self.service.opencode_tools(bob, role_based, {**changes, "managers": ["carol"]})
        self.roles["bob"] = ["magicstick-user"]
        with self.assertRaises(LicenseError):
            self.service.opencode_tools(bob, role_based)

    def test_minimum_role_is_checked_live_and_cannot_be_bypassed_with_stale_token(self):
        principal = self.principal("alice")
        self.private["spec"]["access"]["role"] = "viewer"
        self.roles["alice"] = ["magicstick-user"]
        self.assertFalse(self.service.can_use(self.private, principal))

    def test_empty_invalid_and_public_restrictions_fail_closed(self):
        for policy in ({"mode": "selected"}, {"mode": "all", "users": ["alice"]}, None, {}, {"mode": "unknown"}):
            value = copy.deepcopy(self.private)
            value["spec"]["access"]["sharing"] = policy
            with self.subTest(policy=policy):
                self.assertTrue(restricted(value))
                self.assertFalse(self.service.can_use(value, self.principal("alice")))
        self.private["spec"]["access"]["authentication"] = "none"
        self.assertFalse(self.service.can_use(self.private, self.principal("alice")))

    def test_missing_policy_code_denies_only_private_and_license_failure_is_irrelevant(self):
        with patch.dict(sys.modules, {"magicstick_core": None, "magicstick_core.sharing": None}):
            self.assertFalse(self.service.can_use(self.private, self.principal("alice")))
            self.assertTrue(self.service.can_use(self.public, self.principal("alice")))
        with patch("licensing.LicenseService.status", side_effect=OSError("Unavailable")):
            self.assertTrue(self.service.can_use(self.private, self.principal("alice")))

    def test_ids_not_display_names_and_strict_policy_validation(self):
        for policy in ({"mode": "selected", "users": ["alice", "alice"]}, {"mode": "selected", "groups": "team"},
                       {"mode": "selected", "users": ["../admin"]}, {"mode": "selected", "users": [str(i) for i in range(101)]},
                       {"mode": "all", "groups": ["team"]}, {"mode": "selected", "adminBypass": True}):
            with self.subTest(policy=policy), self.assertRaises(ValueError):
                sharing_core.validate_policy(policy)
        self.users["carol"]["username"] = "alice"
        self.assertFalse(self.service.can_use(self.private, self.principal("carol")))

    def test_visibility_and_membership_privacy(self):
        self.assertEqual(self.service.visible([self.private, self.public], self.principal("carol")), [self.public])
        self.assertEqual(self.service.visible([self.private, self.public], self.principal("admin")), [self.private, self.public])
        self.users["admin"]["enabled"] = False
        with self.assertRaises(LicenseError):
            self.service.visible([self.private], self.principal("admin"))

    def test_policy_mutation_requires_admin_license_ready_guard_and_revision(self):
        payload = {"sharing": {"mode": "selected", "users": ["carol"]}, "expectedRevision": "4"}
        for name, resource, body in (("alice", self.private, payload), ("admin", self.private, {**payload, "expectedRevision": "3"}),
                                    ("admin", {**self.private, "status": {}}, payload)):
            with self.subTest(name=name), self.assertRaises(LicenseError):
                self.service.update(self.principal(name), resource, body)
        self.assertFalse(self.writes)
        result = self.service.update(self.principal("admin"), self.private, payload)
        self.assertEqual(result["sharing"], {"mode": "selected", "users": ["carol"], "groups": []})
        self.assertEqual(self.writes[0][0], "PUT")
        self.assertEqual(self.writes[0][2]["metadata"]["resourceVersion"], "4")
        self.assertNotIn("status", self.writes[0][2])
        self.assertEqual(result["principals"]["users"], [{"id": "carol", "name": "carol"}])

    def test_reject_disabled_users_service_accounts_missing_groups(self):
        self.users["alice"]["enabled"] = False
        self.users["bob"]["serviceAccountClientId"] = "machine"
        for user in ("alice", "bob"):
            with self.assertRaises(ValueError):
                self.service.prepare(self.principal("admin"), {"mode": "selected", "users": [user]})
        with self.assertRaises(ValueError):
            self.service.prepare(self.principal("admin"), {"mode": "selected", "users": ["carol"]}, "none")

    def test_redacts_routes_events_and_workload_metadata(self):
        payload = {"routes": [{"name": "private-local", "hostnames": ["private.hermes.example.local"]}, {"name": "public", "hostnames": ["public.hermes.example.local"]}],
                   "events": [{"message": "Created hermes-private-pod"}, {"message": "Cluster ready"}],
                   "modules": {"message": "Wait for hermes-private"}, "count": 0}
        result = redact_hidden(payload, [self.private])
        self.assertNotIn("private", json.dumps(result))
        self.assertIn("public", json.dumps(result))
        self.assertIn("Cluster ready", json.dumps(result))

    def test_directory_is_admin_only_and_returns_no_secrets(self):
        with self.assertRaises(LicenseError):
            self.service.principals(self.principal("alice"), {})
        self.users["alice"]["attributes"] = {"private": ["do-not-return"]}
        result = self.service.principals(self.principal("admin"), {"kind": ["users"]})
        self.assertNotIn("attributes", json.dumps(result))
        self.assertTrue(all(set(item) == {"id", "name"} for item in result["items"]))

    def test_http_guard_and_every_visibility_surface(self):
        manifest = yaml.safe_load((ROOT / "magic-cluster/apps/dashboard/dashboard-api.yaml").read_text())
        code = manifest["data"]["server.py"].replace("SSL_CONTEXT = ssl.create_default_context(cafile=SA_CA_PATH)", "SSL_CONTEXT = None")
        server = {"__name__": "sharing_http_test"}
        exec(compile(code, "server.py", "exec"), server)
        server["instance_access_service"] = lambda: self.service
        server["app_instances"] = lambda: [copy.deepcopy(self.private), copy.deepcopy(self.public)]
        server["app_instance"] = lambda name: copy.deepcopy(next((value for value in [self.private, self.public] if value["metadata"]["name"] == name), None))
        server["live_admin_actor"] = self.service.require_admin
        server["instance_credentials"] = lambda name: {"credentials": [{"key": "token", "value": "synthetic-credential"}]}
        original = {"appInstances": [self.private, self.public], "routes": [{"hostnames": ["private.hermes.example.local"]}]}
        server["appliance"] = server["summarized_modules"] = lambda: copy.deepcopy(original)
        for name in ("status_payload", "summarized_events"):
            if name in server:
                server[name] = lambda: copy.deepcopy(original)
        server["list_resource"] = lambda path: [{"metadata": {"name": "hermes-private-event"}, "message": "private.hermes.example.local"}]

        def authenticate(header):
            name = header.removeprefix("Bearer ")
            if name not in self.users:
                raise server["AuthError"](401, "Invalid token")
            return self.principal(name)
        server["authenticated_principal"] = authenticate
        http = server["ThreadingHTTPServer"](("127.0.0.1", 0), server["Handler"])
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)

        def request(path, name="carol", method="GET", body=None, headers=None):
            headers = {"Authorization": "Bearer " + name, **(headers or {})}
            if body is not None:
                headers["Content-Type"] = "application/json"
            req = urllib.request.Request(f"http://127.0.0.1:{http.server_port}" + path, method=method, headers=headers,
                                         data=json.dumps(body).encode() if body is not None else None)
            try:
                response = urllib.request.urlopen(req, timeout=5)
            except urllib.error.HTTPError as error:
                response = error
            return response.status, response.read().decode()
        guard = "/internal/instance-access/hermes-private/test-uid/anything"
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"):
            self.assertEqual(request(guard, "alice", method)[0], 200)
            self.assertEqual(request(guard, "carol", method)[0], 403)
        self.assertEqual(request(guard, "unknown", headers={"X-User": "alice", "X-Auth-Request-User": "alice"})[0], 401)
        self.assertEqual(request(guard, "admin")[0], 403)
        self.assertEqual(request(guard.replace("test-uid", "old-uid"), "alice")[0], 403)
        self.assertEqual(request(guard, "", headers={"Authorization": "", "Cookie": "__Host-MagicStickAccessToken=alice"})[0], 200)
        self.assertEqual(request(guard, "", headers={"Authorization": "", "Cookie": "MagicStickAccessToken=alice"})[0], 401)
        self.assertEqual(request(guard.replace("hermes-private", "hermes-public"), "unknown")[0], 401)
        self.assertEqual(request(guard.replace("hermes-private", "hermes-public"), "alice")[0], 200)
        session_guard = "/internal/session-access/anything"
        self.assertEqual(request(session_guard, "alice")[0], 200)
        self.assertEqual(request(session_guard, "unknown")[0], 401)
        self.assertEqual(request(session_guard, "unknown", headers={"Cookie": "__Host-MagicStickAccessToken=alice"})[0], 200)
        self.assertEqual(request("/api/instances/hermes-private/credentials", "admin")[0], 403)
        for path in ("/api/instances", "/api/appliance", "/api/modules", "/api/my-instances", "/api/status", "/api/events"):
            code, body = request(path)
            self.assertEqual(code, 200, body)
            self.assertNotIn("private", body, path)
        self.assertIn("private", request("/api/instances", "alice")[1])
        self.assertNotIn('"groups"', request("/api/instances", "alice")[1])
        self.assertEqual(request("/api/instances/hermes-private/access", "carol")[0], 403)
        self.assertEqual(request("/api/instances/hermes-private/access", "admin", "PUT", {"sharing": {"mode": "all"}, "expectedRevision": "4"})[0], 403)
        self.roles["alice"] = ["magicstick-user"]
        self.assertEqual(request("/api/session", "alice")[0], 200)
        self.assertIn("private", request("/api/my-instances", "alice")[1])
        self.assertEqual(request("/api/status", "alice")[0], 403)

        # Legacy create/upsert clients preserve sharing and use the checked
        # revision, so concurrent ACL changes cannot be silently overwritten.
        manifest = ROOT / "magic-cluster/platform/magicstick-operator/app-catalog.yaml"
        app_catalog = json.loads(yaml.safe_load(manifest.read_text())["data"]["applications.json"])
        server["app_catalog_json"] = lambda: app_catalog
        stored = []
        def store(method, path, body, *_):
            stored.append((method, path, copy.deepcopy(body)))
            return body
        server["request_json"] = store
        mutation_headers = {"X-MagicStick-CSRF": "dashboard"}
        self.assertEqual(request("/api/instances/kubeopencode", "admin", "POST",
                                 {"name": "retired"}, mutation_headers)[0], 404)
        self.assertFalse(stored)
        code, body = request("/api/instances/hermes", "admin", "POST", {"name": "private"}, mutation_headers)
        self.assertEqual(code, 200, body)
        self.assertEqual(stored[-1][0], "PATCH")
        self.assertEqual(stored[-1][2]["metadata"]["resourceVersion"], "4")
        self.assertEqual(stored[-1][2]["spec"]["access"]["sharing"], self.private["spec"]["access"]["sharing"])
        code, body = request("/api/instances/hermes", "admin", "POST", {"name": "brand-new"}, mutation_headers)
        self.assertEqual(code, 200, body)
        self.assertEqual(stored[-1][0], "POST")
        self.roles["bob"] = ["magicstick-operator"]
        self.assertEqual(request("/api/instances/hermes", "bob", "POST", {"name": "private"}, mutation_headers)[0], 403)
        self.assertEqual(len(stored), 2)

        # Exercise the actual router with an ordinary Magic Stick user, a stale
        # concurrent client, and a user who cannot access this workspace.
        workspace = instance("opencode-fixture", {"mode": "selected", "users": ["alice"], "groups": []})
        workspace["spec"].update(application="opencode", values={"model": "chosen-model"})
        workspace["spec"]["access"]["exposure"] = "local"
        previous_lookup = server["app_instance"]
        server["app_instance"] = lambda name: copy.deepcopy(workspace) if name == "opencode-fixture" else previous_lookup(name)
        endpoint = "/api/instances/opencode-fixture/tool-permissions"

        def persist_workspace(method, path, body):
            self.assertEqual(method, "PUT")
            self.assertTrue(path.endswith("/appinstances/opencode-fixture"))
            self.assertEqual(body["metadata"]["resourceVersion"], workspace["metadata"]["resourceVersion"])
            next_revision = str(int(body["metadata"]["resourceVersion"]) + 1)
            workspace.update(copy.deepcopy(body))
            workspace["metadata"]["resourceVersion"] = next_revision
            return copy.deepcopy(workspace)

        self.service.request = persist_workspace
        self.assertEqual(request(endpoint, "bob")[0], 404)
        snapshot_status, snapshot_body = request(endpoint, "alice")
        self.assertEqual(snapshot_status, 200)
        snapshot = json.loads(snapshot_body)
        self.assertFalse(snapshot["canEdit"])
        start = {"uid": snapshot["uid"], "expectedRevision": snapshot["revision"]}
        self.assertEqual(request(endpoint, "admin", "PUT", {**start, "managers": ["alice"]})[0], 403)
        self.assertEqual(request(endpoint, "admin", "PUT", {**start, "managers": ["alice"]}, mutation_headers)[0], 200)
        rules = {"inspect": "ask", "edit": "allow"}
        self.assertEqual(request(endpoint, "alice", "PUT", {**start, "permissions": rules}, mutation_headers)[0], 409)
        start["expectedRevision"] = json.loads(request(endpoint, "alice")[1])["revision"]
        status, response = request(endpoint, "alice", "PUT", {**start, "permissions": rules}, mutation_headers)
        self.assertEqual(status, 200)
        allowed = json.loads(response)
        self.assertEqual(allowed["permissions"], rules)
        start["expectedRevision"] = allowed["revision"]
        self.assertEqual(request(endpoint, "alice", "PUT", {**start, "permissions": {**rules, "edit": "deny"}}, mutation_headers)[0], 200)
        self.assertEqual(json.loads(request(endpoint, "alice")[1])["permissions"]["edit"], "deny")

        # Use the actual edge handler: group membership and role mode must not
        # sidestep SSO, the role floor, updated ACLs or the UID binding.
        open_code_guard = "/internal/instance-access/opencode-fixture/test-uid/anything"
        sharing_endpoint = "/api/instances/opencode-fixture/access"
        workspace["spec"]["access"]["role"] = "viewer"
        group_change = {"sharing": {"mode": "selected", "groups": ["team"]},
                        "expectedRevision": workspace["metadata"]["resourceVersion"]}
        self.assertEqual(request(sharing_endpoint, "bob", "PUT", group_change, mutation_headers)[0], 403)
        self.assertEqual(request(sharing_endpoint, "admin", "PUT", group_change, mutation_headers)[0], 200)
        self.assertEqual(request(open_code_guard, "bob")[0], 200)
        self.assertEqual(request(open_code_guard, "carol")[0], 403)
        self.assertEqual(request(open_code_guard, "admin")[0], 403)
        self.assertEqual(request(open_code_guard.replace("test-uid", "old-uid"), "bob")[0], 403)
        self.assertEqual(request(open_code_guard, "unknown")[0], 401)
        self.membership["bob"] = []
        self.assertEqual(request(open_code_guard, "bob")[0], 403)
        self.assertEqual(request(sharing_endpoint, "admin", "PUT", {
            "sharing": {"mode": "all"}, "expectedRevision": group_change["expectedRevision"]}, mutation_headers)[0], 409)
        self.assertEqual(request(sharing_endpoint, "admin", "PUT", {
            "sharing": {"mode": "all"}, "expectedRevision": workspace["metadata"]["resourceVersion"]}, mutation_headers)[0], 200)
        self.assertEqual(request(open_code_guard, "bob")[0], 200)
        self.assertEqual(request(open_code_guard, "alice")[0], 403)
        self.assertEqual(request(open_code_guard, "unknown")[0], 401)
        self.users["bob"]["enabled"] = False
        self.assertEqual(request(open_code_guard, "bob")[0], 403)


if __name__ == "__main__":
    unittest.main()
