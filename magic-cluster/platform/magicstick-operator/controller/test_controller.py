import pathlib
import sys
import unittest
from unittest.mock import patch

import yaml


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CLUSTER_ROOT = ROOT.parents[1]


def load_controller(*, cache_gate=False):
    manifest = yaml.safe_load((ROOT / "controller-configmap.yaml").read_text(encoding="utf-8"))
    source = manifest["data"]["controller.py"].replace(
        "SSL_CONTEXT = ssl.create_default_context(cafile=SA_CA_PATH)",
        "SSL_CONTEXT = None",
    )
    namespace = {"__name__": "magicstick_controller_test"}
    exec(compile(source, "controller.py", "exec"), namespace)
    if not cache_gate:
        namespace["model_cache_cleanup_active"] = lambda: False
    namespace["mdns_domain"] = lambda: "magicstick.local"
    namespace["public_domain"] = lambda: "magicstick.example.com"
    namespace["dashboard_public_host"] = lambda: "magicstick.example.com"
    return namespace


class HelmAppInstanceTests(unittest.TestCase):
    def test_optional_service_helm_installs_allow_cold_image_pulls(self):
        for path in (
            "platform/ai/openclaw-operator/helmrelease.yaml",
            "platform/ai/paperclip-operator/helmrelease.yaml",
            "platform/ai/agent-sandbox/helmrelease.yaml",
        ):
            with self.subTest(path=path):
                release = yaml.safe_load((CLUSTER_ROOT / path).read_text(encoding="utf-8"))
                self.assertEqual(release["spec"]["install"]["timeout"], "15m0s")
                self.assertNotIn("timeout", release["spec"].get("uninstall", {}))

    @classmethod
    def setUpClass(cls):
        cls.controller = load_controller()

    def test_pipecat_routes_and_keys_are_instance_scoped(self):
        manifest = yaml.safe_load((ROOT / "app-catalog.yaml").read_text())
        definition = yaml.safe_load(manifest["data"]["applications.json"])["applications"]["pipecat"]
        for name in ("desk", "reception"):
            instance = {"metadata": {"name": "pipecat-" + name, "uid": "fixture-" + name},
                        "spec": {"application": "pipecat", "targetNamespace": "ai",
                                 "access": {"authentication": "sso", "exposure": "local"},
                                 "values": {"name": name, "model": name, "voice": name}}}
            release, url = self.controller["app_instance_helmrelease"](instance, definition, {})
            self.assertEqual(url, f"https://{name}.pipecat.magicstick.local/")
            values = release["spec"]["values"]["instance"]
            self.assertEqual(values["values"]["voice"], name)
            self.assertEqual(values["litellmKey"]["name"], f"pipecat-{name}-litellm")
            resources, _ = self.controller["app_instance_access_resources"](instance, definition)
            self.assertTrue(any(item["kind"] == "SecurityPolicy" for item in resources))
            self.assertTrue(any(item["kind"] == "EnvoyExtensionPolicy" for item in resources))

    def test_pipecat_scope_only_grants_registered_aliases_of_the_selected_type(self):
        catalog = [{"type": "chat", "id": "chat"}, {"type": "audio_transcription", "id": "stt", "provider": "litellm"},
                   {"type": "audio_speech", "id": "tts", "provider": "litellm"}]
        def scoped(values, namespace):
            return list(self.controller["pipecat_operations"](values, namespace).values())
        with patch.dict(self.controller, model_catalog_models=lambda namespace: catalog):
            self.assertEqual(scoped({"model": "chat", "sttService": "direct:8000", "sttModel": "other"}, "ai"), ["chat"])
            self.assertEqual(scoped({"model": "chat", "sttService": "litellm", "sttModel": "stt",
                                     "ttsService": "litellm", "ttsModel": "tts"}, "ai"), ["chat", "stt", "tts"])
            for value in ("stt", "", "missing", "all-proxy-models"):
                with self.subTest(value=value), self.assertRaisesRegex(self.controller["InvalidAppModelContext"], "Pipecat TTS"):
                    scoped({"model": "chat", "ttsService": "litellm", "ttsModel": value}, "ai")

    def test_pipecat_maps_only_proven_legacy_bindings_and_keeps_mixed_chat(self):
        catalog = [{"type": "chat", "id": "qwen"}, {"type": "chat", "id": "lfm", "provider": "litellm",
                    "supportedEndpoints": ["/v1/audio/transcriptions", "/v1/audio/speech"],
                    "speechStatus": {"stt": "ready", "tts": "ready"},
                    "legacySpeechIds": {"stt": "old-stt", "tts": "old-tts"}}]
        values = dict(model="qwen", sttService="litellm", sttModel="old-stt", ttsService="litellm", ttsModel="old-tts")
        scoped = self.controller["pipecat_operations"]
        with patch.dict(self.controller, model_catalog_models=lambda _: catalog):
            self.assertEqual(scoped(values, "ai"), {"chat": "qwen", "audio_transcription": "lfm", "audio_speech": "lfm"})
            self.assertEqual((values["model"], values["sttModel"], values["ttsModel"]), ("qwen", "lfm", "lfm"))
            self.assertEqual(set(scoped(dict(values, model="lfm"), "ai").values()), {"lfm"})
            for bad in ["old-stt", "old-model-tts", "qwen"]:
                with self.assertRaises(self.controller["InvalidAppModelContext"]):
                    scoped(dict(values, ttsModel=bad), "ai")

    def test_pipecat_reconciliation_scopes_the_key_and_fences_a_removed_alias(self):
        instance = {"metadata": {"name": "pipecat-desk", "uid": "fixture-pipecat", "generation": 2},
                    "spec": {"application": "pipecat", "targetNamespace": "ai",
                             "access": {"authentication": "sso", "exposure": "local"},
                             "values": {"model": "chat", "sttService": "direct:8000", "sttModel": "whisper",
                                        "ttsService": "litellm", "ttsModel": "tts", "voice": "alloy"}}}
        definition = {"chartPath": "magic-cluster/apps/instances/pipecat", "litellmKey": True}
        catalog = [{"type": "chat", "id": "chat"}, {"type": "audio_speech", "id": "tts", "provider": "litellm"}]
        keys, routes, releases = [], [], []

        def remember_key(*args, **scope):
            keys.append(scope)
            return {"name": "pipecat-desk-litellm", "key": "LITELLM_API_KEY", "revision": "scoped"}

        def remember_routes(*args, enabled):
            routes.append(enabled)
            return {"accessGuardReady": enabled}

        with patch.dict(self.controller, model_catalog_models=lambda _: catalog, ensure_app_instance_finalizer=lambda _: None,
                        reconcile_service_key=remember_key, sync_app_instance_access=remember_routes, apply_resource=releases.append,
                        get_applied_resource=lambda _: {}, patch_instance_status=lambda *args, **kwargs: None):
            reconcile = self.controller["reconcile_instance"]
            app_catalog = {"applications": {"pipecat": definition}}
            self.assertEqual(reconcile(instance, {}, app_catalog, {})[0], "Reconciling")
            catalog.pop()
            self.assertEqual(reconcile(instance, {}, app_catalog, {})[0], "Degraded")
        self.assertEqual(keys, [{"enabled": True, "models": ["chat", "tts"],
                                 "operations": {"chat": "chat", "audio_speech": "tts"}}, {"enabled": False}])
        self.assertEqual(routes, [True, False])
        self.assertEqual(len(releases), 1)

    def test_generates_helmrelease_from_app_definition(self):
        instance = {
            "metadata": {"name": "pi-coding-demo"},
            "spec": {
                "application": "pi-coding",
                "targetNamespace": "ai",
                "values": {
                    "name": "demo",
                    "model": "qwen3635b",
                    "server": {"ingress": {"host": "demo.example.local"}},
                },
            },
        }
        definition = {
            "chartPath": "magic-cluster/apps/instances/pi-coding",
            "route": {"serviceName": "instance", "port": 7681},
        }
        source = {"kind": "GitRepository", "name": "magicstick-public", "namespace": "flux-system"}

        release, url = self.controller["app_instance_helmrelease"](instance, definition, source)

        self.assertEqual(release["apiVersion"], "helm.toolkit.fluxcd.io/v2")
        self.assertEqual(release["metadata"]["namespace"], "ai-system")
        self.assertEqual(
            release["spec"]["chart"]["spec"]["chart"],
            "./magic-cluster/apps/instances/pi-coding",
        )
        self.assertEqual(release["spec"]["chart"]["spec"]["sourceRef"]["name"], "magicstick-public")
        self.assertEqual(release["spec"]["targetNamespace"], "ai")
        self.assertEqual(release["spec"]["install"], {"createNamespace": True, "timeout": "15m0s"})
        self.assertEqual(release["spec"]["uninstall"], {"keepHistory": False})
        self.assertEqual(
            release["spec"]["values"]["instance"]["values"]["ingress"]["host"],
            "demo.pi-coding.magicstick.example.com",
        )
        self.assertFalse(release["spec"]["values"]["instance"]["values"]["ingress"]["enabled"])
        self.assertEqual(url, "https://demo.pi-coding.magicstick.local/")

    def test_anythingllm_initial_model_parameters_reach_only_its_generated_substitutions(self):
        catalog = yaml.safe_load(yaml.safe_load((ROOT / "module-catalog.yaml").read_text())["data"]["modules.json"])
        definition = catalog["modules"]["anything-llm"]
        selections = {"chatModel": "selected-chat", "embeddingModel": "selected-embedding", "storage": "3Gi"}
        resource = self.controller["generated_kustomization"]("anything-llm", definition, catalog, True,
            {"kind": "GitRepository", "name": "flux-system"}, selections)
        self.assertEqual(resource["spec"]["path"], "./magic-cluster/apps/ai/anything-llm/base")
        values = resource["spec"]["postBuild"]["substitute"]
        self.assertEqual(values["AI_APPLIANCE_ANYTHING_LLM_CHAT_MODEL"], "selected-chat")
        self.assertEqual(values["AI_APPLIANCE_ANYTHING_LLM_EMBEDDING_MODEL"], "selected-embedding")
        self.assertNotIn("AI_APPLIANCE_DEFAULT_CHAT_MODEL", values)
        self.assertNotIn("AI_APPLIANCE_DEFAULT_EMBEDDING_MODEL", values)

    def test_catalog_routes_hermes_to_its_dashboard_port(self):
        manifest = yaml.safe_load((ROOT / "app-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["applications.json"])

        self.assertEqual(catalog["applications"]["hermes"]["route"]["port"], 9119)
        self.assertTrue(catalog["applications"]["hermes"]["route"]["stripCookies"])

    def test_catalog_disables_request_timeout_for_all_streaming_applications(self):
        manifest = yaml.safe_load((ROOT / "app-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["applications.json"])

        self.assertEqual(
            {
                name: definition["route"].get("requestTimeout")
                for name, definition in catalog["applications"].items()
            },
            {
                "openclaw": "0s",
                "hermes": "0s",
                "paperclip": "0s",
                "odysseus": "0s",
                "pipecat": "0s",
                "pi-coding": "0s",
                "opencode": "0s",
            },
        )

    def test_catalog_keeps_browser_bearer_out_of_paperclip_and_opencode(self):
        manifest = yaml.safe_load((ROOT / "app-catalog.yaml").read_text(encoding="utf-8"))
        applications = yaml.safe_load(manifest["data"]["applications.json"])["applications"]
        for name, definition in applications.items():
            with self.subTest(application=name):
                self.assertIs(definition["route"].get("forwardAccessToken", True), name not in ("paperclip", "opencode", "pipecat"))

    def test_oidc_forwarding_is_catalog_driven_without_changing_access_guards(self):
        instance = {"metadata": {"name": "paperclip-demo", "uid": "fixture-paperclip-uid"},
                    "spec": {"application": "paperclip", "targetNamespace": "ai", "values": {}}}
        route = {"serviceName": "instance", "port": 3100}
        baseline, _ = self.controller["app_instance_access_resources"](instance, {"route": route})
        resources, _ = self.controller["app_instance_access_resources"](
            instance, {"route": {**route, "forwardAccessToken": False}})
        policies = [item for item in resources if item["kind"] == "SecurityPolicy"]
        self.assertEqual(len(policies), 2)
        for item, original in zip(resources, baseline):
            with self.subTest(resource=item["metadata"]["name"]):
                if item["kind"] == "SecurityPolicy":
                    self.assertIs(item["spec"]["oidc"]["forwardAccessToken"], False)
                    original["spec"]["oidc"]["forwardAccessToken"] = False
                self.assertEqual(item, original)

    def test_oidc_forwarding_rejects_non_boolean_catalog_values(self):
        instance = {"metadata": {"name": "paperclip-demo", "uid": "fixture-paperclip-uid"},
                    "spec": {"application": "paperclip", "values": {}}}
        for value in ("false", "true", 0, 1, None, [], {}):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "route.forwardAccessToken must be a boolean"):
                    self.controller["app_instance_access_resources"](
                        instance, {"route": {"port": 3100, "forwardAccessToken": value}})

    def test_instance_values_cannot_override_catalog_oidc_forwarding(self):
        manifest = yaml.safe_load((ROOT / "app-catalog.yaml").read_text(encoding="utf-8"))
        applications = yaml.safe_load(manifest["data"]["applications.json"])["applications"]
        for application in ("paperclip", "odysseus"):
            instance = {"metadata": {"name": application + "-demo", "uid": "fixture-owner-uid"},
                        "spec": {"application": application, "values": {
                            "forwardAccessToken": application == "paperclip",
                            "route": {"forwardAccessToken": application == "paperclip"}}}}
            resources, _ = self.controller["app_instance_access_resources"](instance, applications[application])
            for item in resources:
                if item["kind"] == "SecurityPolicy":
                    self.assertIs(item["spec"]["oidc"]["forwardAccessToken"], application != "paperclip")

    def test_changed_oidc_forwarding_waits_for_its_own_accepted_revision(self):
        import copy
        import hashlib
        import json

        controller = load_controller()
        instance = {"metadata": {"name": "paperclip-demo", "uid": "fixture-owner-uid"},
                    "spec": {"application": "paperclip", "values": {}}}
        definition = {"route": {"port": 3100, "forwardAccessToken": False}}
        mode, applied = ["old-spec"], []

        def observed(resource):
            value = copy.deepcopy(resource)
            metadata = value["metadata"]
            metadata.update(uid="fixture-policy-uid", resourceVersion="7", generation=2)
            spec = copy.deepcopy(value["spec"])
            if value["kind"] == "SecurityPolicy" and mode[0] == "old-spec":
                spec["oidc"]["forwardAccessToken"] = True
            metadata.setdefault("annotations", {})["appliance.magicstick.dev/access-guard-spec"] = (
                hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest())
            value["status"] = {"ancestors": [{"conditions": [{"type": "Accepted", "status": "True",
                "observedGeneration": 1 if mode[0] == "old-generation" else 2}]}]}
            return value

        with patch.dict(controller, {"get_applied_resource": observed,
                                    "apply_resource": lambda item: applied.append(item),
                                    "CALLBACK_REGISTRY_READY": True,
                                    "CALLBACK_ADMITTED_UIDS": {"fixture-owner-uid"}}):
            for state, ready in (("old-spec", False), ("old-generation", False), ("current", True)):
                with self.subTest(state=state):
                    mode[0] = state
                    applied.clear()
                    result = controller["sync_app_instance_access"](instance, definition)
                    self.assertIs(result["accessGuardReady"], ready)
                    routes = [item for item in applied if item["kind"] == "HTTPRoute"]
                    self.assertEqual(len(routes), 4)
                    self.assertTrue(all(bool(rule["backendRefs"]) is ready
                                        for item in routes for rule in item["spec"]["rules"]))

    def test_hermes_route_strips_edge_session_cookies_before_upstream(self):
        instance = {
            "metadata": {"name": "hermes-demo", "uid": "fixture-hermes-uid"},
            "spec": {"application": "hermes", "targetNamespace": "ai", "values": {}},
        }
        definition = {"route": {"serviceName": "instance", "port": 9119, "stripCookies": True}}

        resources, _ = self.controller["app_instance_access_resources"](instance, definition)

        routes = [resource for resource in resources if resource["kind"] == "HTTPRoute"]
        application_routes = [
            route for route in routes if not route["metadata"]["name"].endswith("-callback")
        ]
        for route in application_routes:
            self.assertEqual(route["spec"]["rules"][0]["backendRefs"][0]["port"], 9119)
            self.assertEqual(
                route["spec"]["rules"][0]["filters"],
                [{"type": "RequestHeaderModifier", "requestHeaderModifier": {"remove": ["Cookie"]}}],
            )

    def test_generates_sso_protected_local_and_public_routes_by_default(self):
        instance = {
            "metadata": {"name": "pi-coding-demo", "uid": "fixture-pi-coding-uid"},
            "spec": {"application": "pi-coding", "targetNamespace": "ai", "values": {"name": "demo"}},
        }
        definition = {
            "route": {"serviceName": "instance", "port": 7681, "requestTimeout": "0s"}
        }

        resources, access = self.controller["app_instance_access_resources"](instance, definition)

        routes = [resource for resource in resources if resource["kind"] == "HTTPRoute"]
        policies = [resource for resource in resources if resource["kind"] == "SecurityPolicy"]
        grants = [resource for resource in resources if resource["kind"] == "ReferenceGrant"]
        self.assertEqual(len(routes), 4)
        self.assertEqual(len(policies), 2)
        self.assertEqual(len(grants), 1)
        local_route = next(route for route in routes if route["metadata"]["name"].endswith("-local"))
        self.assertEqual(local_route["metadata"]["annotations"]["lab42.io/mdns.enabled"], "true")
        self.assertEqual(local_route["spec"]["hostnames"], ["demo.pi-coding.magicstick.local"])
        self.assertEqual(local_route["spec"]["rules"][0]["backendRefs"][0], {"name": "pi-coding-demo", "namespace": "ai", "port": 7681})
        self.assertEqual(local_route["spec"]["rules"][0]["timeouts"], {"request": "0s"})
        local_callback = next(route for route in routes if route["metadata"]["name"].endswith("-local-callback"))
        self.assertEqual(local_callback["spec"]["hostnames"], ["demo.pi-coding.magicstick.local"])
        self.assertNotIn("timeouts", local_callback["spec"]["rules"][0])
        self.assertEqual(
            local_callback["spec"]["rules"][0]["matches"][0]["path"],
            {"type": "Exact", "value": "/oauth2/callback/pi-coding-demo-local"},
        )
        self.assertEqual(access["authentication"], "sso")
        self.assertEqual(access["requiredRole"], "user")
        self.assertEqual(access["publicURL"], "https://demo.pi-coding.magicstick.example.com/")
        policy = policies[0]
        self.assertEqual(len(policy["spec"]["targetRefs"]), 2)
        self.assertEqual(policy["spec"]["oidc"]["redirectURL"], "https://demo.pi-coding.magicstick.local/oauth2/callback/pi-coding-demo-local")
        self.assertNotIn("cookieDomain", policy["spec"]["oidc"])
        self.assertEqual(policy["spec"]["jwt"]["providers"][0]["extractFrom"]["cookies"], ["__Host-MagicStickAccessToken"])
        self.assertIn("magicstick-admin", policy["spec"]["authorization"]["rules"][0]["principal"]["jwt"]["claims"][0]["values"])

    def test_rejects_unsupported_application_route_timeout(self):
        instance = {
            "metadata": {"name": "pi-coding-demo"},
            "spec": {"application": "pi-coding", "targetNamespace": "ai", "values": {}},
        }
        definition = {
            "route": {"serviceName": "instance", "port": 7681, "requestTimeout": "30s"}
        }

        with self.assertRaisesRegex(ValueError, "route.requestTimeout must be 0s"):
            self.controller["app_instance_access_resources"](instance, definition)

    def test_explicit_public_local_instance_keeps_guard_but_omits_oidc(self):
        instance = {
            "metadata": {"name": "odysseus-demo"},
            "spec": {
                "application": "odysseus",
                "targetNamespace": "ai",
                "access": {"authentication": "none", "exposure": "local"},
                "values": {"name": "demo"},
            },
        }
        definition = {"route": {"serviceName": "instance", "port": 7000}}

        resources, access = self.controller["app_instance_access_resources"](instance, definition)

        self.assertEqual(len([resource for resource in resources if resource["kind"] == "HTTPRoute"]), 1)
        policies = [resource for resource in resources if resource["kind"] == "SecurityPolicy"]
        self.assertEqual(len(policies), 1)
        self.assertNotIn("oidc", policies[0]["spec"])
        self.assertFalse(any(resource["kind"] == "EnvoyExtensionPolicy" for resource in resources))
        self.assertFalse(policies[0]["spec"]["extAuth"]["failOpen"])
        self.assertEqual(access["authentication"], "none")
        self.assertEqual(access["publicURL"], "")

    def test_resource_paths_cover_core_and_flux_resources(self):
        resource_path = self.controller["resource_path"]
        self.assertEqual(
            resource_path("v1", "ConfigMap", "ai-system", "catalog"),
            "/api/v1/namespaces/ai-system/configmaps/catalog",
        )
        self.assertEqual(
            resource_path("helm.toolkit.fluxcd.io/v2", "HelmRelease", "ai-system", "demo"),
            "/apis/helm.toolkit.fluxcd.io/v2/namespaces/ai-system/helmreleases/demo",
        )

    def test_guard_is_bound_to_instance_uid_and_checks_before_backend_is_exposed(self):
        controller = load_controller()
        instance = {"metadata": {"name": "hermes-example", "uid": "immutable-test-uid"},
                    "spec": {"application": "hermes", "targetNamespace": "ai", "values": {"name": "example"}}}
        definition = {"route": {"serviceName": "instance", "port": 9119}}
        guard = controller["app_instance_guard"](instance)
        self.assertEqual(guard["http"]["path"], "/internal/instance-access/hermes-example/immutable-test-uid")
        self.assertFalse(guard["failOpen"])
        self.assertEqual(set(guard["headersToExtAuth"]), {"Cookie", "Authorization", "Accept", "Sec-Fetch-Mode", "Sec-Fetch-Dest"})
        applied = []
        with patch.dict(controller, {"apply_resource": lambda resource: applied.append(resource), "get_applied_resource": lambda resource: None}):
            status = controller["sync_app_instance_access"](instance, definition)
        self.assertFalse(status["accessGuardReady"])
        policy_kinds = {item["kind"] for item in applied if item["kind"] in {"SecurityPolicy", "EnvoyExtensionPolicy"}}
        self.assertEqual(policy_kinds, {"SecurityPolicy", "EnvoyExtensionPolicy"})
        self.assertLess(max(index for index, item in enumerate(applied) if item["kind"] in policy_kinds),
                        min(index for index, item in enumerate(applied) if item["kind"] == "HTTPRoute"))
        for resource in applied:
            if resource["kind"] == "HTTPRoute":
                self.assertTrue(all(not rule["backendRefs"] for rule in resource["spec"]["rules"]))

        def accepted(resource):
            return {"metadata": {**resource["metadata"], "generation": 3, "uid": "gate-uid", "resourceVersion": "7"}, "status": {"ancestors": [{"conditions": [{"type": "Accepted", "status": "True", "observedGeneration": 3}]}]}}
        applied.clear()
        with patch.dict(controller, {"apply_resource": lambda resource: applied.append(resource), "get_applied_resource": accepted, "CALLBACK_REGISTRY_READY": False}):
            self.assertFalse(controller["sync_app_instance_access"](instance, definition)["accessGuardReady"])
        self.assertTrue(all(not rule["backendRefs"] for resource in applied if resource["kind"] == "HTTPRoute" for rule in resource["spec"]["rules"]))
        applied.clear()
        with patch.dict(controller, {"apply_resource": lambda resource: applied.append(resource), "get_applied_resource": accepted, "CALLBACK_REGISTRY_READY": True, "CALLBACK_ADMITTED_UIDS": {"immutable-test-uid"}}):
            self.assertTrue(controller["sync_app_instance_access"](instance, definition)["accessGuardReady"])
        self.assertTrue(all(rule["backendRefs"] for resource in applied if resource["kind"] == "HTTPRoute" for rule in resource["spec"]["rules"]))

        def stale(resource):
            value = accepted(resource)
            value["metadata"]["generation"] = 4
            return value
        with patch.dict(controller, {"apply_resource": lambda resource: None, "get_applied_resource": stale, "CALLBACK_REGISTRY_READY": True, "CALLBACK_ADMITTED_UIDS": {"immutable-test-uid"}}):
            self.assertFalse(controller["sync_app_instance_access"](instance, definition)["accessGuardReady"])

    def test_callback_gate_rejects_foreign_owner_and_deletes_with_preconditions(self):
        controller = load_controller()
        instance = {"metadata": {"name": "openclaw-demo", "uid": "owner-uid"},
                    "spec": {"application": "openclaw"}}
        def current(resource):
            if resource["kind"] != "EnvoyExtensionPolicy" or not resource["metadata"]["name"].endswith("-local-gate"):
                return None
            return {"metadata": {"uid": "gate-uid", "resourceVersion": "42", "labels": {
                "appliance.magicstick.dev/owner-uid": "foreign-uid"}}}
        with patch.dict(controller, {"get_applied_resource": current}):
            with self.assertRaisesRegex(ValueError, "unowned callback gate"):
                controller["sync_app_instance_access"](instance, {}, enabled=False)
        def owned(resource):
            value = current(resource)
            if value:
                value["metadata"]["labels"]["appliance.magicstick.dev/owner-uid"] = "owner-uid"
            return value
        deleted = []
        with patch.dict(controller, {"get_applied_resource": owned, "delete_json": lambda path, body: deleted.append((path, body))}):
            controller["sync_app_instance_access"](instance, {}, enabled=False)
        self.assertEqual(len(deleted), 1)
        self.assertEqual(deleted[0][1]["preconditions"], {"uid": "gate-uid", "resourceVersion": "42"})

    def test_callback_registry_requires_exact_fresh_ack(self):
        import hashlib
        import json
        from datetime import datetime, timezone, timedelta
        controller = load_controller()
        instance = {"metadata": {"name": "pi-coding-demo", "uid": "uid-1"},
                    "spec": {"application": "pi-coding", "values": {"name": "demo"}}}
        current = {"metadata": {"resourceVersion": "1"}, "data": {}}
        status = {"data": {}}
        patches = []
        def read(path):
            return status if path.endswith("-status") else current
        def patch_resource(path, body):
            patches.append(body)
            current["data"].update(body["data"])
        with patch.dict(controller, {"get_json": read, "patch_json": patch_resource}):
            self.assertFalse(controller["reconcile_callback_registry"]([instance]))
            desired = current["data"]["callbacks.json"]
            parsed = json.loads(desired)
            self.assertEqual(parsed["entries"][0]["local"], "https://demo.pi-coding.magicstick.local/oauth2/callback/pi-coding-demo-local")
            self.assertEqual(patches[0]["metadata"]["resourceVersion"], "1")
            digest = hashlib.sha256(desired.encode()).hexdigest()
            status["data"] = {"version": "1", "client-id": "magicstick-human-gateway-local",
                              "desired-sha256": digest, "verified-sha256": digest,
                              "verified-registry": desired,
                              "verified-at": datetime.now(timezone.utc).isoformat()}
            self.assertTrue(controller["reconcile_callback_registry"]([instance]))
            status["data"]["verified-sha256"] = "wrong"
            self.assertFalse(controller["reconcile_callback_registry"]([instance]))
            status["data"]["verified-sha256"] = digest
            status["data"]["verified-at"] = (datetime.now(timezone.utc) - timedelta(seconds=61)).isoformat()
            self.assertFalse(controller["reconcile_callback_registry"]([instance]))

    def test_callback_overflow_preserves_verified_instances(self):
        import hashlib
        import json
        from datetime import datetime, timezone
        controller = load_controller()
        instances = [{"metadata": {"name": "hermes-z" + str(i).zfill(3), "uid": "uid-" + str(i)},
                      "spec": {"application": "hermes", "values": {"name": "z" + str(i).zfill(3)}}}
                     for i in range(120)]
        current = {"metadata": {"resourceVersion": "1"}, "data": {}}
        status = {"data": {}}
        writes = []
        def read(path):
            return status if path.endswith("-status") else current
        def write(_path, body):
            writes.append(body)
            current["data"].update(body["data"])
        with patch.dict(controller, {"get_json": read, "patch_json": write}):
            self.assertFalse(controller["reconcile_callback_registry"](instances))
            raw = current["data"]["callbacks.json"]
            entries = json.loads(raw)["entries"]
            self.assertTrue(entries)
            self.assertLess(len(entries), len(instances))
            original_uids = {entry["uid"] for entry in entries}
            digest = hashlib.sha256(raw.encode()).hexdigest()
            status["data"] = {"version": "1", "client-id": "magicstick-human-gateway-local",
                              "desired-sha256": digest, "verified-sha256": digest,
                              "verified-registry": raw,
                              "verified-at": datetime.now(timezone.utc).isoformat()}
            extra = {"metadata": {"name": "hermes-aaa", "uid": "uid-new"},
                     "spec": {"application": "hermes", "values": {"name": "aaa"}}}
            writes.clear()
            self.assertTrue(controller["reconcile_callback_registry"]([extra] + instances))
            self.assertEqual(writes, [], "overflow must not rewrite the confirmed registry")
            self.assertEqual(controller["CALLBACK_ADMITTED_UIDS"], original_uids)
            self.assertIn("uid-new", controller["CALLBACK_REJECTED_UIDS"])
            definition = {"route": {"serviceName": "instance", "port": 9119}}
            def accepted(resource):
                return {"metadata": {**resource["metadata"], "generation": 1, "uid": "gate-uid", "resourceVersion": "7"}, "status": {"ancestors": [{"conditions": [{"type": "Accepted", "status": "True", "observedGeneration": 1}]}]}}
            applied = []
            with patch.dict(controller, {"CALLBACK_REGISTRY_READY": True, "apply_resource": lambda value: applied.append(value), "get_applied_resource": accepted}):
                result = controller["sync_app_instance_access"](extra, definition)
            self.assertFalse(result["accessGuardReady"])
            self.assertTrue(result["callbackCapacityExceeded"])
            self.assertTrue(all(not rule["backendRefs"] for value in applied if value["kind"] == "HTTPRoute" for rule in value["spec"]["rules"]))

    def test_callback_staging_keeps_only_exact_verified_live_owners(self):
        import hashlib
        from datetime import datetime, timezone
        controller = load_controller()
        first = {"metadata": {"name": "hermes-first", "uid": "uid-first"},
                 "spec": {"application": "hermes", "values": {"name": "first"}}}
        second = {"metadata": {"name": "hermes-second", "uid": "uid-second"},
                  "spec": {"application": "hermes", "values": {"name": "second"}}}
        current = {"metadata": {"resourceVersion": "1"}, "data": {}}
        status = {"data": {}}
        def read(path):
            return status if path.endswith("-status") else current
        def write(_path, body):
            current["data"].update(body["data"])
        def confirm():
            raw = current["data"]["callbacks.json"]
            digest = hashlib.sha256(raw.encode()).hexdigest()
            status["data"] = {"version": "1", "client-id": "magicstick-human-gateway-local",
                              "desired-sha256": digest, "verified-sha256": digest,
                              "verified-registry": raw, "verified-at": datetime.now(timezone.utc).isoformat()}
        with patch.dict(controller, {"get_json": read, "patch_json": write}):
            self.assertFalse(controller["reconcile_callback_registry"]([first]))
            confirm()
            self.assertTrue(controller["reconcile_callback_registry"]([first]))
            self.assertEqual(controller["CALLBACK_ADMITTED_UIDS"], {"uid-first"})
            self.assertTrue(controller["reconcile_callback_registry"]([first, second]))
            self.assertEqual(controller["CALLBACK_ADMITTED_UIDS"], {"uid-first"})
            confirm()
            self.assertTrue(controller["reconcile_callback_registry"]([first, second]))
            self.assertEqual(controller["CALLBACK_ADMITTED_UIDS"], {"uid-first", "uid-second"})
            changed = {**first, "spec": {**first["spec"], "values": {"name": "changed"}}}
            self.assertTrue(controller["reconcile_callback_registry"]([changed, second]))
            self.assertEqual(controller["CALLBACK_ADMITTED_UIDS"], {"uid-second"})
            # Identity has announced an in-flight PUT for the changed host.
            # Reverting the owner before that PUT's ACK must not reactivate
            # the stale original callback merely because it used to be valid.
            pending = current["data"]["callbacks.json"]
            status["data"]["pending-registry"] = pending
            status["data"]["pending-sha256"] = hashlib.sha256(pending.encode()).hexdigest()
            self.assertTrue(controller["reconcile_callback_registry"]([first, second]))
            self.assertEqual(controller["CALLBACK_ADMITTED_UIDS"], {"uid-second"})
            status["data"]["pending-sha256"] = "wrong"
            self.assertFalse(controller["reconcile_callback_registry"]([first, second]))
            status["data"].pop("pending-registry")
            status["data"].pop("pending-sha256")
            self.assertTrue(controller["reconcile_callback_registry"]([second]))
            self.assertEqual(controller["CALLBACK_ADMITTED_UIDS"], {"uid-second"})
            recreated = {**second, "metadata": {"name": "hermes-second", "uid": "uid-replacement"}}
            self.assertTrue(controller["reconcile_callback_registry"]([recreated]))
            self.assertEqual(controller["CALLBACK_ADMITTED_UIDS"], set())

    def test_sharing_reconciliation_has_no_license_probe(self):
        controller = load_controller()
        resource_path = controller["resource_path"]
        self.assertNotIn("instance_sharing_entitled", controller)
        self.assertIn("sync_app_instance_access", controller)
        self.assertEqual(
            resource_path("gateway.networking.k8s.io/v1", "HTTPRoute", "identity-system", "demo-local"),
            "/apis/gateway.networking.k8s.io/v1/namespaces/identity-system/httproutes/demo-local",
        )
        self.assertEqual(
            resource_path("networking.k8s.io/v1", "NetworkPolicy", "paperclip-demo-company", "runtime-egress"),
            "/apis/networking.k8s.io/v1/namespaces/paperclip-demo-company/networkpolicies/runtime-egress",
        )

    def test_paperclip_tenant_runtime_resources_are_instance_scoped(self):
        company_id = "3c58fd1a-a31e-4947-97ab-e7a904915ad0"
        namespace = {
            "metadata": {
                "name": f"paperclip-demo-{company_id}",
                "labels": {
                    "paperclip.io/company-id": company_id,
                    "paperclip.io/managed-by": "paperclip-k8s-plugin",
                },
            },
        }
        instance = {
            "metadata": {"name": "paperclip-demo"},
            "spec": {
                "application": "paperclip",
                "targetNamespace": "ai",
                "values": {"agentExecution": {"maxConcurrentAgents": 2}},
            },
        }

        self.assertIs(
            self.controller["paperclip_tenant_instance"](namespace, [instance]),
            instance,
        )
        resources = self.controller["paperclip_tenant_resources"](namespace, instance)
        by_kind = {resource["kind"]: resource for resource in resources}
        policy = by_kind["NetworkPolicy"]
        self.assertEqual(policy["metadata"]["namespace"], namespace["metadata"]["name"])
        self.assertEqual(
            policy["spec"]["podSelector"],
            {"matchLabels": {"paperclip.io/role": "agent"}},
        )
        self.assertEqual(
            policy["spec"]["egress"],
            [
                {
                    "to": [{
                        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "ai"}},
                        "podSelector": {"matchLabels": {"app": "litellm"}},
                    }],
                    "ports": [{"protocol": "TCP", "port": 4000}],
                },
                {
                    "to": [{
                        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "ai"}},
                        "podSelector": {"matchLabels": {
                            "app.kubernetes.io/name": "paperclip",
                            "app.kubernetes.io/instance": "paperclip-demo",
                            "app.kubernetes.io/component": "server",
                        }},
                    }],
                    "ports": [{"protocol": "TCP", "port": 3100}],
                },
            ],
        )
        self.assertEqual(
            by_kind["ResourceQuota"]["spec"]["hard"],
            {
                "pods": "2",
                "requests.cpu": "1000m",
                "requests.memory": "2Gi",
                "limits.cpu": "4",
                "limits.memory": "8Gi",
            },
        )
        self.assertEqual(
            by_kind["LimitRange"]["spec"]["limits"][0]["max"],
            {"cpu": "2", "memory": "4Gi"},
        )

    def test_paperclip_tenant_matching_is_exact_and_requires_an_active_instance(self):
        company_id = "3c58fd1a-a31e-4947-97ab-e7a904915ad0"
        namespace = {
            "metadata": {
                "name": f"paperclip-demo-{company_id}",
                "labels": {
                    "paperclip.io/company-id": company_id,
                    "paperclip.io/managed-by": "paperclip-k8s-plugin",
                },
            },
        }
        unrelated = {
            "metadata": {"name": "paperclip-dem"},
            "spec": {"application": "paperclip"},
        }
        disabled = {
            "metadata": {"name": "paperclip-demo"},
            "spec": {"application": "paperclip", "enabled": False},
        }

        self.assertIsNone(
            self.controller["paperclip_tenant_instance"](namespace, [unrelated, disabled])
        )

    def test_operator_rbac_can_only_reconcile_required_tenant_resources(self):
        documents = list(yaml.safe_load_all((ROOT / "rbac.yaml").read_text(encoding="utf-8")))
        cluster_role = next(document for document in documents if document["kind"] == "ClusterRole")
        rules = cluster_role["rules"]

        namespace_rule = next(
            rule for rule in rules if rule["apiGroups"] == [""] and rule["resources"] == ["namespaces"]
        )
        quota_rule = next(
            rule
            for rule in rules
            if rule["apiGroups"] == [""] and rule["resources"] == ["resourcequotas", "limitranges"]
        )
        policy_rule = next(
            rule
            for rule in rules
            if rule["apiGroups"] == ["networking.k8s.io"]
            and rule["resources"] == ["networkpolicies"]
        )
        pod_rule = next(
            rule for rule in rules if rule["apiGroups"] == [""] and rule["resources"] == ["pods"]
        )
        self.assertEqual(namespace_rule["verbs"], ["get", "list", "watch", "create"])
        self.assertEqual(quota_rule["verbs"], ["get", "create", "update", "patch"])
        self.assertEqual(policy_rule["verbs"], ["get", "create", "update", "patch", "delete"])
        self.assertEqual(pod_rule["verbs"], ["get", "list", "watch", "delete"])

    def test_default_appliance_is_gpu_neutral(self):
        appliance = yaml.safe_load((ROOT / "default-appliance.yaml").read_text(encoding="utf-8"))
        modules = appliance["spec"]["modules"]

        self.assertEqual(set(modules), {"basis", "dashboard", "litellm", "model-catalog"})
        self.assertNotIn("gpu", modules)
        self.assertNotIn("kubeai", modules)

    def test_controller_rollouts_wait_for_old_reconciler_termination(self):
        deployment = yaml.safe_load((ROOT / "deployment.yaml").read_text(encoding="utf-8"))

        self.assertEqual(deployment["spec"]["replicas"], 1)
        self.assertEqual(
            deployment["spec"]["strategy"],
            {
                "type": "Recreate",
                "rollingUpdate": None,
            },
        )

    def test_accelerator_operators_are_hardware_detected_and_kubeai_stays_on_demand(self):
        manifest = yaml.safe_load((ROOT / "module-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["modules.json"])

        for name in ("gpu", "amd-gpu", "intel-gpu"):
            self.assertFalse(catalog["modules"][name]["default"])
            self.assertEqual(catalog["modules"][name]["activationPolicy"], "hardware-detected")
            self.assertIn("hardware-discovery", catalog["modules"][name]["requires"])
            self.assertTrue(catalog["modules"][name]["waitForReady"])

        self.assertFalse(catalog["modules"]["kubeai"]["default"])
        self.assertEqual(catalog["modules"]["kubeai"]["activationPolicy"], "local-model")
        self.assertEqual(catalog["modules"]["hardware-discovery"]["activationMode"], "static")

    def test_hardware_catalog_uses_standard_vendor_labels_and_resources(self):
        manifest = yaml.safe_load((ROOT / "module-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["modules.json"])["modules"]

        self.assertEqual(
            {
                name: (
                    spec["hardware"]["detectionLabel"],
                    spec["hardware"]["resourceNames"],
                )
                for name, spec in catalog.items()
                if spec.get("hardware")
            },
            {
                "gpu": (
                    "feature.node.kubernetes.io/pci-10de.present",
                    ["nvidia.com/gpu"],
                ),
                "amd-gpu": (
                    "feature.node.kubernetes.io/pci-1002.present",
                    ["amd.com/gpu"],
                ),
                "intel-gpu": (
                    "feature.node.kubernetes.io/pci-8086.present",
                    ["gpu.intel.com/i915", "gpu.intel.com/xe"],
                ),
            },
        )

    def test_hardware_discovery_does_not_install_vendor_operators_without_gpus(self):
        manifest = yaml.safe_load((ROOT / "module-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["modules.json"])
        original = self.controller["ensure_module_activation"]
        self.controller["ensure_module_activation"] = lambda *_args, **_kwargs: self.fail(
            "vendor operators must not be activated without detected hardware"
        )
        nodes = [{
            "metadata": {
                "name": "cpu-only",
                "labels": {"kubernetes.io/os": "linux", "kubernetes.io/arch": "arm64"},
            },
            "status": {
                "nodeInfo": {
                    "architecture": "arm64",
                    "operatingSystem": "linux",
                    "kubeletVersion": "v1.36.3+k3s1",
                },
                "conditions": [{"type": "Ready", "status": "True"}],
                "allocatable": {},
            },
        }]
        try:
            statuses = self.controller["hardware_operator_statuses"](
                catalog,
                {},
                nodes=nodes,
                crd_names=set(),
                activate=True,
            )
        finally:
            self.controller["ensure_module_activation"] = original

        self.assertEqual(set(statuses), {"gpu", "amd-gpu", "intel-gpu"})
        self.assertTrue(all(item["phase"] == "NotRequired" for item in statuses.values()))
        self.assertTrue(all(item["operatorActive"] is False for item in statuses.values()))

    def test_detected_nvidia_gpu_requests_operator_and_becomes_ready_after_resource(self):
        manifest = yaml.safe_load((ROOT / "module-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["modules.json"])
        requested = []
        original = self.controller["ensure_module_activation"]
        self.controller["ensure_module_activation"] = lambda *args, **kwargs: requested.append((args, kwargs))
        node = {
            "metadata": {
                "name": "gpu-node",
                "labels": {
                    "kubernetes.io/os": "linux",
                    "kubernetes.io/arch": "amd64",
                    "feature.node.kubernetes.io/pci-10de.present": "true",
                },
            },
            "status": {
                "nodeInfo": {
                    "architecture": "amd64",
                    "operatingSystem": "linux",
                    "kubeletVersion": "v1.36.3+k3s1",
                },
                "conditions": [{"type": "Ready", "status": "True"}],
                "allocatable": {},
            },
        }
        try:
            initial = self.controller["hardware_operator_statuses"](
                catalog,
                {},
                nodes=[node],
                crd_names=set(),
                activate=True,
            )["gpu"]
        finally:
            self.controller["ensure_module_activation"] = original

        self.assertEqual(initial["phase"], "Detected")
        self.assertEqual(
            requested,
            [(('gpu',), {"auto": True, "activation_source": "hardware-detection"})],
        )

        node["status"]["allocatable"]["nvidia.com/gpu"] = "1"
        activation = {"metadata": {"name": "gpu"}, "spec": {"module": "gpu", "enabled": True}}
        ready = self.controller["hardware_operator_statuses"](
            catalog,
            {"gpu": activation},
            module_statuses={"gpu": {"phase": "Ready"}},
            nodes=[node],
            crd_names={"clusterpolicies.nvidia.com"},
        )["gpu"]

        self.assertEqual(ready["phase"], "Ready")
        self.assertEqual(ready["allocatableResources"], 1)
        self.assertEqual(ready["managedBy"], "magicstick")

    def test_detected_amd_and_intel_gpus_each_request_and_reach_ready(self):
        manifest = yaml.safe_load((ROOT / "module-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["modules.json"])
        providers = {
            "amd-gpu": {
                "detectionLabel": "feature.node.kubernetes.io/pci-1002.present",
                "supportedLabel": "feature.node.kubernetes.io/amd-gpu",
                "resource": "amd.com/gpu",
                "crd": "deviceconfigs.amd.com",
            },
            "intel-gpu": {
                "detectionLabel": "feature.node.kubernetes.io/pci-8086.present",
                "supportedLabel": "intel.feature.node.kubernetes.io/gpu",
                "resource": "gpu.intel.com/i915",
                "crd": "gpudeviceplugins.deviceplugin.intel.com",
            },
        }

        for module_name, provider in providers.items():
            with self.subTest(module=module_name):
                requested = []
                original = self.controller["ensure_module_activation"]
                self.controller["ensure_module_activation"] = (
                    lambda *args, **kwargs: requested.append((args, kwargs))
                )
                node = {
                    "metadata": {
                        "name": module_name + "-node",
                        "labels": {
                            "kubernetes.io/os": "linux",
                            "kubernetes.io/arch": "amd64",
                            provider["detectionLabel"]: "true",
                            provider["supportedLabel"]: "true",
                        },
                    },
                    "status": {
                        "nodeInfo": {
                            "architecture": "amd64",
                            "operatingSystem": "linux",
                            "kubeletVersion": "v1.36.3+k3s1",
                        },
                        "conditions": [{"type": "Ready", "status": "True"}],
                        "allocatable": {},
                    },
                }
                try:
                    initial = self.controller["hardware_operator_statuses"](
                        catalog,
                        {},
                        nodes=[node],
                        crd_names=set(),
                        activate=True,
                    )[module_name]
                finally:
                    self.controller["ensure_module_activation"] = original

                self.assertEqual(initial["phase"], "Detected")
                self.assertEqual(
                    requested,
                    [
                        (
                            (module_name,),
                            {"auto": True, "activation_source": "hardware-detection"},
                        )
                    ],
                )

                node["status"]["allocatable"][provider["resource"]] = "2"
                activation = {
                    "metadata": {"name": module_name},
                    "spec": {"module": module_name, "enabled": True},
                }
                ready = self.controller["hardware_operator_statuses"](
                    catalog,
                    {module_name: activation},
                    module_statuses={module_name: {"phase": "Ready"}},
                    nodes=[node],
                    crd_names={provider["crd"]},
                )[module_name]

                self.assertEqual(ready["phase"], "Ready")
                self.assertEqual(ready["allocatableResources"], 2)
                self.assertEqual(ready["managedBy"], "magicstick")

    def test_missing_hardware_signal_retains_an_existing_operator(self):
        manifest = yaml.safe_load((ROOT / "module-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["modules.json"])
        activation = {
            "metadata": {
                "name": "gpu",
                "annotations": {"appliance.magicstick.dev/auto-enabled": "true"},
            },
            "spec": {"module": "gpu", "enabled": True},
        }

        status = self.controller["hardware_operator_statuses"](
            catalog,
            {"gpu": activation},
            module_statuses={"gpu": {"phase": "Ready"}},
            nodes=[],
            crd_names={"clusterpolicies.nvidia.com"},
        )["gpu"]

        self.assertEqual(status["phase"], "Unknown")
        self.assertTrue(status["operatorActive"])
        self.assertIn("retained", status["message"])

    def test_vendor_support_rule_can_reject_a_detected_amd_gpu(self):
        manifest = yaml.safe_load((ROOT / "module-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["modules.json"])
        node = {
            "metadata": {
                "name": "amd-node",
                "labels": {
                    "kubernetes.io/os": "linux",
                    "kubernetes.io/arch": "amd64",
                    "feature.node.kubernetes.io/pci-1002.present": "true",
                },
            },
            "status": {
                "nodeInfo": {
                    "architecture": "amd64",
                    "operatingSystem": "linux",
                    "kubeletVersion": "v1.36.3",
                },
                "conditions": [{"type": "Ready", "status": "True"}],
                "allocatable": {},
            },
        }
        activation = {"metadata": {"name": "amd-gpu"}, "spec": {"enabled": True}}

        status = self.controller["hardware_operator_statuses"](
            catalog,
            {"amd-gpu": activation},
            module_statuses={"amd-gpu": {"phase": "Ready"}},
            nodes=[node],
            crd_names={"deviceconfigs.amd.com"},
        )["amd-gpu"]

        self.assertEqual(status["phase"], "Unsupported")
        self.assertIn("support rule", status["message"])

    def test_existing_vendor_crd_blocks_a_second_operator_install(self):
        manifest = yaml.safe_load((ROOT / "module-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["modules.json"])
        node = {
            "metadata": {
                "name": "intel-node",
                "labels": {
                    "kubernetes.io/os": "linux",
                    "kubernetes.io/arch": "amd64",
                    "feature.node.kubernetes.io/pci-8086.present": "true",
                },
            },
            "status": {
                "nodeInfo": {
                    "architecture": "amd64",
                    "operatingSystem": "linux",
                    "kubeletVersion": "v1.36.3",
                },
                "conditions": [{"type": "Ready", "status": "True"}],
                "allocatable": {},
            },
        }

        status = self.controller["hardware_operator_statuses"](
            catalog,
            {},
            nodes=[node],
            crd_names={"gpudeviceplugins.deviceplugin.intel.com"},
        )["intel-gpu"]

        self.assertEqual(status["phase"], "Conflict")
        self.assertEqual(status["managedBy"], "external")

    def test_waiting_module_suspends_kustomization_without_deleting_resources(self):
        names = (
            "ensure_module_finalizer",
            "ensure_module_activation",
            "missing_module_dependencies",
            "apply_resource",
            "delete_module_kustomization",
            "patch_module_status",
        )
        originals = {name: self.controller[name] for name in names}
        applied = []
        self.controller["ensure_module_finalizer"] = lambda _activation: None
        self.controller["ensure_module_activation"] = lambda _module, auto=False: None
        self.controller["missing_module_dependencies"] = lambda _spec, _catalog: ["litellm"]
        self.controller["apply_resource"] = applied.append
        self.controller["delete_module_kustomization"] = lambda *_args: self.fail(
            "transient dependency waits must not delete module resources"
        )
        self.controller["patch_module_status"] = lambda *_args, **_kwargs: None
        activation = {
            "metadata": {"name": "anything-llm", "generation": 3},
            "spec": {
                "module": "anything-llm",
                "enabled": True,
                "parameters": {"storage": "2Gi"},
            },
        }
        catalog = {
            "modules": {
                "anything-llm": {
                    "kustomizationName": "app-anything-llm",
                    "path": "magic-cluster/apps/ai/anything-llm/base",
                    "requires": ["litellm"],
                }
            }
        }
        source = {"kind": "GitRepository", "name": "flux-system"}

        try:
            phase, status = self.controller["reconcile_module"](
                "anything-llm", activation, catalog, source
            )
        finally:
            self.controller.update(originals)

        self.assertEqual(phase, "WaitingForModules")
        self.assertEqual(status["kustomization"], "app-anything-llm")
        self.assertEqual(len(applied), 1)
        self.assertTrue(applied[0]["spec"]["suspend"])
        self.assertTrue(applied[0]["spec"]["prune"])
        self.assertEqual(applied[0]["spec"]["deletionPolicy"], "Delete")

    def test_model_module_dependencies_separate_local_and_external_models(self):
        required = self.controller["model_required_modules"]

        self.assertEqual(required("external"), ["litellm", "model-catalog"])
        self.assertEqual(
            required("local", "nvidia-gpu"),
            ["gpu", "kubeai", "litellm", "model-catalog"],
        )
        self.assertEqual(
            required("local", "cpu"),
            ["kubeai", "litellm", "model-catalog"],
        )
        self.assertEqual(
            required("local", "amd-gpu"),
            ["amd-gpu", "kubeai", "litellm", "model-catalog"],
        )
        self.assertEqual(
            required("local", "intel-gpu"),
            ["intel-gpu", "kubeai", "litellm", "model-catalog"],
        )

    def test_model_contract_exposes_all_local_engines_with_explicit_target_matrix(self):
        crd = yaml.safe_load(
            (ROOT / "crds/modelactivations.appliance.magicstick.dev.yaml").read_text(encoding="utf-8")
        )
        local_schema = (
            crd["spec"]["versions"][0]["schema"]["openAPIV3Schema"]["properties"]["spec"]
            ["properties"]["local"]
        )
        self.assertEqual(local_schema["properties"]["engine"]["enum"], ["VLLM", "OLlama"])
        self.assertEqual(local_schema["properties"]["artifact"]["type"], "string")
        self.assertNotIn("freetoken", local_schema["properties"])
        spec_fields = crd["spec"]["versions"][0]["schema"]["openAPIV3Schema"]["properties"]["spec"]["properties"]
        self.assertTrue(spec_fields["external"]["x-kubernetes-preserve-unknown-fields"])
        self.assertEqual(spec_fields["external"]["properties"]["capabilities"]["type"], "object")
        status_schema = (
            crd["spec"]["versions"][0]["schema"]["openAPIV3Schema"]["properties"]
            ["status"]["properties"]
        )
        self.assertEqual(status_schema["artifact"]["type"], "string")
        self.assertEqual(status_schema["precision"]["type"], "string")
        self.assertEqual(status_schema["quantization"]["type"], "string")

        manifest = yaml.safe_load((ROOT / "compute-target-catalog.yaml").read_text(encoding="utf-8"))
        catalog = yaml.safe_load(manifest["data"]["targets.json"])
        self.assertEqual(catalog["schemaVersion"], 3)
        self.assertEqual(catalog["targets"]["cpu"]["engines"], ["VLLM", "OLlama"])
        self.assertEqual(catalog["targets"]["nvidia-gpu"]["engines"], ["VLLM", "OLlama"])
        self.assertEqual(catalog["targets"]["amd-gpu"]["engines"], ["VLLM", "OLlama"])
        self.assertEqual(catalog["targets"]["intel-gpu"]["engines"], ["VLLM"])

    def artifact_preset(self):
        return {
            "artifact-demo": {
                "title": "Artifact demo",
                "modelType": "chat",
                "features": ["TextGeneration"],
                "contextWindow": 2048,
                "variants": [
                    {
                        "id": "vllm-nvidia",
                        "engine": "VLLM",
                        "computeTarget": "nvidia-gpu",
                        "resourceProfile": "magicstick-nvidia-gpu:1",
                        "maxNumSeqs": 1,
                        "defaultArtifact": "awq-int4",
                        "artifacts": [
                            {
                                "id": "awq-int4",
                                "title": "AWQ INT4",
                                "precision": "INT4",
                                "quantization": "AWQ",
                                "url": "hf://example/demo-awq-int4",
                                "vram": "8Gi",
                                "vramMi": 8192,
                            },
                            {
                                "id": "fp8",
                                "title": "FP8",
                                "precision": "FP8",
                                "quantization": "FP8",
                                "url": "hf://example/demo-fp8",
                                "vram": "12Gi",
                                "vramMi": 12288,
                            },
                        ],
                    }
                ],
            }
        }

    def test_preset_variant_uses_default_artifact_and_then_allowed_local_overrides(self):
        activation = {
            "metadata": {"name": "artifact-default"},
            "spec": {
                "local": {
                    "preset": "artifact-demo",
                    "contextWindow": 4096,
                    "url": "hf://attacker/forged-checkpoint",
                    "unsupportedOverride": "must-not-leak",
                }
            },
        }

        resolved = self.controller["merged_local_model"](activation, self.artifact_preset())

        self.assertEqual(resolved["artifact"], "awq-int4")
        self.assertEqual(resolved["url"], "hf://example/demo-awq-int4")
        self.assertEqual(resolved["precision"], "INT4")
        self.assertEqual(resolved["quantization"], "AWQ")
        self.assertEqual(resolved["vramMi"], 8192)
        self.assertEqual(resolved["contextWindow"], 4096)
        self.assertNotIn("artifacts", resolved)
        self.assertNotIn("unsupportedOverride", resolved)

    def test_preset_variant_resolves_explicit_artifact_from_allowlist(self):
        activation = {
            "metadata": {"name": "artifact-explicit"},
            "spec": {"local": {"preset": "artifact-demo", "artifact": "fp8"}},
        }

        resolved = self.controller["merged_local_model"](activation, self.artifact_preset())

        self.assertEqual(resolved["artifact"], "fp8")
        self.assertEqual(resolved["url"], "hf://example/demo-fp8")
        self.assertEqual(resolved["precision"], "FP8")
        self.assertEqual(resolved["quantization"], "FP8")
        self.assertEqual(resolved["vramMi"], 12288)
        _resource, runtime = self.controller["kubeai_model_resource"](
            activation,
            self.artifact_preset(),
        )
        self.assertEqual(runtime["artifact"], "fp8")
        self.assertEqual(runtime["precision"], "FP8")
        self.assertEqual(runtime["quantization"], "FP8")

    def test_model_status_persists_resolved_artifact_metadata(self):
        patches = []
        original = self.controller["patch_json"]
        self.controller["patch_json"] = lambda path, payload: patches.append((path, payload))
        try:
            self.controller["patch_model_status"](
                {"metadata": {"name": "artifact-status", "namespace": "ai-system"}},
                "Ready",
                "CatalogReady",
                "ready",
                artifact="awq-int4",
                precision="INT4",
                quantization="AWQ",
            )
        finally:
            self.controller["patch_json"] = original

        status = patches[0][1]["status"]
        self.assertEqual(status["artifact"], "awq-int4")
        self.assertEqual(status["precision"], "INT4")
        self.assertEqual(status["quantization"], "AWQ")

    def test_preset_variant_rejects_unknown_artifact(self):
        activation = {
            "metadata": {"name": "artifact-unknown"},
            "spec": {"local": {"preset": "artifact-demo", "artifact": "not-allowed"}},
        }

        with self.assertRaisesRegex(ValueError, "unknown local model artifact not-allowed"):
            self.controller["merged_local_model"](activation, self.artifact_preset())

    def test_legacy_preset_variant_without_artifacts_remains_compatible(self):
        presets = {
            "legacy-demo": {
                "modelType": "chat",
                "variants": [
                    {
                        "id": "vllm-nvidia",
                        "engine": "VLLM",
                        "computeTarget": "nvidia-gpu",
                        "url": "hf://example/legacy",
                        "vram": "4Gi",
                        "vramMi": 4096,
                    }
                ],
            }
        }
        activation = {
            "metadata": {"name": "legacy-compatible"},
            "spec": {"local": {"preset": "legacy-demo"}},
        }

        resolved = self.controller["merged_local_model"](activation, presets)

        self.assertEqual(resolved["url"], "hf://example/legacy")
        self.assertNotIn("artifact", resolved)
        activation["spec"]["local"]["url"] = "hf://example/legacy-override"
        resolved = self.controller["merged_local_model"](activation, presets)
        self.assertEqual(resolved["url"], "hf://example/legacy-override")
        activation["spec"]["local"]["artifact"] = "fp8"
        with self.assertRaisesRegex(ValueError, "unknown local model artifact fp8 for legacy preset"):
            self.controller["merged_local_model"](activation, presets)

    def test_qwen38_preset_generates_validated_single_gpu_runtime(self):
        manifest = yaml.safe_load((ROOT / "model-presets.yaml").read_text(encoding="utf-8"))
        presets = yaml.safe_load(manifest["data"]["presets.json"])["presets"]
        preset = presets["qwen3827b"]["variants"][0]
        activation = {
            "metadata": {"name": "qwen3827b"},
            "spec": {
                "targetNamespace": "ai",
                "local": {"preset": "qwen3827b"},
            },
        }

        resource, runtime = self.controller["kubeai_model_resource"](activation, presets)

        self.assertEqual(preset["url"], "hf://cyankiwi/Qwen3.8-27B-AWQ-INT4")
        self.assertEqual(preset["maxOutputTokens"], 8192)
        self.assertEqual(runtime["vramMi"], 24062)
        self.assertEqual(runtime["computeTarget"], "nvidia-gpu")
        self.assertEqual(runtime["engine"], "VLLM")
        self.assertEqual(runtime["artifact"], "awq-int4")
        self.assertEqual(runtime["precision"], "int4")
        self.assertEqual(runtime["quantization"], "awq")
        self.assertEqual(runtime["resourceProfile"], "magicstick-nvidia-gpu:1")
        self.assertEqual(resource["metadata"]["annotations"]["ai-appliance.io/context-window"], "20000")
        self.assertEqual(resource["metadata"]["annotations"]["ai-appliance.io/max-output-tokens"], "8192")
        self.assertEqual(resource["spec"]["env"]["MAGICSTICK_VLLM_VRAM_LIMIT"], "24062Mi")
        self.assertEqual(
            resource["spec"]["args"],
            [
                "--tensor-parallel-size=1",
                "--reasoning-parser=qwen3",
                "--enable-auto-tool-choice",
                "--tool-call-parser=qwen3_coder",
                "--max-model-len=20000",
                "--max-num-seqs=1",
                "--kv-cache-dtype=auto",
            ],
        )

        activation["spec"]["local"]["kvCacheType"] = "fp8"
        fp8_resource, fp8_runtime = self.controller["kubeai_model_resource"](activation, presets)
        self.assertEqual(fp8_runtime["kvCacheType"], "fp8")
        self.assertIn("--kv-cache-dtype=fp8", fp8_resource["spec"]["args"])
        self.assertNotIn("--calculate-kv-scales", fp8_resource["spec"]["args"])
        self.assertNotIn("--kv-cache-dtype=auto", fp8_resource["spec"]["args"])

    def test_cpu_preset_generates_cpu_runtime_without_gpu_requirements(self):
        manifest = yaml.safe_load((ROOT / "model-presets.yaml").read_text(encoding="utf-8"))
        presets = yaml.safe_load(manifest["data"]["presets.json"])["presets"]
        catalog_manifest = yaml.safe_load((ROOT / "compute-target-catalog.yaml").read_text(encoding="utf-8"))
        compute_catalog = yaml.safe_load(catalog_manifest["data"]["targets.json"])
        activation = {
            "metadata": {"name": "qwen2505bcpu"},
            "spec": {
                "targetNamespace": "ai",
                "local": {"preset": "qwen2505bcpu", "computeTarget": "cpu"},
            },
        }
        original = self.controller["cluster_architectures"]
        self.controller["cluster_architectures"] = lambda: {"arm64"}
        try:
            resource, runtime = self.controller["kubeai_model_resource"](
                activation,
                presets,
                compute_catalog,
            )
        finally:
            self.controller["cluster_architectures"] = original

        self.assertEqual(runtime["computeTarget"], "cpu")
        self.assertEqual(runtime["resourceProfile"], "magicstick-vllm-cpu-memory:256")
        self.assertEqual(runtime["memoryMi"], 4096)
        self.assertEqual(runtime["vramMi"], 0)
        self.assertEqual(resource["spec"]["engine"], "VLLM")
        self.assertEqual(resource["spec"]["env"]["MAGICSTICK_COMPUTE_TARGET"], "cpu")
        self.assertEqual(resource["spec"]["env"]["MAGICSTICK_VLLM_WRAPPER_ENABLED"], "true")
        self.assertTrue(resource["spec"]["env"]["PYTHONPATH"].startswith("/opt/magicstick/vllm-wrapper"))
        self.assertNotIn("VLLM_CPU_KVCACHE_SPACE", resource["spec"]["env"])
        self.assertNotIn("MAGICSTICK_VLLM_VRAM_LIMIT", resource["spec"]["env"])
        self.assertIn("--kv-cache-memory-bytes=536870912", resource["spec"]["args"])
        self.assertEqual(
            resource["metadata"]["labels"]["appliance.magicstick.dev/compute-target"],
            "cpu",
        )

        release = yaml.safe_load(
            (CLUSTER_ROOT / "platform/ai/kubeai/base/helmrelease.yaml").read_text(encoding="utf-8")
        )
        profile_name, multiple = runtime["resourceProfile"].split(":", 1)
        profile = release["spec"]["values"]["resourceProfiles"][profile_name]
        self.assertEqual(profile["requests"]["memory"], "16Mi")
        self.assertEqual(int(multiple) * 16, runtime["memoryMi"])
        self.assertEqual(int(multiple) * 4, 1024)

    def test_cpu_vllm_uses_dashboard_derived_kv_cache_budget(self):
        catalog_manifest = yaml.safe_load((ROOT / "compute-target-catalog.yaml").read_text(encoding="utf-8"))
        compute_catalog = yaml.safe_load(catalog_manifest["data"]["targets.json"])
        activation = {
            "metadata": {"name": "cpu-derived-cache"},
            "spec": {
                "targetNamespace": "ai",
                "local": {
                    "engine": "VLLM",
                    "computeTarget": "cpu",
                    "url": "hf://example/model",
                    "memoryRequiredMi": 5200,
                    "contextWindow": 4096,
                    "maxNumSeqs": 1,
                    "kvCacheMemoryBytes": 104857600,
                },
            },
        }
        original = self.controller["cluster_architectures"]
        self.controller["cluster_architectures"] = lambda: {"amd64"}
        try:
            resource, _runtime = self.controller["kubeai_model_resource"](
                activation,
                {},
                compute_catalog,
            )
        finally:
            self.controller["cluster_architectures"] = original

        self.assertIn("--kv-cache-memory-bytes=104857600", resource["spec"]["args"])
        self.assertNotIn("--kv-cache-memory-bytes=536870912", resource["spec"]["args"])

    def test_cpu_vllm_rejects_fp8_kv_cache(self):
        catalog_manifest = yaml.safe_load((ROOT / "compute-target-catalog.yaml").read_text(encoding="utf-8"))
        compute_catalog = yaml.safe_load(catalog_manifest["data"]["targets.json"])
        activation = {
            "metadata": {"name": "cpu-fp8-cache"},
            "spec": {
                "targetNamespace": "ai",
                "local": {
                    "engine": "VLLM",
                    "computeTarget": "cpu",
                    "url": "hf://example/model",
                    "kvCacheType": "fp8",
                },
            },
        }

        with self.assertRaisesRegex(ValueError, "only on CUDA and ROCm"):
            self.controller["kubeai_model_resource"](activation, {}, compute_catalog)

    def test_ollama_cpu_preset_generates_native_kubeai_ollama_runtime(self):
        manifest = yaml.safe_load((ROOT / "model-presets.yaml").read_text(encoding="utf-8"))
        presets = yaml.safe_load(manifest["data"]["presets.json"])["presets"]
        catalog_manifest = yaml.safe_load((ROOT / "compute-target-catalog.yaml").read_text(encoding="utf-8"))
        compute_catalog = yaml.safe_load(catalog_manifest["data"]["targets.json"])
        activation = {
            "metadata": {"name": "qwen2505b-ollama-cpu"},
            "spec": {
                "targetNamespace": "ai",
                "local": {
                    "preset": "qwen2505bcpu",
                    "engine": "OLlama",
                    "computeTarget": "cpu",
                    "kvCacheType": "q8_0",
                },
            },
        }
        original = self.controller["cluster_architectures"]
        self.controller["cluster_architectures"] = lambda: {"arm64"}
        try:
            resource, runtime = self.controller["kubeai_model_resource"](
                activation,
                presets,
                compute_catalog,
            )
        finally:
            self.controller["cluster_architectures"] = original

        self.assertEqual(runtime["engine"], "OLlama")
        self.assertEqual(runtime["computeTarget"], "cpu")
        self.assertEqual(runtime["resourceProfile"], "magicstick-ollama-cpu-memory:128")
        self.assertEqual(runtime["memoryMi"], 2048)
        self.assertEqual(resource["spec"]["engine"], "OLlama")
        self.assertEqual(resource["spec"]["url"], "ollama://qwen2.5:0.5b-instruct-q4_K_M")
        self.assertEqual(runtime["artifact"], "q4-k-m")
        self.assertEqual(runtime["precision"], "int4")
        self.assertEqual(runtime["quantization"], "q4_k_m")
        self.assertEqual(resource["spec"]["args"], [])
        self.assertEqual(resource["spec"]["env"]["OLLAMA_CONTEXT_LENGTH"], "2048")
        self.assertEqual(resource["spec"]["env"]["OLLAMA_NUM_PARALLEL"], "1")
        self.assertEqual(resource["spec"]["env"]["OLLAMA_MAX_LOADED_MODELS"], "1")
        self.assertEqual(resource["spec"]["env"]["OLLAMA_KV_CACHE_TYPE"], "q8_0")
        self.assertEqual(resource["spec"]["env"]["OLLAMA_FLASH_ATTENTION"], "1")
        self.assertEqual(runtime["kvCacheType"], "q8_0")
        self.assertNotIn("MAGICSTICK_VLLM_WRAPPER_ENABLED", resource["spec"]["env"])
        self.assertNotIn("MAGICSTICK_VLLM_VRAM_LIMIT", resource["spec"]["env"])

        release = yaml.safe_load(
            (CLUSTER_ROOT / "platform/ai/kubeai/base/helmrelease.yaml").read_text(encoding="utf-8")
        )
        profile_name, multiple = runtime["resourceProfile"].split(":", 1)
        profile = release["spec"]["values"]["resourceProfiles"][profile_name]
        self.assertEqual(profile["requests"]["memory"], "16Mi")
        self.assertEqual(int(multiple) * 16, runtime["memoryMi"])
        self.assertEqual(int(multiple) * 8, 1024)

    def test_cpu_memory_override_changes_kubeai_resource_profile_multiplier_for_both_engines(self):
        manifest = yaml.safe_load((ROOT / "model-presets.yaml").read_text(encoding="utf-8"))
        presets = yaml.safe_load(manifest["data"]["presets.json"])["presets"]
        catalog_manifest = yaml.safe_load((ROOT / "compute-target-catalog.yaml").read_text(encoding="utf-8"))
        compute_catalog = yaml.safe_load(catalog_manifest["data"]["targets.json"])
        original = self.controller["cluster_architectures"]
        self.controller["cluster_architectures"] = lambda: {"amd64"}
        try:
            for engine, profile_name in (
                ("VLLM", "magicstick-vllm-cpu-memory"),
                ("OLlama", "magicstick-ollama-cpu-memory"),
            ):
                with self.subTest(engine=engine):
                    activation = {
                        "metadata": {"name": "cpu-custom-memory-" + engine.lower()},
                        "spec": {
                            "targetNamespace": "ai",
                            "local": {
                                "preset": "qwen2505bcpu",
                                "engine": engine,
                                "computeTarget": "cpu",
                                "memoryRequiredMi": 6145,
                            },
                        },
                    }
                    resource, runtime = self.controller["kubeai_model_resource"](
                        activation,
                        presets,
                        compute_catalog,
                    )

                    # The request is rounded up to the 16 MiB resource-profile
                    # unit and reaches the generated KubeAI Model for both
                    # supported CPU inference engines.
                    self.assertEqual(runtime["memoryMi"], 6160)
                    self.assertEqual(runtime["resourceProfile"], profile_name + ":385")
                    self.assertEqual(resource["spec"]["resourceProfile"], profile_name + ":385")
        finally:
            self.controller["cluster_architectures"] = original

    def test_modelactivation_crd_exposes_cpu_memory_reservation(self):
        manifest = yaml.safe_load(
            (ROOT / "crds/modelactivations.appliance.magicstick.dev.yaml").read_text(encoding="utf-8")
        )
        local_properties = (
            manifest["spec"]["versions"][0]["schema"]["openAPIV3Schema"]
            ["properties"]["spec"]["properties"]["local"]["properties"]
        )

        self.assertEqual(local_properties["memoryRequiredMi"]["type"], "integer")
        self.assertEqual(local_properties["memoryRequiredMi"]["minimum"], 16)

    def test_ollama_selects_vendor_specific_gpu_profiles_but_not_intel(self):
        manifest = yaml.safe_load((ROOT / "model-presets.yaml").read_text(encoding="utf-8"))
        presets = yaml.safe_load(manifest["data"]["presets.json"])["presets"]
        catalog_manifest = yaml.safe_load((ROOT / "compute-target-catalog.yaml").read_text(encoding="utf-8"))
        compute_catalog = yaml.safe_load(catalog_manifest["data"]["targets.json"])
        originals = {
            "cluster_architectures": self.controller["cluster_architectures"],
            "list_items": self.controller["list_items"],
        }
        self.controller["cluster_architectures"] = lambda: {"amd64"}
        self.controller["list_items"] = lambda path: [{
            "metadata": {"labels": {"kubernetes.io/os": "linux"}},
            "spec": {},
            "status": {
                "nodeInfo": {"architecture": "amd64"},
                "conditions": [{"type": "Ready", "status": "True"}],
                "allocatable": {"amd.com/gpu": "1", "nvidia.com/gpu": "1"},
            },
        }] if path == "/api/v1/nodes" else []
        try:
            for target, expected_profile in (
                ("nvidia-gpu", "magicstick-ollama-nvidia-gpu:1"),
                ("amd-gpu", "magicstick-ollama-amd-gpu:1"),
            ):
                with self.subTest(target=target):
                    activation = {
                        "metadata": {"name": "ollama-" + target},
                        "spec": {
                            "targetNamespace": "ai",
                            "local": {
                                "preset": "qwen2505bcpu",
                                "engine": "OLlama",
                                "computeTarget": target,
                            },
                        },
                    }
                    resource, runtime = self.controller["kubeai_model_resource"](
                        activation,
                        presets,
                        compute_catalog,
                    )
                    self.assertEqual(runtime["resourceProfile"], expected_profile)
                    self.assertEqual(resource["spec"]["engine"], "OLlama")
                    self.assertEqual(resource["spec"]["env"]["MAGICSTICK_ENGINE"], "OLlama")

            with self.assertRaisesRegex(ValueError, "intel-gpu does not support OLlama"):
                self.controller["kubeai_model_resource"]({
                    "metadata": {"name": "ollama-intel"},
                    "spec": {
                        "targetNamespace": "ai",
                        "local": {
                            "preset": "qwen2505bcpu",
                            "engine": "OLlama",
                            "computeTarget": "intel-gpu",
                        },
                    },
                }, presets, compute_catalog)
        finally:
            self.controller.update(originals)

    def test_ollama_rejects_vllm_url_and_raw_server_arguments(self):
        base = {
            "metadata": {"name": "invalid-ollama"},
            "spec": {
                "targetNamespace": "ai",
                "local": {
                    "engine": "OLlama",
                    "computeTarget": "cpu",
                    "url": "hf://example/model",
                },
            },
        }
        with self.assertRaisesRegex(ValueError, "must use the ollama:// scheme"):
            self.controller["kubeai_model_resource"](base, {})

        base["spec"]["local"]["url"] = "ollama://qwen2.5:0.5b"
        base["spec"]["local"]["args"] = ["serve"]
        with self.assertRaisesRegex(ValueError, "local.args is not supported"):
            self.controller["kubeai_model_resource"](base, {})

    def test_portable_preset_generates_amd_and_intel_gpu_runtimes(self):
        manifest = yaml.safe_load((ROOT / "model-presets.yaml").read_text(encoding="utf-8"))
        presets = yaml.safe_load(manifest["data"]["presets.json"])["presets"]
        catalog_manifest = yaml.safe_load((ROOT / "compute-target-catalog.yaml").read_text(encoding="utf-8"))
        compute_catalog = yaml.safe_load(catalog_manifest["data"]["targets.json"])
        originals = {
            "cluster_architectures": self.controller["cluster_architectures"],
            "list_items": self.controller["list_items"],
        }
        self.controller["cluster_architectures"] = lambda: {"amd64"}
        self.controller["list_items"] = lambda path: [{
            "metadata": {"labels": {"kubernetes.io/os": "linux"}},
            "spec": {},
            "status": {
                "nodeInfo": {"architecture": "amd64"},
                "conditions": [{"type": "Ready", "status": "True"}],
                "allocatable": {"amd.com/gpu": "1", "gpu.intel.com/xe": "1"},
            },
        }] if path == "/api/v1/nodes" else []
        try:
            for target, profile in (
                ("amd-gpu", "magicstick-amd-gpu:1"),
                ("intel-gpu", "magicstick-intel-xe-gpu:1"),
            ):
                with self.subTest(target=target):
                    activation = {
                        "metadata": {"name": "portable-" + target},
                        "spec": {
                            "targetNamespace": "ai",
                            "local": {"preset": "qwen2505bcpu", "computeTarget": target},
                        },
                    }
                    resource, runtime = self.controller["kubeai_model_resource"](
                        activation,
                        presets,
                        compute_catalog,
                    )
                    self.assertEqual(runtime["computeTarget"], target)
                    self.assertEqual(runtime["resourceProfile"], profile)
                    self.assertEqual(runtime["vramMi"], 4096)
                    self.assertEqual(resource["spec"]["env"]["MAGICSTICK_COMPUTE_TARGET"], target)
                    self.assertEqual(resource["spec"]["env"]["MAGICSTICK_VLLM_VRAM_LIMIT"], "4Gi")
                    self.assertNotIn("--kv-cache-memory-bytes=536870912", resource["spec"]["args"])
        finally:
            self.controller.update(originals)

    def test_all_qwen_chat_presets_generate_every_supported_runtime_variant(self):
        manifest = yaml.safe_load((ROOT / "model-presets.yaml").read_text(encoding="utf-8"))
        presets = yaml.safe_load(manifest["data"]["presets.json"])["presets"]
        catalog_manifest = yaml.safe_load((ROOT / "compute-target-catalog.yaml").read_text(encoding="utf-8"))
        compute_catalog = yaml.safe_load(catalog_manifest["data"]["targets.json"])
        preset_ids = (
            "qwen3508b",
            "qwen352b",
            "qwen354b",
            "qwen359b",
            "qwen3527b",
            "qwen3535b",
            "qwen3627b",
            "qwen3635b",
            "qwen3827b",
        )
        matrix = (
            ("VLLM", "cpu"),
            ("OLlama", "cpu"),
            ("VLLM", "nvidia-gpu"),
            ("OLlama", "nvidia-gpu"),
            ("VLLM", "amd-gpu"),
            ("OLlama", "amd-gpu"),
            ("VLLM", "intel-gpu"),
        )
        originals = {
            "cluster_architectures": self.controller["cluster_architectures"],
            "list_items": self.controller["list_items"],
        }
        self.controller["cluster_architectures"] = lambda: {"amd64"}
        self.controller["list_items"] = lambda path: [{
            "metadata": {
                "labels": {
                    "kubernetes.io/os": "linux",
                    "feature.node.kubernetes.io/amd-gpu": "true",
                    "intel.feature.node.kubernetes.io/gpu": "true",
                },
            },
            "spec": {},
            "status": {
                "nodeInfo": {"architecture": "amd64"},
                "conditions": [{"type": "Ready", "status": "True"}],
                "allocatable": {
                    "nvidia.com/gpu": "1",
                    "amd.com/gpu": "1",
                    "gpu.intel.com/xe": "1",
                },
            },
        }] if path == "/api/v1/nodes" else []
        try:
            for preset_id in preset_ids:
                for engine, target in matrix:
                    with self.subTest(preset=preset_id, engine=engine, target=target):
                        activation = {
                            "metadata": {"name": f"{preset_id}-{engine.lower()}-{target}"},
                            "spec": {
                                "targetNamespace": "ai",
                                "local": {
                                    "preset": preset_id,
                                    "engine": engine,
                                    "computeTarget": target,
                                },
                            },
                        }
                        resource, runtime = self.controller["kubeai_model_resource"](
                            activation,
                            presets,
                            compute_catalog,
                        )
                        self.assertEqual(runtime["engine"], engine)
                        self.assertEqual(runtime["computeTarget"], target)
                        self.assertEqual(resource["spec"]["engine"], engine)
                        if engine == "VLLM":
                            self.assertTrue(resource["spec"]["url"].startswith("hf://"))
                        else:
                            self.assertTrue(resource["spec"]["url"].startswith("ollama://"))
                            self.assertEqual(resource["spec"]["args"], [])
        finally:
            self.controller.update(originals)

    def test_preset_variant_must_support_selected_compute_target(self):
        manifest = yaml.safe_load((ROOT / "model-presets.yaml").read_text(encoding="utf-8"))
        presets = yaml.safe_load(manifest["data"]["presets.json"])["presets"]
        catalog_manifest = yaml.safe_load((ROOT / "compute-target-catalog.yaml").read_text(encoding="utf-8"))
        compute_catalog = yaml.safe_load(catalog_manifest["data"]["targets.json"])
        activation = {
            "metadata": {"name": "qwen352bvlembedding"},
            "spec": {
                "targetNamespace": "ai",
                "local": {"preset": "qwen352bvlembedding", "computeTarget": "cpu"},
            },
        }
        original = self.controller["cluster_architectures"]
        self.controller["cluster_architectures"] = lambda: {"arm64"}
        try:
            with self.assertRaisesRegex(ValueError, "has no unique VLLM/cpu variant"):
                self.controller["kubeai_model_resource"](activation, presets, compute_catalog)
        finally:
            self.controller["cluster_architectures"] = original

    def test_nvidia_capacity_uses_allocatable_resources(self):
        original = self.controller["list_items"]
        self.controller["list_items"] = lambda _path: [
            {"status": {"allocatable": {"nvidia.com/gpu": "2"}}},
            {"status": {"capacity": {"nvidia.com/gpu": "1"}}},
            {"status": {"allocatable": {}}},
        ]
        try:
            self.assertEqual(self.controller["nvidia_gpu_capacity"](), 3)
        finally:
            self.controller["list_items"] = original

    def test_external_model_reconciliation_never_requests_gpu_runtime(self):
        names = (
            "ensure_model_finalizer",
            "ensure_module_activation",
            "module_ready",
            "catalog_contains_model",
            "patch_model_status",
            "nvidia_gpu_capacity",
        )
        originals = {name: self.controller[name] for name in names}
        requested = []
        statuses = []
        self.controller["ensure_model_finalizer"] = lambda _activation: None
        self.controller["ensure_module_activation"] = lambda module, auto=False: requested.append((module, auto))
        self.controller["module_ready"] = lambda _module, _catalog: True
        self.controller["catalog_contains_model"] = lambda _namespace, _name: True
        self.controller["patch_model_status"] = lambda *args, **kwargs: statuses.append((args, kwargs))
        self.controller["nvidia_gpu_capacity"] = lambda: self.fail("external models must not inspect GPU capacity")
        activation = {
            "metadata": {"name": "remote-chat", "namespace": "ai-system", "generation": 1},
            "spec": {"type": "external", "targetNamespace": "ai", "external": {"model": "openai/example"}},
        }
        try:
            phase, _status = self.controller["reconcile_model_activation"](activation, {"modules": {}}, {})
        finally:
            self.controller.update(originals)

        self.assertEqual(phase, "Ready")
        self.assertEqual(requested, [("litellm", True), ("model-catalog", True)])
        self.assertEqual(statuses[-1][0][1], "Ready")

    def test_local_model_waits_for_gpu_before_creating_kubeai_model(self):
        names = (
            "ensure_model_finalizer",
            "ensure_module_activation",
            "module_ready",
            "kubeai_model_resource",
            "nvidia_gpu_capacity",
            "patch_model_status",
            "apply_resource",
        )
        originals = {name: self.controller[name] for name in names}
        requested = []
        statuses = []
        self.controller["ensure_model_finalizer"] = lambda _activation: None
        self.controller["ensure_module_activation"] = lambda module, auto=False: requested.append((module, auto))
        self.controller["module_ready"] = lambda _module, _catalog: True
        runtime = {
            "computeTarget": "nvidia-gpu",
            "engine": "VLLM",
            "kvCacheType": "fp8",
            "resourceProfile": "magicstick-nvidia-gpu:1",
            "vramMi": 8192,
            "memoryMi": 0,
        }
        self.controller["kubeai_model_resource"] = lambda _activation, _presets: ({}, runtime)
        self.controller["nvidia_gpu_capacity"] = lambda: 0
        self.controller["patch_model_status"] = lambda *args, **kwargs: statuses.append((args, kwargs))
        self.controller["apply_resource"] = lambda _resource: self.fail("KubeAI Model must not be created without a GPU")
        activation = {
            "metadata": {"name": "local-chat", "namespace": "ai-system", "generation": 1},
            "spec": {"type": "local", "targetNamespace": "ai", "local": {}},
        }
        try:
            phase, status = self.controller["reconcile_model_activation"](
                activation,
                {"modules": {"gpu": {"activationPolicy": "hardware-detected"}}},
                {},
            )
        finally:
            self.controller.update(originals)

        self.assertEqual(phase, "WaitingForGPU")
        self.assertEqual(status["vramRequiredMi"], 8192)
        self.assertEqual(
            requested,
            [("kubeai", True), ("litellm", True), ("model-catalog", True)],
        )
        self.assertEqual(statuses[-1][0][1], "WaitingForGPU")

    def test_local_model_stays_starting_until_kubeai_has_a_ready_replica(self):
        names = (
            "ensure_model_finalizer",
            "ensure_module_activation",
            "module_ready",
            "kubeai_model_resource",
            "nvidia_gpu_capacity",
            "crd_exists",
            "apply_resource",
            "get_resource",
            "catalog_contains_model",
            "patch_model_status",
            "list_items",
        )
        originals = {name: self.controller[name] for name in names}
        statuses = []
        resource = {
            "metadata": {"name": "local-chat", "namespace": "ai"},
            "spec": {"minReplicas": 1},
            "status": {"replicas": {"all": 1, "ready": 0}},
        }
        self.controller["ensure_model_finalizer"] = lambda _activation: None
        self.controller["ensure_module_activation"] = lambda _module, auto=False: None
        self.controller["module_ready"] = lambda _module, _catalog: True
        runtime = {
            "computeTarget": "nvidia-gpu",
            "engine": "VLLM",
            "kvCacheType": "fp8",
            "resourceProfile": "magicstick-nvidia-gpu:1",
            "vramMi": 8192,
            "memoryMi": 0,
        }
        self.controller["kubeai_model_resource"] = lambda _activation, _presets: (resource, runtime)
        self.controller["nvidia_gpu_capacity"] = lambda: 1
        self.controller["crd_exists"] = lambda _name: True
        self.controller["apply_resource"] = lambda _resource: resource
        self.controller["get_resource"] = lambda *_args: resource
        self.controller["catalog_contains_model"] = lambda *_args: self.fail(
            "an unready KubeAI model must not be accepted from the catalog"
        )
        self.controller["patch_model_status"] = lambda *args, **kwargs: statuses.append((args, kwargs))
        self.controller["list_items"] = lambda _path: [{"metadata": {"name": "model-local-chat-example"}, "status": {"phase": "Pending"}}]
        activation = {
            "metadata": {"name": "local-chat", "namespace": "ai-system", "generation": 1},
            "spec": {"type": "local", "targetNamespace": "ai", "local": {}},
        }
        try:
            phase, status = self.controller["reconcile_model_activation"](activation, {"modules": {}}, {})
        finally:
            self.controller.update(originals)

        self.assertEqual(phase, "Starting")
        self.assertEqual(
            status["message"],
            "Waiting for KubeAI/VLLM on nvidia-gpu to become ready: 0/1 replicas ready.",
        )
        self.assertEqual(statuses[-1][0][1], "Starting")
        self.assertEqual(statuses[-1][0][2], "WaitingForReadyReplica")
        self.assertEqual(statuses[-1][1]["requested_kv_cache_type"], "fp8")
        self.assertEqual(statuses[-1][1]["effective_kv_cache_type"], "")

    def test_ollama_alias_is_created_after_source_download_finishes(self):
        names = ("list_items", "ollama_request_json")
        originals = {name: self.controller[name] for name in names}
        calls = []
        tag_responses = iter([
            {"models": [{"name": "qwen3.8:27b-q4_K_M"}]},
            {
                "models": [
                    {"name": "qwen3.8:27b-q4_K_M"},
                    {"name": "qwen3827b:latest"},
                ]
            },
        ])
        self.controller["list_items"] = lambda _path: [{
            "metadata": {
                "name": "model-qwen3827b-example",
                "annotations": {"model-pod-port": "8000"},
            },
            "status": {
                "podIP": "10.42.0.10",
                "conditions": [{"type": "Ready", "status": "True"}],
            },
        }]

        def request(endpoint, method, path, body=None):
            calls.append((endpoint, method, path, body))
            if path == "/api/tags":
                return next(tag_responses)
            return {}

        self.controller["ollama_request_json"] = request
        try:
            phase, reason, message = self.controller["ensure_ollama_model_alias"](
                "ai",
                "qwen3827b",
                "ollama://qwen3.8:27b-q4_K_M",
            )
        finally:
            self.controller.update(originals)

        self.assertEqual((phase, reason), ("Ready", "ReplicaReady"))
        self.assertIn("every ready model pod", message)
        self.assertEqual(
            calls,
            [
                ("http://10.42.0.10:8000", "GET", "/api/tags", None),
                (
                    "http://10.42.0.10:8000",
                    "POST",
                    "/api/copy",
                    {"source": "qwen3.8:27b-q4_K_M", "destination": "qwen3827b"},
                ),
                ("http://10.42.0.10:8000", "GET", "/api/tags", None),
            ],
        )

    def test_ollama_ready_pod_missing_source_is_not_a_download(self):
        names = ("list_items", "ollama_request_json")
        originals = {name: self.controller[name] for name in names}
        calls = []
        self.controller["list_items"] = lambda _path: [{
            "metadata": {"name": "model-qwen3827b-example"},
            "status": {
                "podIP": "fd00::10",
                "conditions": [{"type": "Ready", "status": "True"}],
            },
        }]

        def request(endpoint, method, path, body=None):
            calls.append((endpoint, method, path, body))
            return {"models": []}

        self.controller["ollama_request_json"] = request
        try:
            phase, reason, message = self.controller["ensure_ollama_model_alias"](
                "ai",
                "qwen3827b",
                "ollama://qwen3.8:27b-q4_K_M",
            )
        finally:
            self.controller.update(originals)

        self.assertEqual((phase, reason), ("Degraded", "OllamaSourceMissing"))
        self.assertIn("qwen3.8:27b-q4_K_M", message)
        self.assertIn("stop and start", message)
        self.assertNotIn("downloading", message)
        self.assertEqual(calls, [("http://[fd00::10]:8000", "GET", "/api/tags", None)])

    def test_ollama_unavailable_inventory_is_not_proof_of_a_missing_source(self):
        check = self.controller["ensure_ollama_model_alias"]
        def request(*_args):
            raise OSError("not ready")

        with patch.dict(self.controller, model_pod_endpoints=lambda *_: ["http://fixture"],
                        ollama_request_json=request):
            for response in (None, {}, {"models": None}, {"models": [{}]}, {"models": "invalid"}):
                with self.subTest(response=response):
                    if response is not None:
                        self.controller["ollama_request_json"] = lambda *_: response
                    self.assertEqual(check("ai", "alias", "ollama://source")[:2],
                                     ("Starting", "WaitingForOllamaAlias"))
            self.controller["ollama_request_json"] = lambda *_: {"models": [{"model": "alias:latest"}]}
            self.assertEqual(check("ai", "alias", "ollama://source")[0], "Ready")

    def test_ollama_model_requires_a_confirmed_alias_before_catalog_and_active_kv(self):
        names = (
            "ensure_model_finalizer",
            "ensure_module_activation",
            "module_ready",
            "kubeai_model_resource",
            "crd_exists",
            "apply_resource",
            "get_resource",
            "ensure_ollama_model_alias",
            "catalog_contains_model",
            "patch_model_status",
        )
        originals = {name: self.controller[name] for name in names}
        statuses = []
        resource = {
            "metadata": {"name": "qwen3827b", "namespace": "ai"},
            "spec": {
                "url": "ollama://qwen3.8:27b-q4_K_M",
                "minReplicas": 1,
            },
            "status": {"replicas": {"all": 1, "ready": 1}},
        }
        runtime = {
            "computeTarget": "cpu",
            "engine": "OLlama",
            "artifact": "q4-k-m",
            "precision": "int4",
            "quantization": "q4_k_m",
            "resourceProfile": "magicstick-ollama-cpu-memory:1913",
            "vramMi": 0,
            "memoryMi": 30608,
        }
        self.controller["ensure_model_finalizer"] = lambda _activation: None
        self.controller["ensure_module_activation"] = lambda _module, auto=False: None
        self.controller["module_ready"] = lambda _module, _catalog: True
        self.controller["kubeai_model_resource"] = lambda _activation, _presets: (resource, runtime)
        self.controller["crd_exists"] = lambda _name: True
        self.controller["apply_resource"] = lambda _resource: resource
        self.controller["get_resource"] = lambda *_args: resource
        runtime["kvCacheType"] = "q8_0"
        self.controller["catalog_contains_model"] = lambda *_args: self.fail(
            "an Ollama model without its runtime alias must not enter the catalog"
        )
        self.controller["patch_model_status"] = lambda *args, **kwargs: statuses.append((args, kwargs))
        activation = {
            "metadata": {"name": "qwen3827b", "namespace": "ai-system", "generation": 1},
            "spec": {
                "type": "local",
                "targetNamespace": "ai",
                "local": {"computeTarget": "cpu", "engine": "OLlama"},
            },
        }
        try:
            for expected, reason in (("Starting", "WaitingForOllamaAlias"), ("Degraded", "OllamaSourceMissing")):
                with self.subTest(reason=reason):
                    self.controller["ensure_ollama_model_alias"] = lambda *_: (expected, reason, "Alias not ready.")
                    phase, status = self.controller["reconcile_model_activation"](activation, {"modules": {}}, {})
                    self.assertEqual(phase, expected)
                    self.assertEqual(status["message"], "Alias not ready.")
                    self.assertEqual(statuses[-1][0][2], reason)
                    self.assertEqual(statuses[-1][1]["effective_kv_cache_type"], "")
        finally:
            self.controller.update(originals)

    def test_local_model_is_ready_only_after_kubeai_and_catalog_are_ready(self):
        names = (
            "ensure_model_finalizer",
            "ensure_module_activation",
            "module_ready",
            "kubeai_model_resource",
            "nvidia_gpu_capacity",
            "crd_exists",
            "apply_resource",
            "get_resource",
            "catalog_contains_model",
            "patch_model_status",
        )
        originals = {name: self.controller[name] for name in names}
        statuses = []
        resource = {
            "metadata": {"name": "local-chat", "namespace": "ai"},
            "spec": {"minReplicas": 1},
            "status": {"replicas": {"all": 1, "ready": 1}},
        }
        self.controller["ensure_model_finalizer"] = lambda _activation: None
        self.controller["ensure_module_activation"] = lambda _module, auto=False: None
        self.controller["module_ready"] = lambda _module, _catalog: True
        runtime = {
            "computeTarget": "nvidia-gpu",
            "engine": "VLLM",
            "kvCacheType": "fp8",
            "resourceProfile": "magicstick-nvidia-gpu:1",
            "vramMi": 8192,
            "memoryMi": 0,
        }
        self.controller["kubeai_model_resource"] = lambda _activation, _presets: (resource, runtime)
        self.controller["nvidia_gpu_capacity"] = lambda: 1
        self.controller["crd_exists"] = lambda _name: True
        self.controller["apply_resource"] = lambda _resource: resource
        self.controller["get_resource"] = lambda *_args: resource
        self.controller["catalog_contains_model"] = lambda *_args: True
        self.controller["patch_model_status"] = lambda *args, **kwargs: statuses.append((args, kwargs))
        activation = {
            "metadata": {"name": "local-chat", "namespace": "ai-system", "generation": 1},
            "spec": {"type": "local", "targetNamespace": "ai", "local": {}},
        }
        try:
            phase, _status = self.controller["reconcile_model_activation"](activation, {"modules": {}}, {})
        finally:
            self.controller.update(originals)

        self.assertEqual(phase, "Ready")
        self.assertEqual(statuses[-1][0][1], "Ready")
        self.assertEqual(statuses[-1][1]["requested_kv_cache_type"], "fp8")
        self.assertEqual(statuses[-1][1]["effective_kv_cache_type"], "fp8")

    def test_cpu_model_never_requests_or_checks_nvidia_runtime(self):
        names = (
            "ensure_model_finalizer",
            "ensure_module_activation",
            "module_ready",
            "kubeai_model_resource",
            "nvidia_gpu_capacity",
            "crd_exists",
            "apply_resource",
            "get_resource",
            "catalog_contains_model",
            "patch_model_status",
        )
        originals = {name: self.controller[name] for name in names}
        requested = []
        statuses = []
        resource = {
            "metadata": {"name": "local-cpu", "namespace": "ai"},
            "spec": {"minReplicas": 1},
            "status": {"replicas": {"all": 1, "ready": 1}},
        }
        runtime = {
            "computeTarget": "cpu",
            "engine": "VLLM",
            "resourceProfile": "magicstick-vllm-cpu:1",
            "vramMi": 0,
            "memoryMi": 4096,
        }
        self.controller["ensure_model_finalizer"] = lambda _activation: None
        self.controller["ensure_module_activation"] = lambda module, auto=False: requested.append((module, auto))
        self.controller["module_ready"] = lambda _module, _catalog: True
        self.controller["kubeai_model_resource"] = lambda _activation, _presets: (resource, runtime)
        self.controller["nvidia_gpu_capacity"] = lambda: self.fail("CPU models must not inspect NVIDIA capacity")
        self.controller["crd_exists"] = lambda _name: True
        self.controller["apply_resource"] = lambda _resource: resource
        self.controller["get_resource"] = lambda *_args: resource
        self.controller["catalog_contains_model"] = lambda *_args: True
        self.controller["patch_model_status"] = lambda *args, **kwargs: statuses.append((args, kwargs))
        activation = {
            "metadata": {"name": "local-cpu", "namespace": "ai-system", "generation": 1},
            "spec": {
                "type": "local",
                "targetNamespace": "ai",
                "local": {"computeTarget": "cpu"},
            },
        }
        try:
            phase, status = self.controller["reconcile_model_activation"](
                activation,
                {"modules": {}},
                {},
            )
        finally:
            self.controller.update(originals)

        self.assertEqual(phase, "Ready")
        self.assertEqual(status["computeTarget"], "cpu")
        self.assertEqual(status["memoryRequiredMi"], 4096)
        self.assertEqual(
            requested,
            [("kubeai", True), ("litellm", True), ("model-catalog", True)],
        )
        self.assertEqual(statuses[-1][1]["compute_target"], "cpu")


class HardwareOperatorManifestTests(unittest.TestCase):
    def load(self, path):
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def test_shared_nfd_is_pinned_and_relabels_every_sixty_seconds(self):
        release = self.load(CLUSTER_ROOT / "platform/hardware-discovery/helmrelease.yaml")
        chart = release["spec"]["chart"]["spec"]
        worker = release["spec"]["values"]["worker"]["config"]

        self.assertEqual(chart["chart"], "node-feature-discovery")
        self.assertEqual(str(chart["version"]), "0.18.3")
        self.assertEqual(worker["core"]["sleepInterval"], "60s")
        self.assertEqual(worker["sources"]["pci"]["deviceClassWhitelist"], ["03"])
        self.assertEqual(worker["sources"]["pci"]["deviceLabelFields"], ["vendor"])

    def test_vendor_charts_are_pinned_and_do_not_duplicate_nfd(self):
        gpu_root = CLUSTER_ROOT / "platform/gpu"
        nvidia = self.load(gpu_root / "nvidia-gpu-operator/helmrelease.yaml")
        amd = self.load(gpu_root / "amd-gpu-operator/helmrelease.yaml")
        intel_operator = self.load(gpu_root / "intel-gpu-operator/operator-helmrelease.yaml")
        intel_plugin = self.load(gpu_root / "intel-gpu-operator/gpu-plugin-helmrelease.yaml")

        self.assertEqual(str(nvidia["spec"]["chart"]["spec"]["version"]), "v26.7.0")
        self.assertFalse(nvidia["spec"]["values"]["nfd"]["enabled"])
        self.assertEqual(nvidia["spec"]["values"]["driver"]["version"], "595.91.07")
        self.assertEqual(nvidia["spec"]["values"]["driver"]["kernelModuleType"], "auto")
        self.assertTrue(nvidia["spec"]["values"]["clusterPolicy"]["deployCR"])
        self.assertFalse(nvidia["spec"]["values"]["gpuCluster"]["deployCR"])
        self.assertFalse(nvidia["spec"]["values"]["cdi"]["nriPluginEnabled"])
        toolkit_env = {entry["name"]: entry["value"] for entry in nvidia["spec"]["values"]["toolkit"]["env"]}
        self.assertEqual(toolkit_env["CONTAINERD_CONFIG"], "/var/lib/rancher/k3s/agent/etc/containerd/config.toml")
        self.assertEqual(toolkit_env["CONTAINERD_SOCKET"], "/run/k3s/containerd/containerd.sock")
        self.assertEqual(toolkit_env["RUNTIME_CONFIG_SOURCE"], "file=/var/lib/rancher/k3s/agent/etc/containerd/config.toml")
        self.assertEqual(toolkit_env["RUNTIME_DROP_IN_CONFIG"], "/var/lib/rancher/k3s/agent/etc/containerd/config-v3.toml.d/99-nvidia.toml")
        self.assertEqual(str(amd["spec"]["chart"]["spec"]["version"]), "v1.5.1")
        self.assertFalse(amd["spec"]["values"]["node-feature-discovery"]["enabled"])
        self.assertFalse(amd["spec"]["values"]["kmm"]["enabled"])
        self.assertFalse(amd["spec"]["values"]["deviceConfig"]["spec"]["driver"]["enable"])
        self.assertTrue(amd["spec"]["values"]["installdefaultNFDRule"])
        self.assertEqual(str(intel_operator["spec"]["chart"]["spec"]["version"]), "0.36.0")
        self.assertEqual(str(intel_plugin["spec"]["chart"]["spec"]["version"]), "0.36.0")
        self.assertEqual(
            intel_plugin["spec"]["dependsOn"],
            [{"name": "intel-device-plugins-operator"}],
        )
        self.assertTrue(intel_plugin["spec"]["values"]["nodeFeatureRule"])

    def test_flux_starts_shared_discovery_before_magicstick_operator(self):
        graph = CLUSTER_ROOT / "flux/graph/base"
        graph_kustomization = self.load(graph / "kustomization.yaml")
        controller = self.load(graph / "15-magicstick-operator.yaml")

        self.assertIn("03-hardware-discovery.yaml", graph_kustomization["resources"])
        self.assertIn(
            {"name": "hardware-discovery"},
            controller["spec"]["dependsOn"],
        )


if __name__ == "__main__":
    unittest.main()
