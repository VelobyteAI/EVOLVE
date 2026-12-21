import inspect

from ..library.data import require
from ..library.flow import HandleTable, ProgramError, check_value, collect_handles
from ..library.index import Binder


class ProgramHost:
    def __init__(self, catalog, choice, handlers, *, cleanup=None, context=None):
        self.catalog = catalog
        self.choice = choice
        self.machine = catalog.machine(choice)
        contract = getattr(catalog, "contract", None)
        if contract is None:
            contract = getattr(getattr(catalog, "selection", None), "contract", None)
        self.basis = contract(self.machine.family) if contract else catalog.basis
        if context is not None:
            Binder(catalog).compose(self.machine.family.pattern, [choice], context=context)
        else:
            local_needs = self.machine.family.needs - self.basis.environment(self.machine.family.needs)
            require(not local_needs, f"Missing local premise: {sorted(local_needs)}")
        self.table = HandleTable(cleanup=cleanup)
        used = self.machine.program.summary.used_caps
        require(used <= handlers.keys(), "Missing capability implementations")
        require(all(callable(handlers[k]) for k in used), "Invalid capability handler")
        self.handlers = {k: handlers[k] for k in used}

    async def _guard(self, cap_name, cap, arg_values, handler):
        moved = []
        raw_args = {k: self.table.unwrap(arg_values[k], ty, moved) for k, ty in cap.inputs}
        try:
            res = handler(**raw_args)
            out = await res if inspect.isawaitable(res) else res
        finally:
            for hid in moved:
                self.table.live.pop(hid, None)
        wrapped = self.table.wrap(out, cap.output)
        return check_value(wrapped, cap.output, live_handles=self.table.live)

    def release_all(self):
        self.table.release_all()

    async def run(self, inputs=None):
        raw_inputs = self.table.wrap(inputs or {}, ["record", dict(self.machine.program.inputs)])
        try:
            result = await self.machine.run(raw_inputs, self.basis, self.handlers, guard=self._guard)
            returned = []
            collect_handles(result, self.machine.program.output, returned)
            returned_ids = {hv.id for hv in returned}
            leaked = [hid for hid in self.table.live if hid not in returned_ids]
            if leaked:
                raise ProgramError("Program exited with unconsumed linear handles")
            out_raw = self.table.unwrap(result, self.machine.program.output, [])
            for hid in returned_ids:
                self.table.live.pop(hid, None)
            return out_raw
        except BaseException:
            self.release_all()
            raise
