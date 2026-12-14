import json
import unittest
from unittest.mock import patch

from test_dashboard_api import load_server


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
