import unittest
from unittest.mock import patch

from test_controller import load_controller


class SpeechDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.c = load_controller()
        self.parent = {"metadata": {"uid": "a"}}
        self.model = {"metadata": {"name": "local", "uid": "m", "generation": 4,
                                  "labels": {"appliance.magicstick.dev/activation-uid": "a"}},
                      "spec": {"url": "ollama://source:tag"}, "status": {"replicas": {"ready": 1}}}
        self.pod = {"metadata": {"ownerReferences": [{"uid": "m", "kind": "Model", "controller": True}]},
                    "status": {"podIP": "192.0.2.1", "conditions": [{"type": "Ready", "status": "True"}]}}
        self.tags = [{"name": "local:latest", "digest": "a" * 64}, {"name": "source:tag", "digest": "a" * 64}]
        self.detail = {"capabilities": ["completion", "audio", "speech"], "voices": ["voice-b", "voice-a", "bad voice"]}
        self.c.update(list_items=lambda path: [self.pod], ollama_request_json=self.request)

    def request(self, endpoint, method, path, body=None):
        self.assertEqual(endpoint, "http://192.0.2.1:8000")
        if path == "/api/show":
            self.assertEqual((method, body), ("POST", {"model": "local"}))
            return self.detail
        self.assertEqual(method, "GET")
        return {"/api/tags": {"models": self.tags}, "/api/version": {"version": "0.40.21"}}[path]

    def observe(self):
        return self.c["observed_ollama_speech"](self.parent, self.model, "ai")

    def test_separate_native_operations(self):
        self.assertEqual(self.observe(), dict(activationUid="a", modelUid="m", modelGeneration=4,
                         version="0.40.21", digest="a" * 64, stt=True, tts=True, voices=["voice-a", "voice-b"]))
        for stt, tts in ((True, False), (False, True), (False, False)):
            self.detail["capabilities"] = (["audio"] if stt else []) + (["speech"] if tts else [])
            self.assertEqual((self.observe()["stt"], self.observe()["tts"]), (stt, tts))

    def test_missing_alias_unowned_or_stale(self):
        for obj, change in [(self.tags[0], {"name": "other"}), (self.tags[1], {"digest": "b" * 64}),
                            (self.model["status"]["replicas"], {"ready": 2}),
                            (self.pod["metadata"], {"deletionTimestamp": "now"}),
                            (self.pod["metadata"], {"ownerReferences": []}), (self.parent["metadata"], {"uid": "new"})]:
            with self.subTest(change=change), patch.dict(obj, change):
                self.assertIsNone(self.observe())

    def test_failed_probe_does_not_break_alias(self):
        def offline(*_):
            raise TimeoutError()
        self.c["ollama_request_json"] = offline
        self.assertIsNone(self.observe())
