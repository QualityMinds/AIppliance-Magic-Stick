# Demo orders: 100 processing, 200 shipped, 300 delivered.
def look_up_order(state, order_number: str):
    """Look up a fictional order by its number."""
    state["number"] = order_number
    status = {"100": "processing", "200": "shipped", "300": "delivered"}.get(order_number, "not_found")
    return {"status": status, "ship_date": "tomorrow", "arrival": "Friday", "delivery": "front desk"}


def cancel_order(state):
    """Simulate the customer's request: cancel order."""
    state["request"] = "cancel_order"
    return {"simulated": True, "request": state["request"], "order": state.get("number")}


def report_missing(state):
    """Simulate the customer's request: report missing."""
    state["request"] = "report_missing"
    return {"simulated": True, "request": state["request"], "order": state.get("number")}


def start_return(state):
    """Simulate the customer's request: start return."""
    state["request"] = "start_return"
    return {"simulated": True, "request": state["request"], "order": state.get("number")}


def request_reship(state):
    """Simulate the customer's request: request reship."""
    state["request"] = "request_reship"
    return {"simulated": True, "request": state["request"], "order": state.get("number")}
