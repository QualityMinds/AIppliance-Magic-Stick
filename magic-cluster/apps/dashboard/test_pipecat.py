import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from test_dashboard_api import load_server

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "dashboard/apps/api"))


class PipecatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = load_server()

    def create(self, **overrides):
        payload = dict(name="desk", model="chat", sttService="stt:8000", sttModel="whisper",
                       ttsService="tts:8001", voice="test", language="de")
        with patch.dict(self.api, generated_model_catalog=lambda: {"models": [
            {"type": "chat", "id": "chat", "provider": "litellm"},
            {"type": "chat", "id": "lfm", "provider": "litellm", "speechStatus": {"stt": "ready", "tts": "ready"},
             "supportedEndpoints": ["/v1/audio/transcriptions", "/v1/audio/speech"]},
            {"type": "audio_transcription", "id": "speech/stt.v1", "provider": "litellm", "speechFor": "chat"},
            {"type": "audio_speech", "id": "speech/tts.v2", "provider": "litellm", "speechFor": "chat"},
            {"type": "audio_speech", "id": "not-a-gateway-model", "provider": "other"},
        ]}):
            return self.api["app_instance_payload"]("pipecat", {**payload, **overrides})

    def test_same_alias_for_all_endpoints(self):
        item = self.create(model="lfm", sttService="litellm", sttModel="lfm", ttsService="litellm", ttsModel="lfm")
        self.assertEqual([item["spec"]["values"][k] for k in ("model", "sttModel", "ttsModel")], ["lfm"] * 3)

    def test_graph_editor_patches_only_the_active_flow_and_fences_old_tabs(self):
        item = self.create()
        item["metadata"].update(uid="desk-id", generation=3, resourceVersion="11")
        route = self.api["pipecat_flow"]
        flow = "initial_node: a\nnodes: {a: {task_messages: [{role: developer, content: Hallo}]}}"
        def persist(method, path, body, content_type):
            self.assertEqual(method, "PATCH")
            self.assertTrue(path.endswith("/appinstances/pipecat-desk"))
            self.assertEqual(content_type, "application/merge-patch+json")
            self.assertEqual(body, {"metadata": {"resourceVersion": "12"},
                                    "spec": {"values": {"flow": self.api["validate_pipecat_flow"](flow)}}})
            item["spec"]["values"].update(body["spec"]["values"])
            item["metadata"].update(resourceVersion="13", generation=4)
            return item
        write = Mock(side_effect=persist)
        with patch.dict(self.api, app_instance=lambda name: item, request_json=write):
            state = route("pipecat-desk", {})
            self.assertEqual(state["flow"], "")
            item["metadata"]["resourceVersion"] = "12"  # status-only update
            payload = dict(flow=flow, expectedRevision=state["revision"])
            for bad in (dict(payload, model="other"), dict(payload, flow="nodes: {}"),
                        dict(payload, flow=" " * 16385), {}, dict(payload, flow="")):
                with self.assertRaises((ValueError, self.api["RequestError"])):
                    route("pipecat-desk", {}, bad)
            write.assert_not_called()
            saved = route("pipecat-desk", {}, payload)
            self.assertEqual(saved, route("pipecat-desk", {}))
            self.assertNotEqual(saved["revision"], state["revision"])
            with self.assertRaises(self.api["RequestError"]) as stale:
                route("pipecat-desk", {}, payload)
            self.assertEqual(stale.exception.status, 409)
            payload["expectedRevision"] = saved["revision"]
            self.assertEqual(saved, route("pipecat-desk", {}, payload))
            write.assert_called_once()
            payload["flow"] = flow.replace("Hallo", "Hello")
            write.side_effect = HTTPError("path", 409, "conflict", {}, None)
            with self.assertRaises(self.api["RequestError"]) as race:
                route("pipecat-desk", {}, payload)
            self.assertEqual(race.exception.status, 409)
            write.reset_mock()
            item["metadata"]["uid"] = "replacement"
            with self.assertRaises(self.api["RequestError"]):
                route("pipecat-desk", {}, payload)
            item["spec"]["enabled"] = False
            with self.assertRaises(self.api["RequestError"]):
                route("pipecat-desk", {})
            write.assert_not_called()

    def test_editor_requires_admin_sharing_and_same_origin(self):
        handler = Mock()
        handle = self.api["Handler"].handle_pipecat_flow
        handler.require_access.side_effect = self.api["AuthError"](403, "denied")
        for update in (False, True):
            handle(handler, "pipecat-desk", update)
            handler.require_access.assert_called_with("admin")
        handler.require_access.side_effect = None
        handler.headers = {"X-MagicStick-CSRF": "dashboard", "Sec-Fetch-Site": "cross-site"}
        handle(handler, "pipecat-desk", True)
        item = self.create(access={"sharing": {"mode": "selected", "users": ["other"]}})
        service = Mock()
        service.can_use.return_value = False
        with patch.dict(self.api, app_instance=lambda name: item, instance_access_service=lambda: service):
            handle(handler, "pipecat-desk")
            service.can_use.assert_called_once()
        self.assertEqual(handler.send_auth_error.call_count, 4)
        handler.send_json.assert_not_called()

    def test_program_check_save_and_redaction(self):
        item = self.create()
        item["metadata"].update(uid="desk-id", generation=3, resourceVersion="11")
        route = self.api["pipecat_flow"]
        def persist(method, path, body, content_type):
            self.assertEqual(body["metadata"], {"resourceVersion": "11"})
            self.assertEqual(set(body["spec"]["values"]), {"flow", "flowHandlers", "flowVariables"})
            item["spec"]["values"].update(body["spec"]["values"])
            item["metadata"].update(resourceVersion="12", generation=4)
            return item
        write = Mock(side_effect=persist)
        with patch.dict(self.api, app_instance=lambda name: item, request_json=write, app_instances=lambda: [item]):
            revision = route("pipecat-desk", {})["revision"]
            payload = dict(expectedRevision=revision, flow="""initial_node: a
nodes:
  a:
    task_messages: [{role: developer, content: "Welcome to {{ restaurant_name }}"}]
    pre_actions: [{type: function, handler: prepare}]
    functions: [{name: order, transition_to: {field: ok, cases: {true: b}, default: a}}]
  b:
    task_messages: [{role: developer, content: Confirm}]
    post_actions: [{type: end_conversation}]
""", handlers='def prepare(state, action: dict):\n    pass\n\ndef order(state, size: int):\n    return {"ok": True}',
                           variables='{"restaurant_name": "Test Pizza"}')
            self.assertEqual(route("pipecat-desk", {}, payload, check_only=True), {"valid": True})
            for change in (dict(handlers="def bad("), dict(handlers="import os"), dict(handlers=""),
                           dict(handlers=payload["handlers"] + "\n    open('file')"),
                           dict(variables="{}"), dict(variables='{"a":1,"a":2}'),
                           dict(variables="[]"), dict(variables={"a": 1}),
                           dict(flow=payload["flow"].replace("default: a", "default: missing"))):
                with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                    route("pipecat-desk", {}, {**payload, **change})
            write.assert_not_called()
            saved = route("pipecat-desk", {}, payload)
            write.assert_called_once()
            self.assertEqual(saved, route("pipecat-desk", {}))
            self.assertEqual(saved["handlers"], payload["handlers"])
            self.assertEqual(saved["variables"], payload["variables"])
            with self.assertRaises(self.api["RequestError"]) as stale:
                route("pipecat-desk", {}, payload, check_only=True)
            self.assertEqual(stale.exception.status, 409)
            for kind, data in (("instances", {"items": [item]}), ("status", {"appInstances": [item]})):
                response = self.api["instance_scoped_response"](kind, data, {})
                self.assertNotIn("flowHandlers", json.dumps(response))
                self.assertNotIn("Test Pizza", json.dumps(response))
            self.assertEqual(saved, route("pipecat-desk", {}))
            with self.assertRaises(ValueError):
                self.create(flowHandlers=payload["handlers"])

    def test_scoped_settings(self):
        flow = """initial_node: start
nodes:
  start:
    task_messages:
      - {role: developer, content: Greet the user}
    functions:
      - {name: next_step, transition_only: true, description: Continue, transition_to: final}
  final:
    task_messages:
      - {role: developer, content: Say goodbye}
"""
        sharing = dict(mode="selected", users=["one"], groups=["support"])
        item = self.create(flow=flow, access=dict(sharing=sharing))
        self.assertEqual(item["metadata"]["name"], "pipecat-desk")
        self.assertEqual(item["spec"]["access"]["sharing"], sharing)
        self.assertEqual(item["spec"]["access"]["authentication"], "sso")
        self.assertEqual(json.loads(item["spec"]["values"]["flow"])["initial_node"], "start")
        with self.assertRaises(ValueError):
            self.create(flow="initial_node: duplicate\n" + flow)
        with self.assertRaises(ValueError):
            self.create(flow=flow.replace("transition_to: final", "transition_to: missing"))

    def test_reject_invalid_settings_before_write(self):
        for changes in (dict(access={"authentication": "none"}), dict(model="unknown"),
                        dict(namespace="other"), dict(sttService="example.com:443"),
                        dict(ttsService="name:99999"), dict(voice=""),
                        dict(flow="nodes: ["), dict(flow="a: &a [*a]"), dict(flow="initial_node: x\nnodes: {}")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.create(**changes)

    def test_speech_language_validation_checks_format_not_provider_support(self):
        for language in ("de", " pl ", "pt-BR", "qaa-demo", "en_US"):
            with self.subTest(language=language):
                settings = self.create(language=language)["spec"]["values"]
                self.assertEqual(settings["language"], language.strip())
        for language in (None, 42, "", "  ", "pt BR", "pl-", "pl\nBR", "a" * 65):
            with self.subTest(language=language), self.assertRaisesRegex(ValueError, "language code"):
                self.create(language=language)

    def test_selects_litellm_speech_modes_and_keeps_mixed_direct_compatibility(self):
        overrides = dict(sttService="litellm", sttModel="speech/stt.v1", ttsService="litellm", ttsModel="speech/tts.v2")
        item = self.create(**overrides)
        self.assertEqual({key: item["spec"]["values"][key] for key in overrides}, overrides)
        mixed = self.create(sttService="litellm", sttModel="speech/stt.v1")["spec"]["values"]
        self.assertEqual(mixed["ttsService"], "tts:8001")
        self.assertNotIn("ttsModel", mixed)
        for model in ("", "chat", "speech/stt.v1", "not-a-gateway-model", "all-proxy-models", "unknown"):
            with self.subTest(model=model), self.assertRaisesRegex(ValueError, "available TTS model"):
                self.create(ttsService="litellm", ttsModel=model)
        with self.assertRaisesRegex(ValueError, "available STT model"):
            self.create(sttService="litellm", sttModel="speech/tts.v2")
