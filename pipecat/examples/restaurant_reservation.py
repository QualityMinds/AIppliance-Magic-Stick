def collect_party_size(state, size: int):
    """Remember the number of people dining."""
    state["party_size"] = size
    return {"size": size}


def check_availability(state, time: str, party_size: int):
    """Check a demo table from 5 to 10 PM. Use 24-hour HH:MM for time."""
    available = "17:00" <= time < "22:00" and time != "19:00" and 1 <= party_size <= 8
    if available:
        state["time"] = time
        return {"status": "available", "time": time, "party_size": party_size}
    return {"status": "unavailable", "alternatives": ["18:00", "20:00"] if party_size <= 8 else []}
