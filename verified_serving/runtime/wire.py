"""Length-delimited messages between explicitly paired trusted processes. No object deserialization."""

import struct

from ..library.data import canonical, integer, require

PROTOCOL = "stream.v3"
MAX_FRAME = 64 * 1024 * 1024


def frame(obj):
    body = canonical(obj)
    require(len(body) <= MAX_FRAME, "Worker message too large")
    return struct.pack("!I", len(body)) + body


def size(header):
    return integer(struct.unpack("!I", header)[0], minimum=1, maximum=MAX_FRAME)
