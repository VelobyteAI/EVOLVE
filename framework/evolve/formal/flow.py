from ..library.data import require
from .flow_lean import emit_lean
from .flow_rattle import emit_rattle
from .flow_verify import verify_program


def obligations(family, raw, emit, catalog=None):
    require(family.program is not None, "Expected a program construction")
    analysis = verify_program(family, raw, catalog)
    yield from emit_lean(family, analysis, emit)


def certify(family, raw, universal, concrete, names, params, catalog=None):
    require(family.program is not None, "Expected a program construction")
    return emit_rattle(family, raw, universal, concrete, names, catalog)
