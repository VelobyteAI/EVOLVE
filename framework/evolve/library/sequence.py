from functools import cache

from .domain import Domain
from .kernel import Basis, Decision, Primitive


def _choices(*values):
    return dict(choices=list(values), default=values[0])


@cache
def serving():
    ingest = Decision(budget="tokens", single=("mode", "direct"), singleton="batch.one")
    return Basis(
        {
            "assign": Primitive(
                "route",
                Domain.read({"policy": _choices("round_robin", "least_loaded", "affinity")}),
                emits=frozenset({"assigned"}),
                decision=Decision(rank_limit=4096),
            ),
            "prefix_route": Primitive(
                "route",
                Domain.read({"policy": _choices("least_loaded", "round_robin", "affinity")}),
                frozenset({"reusable"}),
                frozenset({"prefix-owner"}),
                decision=Decision(rank_limit=4096),
            ),
            "reuse": Primitive(
                "prefill",
                Domain.read(
                    {
                        "tokens": dict(min=1, max=1048576, default=512),
                        "mode": _choices("direct", "fused"),
                        "minimum": dict(min=1, max=131072, default=1),
                        "kib": dict(min=1, max=1048576, default=1024),
                        "entries": dict(min=1, max=4096, default=128),
                    },
                    [["lt", ["mul", 4, "$minimum"], ["mul", 1024, "$kib"]]],
                ),
                frozenset({"prefix-owner", "reusable"}),
                frozenset({"committed"}),
                decision=ingest,
            ),
            "ingest": Primitive(
                "prefill",
                Domain.read(
                    {
                        "tokens": dict(min=1, max=1048576, default=512),
                        "mode": _choices("direct", "fused"),
                    }
                ),
                frozenset({"assigned"}),
                frozenset({"committed"}),
                decision=ingest,
                internal=frozenset({"tokens", "mode"}),
            ),
            "keep": Primitive(
                "handoff", Domain.read({}), frozenset({"committed"}), frozenset({"resident"})
            ),
            "transfer": Primitive(
                "handoff",
                Domain.read({"codec": _choices("raw", "zlib")}),
                frozenset({"committed", "portable", "multiple"}),
                frozenset({"resident"}),
                decision=Decision(rank_limit=4095),
            ),
            "advance": Primitive(
                "decode",
                Domain.read({"quantum": dict(min=1, max=256, default=1)}),
                frozenset({"resident"}),
                frozenset({"stream"}),
                decision=Decision(budget="quantum", singleton="batch.one"),
            ),
        },
        frozenset({"multiple", "portable", "batch.one", "reusable"}),
        axes=frozenset({"device"}),
        entry=("route", "prefill", "handoff", "decode"),
    )
