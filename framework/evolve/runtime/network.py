import asyncio
import json
import ssl
from contextlib import asynccontextmanager
from pathlib import Path

from ..library.data import digest, fields, integer, require
from .remote import Remote
from .transfer import Transfer
from .wire import frame, size


def context(ca, cert, key, *, server=False):
    purpose = ssl.Purpose.CLIENT_AUTH if server else ssl.Purpose.SERVER_AUTH
    settings = ssl.create_default_context(purpose, cafile=ca)
    settings.minimum_version = ssl.TLSVersion.TLSv1_3
    settings.load_cert_chain(certfile=cert, keyfile=key)
    settings.verify_mode = ssl.CERT_REQUIRED
    return settings


def peer(writer):
    link = writer.get_extra_info("ssl_object")
    require(link is not None, "Expected a mutually authenticated connection")
    cert = link.getpeercert(binary_form=True)
    require(cert, "Missing peer certificate")
    return digest(cert)


def endpoint(item):
    fields(item, ("connect", "port", "ca", "cert", "key"), ("server_name", "timeout", "peer"))
    for name in item.keys() - {"port", "timeout"}:
        require(type(item[name]) is str and item[name].strip(), "Expected a connection setting")
    integer(item["port"], minimum=1, maximum=65535)
    integer(item.get("timeout", 120), minimum=1, maximum=86400)
    return item["connect"], item["port"]


@asynccontextmanager
async def connection(item, base):
    address = endpoint(item)
    credentials = [Path(base) / item[name] for name in ("ca", "cert", "key")]
    config = context(*credentials)
    timeout = item.get("timeout", 120)
    name = item.get("server_name", address[0])
    async with asyncio.timeout(timeout):
        reader, writer = await asyncio.open_connection(
            *address, ssl=config, server_hostname=name, ssl_handshake_timeout=10, ssl_shutdown_timeout=3
        )
    try:
        fingerprint = peer(writer)
        require(item.get("peer", fingerprint) == fingerprint, "Unexpected worker certificate")
        client = await Remote.attach(reader, writer, timeout=timeout)
        client.transport = dict(protocol="mtls.v1", name=name, certificate=fingerprint)
        try:
            yield client
        finally:
            await client.close()
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except (TimeoutError, OSError):
            pass


async def response(writer, msg, result):
    data = None
    if isinstance(result, Transfer):
        data, result = result.payload, result.header()
    elif msg["op"] == "export":
        data, result = result, len(result)
    if msg["op"] != "release":
        writer.write(frame(dict(value=result)))
        if data is not None:
            view = memoryview(data)
            for i in range(0, len(data), 256 * 1024):
                writer.write(view[i : i + 256 * 1024])
                await writer.drain()
        await writer.drain()


class Listener:
    def __init__(self, provider, *, pin=None, timeout=120, maximum=65536):
        self.provider = provider
        self.pin = pin
        self.timeout = integer(timeout, minimum=1, maximum=86400)
        self.maximum = integer(maximum, minimum=1, maximum=65536)
        self.active = None
        self.failed = False

    async def session(self, reader, writer):
        from ..worker import Worker

        worker = Worker(self.provider)
        started = False
        try:
            while True:
                head = await reader.readexactly(4)
                async with asyncio.timeout(self.timeout):
                    data = await reader.readexactly(size(head))
                    msg = json.loads(data)
                    require(type(msg) is dict and type(msg.get("op")) is str, "Invalid worker header")
                    require((msg["op"] == "hello") != started, "Expected a single handshake")
                    started = True
                    need = worker.payload_size(msg)
                    if need:
                        msg["payload"] = await reader.readexactly(need)
                    if msg["op"] in ("step", "restore", "restore_packet"):
                        count = len(msg["rows"]) if msg["op"] == "step" else 1
                        incoming = (
                            sum(row["state"] == 0 for row in msg["rows"]) if msg["op"] == "step" else 1
                        )
                        if (incoming and len(worker.states) + incoming > self.maximum) or len(
                            worker.states
                        ) + count > self.maximum + self.provider.contract.capacity:
                            writer.write(frame(dict(busy=True)))
                            await writer.drain()
                            continue
                value = await worker.execute(msg)
                if msg["op"] == "hello":
                    value["max_requests"] = self.maximum
                async with asyncio.timeout(self.timeout):
                    await response(writer, msg, value)
                if msg["op"] == "close":
                    return
        finally:
            try:
                worker.release_all()
                if barrier := getattr(self.provider, "release_barrier", None):
                    await barrier()
            except BaseException:
                self.failed = True
                raise

    async def accept(self, reader, writer):
        task = asyncio.current_task()
        try:
            identity = peer(writer)
            if self.active or self.failed or (self.pin and identity != self.pin):
                return
            self.active = task
            await self.session(reader, writer)
        except (asyncio.IncompleteReadError, OSError, TimeoutError):
            pass
        except Exception:
            if not writer.is_closing():
                writer.write(frame(dict(error="Worker rejected the operation")))
        finally:
            if self.active is task:
                self.active = None
            writer.close()

    @asynccontextmanager
    async def listen(self, host, port, settings):
        server = await asyncio.start_server(
            self.accept,
            host,
            port,
            ssl=settings,
            ssl_handshake_timeout=10,
            ssl_shutdown_timeout=3,
            backlog=16,
        )
        try:
            async with server:
                yield server
        finally:
            task = self.active
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
