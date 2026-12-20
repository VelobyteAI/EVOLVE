import tomllib
from pathlib import Path

MESSAGES = tomllib.loads(Path(__file__).with_name("messages.toml").read_text())


def diagnostic(code, *facts):
    return MESSAGES[code].format(*facts)
