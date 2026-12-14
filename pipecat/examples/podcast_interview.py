def proceed_to_topic(state, guest_summary: str):
    """Keep the guest introduction and move on to the topic."""
    state["guest"] = guest_summary
    return {"guest": guest_summary}


def start_interview(state, topic: str):
    """Start the interview with the agreed topic."""
    state["topic"] = topic
    return {"topic": topic}
