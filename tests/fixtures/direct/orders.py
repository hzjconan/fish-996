"""Synthetic booking status. One pending reference per display."""


def settle(pending, notice):
    if notice:
        return None
    return pending


def poll(pending, notice):
    return settle(pending, notice)


def reopen(pending, notice):
    if notice and notice.get("status") == "applied":
        return None
    return pending
