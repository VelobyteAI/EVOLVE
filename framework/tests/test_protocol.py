import asyncio
import json
import tempfile
import unittest
from importlib.util import find_spec

from evolve.library import Catalog
from evolve.protocol.codec import Bytes, Local
from evolve.protocol.input import Stops
from evolve.protocol.service import Text
from evolve.providers.reference import Reference
from evolve.runtime.fleet import Fleet


async def query(app, path, data, method="POST"):
    input_ = asyncio.Queue()
    raw = json.dumps(data, ensure_ascii=False).encode("utf8") if isinstance(data, dict) else data
    await input_.put({"type": "http.request", "body": raw})
    parts = []

    async def send(item):
        parts.append(item)

    await app({"type": "http", "path": path, "method": method}, input_.get, send)
    return parts[0]["status"], b"".join(p["body"] for p in parts[1:])


def events(raw):
    items = raw.decode().split("\n\n")
    assert items[-2:] == ["data: [DONE]", ""]
    return [json.loads(event.removeprefix("data: ")) for event in items[:-2]]


class Compatibility(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fleet = Fleet(Catalog.bundled(), [Reference()])
        self.addAsyncCleanup(self.fleet.close)
        self.app = Text(self.fleet, Bytes(), "local")

    async def test_utf8_and_stop_boundaries(self):
        decode = Bytes().stream()
        self.assertEqual([decode(b) for b in "好".encode()], ["", "", "好"])
        self.assertEqual(decode(None), "")
        out = Stops(("END", "stop"))
        text = "".join(out.push(p) for p in ["alpha", " xE", "N", "Dnot emitted"])
        self.assertEqual(text, "alpha x")
        self.assertTrue(out.hit)

    async def test_text_and_stream_identical(self):
        for path, prompt in [
            ("/v1/completions", dict(prompt="a")),
            ("/v1/chat/completions", dict(messages=[dict(role="user", content="Résumé 🦊")])),
        ]:
            req = dict(prompt, model="local", max_tokens=16, temperature=0)
            status, raw = await query(self.app, path, req)
            self.assertEqual(status, 200)
            response = json.loads(raw)
            choice = response["choices"][0]
            expected = choice["message"]["content"] if "message" in choice else choice["text"]
            status, raw = await query(
                self.app, path, dict(req, stream=True, stream_options=dict(include_usage=True))
            )
            self.assertEqual(status, 200)
            chunks = events(raw)
            self.assertEqual(len({p["id"] for p in chunks}), 1)
            self.assertEqual(chunks[-1]["choices"], [])
            self.assertEqual(chunks[-1]["usage"], response["usage"])
            self.assertEqual(chunks[-2]["choices"][0]["finish_reason"], "length")
            parts = [p["choices"][0] for p in chunks if p["choices"]]
            self.assertEqual(
                "".join(p.get("text", p.get("delta", {}).get("content", "")) for p in parts), expected
            )
            self.assertEqual(response["usage"]["completion_tokens"], 16)
            if expected:
                _, raw = await query(self.app, path, dict(req, stop=expected[0]))
                stopped = json.loads(raw)["choices"][0]
                self.assertEqual(stopped["finish_reason"], "stop")
                self.assertEqual(stopped.get("text", stopped.get("message", {}).get("content")), "")

    async def test_token_prompt_and_explicit_stops(self):
        path = "/v1/completions"
        ids = [1, 2, 3]
        baseline = await self.fleet.generate(ids, limit=6)
        req = dict(model="local", prompt=ids, max_tokens=6)
        self.app.codec.eos = (baseline[0],)
        for options, count in [
            ({}, 1),
            ({"ignore_eos": True}, 6),
            ({"ignore_eos": True, "stop_token_ids": [baseline[2]]}, 3),
            ({"stop_token_ids": [baseline[1]]}, 1),
        ]:
            status, raw = await query(self.app, path, {**req, **options})
            self.assertEqual(status, 200)
            result = json.loads(raw)
            self.assertEqual(result["usage"]["prompt_tokens"], len(ids))
            self.assertEqual(result["usage"]["completion_tokens"], count)
            self.assertEqual(result["choices"][0]["finish_reason"], "length" if count == 6 else "stop")
        for options in (
            {"prompt": [True]},
            {"prompt": [256]},
            {"prompt": []},
            {"prompt": [[4]]},
            {"ignore_eos": 1},
            {"stop_token_ids": [-1]},
            {"stop_token_ids": [256]},
            {"stop_token_ids": 3},
        ):
            self.assertEqual((await query(self.app, path, {**req, **options}))[0], 400)

    async def test_refuse_unknown_sampling_without_dispatch(self):
        for extra in [
            dict(temperature=0.01),
            dict(n=2),
            dict(top_p=0.8),
            dict(tools=[]),
            dict(model="else"),
            dict(max_tokens=10000000),
            dict(stop=""),
            dict(max_tokens=True),
            dict(stream=1),
        ]:
            status, _ = await query(
                self.app, "/v1/completions", dict(dict(model="local", prompt="a"), **extra)
            )
            self.assertEqual(status, 400)
        self.assertEqual(
            (await query(self.app, "/v1/completions", b'{"model":"local","prompt":"x","prompt":"z"}'))[0],
            400,
        )
        self.assertEqual(self.fleet.metrics["admitted"], 0)
        self.assertEqual((await query(self.app, "/ready", b"", "GET"))[0], 200)

    @unittest.skipUnless(
        find_spec("openai") and find_spec("httpx"), "Install the local SDK test dependencies"
    )
    async def test_official_client_no_external_server(self):
        import httpx
        from openai import AsyncOpenAI

        session = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), trust_env=False)
        async with AsyncOpenAI(
            api_key="local", base_url="http://local.test/v1", http_client=session, max_retries=0
        ) as cli:
            listing = await cli.models.list()
            self.assertEqual(listing.data[0].id, "local")
            args = dict(
                model="local",
                messages=[dict(role="user", content="A")],
                temperature=0,
                max_completion_tokens=8,
            )
            chat = await cli.chat.completions.create(**args)
            self.assertEqual(chat.usage.completion_tokens, 8)
            stream = await cli.chat.completions.create(
                **args, stream=True, stream_options={"include_usage": True}
            )
            replies = [row async for row in stream]
            self.assertEqual(
                "".join((r.choices[0].delta.content or "") for r in replies if r.choices),
                chat.choices[0].message.content,
            )
            self.assertEqual(replies[-1].usage.total_tokens, chat.usage.total_tokens)


