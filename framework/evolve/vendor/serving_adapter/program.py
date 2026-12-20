import torch

from evolve.vendor.building_blocks.attention import causal
from evolve.vendor.serving_adapter import contract
from evolve.vendor.speculators.served import SPECULATORS

from . import acceptance, paged, serve, transformers
from . import weights as tensors

SAMPLING = (
    contract.Input("temperature", torch.float32, default=0.0),
    contract.Input("top_p", torch.float32, default=1.0),
    contract.Input("top_k", torch.int32, default=0),
    contract.Input("seed", torch.int64, default=0),
)


def settings(positions, own):
    return {
        **own,
        "drafter": dict(kind="str", restart=True),
        "draft": dict(kind="int", min=0, max=positions, restart=True),
        "page_tokens": dict(kind="int", min=1, max=positions, restart=True),
    }


class Program:
    def __init__(
        self,
        model,
        config,
        limits,
        cases,
        device,
        parameters,
        *,
        paged_spec,
        placement,
        views=dict,
        implementation=transformers.NAME,
        states=(),
        weight_dtype=torch.bfloat16,
        drafters=SPECULATORS,
    ):
        self.config, self.device = config, torch.device(device)
        self.parameters, self.page_tokens = parameters, paged_spec.page_tokens
        self.views, self.masked = views, implementation is not None
        if self.masked:
            config._attn_implementation = implementation
        with self.device:
            self.model = model(config).eval()
        self.drafter = (
            drafters[parameters["drafter"]] if limits.draft and parameters.get("drafter") else None
        )
        if hasattr(self.drafter, "attach"):
            self.drafter = self.drafter.attach(self.model, limits, self.page_tokens, self.device)
        self.append_only = False
        self.trace_topk = int(parameters.get("trace_topk", 0))
        self.trace_layers = (
            tuple(int(i) for i in parameters.get("trace_layers", ())) if self.trace_topk > 0 else ()
        )
        traces = ()
        if self.trace_topk > 0:
            dim = int(config.hidden_size)
            tapped = len(self.trace_layers) or 1
            traces = (
                contract.PerRequest("trace_hidden", (tapped * dim,), torch.bfloat16),
                contract.PerRequest("trace_topk_ids", (self.trace_topk,), torch.int32),
                contract.PerRequest("trace_topk_logp", (self.trace_topk,), torch.float32),
            )
        self.spec = contract.Spec(
            paged=paged_spec,
            requests=(
                contract.PerRequest("last", (), torch.int32),
                contract.PerRequest("drafts", (max(limits.draft, 1),), torch.int32),
                contract.PerRequest("draft_len", (), torch.int32),
                contract.PerRequest(contract.CONTEXT_STATE, (), torch.int32),
            ),
            paged_state=(
                contract.PagedState("history", (), torch.int32),
                *states,
                *getattr(self.drafter, "states", ()),
            ),
            limits=limits,
            cases=tuple(sorted(cases)),
            weights=placement,
            weight_dtype=weight_dtype,
            inputs=SAMPLING,
            traces=traces,
        )
        self.layer_types = sorted(set(getattr(config, "layer_types", None) or ["full_attention"]))
        self._weights = {}

    @property
    def weights(self):
        return self._weights

    @weights.setter
    def weights(self, placed):
        tensors.assign(self.model, self.views(placed))
        self._weights = placed

    def allocate(self):
        slots = self.spec.limits.slots + 1
        return {
            state.name: torch.zeros((slots, *state.shape), dtype=state.dtype, device=self.device)
            for state in self.spec.requests
        }

    def entry(self, case):
        if case.entry == "serve":
            return serve.entry(self, case)
        if case.entry == "prefill":
            return lambda kv, state, buffers: self._prefill(kv, state, buffers, case)
        return lambda kv, state, buffers: self._decode(kv, state, buffers, case)

    def _masks(self, positions, keys, dtype):
        window = getattr(self.config, "sliding_window", None)
        return {
            kind: causal(positions, keys, dtype, window if kind == "sliding_attention" else None)
            for kind in self.layer_types
        }

    def _hidden(self, kv, state, tokens, positions, valid, table, context):
        page, offset = paged.locate(table, positions, valid, self.page_tokens)
        paged.store(state["history"], tokens, page, offset)
        pages = paged.Pages(
            kv,
            page,
            offset,
            table,
            context // self.page_tokens,
            positions.long(),
            valid,
            state,
            self.page_tokens,
        )
        masks = None
        if self.masked:
            masks = self._masks(positions, context, self.model.get_input_embeddings().weight.dtype)
        reads = getattr(self.drafter, "layers", None)
        need_states = bool(reads) or bool(self.trace_layers)
        out = self.model.model(
            input_ids=tokens.long(),
            position_ids=positions.long(),
            use_cache=False,
            attention_mask=masks,
            pages=pages,
            output_hidden_states=need_states,
        )
        if reads:
            self.drafter.observe(state, [out.hidden_states[i] for i in reads], positions, page, offset)
        if self.trace_topk > 0:
            tapped = (
                torch.cat([out.hidden_states[i] for i in self.trace_layers], -1)
                if self.trace_layers
                else out.last_hidden_state
            )
            return out.last_hidden_state, tapped
        return out.last_hidden_state

    def _write_trace(self, buffers, tapped, logits):
        flat_h = tapped.reshape(-1, tapped.shape[-1])
        flat_l = logits.reshape(-1, logits.shape[-1]).float().log_softmax(-1)
        vals, ids = flat_l.topk(self.trace_topk)
        n = flat_h.shape[0]
        buffers["trace_hidden"][:n].copy_(flat_h.to(torch.bfloat16))
        buffers["trace_topk_ids"][:n].copy_(ids.to(torch.int32))
        buffers["trace_topk_logp"][:n].copy_(vals)

    def _logits(self, hidden):
        return self.model.lm_head(hidden)

    def _sampling(self, buffers, rows):
        return (
            buffers["temperature"][rows],
            buffers["top_k"][rows],
            buffers["top_p"][rows],
            buffers["seed"][rows],
        )

    def _draft_next(self, state, slot, table, last, context, live):
        width = self.spec.limits.draft
        if self.drafter is None:
            return
        if hasattr(self.drafter, "draft"):
            drafts, count = self.drafter.draft(state, table, last, context, width)
        else:
            history = paged.read(state["history"], table, self.spec.limits.pages(self.page_tokens))
            history = history.scatter(
                1, context[:, None].clamp(max=history.shape[1] - 1).long(), last[:, None]
            )
            drafts, count = self.drafter(history, context + 1, width, self.parameters)
        active = (drafts >= 0) & (drafts < self.config.vocab_size)
        safe = active.int().cumprod(1).sum(1).int()
        drafts = torch.where(active, drafts, 0).int()
        count = torch.where(live, torch.minimum(count.clamp(0, width).int(), safe), 0)
        target = torch.where(live, slot, self.spec.limits.slots).long()
        state["drafts"].index_copy_(0, target, drafts)
        state["draft_len"].index_copy_(0, target, count)

    def _decode(self, kv, state, buffers, case):
        rows, limit = case.rows, self.spec.limits
        width = case.draft if case.entry == "verify" else limit.draft
        index = torch.arange(rows, device=self.device)
        live = buffers["kind"][:rows] == contract.KIND_DECODE
        slot = torch.where(live, buffers["slot"][:rows], limit.slots).long()
        own = buffers["continued"][:rows] != 0
        context = torch.where(live, torch.where(own, state["context"][slot], buffers["context"][:rows]), 0)
        table = buffers["block_table"][:rows]
        if case.entry == "verify":
            drafts = buffers["drafts"][:rows, :width]
            count = buffers["draft_len"][:rows].clamp(0, width)
        else:
            drafts = state["drafts"][slot][:, :width]
            count = torch.minimum(state["draft_len"][slot], buffers["draft_len"][:rows].clamp_min(0))
        count = torch.minimum(count, (limit.model_len - 2 - context).clamp_min(0).to(count.dtype))
        step = torch.arange(width + 1, device=self.device)
        positions = context[:, None] + step
        valid = live[:, None] & (step[None, :] <= count[:, None]) & (positions < limit.model_len)
        tokens = torch.cat([state["last"][slot][:, None], drafts], 1)
        out_h = self._hidden(kv, state, tokens, positions, valid, table, case.context)
        hidden, tapped = out_h if self.trace_topk > 0 else (out_h, None)
        logits = self._logits(hidden)
        if self.trace_topk > 0:
            self._write_trace(buffers, tapped, logits)
        temperature, top_k, top_p, seed = self._sampling(buffers, index)
        committed, number = acceptance.accept(
            logits, drafts, count, positions + 1, temperature, top_k, top_p, seed
        )
        number = torch.where(live, number, 0)
        out = buffers["committed"][:rows, : width + 1]
        out.copy_(torch.where(live[:, None], committed, out))
        buffers["num_committed"][:rows] = torch.where(live, number, buffers["num_committed"][:rows])
        buffers["advance"][:rows] = torch.where(live, number, buffers["advance"][:rows])
        last = committed.gather(1, (number - 1).clamp_min(0)[:, None].long())[:, 0]
        last = torch.where(live, last, state["last"][slot])
        state["last"].index_copy_(0, slot, last)
        state["context"].index_copy_(0, slot, torch.where(live, context + number, state["context"][slot]))
        self._draft_next(state, slot, table, last, context + number, live)

    def _prefill(self, kv, state, buffers, case):
        limit = self.spec.limits
        row = buffers["prefill_row"].long()
        count = buffers["new_tokens"][row]
        live = count > 0
        slot = torch.where(live, buffers["slot"][row], limit.slots).long()
        own = buffers["continued"][row] != 0
        context = torch.where(live, torch.where(own, state["context"][slot], buffers["context"][row]), 0)
        final = live & (buffers["final"][row] > 0)
        step = torch.arange(case.tokens, device=self.device)
        source = (buffers["token_start"][row] + step).clamp(max=limit.new_tokens - 1)
        valid = step[None, :] < count[:, None]
        tokens = torch.where(valid, buffers["tokens"][source][None, :], 0)
        positions = context[:, None] + step
        table = buffers["block_table"][row]
        out_h = self._hidden(kv, state, tokens, positions, valid, table, case.context)
        hidden, tapped = out_h if self.trace_topk > 0 else (out_h, None)
        if self.trace_topk > 0:
            all_logits = self._logits(hidden)
            self._write_trace(buffers, tapped, all_logits)
            last_logits = all_logits.gather(
                1, (count - 1).clamp_min(0).long()[:, None, None].expand(1, 1, all_logits.shape[-1])
            )
        else:
            last = hidden.gather(
                1, (count - 1).clamp_min(0).long()[:, None, None].expand(1, 1, hidden.shape[-1])
            )
            last_logits = self._logits(last)
        no_drafts = torch.zeros(1, 0, dtype=torch.int32, device=self.device)
        temperature, top_k, top_p, seed = self._sampling(buffers, row)
        first, _ = acceptance.accept(
            last_logits,
            no_drafts,
            count * 0,
            context[:, None] + count[:, None],
            temperature,
            top_k,
            top_p,
            seed,
        )
        state["last"].index_copy_(0, slot, torch.where(final, first[:, 0], state["last"][slot]))
        state["context"].index_copy_(0, slot, context + count)
        out = buffers["committed"][row, :1]
        buffers["committed"][row, :1] = torch.where(live[:, None], first, out)
        buffers["num_committed"][row] = torch.where(live, final.int(), buffers["num_committed"][row])
        buffers["advance"][row] = torch.where(live, count, buffers["advance"][row])
        self._draft_next(state, slot, table, first[:, 0], context + count, final)
