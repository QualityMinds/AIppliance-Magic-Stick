"""Shared validation for the dashboard and Pipecat. Never execute submitted code here."""
import ast
import json
import re

import yaml


TYPES = {"str": str, "int": int, "float": float, "bool": bool, "dict": dict, "list": list}
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
NODE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}")
BUILTINS = {"tts_say", "end_conversation"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def named(name):
    return isinstance(name, str) and NAME.fullmatch(name) and not name.startswith("_")


def signatures(source):
    """Build the public tool interface from syntax, never from imported Python."""
    require(isinstance(source, str) and len(source.encode()) <= 16384, "handlers.py must be at most 16 KiB.")
    try:
        tree = ast.parse(source, filename="handlers.py", feature_version=(3, 9))
    except (SyntaxError, ValueError, RecursionError) as error:
        raise ValueError(f"handlers.py: syntax error on line {getattr(error, 'lineno', 1)}.") from None
    result = {}
    for fn in tree.body:
        require(isinstance(fn, ast.FunctionDef) and not fn.decorator_list and not fn.returns,
                f"handlers.py line {fn.lineno}: use only def functions without decorators or return annotations.")
        args = fn.args
        require(named(fn.name) and fn.name not in result, f"handlers.py line {fn.lineno}: duplicate or invalid name.")
        require(args.args and args.args[0].arg == "state" and not args.args[0].annotation
                and not (args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs or args.defaults),
                f"{fn.name}: use def {fn.name}(state, value: str) without default arguments.")
        params = {}
        for arg in args.args[1:]:
            require(named(arg.arg) and arg.arg not in params and arg.arg not in ("flow_manager", "state", "self")
                    and isinstance(arg.annotation, ast.Name) and arg.annotation.id in TYPES,
                    f"{fn.name}: use distinct, typed arguments (str, int, float, bool, list or dict).")
            params[arg.arg] = TYPES[arg.annotation.id]
        result[fn.name] = (params, ast.get_docstring(fn) or fn.name.replace("_", " "))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.ClassDef, ast.AsyncFunctionDef,
                             ast.Global, ast.Nonlocal, ast.Yield, ast.YieldFrom, ast.Await,
                             ast.With, ast.AsyncWith, ast.AsyncFor, ast.Delete, ast.Lambda)):
            raise ValueError(f"handlers.py line {node.lineno}: unsupported syntax. Use local functions without imports.")
        if ((isinstance(node, ast.Attribute) and node.attr.startswith("_"))
                or isinstance(node, ast.Name) and (node.id.startswith("_") or node.id in {
                    "eval", "exec", "compile", "globals", "locals", "open", "print", "breakpoint"})):
            raise ValueError(f"handlers.py line {node.lineno}: private names and host operations are unavailable.")
    return result


class Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep=deep)
        require(len(result) == len(node.value), "Duplicate YAML key.")
        return result


def normalized(data, limit, label):
    try:
        text = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        require(len(text.encode()) <= limit, f"{label} is too large.")
        return text
    except (TypeError, RecursionError, OverflowError, UnicodeError):
        raise ValueError(f"{label} must contain plain JSON values.") from None


def variables(text):
    require(isinstance(text, str) and len(text.encode()) <= 8192, "Variables must be at most 8 KiB.")
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "Duplicate variable name.")
        return dict(pairs)
    try:
        values = json.loads(text, object_pairs_hook=unique)
    except (json.JSONDecodeError, RecursionError):
        raise ValueError("Variables must be a JSON object.") from None
    require(isinstance(values, dict) and all(named(key) for key in values), "Use a JSON object with named variables.")
    normalized(values, 8192, "Variables")
    return values


def validate_flow(text, source="", initial="{}"):
    require(isinstance(text, str) and len(text.encode()) <= 16384, "Provide a flow of at most 16 KiB.")
    handlers = signatures(source)
    state = variables(initial)
    if not text:
        require(not handlers and not state, "Provide a graph for the handlers and variables.")
        return ""
    try:
        for token in yaml.scan(text):
            require(not isinstance(token, (yaml.tokens.AnchorToken, yaml.tokens.AliasToken, yaml.tokens.TagToken)),
                    "YAML anchors, aliases and includes are not supported.")
        graph = yaml.load(text, Loader=Loader)
        check_graph(graph, handlers, state)
        return normalized(graph, 16384, "Flow")
    except (yaml.YAMLError, TypeError, RecursionError, AttributeError):
        raise ValueError("Invalid Pipecat YAML.") from None


