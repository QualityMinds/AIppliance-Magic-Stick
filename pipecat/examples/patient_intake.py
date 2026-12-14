# Test with fictional data only. This is not an identity check.
def verify_birthday(state, birthday: str):
    """Compare a fictional date in YYYY-MM-DD format with the demo date."""
    return {"verified": birthday == state["demo_birthday"]}

def record_prescriptions(state, prescriptions: list):
    """Keep the list of prescriptions for this demo call only."""
    state["prescriptions"] = prescriptions
    return {"count": len(prescriptions)}


def record_allergies(state, allergies: list):
    """Keep the list of allergies for this demo call only."""
    state["allergies"] = allergies
    return {"count": len(allergies)}


def record_conditions(state, conditions: list):
    """Keep the list of conditions for this demo call only."""
    state["conditions"] = conditions
    return {"count": len(conditions)}


def record_visit_reasons(state, visit_reasons: list):
    """Keep the list of visit reasons for this demo call only."""
    state["visit_reasons"] = visit_reasons
    return {"count": len(visit_reasons)}
