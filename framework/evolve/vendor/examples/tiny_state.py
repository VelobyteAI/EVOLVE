from . import Example


def bind(factory, options):
    import torch

    class Recurrent(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.embed = torch.nn.Embedding(64, 16)
            self.input = torch.nn.Linear(16, 16)
            self.readout = torch.nn.Linear(16, 64)

        def forward(self, ids, state):
            values = state["hidden"] * 0.5 + self.embed(ids)
            hidden = torch.tanh(self.input(values))
            position = state["position"] + 1
            return self.readout(hidden) + position[:, None] * 0.001, dict(hidden=hidden, position=position)

    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(factory.seed)
        module = Recurrent()
    initial = dict(hidden=torch.zeros(16), position=torch.zeros((), dtype=torch.long))

    return factory.recurrent(module, initial, options)


program = Example(bind)
