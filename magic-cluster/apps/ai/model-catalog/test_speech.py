import copy
import json
import unittest
from unittest.mock import patch

from test_controller import load_controller


class SpeechCatalogTests(unittest.TestCase):
    def setUp(self):
        self.c = load_controller()
        self.speech = dict(activationUid="a", modelUid="m", modelGeneration=1, digest="f"*64,
                           version="0.40.21", stt=True, tts=True, voices=["example"])
        self.parent = {"metadata": dict(name="voice", uid="a", generation=2),
                       "spec": dict(type="local", local={"engine": "OLlama"}),
                       "status": dict(observedGeneration=2, phase="Ready", speech=self.speech)}
        self.model = {"metadata": dict(name="voice", uid="m", namespace="ai", generation=1, labels={
            "app.kubernetes.io/managed-by": "magicstick-operator",
            "appliance.magicstick.dev/activation-uid": "a"}),
            "spec": dict(engine="OLlama", features=["TextGeneration"]), "status": {"replicas": {"ready": 1}}}
        self.c.update(list_kubeai_models=lambda: [self.model], read_model_activations=lambda: [self.parent],
                      read_external_models=lambda: [], speech_gateway_support=lambda endpoint: True)

    def entries(self):
        data, _ = self.c["build_catalog"](list(self.c["desired_deployments"]().values()))
        return json.loads(data["catalog.json"])["models"]

    def test_one_alias_three_roles(self):
        desired = self.c["desired_deployments"]()
        self.assertEqual(len(desired), 3)
        self.assertEqual({r["litellm_params"]["model"] for r in desired.values()}, {"openai/voice"})
        self.assertEqual({r["litellm_params"]["api_base"] for r in desired.values()}, {self.c["KUBEAI_API_BASE"]})
        self.assertEqual(len({r["model_name"] for r in desired.values()}), 3)
        self.assertEqual(desired, self.c["desired_deployments"]())
        self.assertEqual(sorted(r["type"] for r in self.entries()), ["audio_speech", "audio_transcription", "chat"])
        self.assertEqual(next(r for r in self.entries() if r["type"]=="audio_speech")["voices"], ["example"])
        chat = desired["voice"]
        chat["model_info"]["mode"] = "audio_speech"
        self.assertEqual(self.c["catalog_entry"](chat)["type"], "chat")

    def test_incomplete_or_stale_support_never_loses_chat(self):
        for changes in (dict(stt=False, tts=False), dict(version="unknown"), dict(modelGeneration=2),
                        dict(activationUid="old"), dict(modelUid="old"), dict(digest="")):
            with self.subTest(changes=changes), patch.dict(self.speech, changes):
                self.assertEqual([r["type"] for r in self.entries()], ["chat"])
        self.c["speech_gateway_support"] = lambda endpoint: endpoint == "speech"
        self.assertEqual([r["type"] for r in self.entries()], ["audio_speech", "chat"])
        self.assertEqual(self.entries()[-1]["speechStatus"]["stt"], "gateway")
        self.parent["metadata"]["generation"] += 1
        self.assertEqual([r["type"] for r in self.entries()], ["chat"])
        self.parent["spec"]["enabled"] = False
        self.assertEqual(self.entries(), [])

    def test_foreign_audio_route_not_adopted(self):
        desired = self.c["desired_deployments"]()
        rows = list(desired.values())
        route = next(row for row in rows if row["model_info"]["mode"] == "audio_speech")
        other = copy.deepcopy(route)
        other["model_info"] = {"id": "foreign", "mode": "audio_speech"}
        self.c["fetch_litellm_models"] = lambda: rows+[other]
        calls = []
        self.c["litellm_request"] = lambda *args: calls.append(args)
        result = self.c["sync_litellm"]()
        self.assertNotIn(route["model_name"], [r["model_name"] for r in result])
        self.assertFalse(any("foreign" in str(call) for call in calls))
        self.assertFalse(any(route["model_info"]["id"] in str(call) for call in calls))

    def test_speech_change_does_not_restart_chat_consumers(self):
        def render():
            return self.c["build_catalog"](list(self.c["desired_deployments"]().values()))
        before, digest = render()
        self.speech["tts"] = False
        after, next_digest = render()
        self.assertNotEqual(digest, next_digest)
        writes = []
        self.c.update(get_configmap=lambda name: {"data": before, "metadata": {"resourceVersion": "1"}},
                      k8s_request=lambda *args: writes.append(args))
        self.assertFalse(self.c["write_catalog"](after, next_digest))
        self.assertEqual(writes[0][0], "PUT")
        self.parent["spec"]["enabled"] = False
        self.assertTrue(self.c["write_catalog"](*render()))

    def test_gateway_rejects_an_ordinary_success_and_checks_each_operation(self):
        c = load_controller()
        from unittest.mock import MagicMock
        response = MagicMock(status=204, headers={})
        with patch("urllib.request.urlopen") as send:
            send.return_value.__enter__.return_value = response
            self.assertFalse(c["speech_gateway_support"]("speech"))
            response.headers["KubeAI-Audio-Contract"] = "model-preserved-v1"
            self.assertTrue(c["speech_gateway_support"]("transcriptions"))
            self.assertEqual(send.call_args.args[0].get_method(), "OPTIONS")
            self.assertTrue(send.call_args.args[0].full_url.endswith("/audio/transcriptions"))
            send.side_effect = TimeoutError()
            self.assertFalse(c["speech_gateway_support"]("speech"))

    def test_second_sync_and_stop(self):
        db = {}
        def request(method, path, body):
            identifier = body.get("id") or body["model_info"]["id"]
            if path == "/model/delete":
                del db[identifier]
            else:
                self.assertEqual(method, "PATCH" if identifier in db else "POST")
                db[identifier] = copy.deepcopy(body)
        self.c.update(litellm_request=request, fetch_litellm_models=lambda: list(db.values()))
        previous = self.c["sync_litellm"]()
        self.assertEqual(previous, self.c["sync_litellm"]())
        self.parent["spec"]["enabled"] = False
        self.assertEqual(self.c["sync_litellm"](), [])
