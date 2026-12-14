# Demo only: prices in dollars, no orders are transmitted.
def check_kitchen_status(state, action: dict):
    state["kitchen_open"] = True


def select_pizza_order(state, size: str, pizza_type: str):
    """Quote one small, medium or large pizza of the requested type."""
    price = {"small": 10, "medium": 15, "large": 20}[size.lower()]
    state["order"] = {"pizza_type": pizza_type, "size": size, "price": price}
    return state["order"]


def select_sushi_order(state, count: int, roll_type: str):
    """Quote the requested number of sushi rolls at eight dollars each."""
    if count < 1:
        raise ValueError("Choose a positive count")
    state["order"] = {"roll_type": roll_type, "count": count, "price": count * 8}
    return state["order"]


def get_delivery_estimate(state):
    """Give the simulated delivery time in minutes."""
    return {"minutes": state["delivery_minutes"], "open": state.get("kitchen_open", True)}
