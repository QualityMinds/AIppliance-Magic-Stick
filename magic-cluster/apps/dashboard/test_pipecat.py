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
        with patch.dict(self.api, generated_model_catalog=lambda: {"models": [{"type": "chat", "id": "chat"}]}):
            return self.api["app_instance_payload"]("pipecat", {**payload, **overrides})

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
                        dict(ttsService="name:99999"), dict(voice=""), dict(language="xx"),
                        dict(flow="nodes: ["), dict(flow="a: &a [*a]"), dict(flow="initial_node: x\nnodes: {}")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.create(**changes)
