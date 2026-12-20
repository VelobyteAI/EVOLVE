from ...architecture.discovery import members
from ...library.data import require, symbol

OBSERVERS = members(__file__, __package__, "*/observe/__init__.py", "register")


def available(rule):
    try:
        return bool(rule["supports"]())
    except (OSError, RuntimeError, ImportError, AttributeError, TypeError, ValueError):
        return False


class Catalogue:
    def __init__(self):
        self.providers = {}

    def provider(
        self, name, *, method, metrics, run, supports, wrap=None, verify=None, describe_device=None
    ):
        key = symbol(name)
        require(key not in self.providers, "Repeated observation provider")
        require(method in ("direct", "instrumented", "replay", "derived"), "Unknown observation method")
        self.providers[key] = dict(
            method=method,
            metrics=tuple(sorted(map(symbol, metrics))),
            run=run,
            supports=supports,
            wrap=wrap,
            verify=verify,
            describe_device=describe_device,
        )

    def hardware(self, device):
        values = ((0, 0), 0, 0)
        for row in self.providers.values():
            if row["describe_device"]:
                try:
                    observed = row["describe_device"](device)
                except (ImportError, OSError, RuntimeError, AttributeError, TypeError, ValueError):
                    continue
                if observed:
                    values = max(values, observed)
        return values

    def describe(self):
        return {
            key: dict(method=row["method"], metrics=row["metrics"], available=available(row))
            for key, row in self.providers.items()
        }

    def select(self, names):
        require(len(names) == len(set(names)), "Duplicate observation provider")
        for key in names:
            require(key in self.providers, f"Unknown observation provider {key}")
            rule = self.providers[key]
            require(available(rule), f"Observation provider unavailable on this host: {key}")
            yield key, rule


def observers():
    result = Catalogue()
    for register in OBSERVERS.values():
        register(result)
    return result
