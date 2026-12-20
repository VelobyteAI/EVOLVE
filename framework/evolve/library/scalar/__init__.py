from ..data import require
from .evaluation import evaluate as evaluate
from .limits import check_cost
from .parser import RESERVED, Parser
from .predicate import predicate as parse_law
from .render import render as render_function

__all__ = ["analyze", "evaluate", "parse_law", "render_function"]


def analyze(program, bound):
    definitions = {}
    costs = {}
    for name, args, _, body in program.helpers:
        require(name not in RESERVED, "Reserved helper name")
        term = Parser(body, args, definitions).parse()
        require(term.id not in {f.id for f in definitions.values()}, "Repeated helper")
        costs[term.id] = check_cost(term.body, costs)
        definitions[name] = term
    parser = Parser(program.body, (*bound, *program.inputs), definitions)
    root = parser.parse()
    require(root.dependencies == {f.id for f in definitions.values()}, "Unused helper")
    require(set(range(len(bound), root.arity)) <= parser.used, "Unused program argument")
    check_cost(root.body, costs)
    return root, {f.id: f for f in definitions.values()}
