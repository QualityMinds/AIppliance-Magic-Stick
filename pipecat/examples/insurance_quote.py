# Fictional dollar amounts for a demo, not insurance advice.
def collect_age(state, age: int):
    """Record age in years."""
    state["age"] = age
    return {"age": age}


def collect_marital_status(state, marital_status: str):
    """Remember the marital status."""
    state["marital_status"] = marital_status
    return {"marital_status": marital_status}


def calculate_quote(state, age: int, marital_status: str):
    """Create an initial sample quote."""
    state["age"] = age
    state["marital_status"] = marital_status
    return update_coverage(state, 100000, 500)


def update_coverage(state, coverage_amount: int, deductible: int):
    """Change the coverage or deductible and return the updated quote."""
    premium = max(1, coverage_amount // 5000 + 25 - deductible // 100)
    previous = state.get("quote", {}).get("monthly_premium")
    state["quote"] = {"coverage_amount": coverage_amount, "deductible": deductible,
                      "monthly_premium": premium, "previous": previous}
    return state["quote"]
