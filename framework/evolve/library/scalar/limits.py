from ..data import require

MAX_WORK = 8192
MAX_DEPTH = 96


def check_cost(term, helpers, depth=1):
    require(depth <= MAX_DEPTH, "Scalar expression too deep")
    op = term[0]
    if op in ("value", "var"):
        return 1, 1
    if op == "let":
        children = [value for _, value in term[1]] + [term[2]]
    elif op == "call":
        children = term[2]
    else:
        children = term[1:]
    costs = [check_cost(child, helpers, depth + 1) for child in children]
    if op == "call":
        costs.append(helpers[term[1]])
    work = 1 + sum(n for n, _ in costs)
    height = 1 + max(h for _, h in costs)
    require(work <= MAX_WORK and height <= MAX_DEPTH, "Expanded scalar program exceeds resource limits")
    return work, height
