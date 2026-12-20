"""Version-bound transfers with explicit, bounded decoding and integrity checks."""

import asyncio
import zlib
from dataclasses import asdict, dataclass

from ..library.data import Invalid, digest, require
from .contract import Ticket


@dataclass(frozen=True, slots=True)
class Transfer:
    contract: str
    ticket: Ticket
    codec: str
    payload: bytes
    checksum: str

    @classmethod
    def pack(cls, spec, ticket, data, codec):
        require(codec in ("raw", "zlib"), "Unknown transfer codec")
        require(type(data) is bytes and 0 < len(data) <= spec.max_transfer_bytes, "Invalid transfer size")
        payload = zlib.compress(data) if codec == "zlib" else data
        return cls(spec.wire_id, ticket, codec, payload, digest(data))

    @staticmethod
    def limit(spec, codec):
        maximum = spec.max_transfer_bytes
        require(codec in ("raw", "zlib") and maximum > 0, "Unknown or unavailable transfer format")
        # DEFLATE can expand incompressible content. Enforce the original
        # uncompressed limit independently at the decoder.
        return maximum if codec == "raw" else maximum + maximum // 64 + 1024

    def header(self):
        return dict(
            contract=self.contract,
            ticket=asdict(self.ticket),
            codec=self.codec,
            checksum=self.checksum,
            bytes=len(self.payload),
        )

    @classmethod
    def read(cls, metadata, payload):
        require(len(payload) == metadata["bytes"], "Wrong encoded length")
        return cls(
            metadata["contract"],
            Ticket(**metadata["ticket"]),
            metadata["codec"],
            payload,
            metadata["checksum"],
        )

    def validate(self, spec, expected, codec):
        require(
            self.ticket == expected and self.contract and self.contract == spec.wire_id,
            "Stale or incompatible transfer",
        )
        require(
            codec == self.codec
            and type(self.payload) is bytes
            and 0 < len(self.payload) <= self.limit(spec, codec),
            "Wrong codec or invalid encoded extent",
        )

    @classmethod
    async def export(cls, provider, state, ticket, codec):
        if hasattr(provider, "export_packet"):
            packet = await provider.export_packet(state, ticket, codec)
        else:
            data = await provider.export(state)
            if type(data) is bytes and len(data) >= 65536:
                packet = await asyncio.to_thread(cls.pack, provider.contract, ticket, data, codec)
            else:
                packet = cls.pack(provider.contract, ticket, data, codec)
        packet.validate(provider.contract, ticket, codec)
        return packet

    async def restore(self, provider, ticket, codec):
        self.validate(provider.contract, ticket, codec)
        if hasattr(provider, "restore_packet"):
            return await provider.restore_packet(self, ticket)
        if len(self.payload) >= 65536 or (
            self.codec == "zlib" and provider.contract.max_transfer_bytes >= 65536
        ):
            data = await asyncio.to_thread(self.unpack, provider.contract, ticket)
        else:
            data = self.unpack(provider.contract, ticket)
        return await provider.restore(data, ticket.offset)

    def unpack(self, spec, expected):
        self.validate(spec, expected, self.codec)
        limit = spec.max_transfer_bytes
        if self.codec == "zlib":
            d = zlib.decompressobj()
            try:
                data = d.decompress(self.payload, limit + 1)
            except zlib.error as exc:
                raise Invalid("Invalid compressed state") from exc
            require(d.eof and not d.unused_data, "Truncated, oversized or trailing transfer")
        else:
            require(self.codec == "raw", "Unknown transfer codec")
            data = self.payload
        require(0 < len(data) <= limit and self.checksum == digest(data), "Corrupt transfer")
        return data
