from evolve.architecture.discovery import members

SPECULATORS = members(__file__, __package__, "*/serving.py", "factory")


def compatible(model):
    import tomllib

    for key in SPECULATORS:
        entries = tuple(SPECULATORS.directory(key).glob("*/speculator.toml"))
        if not entries:
            yield key
            continue
        for entry in entries:
            target = tomllib.loads(entry.read_text())["speculator"]["target"]
            if target.rsplit("/", 1)[-1] == model:
                yield key
                break
