"""Server browser boundary. Visible automation belongs to the desktop EXE only."""
from functools import wraps


def headless_login(platform):
    # Do not permit environment variables, an attached Windows desktop or DISPLAY
    # to turn a remote member's request into an interactive server browser.
    return True


def server_browser_factory(factory):
    @wraps(factory)
    def create(*args, **kwargs):
        kwargs["headless"] = True
        return factory(*args, **kwargs)
    return create
