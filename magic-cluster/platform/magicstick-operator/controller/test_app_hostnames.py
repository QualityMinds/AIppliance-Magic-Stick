"""Catalogued host labels preserve exact per-instance routes and callback authority."""
import hashlib
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import yaml

from test_controller import ROOT, load_controller


class AppHostnameTests(unittest.TestCase):
    def setUp(self):
        self.controller = load_controller()
        self.controller["mdns_domain"] = lambda: "ai.example.local"
        self.controller["public_domain"] = lambda: "ai.example.com"
        self.catalog = json.loads(yaml.safe_load((ROOT / "app-catalog.yaml").read_text())["data"]["applications.json"])
        self.definition = self.catalog["applications"]["opencode"]
        self.instance = {"metadata": {"name": "opencode-demo", "uid": "instance-uid", "generation": 1},
                         "spec": {"application": "opencode", "targetNamespace": "ai",
                                  "access": {"authentication": "sso", "role": "user", "exposure": "local",
                                             "sharing": {"mode": "selected", "users": ["fixture-user"], "groups": []}},
                                  "values": {"name": "demo"}}}

    def test_routes_callbacks_and_status_share_exact_hosts_and_unchanged_guards(self):
        resources, status = self.controller["app_instance_access_resources"](self.instance, self.definition)
        for item in resources:
            if item["kind"] == "HTTPRoute":
                self.assertEqual(item["spec"]["hostnames"], ["demo.code.ai.example.local"])
                if not item["metadata"]["name"].endswith("-callback"):
                    self.assertEqual(item["spec"]["rules"][0]["backendRefs"][0]["name"], "opencode-demo")
            if item["kind"] == "SecurityPolicy":
                self.assertFalse(item["spec"]["extAuth"]["failOpen"])
                self.assertNotIn("cookieDomain", item["spec"]["oidc"])
                self.assertIn("/internal/instance-access/opencode-demo/instance-uid", item["spec"]["extAuth"]["http"]["path"])
                self.assertIn("demo.code.ai.example.", item["spec"]["oidc"]["redirectURL"])
        self.assertEqual(status["localURL"], "https://demo.code.ai.example.local/")
        self.assertEqual(status["publicURL"], "")

    def test_saved_values_cannot_choose_another_hostname_label(self):
        self.instance["spec"]["values"].update(hostnameLabel="foreign", ingress={"host": "foreign.example.com"})
        self.assertEqual(self.controller["app_instance_local_host"](self.instance, "opencode", self.definition),
                         "demo.code.ai.example.local")

    def test_invalid_catalog_host_labels_are_rejected_not_normalized(self):
        for label in ("", "CODE", "*.code", "code.other", "https://code", "-code", "code-", "x" * 64, None, [], {}):
            with self.subTest(label=label):
                definition = {"route": {"hostnameLabel": label}}
                with self.assertRaises(ValueError):
                    self.controller["app_instance_local_host"](self.instance, "opencode", definition)

    def test_other_application_names_stay_unchanged_and_labels_do_not_collide(self):
        labels = []
        for application, definition in self.catalog["applications"].items():
            label = self.controller["app_instance_hostname_label"](application, definition)
            labels.append(label)
            self.assertEqual(label, {"opencode": "code"}.get(application, application))
        self.assertEqual(len(labels), len(set(labels)))

    def test_old_callback_ack_cannot_admit_new_hostname(self):
        current = {"metadata": {"resourceVersion": "1"}, "data": {}}
        status = {"data": {}}
        def read(path):
            return status if path.endswith("-status") else current
        def write(path, body):
            current["data"].update(body["data"])
        def acknowledge():
            raw = current["data"]["callbacks.json"]
            digest = hashlib.sha256(raw.encode()).hexdigest()
            status["data"] = {"version": "1", "client-id": "magicstick-human-gateway-local",
                              "desired-sha256": digest, "verified-sha256": digest, "verified-registry": raw,
                              "verified-at": datetime.now(timezone.utc).isoformat()}
        with patch.dict(self.controller, {"get_json": read, "patch_json": write}):
            self.assertFalse(self.controller["reconcile_callback_registry"]([self.instance]))
            acknowledge()
            self.assertTrue(self.controller["reconcile_callback_registry"]([self.instance], self.catalog))
            self.assertNotIn("instance-uid", self.controller["CALLBACK_ADMITTED_UIDS"])
            entry = json.loads(current["data"]["callbacks.json"])["entries"][0]
            self.assertEqual(entry["local"], "https://demo.code.ai.example.local/oauth2/callback/opencode-demo-local")
            self.assertEqual(entry["application"], "opencode")
            acknowledge()
            self.assertTrue(self.controller["reconcile_callback_registry"]([self.instance], self.catalog))
            self.assertIn("instance-uid", self.controller["CALLBACK_ADMITTED_UIDS"])

    def test_uncatalogued_request_cannot_poison_other_application_callbacks(self):
        unknown = {"metadata": {"name": "kubeopencode-demo", "uid": "unknown-uid"},
                   "spec": {"application": "kubeopencode"}}
        current = {"metadata": {"resourceVersion": "1"}, "data": {}}
        def read(path):
            return {"data": {}} if path.endswith("-status") else current
        with patch.dict(self.controller, {"get_json": read, "patch_json": lambda path, body: current["data"].update(body["data"])}):
            self.controller["reconcile_callback_registry"]([unknown, self.instance], self.catalog)
            self.assertNotIn("unknown-uid", self.controller["CALLBACK_ADMITTED_UIDS"])
        entries = json.loads(current["data"]["callbacks.json"])["entries"]
        self.assertEqual([entry["uid"] for entry in entries], ["instance-uid"])


if __name__ == "__main__":
    unittest.main()
