"""Offline: load the exact editor examples and exercise real Pipecat callbacks."""
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from flow_runtime import Conversation


EXAMPLES = Path(os.environ.get("PIPECAT_EXAMPLES", "static/examples"))
PROGRAMS = Path(__file__).with_name("examples")


def example(name, extra=""):
    defaults = json.loads((PROGRAMS / "variables.json").read_text())
    conversation = Conversation({
        "flow": (EXAMPLES / (name + ".yaml")).read_text(),
        "flowHandlers": (PROGRAMS / (name + ".py")).read_text() + extra,
        "flowVariables": json.dumps(defaults.get(name, {})),
    })
    flow, handlers = conversation.bind()
    manager = SimpleNamespace(state={}, register_action=Mock())
    conversation.initialize(manager, handlers)
    return flow, manager, handlers


class ExampleTests(unittest.IsolatedAsyncioTestCase):
    def test_examples_are_complete(self):
        names = {path.stem for path in EXAMPLES.glob("*.yaml")}
        self.assertEqual(len(names), 8)
        self.assertEqual(names, {path.stem for path in PROGRAMS.glob("*.py")})
        for name in sorted(names):
            with self.subTest(name=name):
                self.assertTrue(example(name)[0].initial_node)

    async def test_order_and_global_tool(self):
        flow, manager, _ = example("food_ordering")
        action = flow.initial_node["pre_actions"][0]
        await action["handler"](action, manager)
        self.assertIs(manager.state["kitchen_open"], True)
        delivery, _ = await flow.global_functions[0].handler({}, manager)
        self.assertEqual(delivery, {"minutes": 30, "open": True})
        pizza = flow.node("choose_pizza")["functions"][0]
        self.assertEqual(set(pizza.required), {"pizza_type", "size"})
        result, node = await pizza.handler({"size": "large", "pizza_type": "olives"}, manager)
        self.assertEqual(result["price"], 20)
        self.assertEqual(node["name"], "confirm")
        self.assertEqual(manager.state["order"], result)
        self.assertNotIn("order", example("food_ordering")[1].state)

    async def test_conditional_branch(self):
        flow, manager, _ = example("restaurant_reservation")
        check = flow.node("get_time")["functions"][0]
        for time, next_node in (("19:00", "no_availability"), ("18:00", "confirm")):
            _, node = await check.handler({"time": time, "party_size": 2}, manager)
            self.assertEqual(node["name"], next_node)

    async def test_failed_calls_do_not_commit_partial_state_or_leak_data(self):
        for body in ("while True: pass", "return 1 / 0", "return missing_host_function()"):
            _, manager, handlers = example("food_ordering",
                '\n\ndef fail(state):\n    state["bad"] = True\n    ' + body + '\n')
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "Handler fail failed"):
                await handlers["fail"](manager)
            self.assertNotIn("bad", manager.state)

    async def test_worker_starts_without_credentials(self):
        _, manager, handlers = example("food_ordering")
        import subprocess
        with patch.dict(os.environ, LITELLM_API_KEY="test-marker", SETTINGS="test-marker"), \
                patch("flow_runtime.subprocess.run", wraps=subprocess.run) as call:
            await handlers["get_delivery_estimate"](manager)
        self.assertNotIn("test-marker", str(call.call_args))
        self.assertEqual(set(call.call_args.kwargs["env"]), {"PATH", "HOME"})
