import asyncio
import json
import sys
from dataclasses import asdict
from itertools import count

from .library.data import integer, require
from .runtime.capacity import describe
from .runtime.contract import Invocation, Ticket
from .runtime.ownership import Ownership
from .runtime.transfer import Transfer
from .runtime.wire import PROTOCOL, frame, size


class Worker:
    def __init__(self, provider):
        self.provider = provider
        self.next_id = count(1)
        self.states = {}
        self.ownership = Ownership(provider)

    def own(self, output):
        key = next(self.next_id)
        self.states[key] = output
        return key

    def invocation(self, data):
        spec = self.provider.contract
        ticket = Ticket(**data["ticket"])
        prompt, stop = tuple(data["prompt"]), tuple(data["stop"])
        spec.tokens(prompt)
        spec.tokens(stop)
        grant = integer(data["grant"], minimum=0, maximum=spec.context)
        require(0 <= ticket.offset <= spec.context - len(prompt) - grant, "Bad worker offset")
        state = self.states[data["state"]] if data["state"] else None
        return Invocation(ticket, state, prompt, grant, frozenset(stop))

    async def execute(self, msg):
        op, p = msg["op"], self.provider
        if op == "hello":
            from .runtime.installation import framework_id

            return dict(
                runtime=framework_id(),
                protocol=PROTOCOL,
                contract=asdict(p.contract),
                device=p.device,
                state_capacity=describe(p),
                binding=p.installation() if hasattr(p, "installation") else None,
            )
        if op == "step":
            require(0 < len(msg["rows"]) <= p.contract.capacity, "Invalid batch size")
            rows = tuple(self.invocation(item) for item in msg["rows"])
            borrowed = [id(row.state) for row in rows if row.state is not None]
            require(len(borrowed) == len(set(borrowed)), "A handle cannot be borrowed twice")
            outputs = await p.step(rows)
            self.ownership.accept(rows, outputs)
            return [
                dict(ticket=asdict(item.ticket), state=self.own(item.state), tokens=item.tokens)
                for item in outputs
            ]
        if op == "release":
            self.ownership.release(self.states.pop(msg["state"]))
            return None
        if op == "export_packet":
            return await Transfer.export(
                p, self.states[msg["state"]], Ticket(**msg["ticket"]), msg["codec"]
            )
        if op == "restore_packet":
            ticket = Ticket(**msg["ticket"])
            integer(ticket.offset, minimum=1, maximum=p.contract.context)
            packet = Transfer.read(msg["packet"], msg["payload"])
            candidate = await packet.restore(p, ticket, packet.codec)
            return self.own(self.ownership.acquire(candidate))
        if op == "export":
            payload = await p.export(self.states[msg["state"]])
            require(
                type(payload) is bytes and 0 < len(payload) <= p.contract.max_transfer_bytes,
                "Invalid state export",
            )
            return payload
        if op == "restore":
            data = msg["payload"]
            require(len(data) <= p.contract.max_transfer_bytes, "Excessive payload")
            offset = integer(msg["offset"], minimum=1, maximum=p.contract.context)
            return self.own(self.ownership.acquire(await p.restore(data, offset)))
        if op in ("barrier", "close"):
            return len(self.states)
        raise ValueError("Unknown worker operation")

    def payload_size(self, msg):
        if msg["op"] in ("restore", "restore_packet"):
            spec = self.provider.contract
            limit = (
                Transfer.limit(spec, msg["packet"]["codec"])
                if msg["op"] == "restore_packet"
                else spec.max_transfer_bytes
            )
            return integer(msg["bytes"], minimum=1, maximum=limit)
        return 0

    def release_all(self):
        failures = []
        for state in self.states.values():
            try:
                self.ownership.release(state)
            except Exception as error:
                failures.append(error)
        self.states.clear()
        require(
            not self.ownership.quarantined and not self.ownership.held and not failures,
            "Worker failed to release state",
        )

    async def serve(self, reader, writer):
        try:
            while header := reader.read(4):
                n = size(header)
                raw = reader.read(n)
                require(len(raw) == n, "Truncated request")
                msg = json.loads(raw)
                if length := self.payload_size(msg):
                    msg["payload"] = reader.read(length)
                    require(len(msg["payload"]) == length, "Truncated worker state")
                value = await self.execute(msg)
                if isinstance(value, Transfer):
                    writer.write(frame(dict(value=value.header())))
                    writer.write(value.payload)
                    writer.flush()
                elif msg["op"] == "export":
                    writer.write(frame(dict(value=len(value))))
                    writer.write(value)
                    writer.flush()
                elif msg["op"] != "release":
                    writer.write(frame(dict(value=value)))
                    writer.flush()
                if msg["op"] == "close":
                    return
        except Exception as error:
            writer.write(frame(dict(error=str(error)[:1024])))
            writer.flush()
        finally:
            self.release_all()


def main():
    import argparse

    from .cli.program import provider, provider_args

    parser = argparse.ArgumentParser(
        description="Run one trusted provider on a private stdin/stdout connection."
    )
    provider_args(parser)
    args = parser.parse_args()
    asyncio.run(Worker(provider(args)).serve(sys.stdin.buffer, sys.stdout.buffer))


if __name__ == "__main__":
    main()