def check_graph(graph, handlers, state):
    require(isinstance(graph, dict) and {"initial_node", "nodes"} <= graph.keys()
            and set(graph) <= {"initial_node", "nodes", "global_functions"}, "Supply initial_node and nodes.")
    nodes = graph["nodes"]
    start = graph["initial_node"]
    require(isinstance(nodes, dict) and start in nodes, "The initial node must exist.")
    tools, actions, registered = set(), set(), {}

    def dest(name):
        require(isinstance(name, str) and name in nodes, "A transition refers to an unknown node.")

    def functions(items, reserved):
        require(isinstance(items, list), "Use a list of functions.")
        seen = set()
        for fn in items:
            require(isinstance(fn, dict) and set(fn) <= {"name", "transition_only", "description", "transition_to"}
                    and isinstance(fn.get("name"), str) and NAME.fullmatch(fn["name"])
                    and type(fn.get("transition_only", False)) is bool,
                    "Invalid function. Use a valid tool name.")
            name = fn["name"]
            require(name not in seen | reserved, f"Duplicate function: {name}.")
            seen.add(name)
            to = fn.get("transition_to")
            if fn.get("transition_only"):
                require(isinstance(fn.get("description"), str) and fn["description"].strip(),
                        f"{name}: describe when to transition.")
                dest(to)
                continue
            require(fn.get("description") is None, f"{name}: describe tools in handlers.py.")
            tools.add(name)
            if isinstance(to, dict):
                cases = to.get("cases")
                require(set(to) <= {"field", "cases", "default"} and isinstance(to.get("field"), str)
                        and to["field"].strip() and isinstance(cases, dict) and cases, f"{name}: invalid branch.")
                canonical = {}
                for key, target in cases.items():
                    dest(target)
                    label = str(key)
                    if label.lower() in ("true", "false"):
                        label = label.lower()
                    require(label not in canonical, f"{name}: duplicate case.")
                    canonical[label] = target
                to["cases"] = canonical
                if to.get("default") is not None:
                    dest(to["default"])
            elif to is not None:
                dest(to)
        return seen

    globals_ = functions(graph.get("global_functions", []), set())
    for name, node in nodes.items():
        require(isinstance(name, str) and NODE.fullmatch(name) and isinstance(node, dict) and
                set(node) <= {"role_message", "task_messages", "functions", "pre_actions", "post_actions",
                              "context_strategy", "respond_immediately"}, "Invalid flow node.")
        messages = node.get("task_messages")
        require(isinstance(messages, list) and messages and isinstance(node.get("role_message", ""), str)
                and node.get("context_strategy") in (None, "append", "reset")
                and type(node.get("respond_immediately", True)) is bool, f"{name}: check messages and context settings.")
        prompts = [node.get("role_message", "")]
        for msg in messages:
            require(isinstance(msg, dict) and set(msg) == {"role", "content"}
                    and msg["role"] in ("developer", "system", "user", "assistant")
                    and isinstance(msg["content"], str) and msg["content"].strip(), f"{name}: invalid message.")
            prompts.append(msg["content"])
        functions(node.get("functions", []), globals_)
        for key in ("pre_actions", "post_actions"):
            require(isinstance(node.get(key, []), list), f"{name}: expected an action list.")
            for action in node.get(key, []):
                require(isinstance(action, dict) and named(action.get("type")), f"{name}: invalid action.")
                kind = action["type"]
                if kind in BUILTINS:
                    require("handler" not in action, f"{kind} does not take a handler.")
                    if kind == "tts_say":
                        require(isinstance(action.get("text"), str) and action["text"].strip(), "tts_say needs text.")
                        prompts.append(action["text"])
                else:
                    handler = action.get("handler", kind if kind != "function" else None)
                    require(named(handler), f"{name}: specify an action handler.")
                    if kind != "function":
                        require(registered.setdefault(kind, handler) == handler,
                                f"{kind}: a custom action needs one consistent handler.")
                    actions.add(handler)
        if name == start:
            for prompt in prompts:
                for path in re.findall(r"(?<!\\){{\s*([\w.]+)\s*}}", prompt):
                    value = state
                    for part in path.split("."):
                        require(isinstance(value, dict) and part in value, f"Set the initial variable {path} in Variables.")
                        value = value[part]
    missing = (actions | tools) - handlers.keys()
    require(not missing, "Missing in handlers.py: " + ", ".join(sorted(missing)) + ".")
    require(not tools & actions, "Use distinct names for actions and tools.")
    for name in actions:
        require(handlers[name][0] == {"action": dict}, f"Use def {name}(state, action: dict) for an action.")
