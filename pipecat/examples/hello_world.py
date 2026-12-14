def record_favorite_color(state, color: str):
    """Record the caller's favorite color."""
    state["color"] = color
    return {"color": color}
