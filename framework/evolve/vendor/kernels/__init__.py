from ...architecture.discovery import members

BACKENDS = members(__file__, __package__, "*.py", ("prepare", "apply", "revision", "default"))


def choices():
    (first,) = (name for name, item in BACKENDS.items() if item.default)
    return [first, *(name for name in BACKENDS if name != first)]
