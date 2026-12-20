import json
from dataclasses import dataclass

from ..library.data import fields, integer, require


@dataclass(frozen=True, slots=True)
class Request:
    prompt: list | str
    limit: int | None
    chat: bool
    stream: bool
    usage: bool
    stops: tuple[str, ...]
    ignore_eos: bool
    token_stops: tuple[int, ...]


def _object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON key")
    return result


def parse(body, model, chat):
    try:
        obj = json.loads(body.decode("utf8"), object_pairs_hook=_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid JSON request") from exc
    key = "messages" if chat else "prompt"
    fields(
        obj,
        ("model", key),
        (
            "max_tokens",
            "max_completion_tokens",
            "temperature",
            "top_p",
            "stream",
            "stream_options",
            "ignore_eos",
            "stop_token_ids",
            "stop",
            "n",
        ),
    )
    require(obj["model"] == model, "Unknown model")
    for name, expected in (("temperature", 0), ("n", 1), ("top_p", 1)):
        x = obj.get(name, expected)
        require(type(x) in (int, float) and x == expected, f"Greedy generation requires {name}={expected}")
    require(
        "max_completion_tokens" not in obj or (chat and "max_tokens" not in obj), "Choose one length limit"
    )
    limit = obj.get("max_completion_tokens", obj.get("max_tokens"))
    if limit is not None:
        integer(limit, minimum=1)
    prompt = obj[key]
    if chat:
        require(type(prompt) is list and 1 <= len(prompt) <= 512, "Expected text messages")
        for msg in prompt:
            fields(msg, ("role", "content"))
            require(
                msg["role"] in ("user", "assistant", "system", "developer") and type(msg["content"]) is str,
                "Unsupported role or content",
            )
            msg["content"].encode("utf8")
    elif type(prompt) is list:
        require(
            prompt and all(type(x) is int and x >= 0 for x in prompt),
            "Expected a nonempty sequence of token IDs",
        )
    else:
        require(type(prompt) is str and prompt, "Expected one nonempty text prompt")
        prompt.encode("utf8")
    stream = obj.get("stream", False)
    require(type(stream) is bool, "Expected a Boolean stream option")
    options = fields(obj.get("stream_options", {}), (), ("include_usage",))
    usage = options.get("include_usage", False)
    require(type(usage) is bool and (stream or not options), "Invalid stream options")
    stops = obj.get("stop", [])
    if type(stops) is str:
        stops = [stops]
    require(
        type(stops) is list
        and len(stops) <= 4
        and all(type(s) is str and 1 <= len(s) <= 256 for s in stops),
        "Expected up to four nonempty stops",
    )
    ignore = obj.get("ignore_eos", False)
    ids = obj.get("stop_token_ids", [])
    require(type(ignore) is bool, "Expected a Boolean ignore_eos option")
    require(type(ids) is list and all(type(x) is int and x >= 0 for x in ids), "Expected stop token IDs")
    return Request(prompt, limit, chat, stream, usage, tuple(stops), ignore, tuple(ids))


class Stops:
    def __init__(self, words):
        self.words = words
        self.wait = max((len(word) - 1 for word in words), default=0)
        self.pending = ""
        self.hit = False

    def push(self, fragment, *, final=False):
        text = self.pending + fragment
        index = min((i for word in self.words if (i := text.find(word)) >= 0), default=None)
        if index is not None:
            self.hit = True
            self.pending = ""
            return text[:index]
        cutoff = len(text) if final else max(0, len(text) - self.wait)
        self.pending = text[cutoff:]
        return text[:cutoff]
