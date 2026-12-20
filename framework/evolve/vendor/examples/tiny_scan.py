from . import Example


def load(wrap):
    import torch

    class Scan(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.embed = torch.nn.Embedding(64, 16)
            self.head = torch.nn.Linear(16, 64)

        def forward(self, ids):
            return self.head(torch.tanh(self.embed(ids).cumsum(1)))

    return Scan()


def bind(factory, options):
    return factory.logits(options)


program = Example(bind, load)
