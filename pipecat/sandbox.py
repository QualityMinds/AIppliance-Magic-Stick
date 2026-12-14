"""One invocation, with a clean environment. Never import or eval the submitted script."""
import json
import sys

from pydantic_monty import Monty


def main():
    request = json.load(sys.stdin)
    # The entry name was checked against the parsed definitions. Only data
    # crosses as inputs, never a FlowManager, a host function or an OS mount.
    name = request["name"]
    if not name.isidentifier() or name.startswith("_"):
        raise ValueError("Invalid handler")
    program = (request["source"] + "\nimport json as _json\n"
               f"_result = {name}(_state, **_args)\n"
               "_json.dumps([_result, _state])")
    limits = dict(max_memory=4 * 1024 * 1024, max_feed_duration_secs=0.25,
                  max_recursion_depth=64, max_suspensions=0, max_total_sleep_secs=0)
    with Monty(max_processes=1, request_timeout=1.5) as pool:
        with pool.checkout(limits=limits) as session:
            result = session.feed_run(program, inputs={"_state": request["state"], "_args": request["args"]},
                                      print_callback=lambda *_: None)
            if not isinstance(result, str) or len(result.encode()) > 32768:
                raise ValueError("Invalid result")
            sys.stdout.write(result)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Never echo source, arguments or state into service logs.
        sys.exit(1)
