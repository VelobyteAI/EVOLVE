import torch

from evolve.vendor.serving_adapter import contract


class Layout:

    def __init__(self, config):
        ratios, sources = config.compress_ratios, config.kv_source_layer_ids
        self.layers, self.dim, self.index_dim = config.num_hidden_layers, config.head_dim, config.index_head_dim
        self.block = config.quantization_block
        self.sources = list(sources)
        self.pooled = [layer for layer in sources if ratios[layer] > 1]
        self.indexed = [layer for layer in sources if layer in config.index_source_layer_ids]

    def states(self):
        dim, index = self.dim, self.index_dim
        declared = [("window", (self.layers, dim), torch.float8_e4m3fn),
                    ("window_scale", (self.layers, dim // self.block), torch.float8_e8m0fnu)]
        if self.pooled:
            declared.append(("pooling", (len(self.pooled), 2, dim), torch.float32))
        if self.sources:
            declared += [("compressed", (len(self.sources), dim // 2), torch.uint8),
                         ("compressed_scale", (len(self.sources), dim // 16), torch.float8_e4m3fn)]
        if self.indexed:
            declared += [("index", (len(self.indexed), index // 2), torch.uint8),
                         ("index_scale", (len(self.indexed), index // self.block), torch.float8_e8m0fnu)]
        return tuple(contract.PagedState(name, shape, dtype) for name, shape, dtype in declared)