@unittest.skipUnless(find_spec("transformers") and find_spec("torch"), "Install the models extra")
class Installed(unittest.TestCase):
    def test_local_fast_tokenizer_and_real_model(self):
        from evolve.providers.models import tiny
        from tokenizers import Tokenizer
        from tokenizers.models import WordLevel
        from tokenizers.pre_tokenizers import Whitespace
        from transformers import PreTrainedTokenizerFast

        vocab = {"unk": 0, "end": 1, "user": 2, "hi": 3, "assistant": 4}
        vocab.update({f"token{i}": i for i in range(5, 64)})
        raw = Tokenizer(WordLevel(vocab, unk_token="unk"))
        raw.pre_tokenizer = Whitespace()
        fast = PreTrainedTokenizerFast(
            tokenizer_object=raw,
            unk_token="unk",
            eos_token="end",
            chat_template="{% for m in messages %}{{ m.role }} {{ m.content }} {% endfor %}assistant",
        )
        target = tiny("tiny-llama", cache="copy")
        with tempfile.TemporaryDirectory() as root:
            fast.save_pretrained(root)
            from dataclasses import replace

            codec = Local(root, target.contract)
            padded = replace(target.contract, vocabulary=80)
            with self.assertRaisesRegex(ValueError, "contiguous vocabulary"):
                Local(root, padded)
            padded_codec = Local(root, padded, allow_padding=True)
            self.assertNotEqual(padded_codec.id, codec.id)
            with self.assertRaisesRegex(ValueError, "unmapped"):
                padded_codec.stream()(64)
            with self.assertRaisesRegex(ValueError, "contiguous vocabulary"):
                Local(root, replace(target.contract, vocabulary=63), allow_padding=True)
            messages = [dict(role="user", content="hi")]
            self.assertEqual(codec.encode(messages, True), (2, 3, 4))

            async def check():
                async with Fleet(Catalog.bundled(), [target]) as fleet:
                    ids = await fleet.generate([2, 3, 4], limit=5, stop=codec.eos)
                    expected = raw.decode(list(ids), skip_special_tokens=True)
                    status, raw_bytes = await query(
                        Text(fleet, codec, "tiny"),
                        "/v1/chat/completions",
                        dict(model="tiny", messages=messages, max_tokens=5),
                    )
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(raw_bytes)["choices"][0]["message"]["content"], expected)

            asyncio.run(check())
