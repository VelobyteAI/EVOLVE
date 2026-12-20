import torch
from torch.nn import functional as F

from . import modules, weights


class DFlash2:

    def __init__(self, native_dir, delta, device, max_pos, settings):
        if delta is not None:
            raise ValueError("DFlash2 has no retrained deltas")
        config, self.w = weights.load(str(native_dir), str(device))
        layer = config["transformer_layer_config"]
        if not config["sliding_window_non_causal"]:
            raise ValueError("Only DFlash2 drafters attending bidirectionally inside a block are supported")
        self.config = dict(layer, conv_group_size=config["conv_group_size"])
        self.block_size, self.window = config["block_size"], layer["sliding_window"]
        self.sliding = [kind == "sliding_attention" for kind in layer["layer_types"]]
        self.reads, self.mask_token = tuple(config["aux_hidden_state_layer_ids"]), config["mask_token_id"]
        self.top_k, self.device = config["selector_top_k"], torch.device(device)
        self.kv_heads, self.head_dim = layer["num_key_value_heads"], layer["head_dim"]
        self.rope = modules.Rope(layer["head_dim"], layer["rope_parameters"]["rope_theta"], self.device)
        self.embed = self.head = None

    def bind(self, embed, head):
        width = embed.weight.shape[1]
        if width != self.config["hidden_size"] or width * len(self.reads) != self.w["fc.weight"].shape[1]:
            raise ValueError(f"This DFlash2 drafter was trained on a target of hidden size {self.config['hidden_size']}, "
                             f"not {width}")
        self.embed, self.head = embed, head

    def window_kv(self, hidden, positions):
        w, eps = self.w, self.config["rms_norm_eps"]
        x = modules.rms_norm(F.linear(torch.cat(hidden, -1), w["fc.weight"]), w["hidden_norm.weight"], eps)
        return torch.stack([torch.stack(modules.context_kv(w, f"layers.{i}.self_attn.", x, positions, self.rope,
                                                           self.head_dim, eps), -3)
                            for i in range(len(self.sliding))], -4)

    def draft(self, window, valid, roots, anchors):
        rows, block = roots.shape[0], self.block_size
        step = torch.arange(block, device=roots.device)
        positions = anchors[:, None] + 1 + step
        masks = torch.full((rows, block - 1), self.mask_token, dtype=roots.dtype, device=roots.device)
        x, residual = self.embed(torch.cat((roots[:, None], masks), 1)), None
        keys = torch.arange(window.shape[1], device=roots.device)
        seen = valid[:, None, :] & (keys < positions[:, :, None])
        near = seen & (positions[:, :, None] - keys < self.window)
        inside = torch.ones(rows, block, block, dtype=torch.bool, device=roots.device)
        for i, sliding in enumerate(self.sliding):
            allowed = torch.cat((near if sliding else seen, inside), -1)
            context = (window[:, :, i, 0], window[:, :, i, 1])
            x, residual = modules.layer(self.w, i, x, residual, positions, context, allowed, self.rope, self.config)
        return modules.rms_norm(x + residual, self.w["norm.weight"], self.config["rms_norm_eps"])

    def head_logits(self, x):
        return self.head(x)

    def select(self, hidden, roots, width):
        w, out = self.w, hidden[:, 1:width + 1]
        unary, candidates = self.head_logits(out).topk(self.top_k, -1)
        projected = F.linear(out, w["candidate_selector.hidden_projection.weight"]).float()
        predecessor, successor = w["candidate_selector.predecessor_codebook"], w["candidate_selector.successor_codebook"]
        previous, tokens = roots.long(), []
        for step in range(out.shape[1]):
            weighted = (predecessor[previous].float() * projected[:, step]).to(successor.dtype).float()
            edges = torch.einsum("rk,rck->rc", weighted, successor[candidates[:, step]].float())
            index = (unary[:, step].float() + edges).argmax(-1, keepdim=True)
            previous = candidates[:, step].gather(1, index)[:, 0]
            tokens.append(previous)
        return torch.stack(tokens, 1)


Drafter = DFlash2
