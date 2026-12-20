"""An optional greedy proposer. Only the target adapter decides which tokens commit."""

from ..library.data import require
from . import device as devices
from .intake import weight_id


class Neural:
    def __init__(self, module, *, vocabulary, context, device="cpu", revision):
        self.device = devices.resolve(device)
        self.module = module.to(self.device).eval()
        self.vocabulary = vocabulary
        self.context = context
        self.revision = revision

    def supports(self, contract):
        require(self.vocabulary == contract.vocabulary, "Predictor vocabulary differs from target")

    def __call__(self, tokens, width):
        import torch

        candidates = []
        with torch.inference_mode():
            for _ in range(min(width, self.context - len(tokens))):
                ids = torch.tensor([(*tokens, *candidates)], device=self.device, dtype=torch.long)
                scores = self.module(ids)[0, -1]
                candidates.append(int(scores.argmax().item()))
        return tuple(candidates)

    def finish(self):
        devices.finish(self.device)

    def installation(self):
        return dict(
            device=self.device,
            toolchain=devices.binding(self.device, self.module),
            revision=self.revision,
            weights=weight_id(self.module),
            vocabulary=self.vocabulary,
            context=self.context,
        )


def proposer(source, *, device="cpu", revision=None, offline=True):
    from .models import example, load_transformer

    if source in ("tiny-scan", "tiny-llama"):
        return Neural(example(source), device=device, context=256, vocabulary=64, revision=source + "-13")
    module, config, revision = load_transformer(source, revision=revision, offline=offline)
    return Neural(
        module,
        device=device,
        vocabulary=config.vocab_size,
        context=config.max_position_embeddings,
        revision=revision,
    )
