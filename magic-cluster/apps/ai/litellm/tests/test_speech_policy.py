"""Exercise the actual startup callback with local and foreign route metadata."""
import asyncio
import importlib.util
import json
import pathlib
import sys
import types
import unittest
from unittest.mock import patch


class Rejection(Exception):
    def __init__(self, status_code, detail):
        self.status_code = status_code


class SpeechPolicyTests(unittest.TestCase):
    def setUp(self):
        self.grants = dict(chat="one", audio_transcription="one", audio_speech="one")
        self.rows = [{"model_name": "one", "model_info": {"ai_appliance_source": "kubeai",
                      "ai_appliance_managed": True, "ai_appliance_type": "chat", "mode": "chat", "id": "id-one",
                      "magicstick_speech_status": {"stt": "ready", "tts": "ready"}, "magicstick_speech_identity": "same",
                      "supported_endpoints": ["/v1/audio/transcriptions", "/v1/audio/speech"]},
                      "litellm_params": {"api_base": "http://kubeai.ai.svc.cluster.local/openai/v1", "model": "openai/one"}},
                     {"model_name": "external", "model_info": {"mode": "audio_speech"}}]
        modules = {"litellm.integrations.custom_logger": types.SimpleNamespace(CustomLogger=object),
                   "fastapi": types.SimpleNamespace(HTTPException=Rejection),
                   "litellm.proxy.proxy_server": types.SimpleNamespace(llm_router=types.SimpleNamespace(model_list=self.rows))}
        self.enterContext(patch.dict(sys.modules, modules))
        path = pathlib.Path(__file__).resolve().parents[1] / "base/mesh_qos.py"
        spec = importlib.util.spec_from_file_location("policy", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.callback = mod.mesh_qos

    def send(self, name, kind, grants=None):
        data = {"model": name, "api_base": "https://example.com",
                "extra_body": {"model": "other", "fallbacks": ["other"]},
                "metadata": {"magicstick_pipecat_operations": json.dumps(self.grants)}}
        key = types.SimpleNamespace(metadata={} if grants is None else {"magicstick_pipecat_operations": json.dumps(grants)})
        return asyncio.run(self.callback.async_pre_call_hook(key, None, data, kind))

    def test_scoped_speech_and_other_providers(self):
        for kind in ("aspeech", "speech", "transcription", "atranscription", "acompletion", "completion"):
            result = self.send("one", kind, self.grants)
            self.assertNotIn("api_base", result)
            self.assertEqual(result["extra_body"], {})
        self.assertEqual(self.send("one", "acompletion")["model"], "one")
        self.assertEqual(self.send("external", "aspeech")["model"], "external")

    def test_scopes_are_pairs_not_a_cross_product(self):
        split = {"chat": "other", "audio_speech": "one"}
        for name, kind, grant in (("one", "aspeech", None), ("one", "aspeech", {"chat": "one"}),
                                  ("one", "atranscription", split), ("other", "aspeech", split),
                                  ("one", "acompletion", split), ("id-one", "aspeech", self.grants),
                                  ("ms-audio-stt-name", "acompletion", None), ("one", "responses", split)):
            with self.subTest(name=name, kind=kind), self.assertRaises(Rejection):
                self.send(name, kind, grant)

    def test_incomplete_or_mixed_routes_fail_closed(self):
        for mode in ("aspeech", "atranscription"):
            with patch.dict(self.rows[0]["model_info"], supported_endpoints=[]), self.assertRaises(Rejection):
                self.send("one", mode, self.grants)
            with patch.dict(self.rows[0]["litellm_params"], model="openai/other"), self.assertRaises(Rejection):
                self.send("one", mode, self.grants)
        self.rows.append({"model_name": "one", "model_info": {"id": "foreign"}})
        with self.assertRaises(Rejection):
            self.send("one", "aspeech", self.grants)
