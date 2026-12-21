from functools import cache

from .domain import Domain
from .kernel import Basis, Capability, Primitive

REQ_INFO = [
    "record",
    {
        "id": "int",
        "prompt_len": "int",
        "limit": "int",
        "offset": "int",
        "generated": "int",
        "cancelled": "bool",
    },
]

STEP_ITEM = [
    "record",
    {
        "req": ["move", ["handle", "request"]],
        "state": ["option", ["move", ["handle", "state"]]],
        "prompt_count": "int",
        "grant": "int",
    },
]

STEP_RESULT = [
    "record",
    {
        "req": ["handle", "request"],
        "ok": "bool",
        "delta": "int",
        "tokens_count": "int",
        "hit_stop": "bool",
        "hit_limit": "bool",
        "state": ["option", ["handle", "state"]],
        "outcome": ["option", ["handle", "outcome"]],
    },
]


@cache
def serving_capabilities():
    empty = Domain.read({})
    return Basis(
        {
            "poll": Primitive(
                "serve",
                empty,
                capability=Capability((("limit", "int"),), ["list", ["handle", "request"]], "read"),
            ),
            "wait": Primitive(
                "serve",
                empty,
                capability=Capability((), "bool", "wait"),
            ),
            "worker_count": Primitive(
                "serve",
                empty,
                capability=Capability((), "int", "pure"),
            ),
            "worker_ready": Primitive(
                "serve",
                empty,
                capability=Capability((("worker", "int"),), "bool", "read"),
            ),
            "worker_capacity": Primitive(
                "serve",
                empty,
                capability=Capability((("worker", "int"),), "int", "pure"),
            ),
            "worker_context": Primitive(
                "serve",
                empty,
                capability=Capability((("worker", "int"),), "int", "pure"),
            ),
            "req_info": Primitive(
                "serve",
                empty,
                capability=Capability((("req", ["handle", "request"]),), REQ_INFO, "read"),
            ),
            "step_batch": Primitive(
                "serve",
                empty,
                capability=Capability(
                    (("worker", "int"), ("items", ["list", STEP_ITEM])),
                    ["list", STEP_RESULT],
                    "step",
                ),
            ),
            "export_state": Primitive(
                "serve",
                empty,
                needs=frozenset({"portable"}),
                capability=Capability(
                    (("worker", "int"), ("state", ["handle", "state"])),
                    "bytes",
                    "read",
                ),
            ),
            "restore_state": Primitive(
                "serve",
                empty,
                needs=frozenset({"portable"}),
                capability=Capability(
                    (("worker", "int"), ("payload", "bytes"), ("offset", "int")),
                    ["handle", "state"],
                    "step",
                ),
            ),
            "release_state": Primitive(
                "serve",
                empty,
                capability=Capability(
                    (("worker", "int"), ("state", ["move", ["handle", "state"]])),
                    "unit",
                    "release",
                ),
            ),
            "commit": Primitive(
                "serve",
                empty,
                capability=Capability(
                    (("req", ["handle", "request"]), ("outcome", ["move", ["handle", "outcome"]])),
                    "bool",
                    "commit",
                ),
            ),
            "finish": Primitive(
                "serve",
                empty,
                capability=Capability(
                    (
                        ("req", ["move", ["handle", "request"]]),
                        ("reason", "symbol"),
                        ("state", ["option", ["move", ["handle", "state"]]]),
                    ),
                    "unit",
                    "commit",
                ),
            ),
        },
        frozenset({"multiple", "portable", "batch.one", "reusable"}),
        axes=frozenset({"device"}),
        entry=("serve",),
    )
