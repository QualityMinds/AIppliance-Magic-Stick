"""Adapt declarative Pipecat tools to short-lived, JSON-only Python workers."""
import asyncio
import inspect
import json
from pathlib import Path
import subprocess
import sys

from pipecat.flows import Flow, FlowConfig, TRANSITION_IN_YAML
from pipecat_contract import BUILTINS, normalized, signatures, validate_flow, variables


SLOTS = asyncio.Semaphore(4)


def run_isolated(source, name, args, state):
    payload = normalized(dict(source=source, name=name, args=args, state=state), 65536, "Handler input")
    process = subprocess.run(
        [sys.executable, "-IB", str(Path(__file__).with_name("sandbox.py"))],
        input=payload.encode(), capture_output=False, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp"}, timeout=3, check=True,
    )
    result, updated = json.loads(process.stdout)
    normalized(result, 16384, "Handler result")
    normalized(updated, 16384, "Conversation state")
    if not isinstance(updated, dict):
        raise ValueError("Invalid state")
    return result, updated


class Conversation:
    def __init__(self, settings):
        self.source = settings.get("flowHandlers", "")
        self.initial = settings.get("flowVariables", "{}")
        graph = settings.get("flow") or Path("example.yaml").read_text()
        parsed = validate_flow(graph, self.source, self.initial)
        self.config = FlowConfig.from_json(parsed)
        self.functions = signatures(self.source)
        self.actions = set()
        self.registered = {}
        for node in self.config.nodes.values():
            for action in node.pre_actions + node.post_actions:
                if action.type not in BUILTINS:
                    key = action.handler or action.type
                    self.actions.add(key)
                    if action.type != "function":
                        self.registered[action.type] = key

    def bind(self):
        # One lock per call: concurrent tools never overwrite a later state.
        lock = asyncio.Lock()

        async def invoke(manager, name, args):
            async with lock, SLOTS:
                try:
                    result, updated = await asyncio.to_thread(run_isolated, self.source, name, args, manager.state)
                except Exception:
                    raise ValueError(f"Handler {name} failed. Check its inputs and resource limits.") from None
                manager.state.clear()
                manager.state.update(updated)
                return result

        def tool(name, params, description):
            async def wrapped(flow_manager, **args):
                result = await invoke(flow_manager, name, args)
                return result, TRANSITION_IN_YAML

            # Give Pipecat a real schema without compiling user annotations.
            wrapped.__name__ = name
            wrapped.__doc__ = description
            wrapped.__annotations__ = params
            wrapped.__signature__ = inspect.Signature(
                [inspect.Parameter(key, inspect.Parameter.POSITIONAL_OR_KEYWORD)
                 for key in ["flow_manager", *params]])
            return wrapped

        def action_handler(name):
            async def wrapped(action, flow_manager):
                await invoke(flow_manager, name, {"action": {k: v for k, v in action.items() if k != "handler"}})
            return wrapped

        handlers = {name: action_handler(name) if name in self.actions else tool(name, *spec)
                    for name, spec in self.functions.items()}
        return Flow(self.config, handlers=handlers), handlers

    def initialize(self, manager, handlers):
        manager.state.update(variables(self.initial))
        for kind, name in self.registered.items():
            manager.register_action(kind, handlers[name])
