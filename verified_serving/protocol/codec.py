"""Opt-in local codecs. The step still receives and commits only integer tokens."""

import codecs
from pathlib import Path

from ..library.data import identity, require


class Bytes:
    """A demonstrator for the byte recurrence, with an explicit UTF-8 policy."""

    id = identity(["byte-example", "utf8-replace.v1"])
    eos = ()

    def encode(self, prompt, chat):
        if chat:
            prompt = "".join(f"<{part['role']}>\n{part['content']}\n" for part in prompt) + "<assistant>\n"
        return tuple(prompt.encode("utf8"))

    def stream(self):
        decoder = codecs.getincrementaldecoder("utf8")(errors="replace")
        return lambda token: decoder.decode(b"" if token is None else bytes([token]), final=token is None)


class Local:
    """Use the exact vocabulary and template of a trusted local fast tokenizer."""

    def __init__(self, path, spec, *, allow_padding=False):
        import tokenizers
        import transformers
        from transformers import AutoTokenizer

        require(Path(path).is_dir(), "Supply an installed tokenizer directory")
        self.tokenizer = AutoTokenizer.from_pretrained(
            str(path), use_fast=True, local_files_only=True, trust_remote_code=False
        )
        backend = getattr(self.tokenizer, "backend_tokenizer", None)
        require(
            backend is not None and hasattr(tokenizers.decoders, "DecodeStream"),
            "A fast tokenizer with incremental decoding is required",
        )
        self.backend = backend
        vocab = set(backend.get_vocab().values())
        require(
            vocab
            and min(vocab) == 0
            and max(vocab) + 1 == len(vocab)
            and (len(vocab) == spec.vocabulary or (allow_padding and len(vocab) < spec.vocabulary)),
            "Expected a matching contiguous vocabulary. Enable padding only for a verified unused suffix.",
        )
        self.count = len(vocab)
        eos = self.tokenizer.eos_token_id
        self.eos = () if eos is None else (eos,)
        spec.tokens(self.eos)
        require(not self.eos or eos in vocab, "Unknown end-of-sequence token")
        self.id = identity(
            [
                backend.to_str(),
                spec.vocabulary,
                allow_padding,
                self.tokenizer.chat_template,
                self.tokenizer.special_tokens_map,
                self.eos,
                transformers.__version__,
                tokenizers.__version__,
            ]
        )

    def encode(self, prompt, chat):
        if chat:
            require(self.tokenizer.chat_template, "This tokenizer does not declare a chat template")
            try:
                prompt = self.tokenizer.apply_chat_template(
                    prompt, tokenize=False, add_generation_prompt=True
                )
            except Exception as exc:
                raise ValueError("Conversation rejected by the chat template") from exc
        return tuple(self.backend.encode(prompt, add_special_tokens=not chat).ids)

    def stream(self):
        from tokenizers.decoders import DecodeStream

        decoder = DecodeStream(skip_special_tokens=True)
        seen, pieces = [], []

        def push(token):
            if token is None:
                text = self.backend.decode(seen, skip_special_tokens=True)
                sent = "".join(pieces)
                require(text.startswith(sent), "Tokenizer cannot provide append-only decoding")
                return text[len(sent) :]
            require(type(token) is int and 0 <= token < self.count, "The model emitted an unmapped token")
            seen.append(token)
            chunk = decoder.step(self.backend, token) or ""
            if chunk:
                pieces.append(chunk)
            return chunk

        return push


def select(source, spec, *, allow_padding=False):
    if source == "bytes":
        require(spec.vocabulary == 256, "The example byte codec needs a 256-symbol model")
        return Bytes()
    return Local(source, spec, allow_padding=allow_padding)
