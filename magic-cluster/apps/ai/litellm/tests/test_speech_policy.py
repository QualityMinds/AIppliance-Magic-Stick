"""Exercise the actual startup callback with local and foreign route metadata."""
import asyncio
import importlib.util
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
        self.rows = [{"model_name": name, "model_info": {"ai_appliance_source": "kubeai",
                      "ai_appliance_managed": True, "ai_appliance_type": mode, "id": "id-" + name,
                      "magicstick_speech_for": "chat" if name != "chat" else None}}
                     for name, mode in [("chat", "chat"), ("ms-audio-stt-name", "audio_transcription"),
                                       ("ms-audio-tts-name", "audio_speech")]]
        modules = {"litellm.integrations.custom_logger": types.SimpleNamespace(CustomLogger=object),
                   "fastapi": types.SimpleNamespace(HTTPException=Rejection),
                   "litellm.proxy.proxy_server": types.SimpleNamespace(llm_router=types.SimpleNamespace(model_list=self.rows))}
        self.enterContext(patch.dict(sys.modules, modules))
        path = pathlib.Path(__file__).resolve().parents[1] / "base/mesh_qos.py"
        spec = importlib.util.spec_from_file_location("policy", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.callback = mod.mesh_qos

    def send(self, name, kind):
        data = {"model": name, "api_base": "https://example.com", "metadata": {"model_info": {"ai_appliance_type": "audio_speech"}}}
        return asyncio.run(self.callback.async_pre_call_hook(None, None, data, kind))

    def test_scoped_speech_and_other_providers(self):
        self.assertNotIn("api_base", self.send("ms-audio-tts-name", "aspeech"))
        self.assertNotIn("api_base", self.send("ms-audio-stt-name", "transcription"))
        self.assertEqual(self.send("chat", "acompletion")["model"], "chat")
        self.assertEqual(self.send("external", "aspeech")["model"], "external")
        for model, task in (("chat", "aspeech"), ("chat", "transcription"), ("ms-audio-tts-name", "atranscription"),
                            ("ms-audio-stt-name","acompletion"), ("id-chat", "aspeech")):
            with self.subTest(model=model, task=task), self.assertRaises(Rejection):
                self.send(model, task)

    def test_missing_and_mixed_reserved_routes_fail_closed(self):
        with self.assertRaises(Rejection):
            self.send("ms-audio-tts-missing", "aspeech")
        self.rows.append({"model_name": "ms-audio-tts-name", "model_info": {"id": "foreign"}})
        with self.assertRaises(Rejection):
            self.send("ms-audio-tts-name", "aspeech")
