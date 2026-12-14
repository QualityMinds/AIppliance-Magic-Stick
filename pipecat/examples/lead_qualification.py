def record_need(state, need: str):
    """Remember what the caller needs."""
    state["need"] = need
    return {"need": need}


def score_lead(state, near_term: bool, budget_known: bool):
    """Score whether they need it soon and have a budget."""
    return {"fit": "high" if near_term and budget_known else "medium" if near_term else "low"}


def schedule_demo(state, time: str, email: str):
    """Simulate a booking. Do not send anything."""
    return {"simulated": True, "time": time}


def send_resources(state, email: str):
    """Simulate a guide request without sending email."""
    return {"simulated": True}
