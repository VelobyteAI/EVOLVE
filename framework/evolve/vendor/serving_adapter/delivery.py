import torch

from evolve.vendor.serving_adapter import contract


def pick(values, at):
    return values.index_select(0, at.reshape(1)).squeeze(0)


def _event(kind, slot, ident, count, context, reason, held, needed, tokens):
    fields = dict(
        kind=kind,
        slot=slot,
        id=ident,
        count=count,
        context=context,
        reason=reason,
        held=held,
        needed=needed,
    )
    columns = [fields[name].to(torch.int32) for name in contract.EVENT]
    return torch.cat([torch.stack(columns, 1), tokens.to(torch.int32)], 1)


def deliver(spec, state, buffers, plan):
    layout = contract.Queues(contract.stop_tokens(spec, buffers["requests"].shape[1])).layout(spec)

    def word(name):
        return buffers["requests"][:, layout["request"][name]]

    slots, model_len = buffers["requests"].shape[0], spec.limits.model_len
    rows = buffers["kind"].shape[0]
    committed, number = buffers["committed"], buffers["num_committed"]
    width = committed.shape[1]
    device = committed.device
    index = torch.arange(slots, device=device)
    after = state[contract.CONTEXT_STATE][:slots]
    taken, prefill_row = plan["taken"], plan["prefill_row"]
    row = plan["target_row"].clamp(max=rows - 1)

    prefilled = torch.where(
        plan["is_prefill_slot"] & plan["prefilled_now"],
        plan["prefilled"] + plan["chunk"],
        plan["prefilled"],
    )
    finished_prompt = (
        plan["is_prefill_slot"] & plan["prefilled_now"] & (plan["done"] + plan["chunk"] == plan["prompt"])
    )
    delivering = taken | finished_prompt
    prefill_row = prefill_row.long()
    raw = torch.where(taken, number[row], torch.where(finished_prompt, pick(number, prefill_row), 0))
    tokens = torch.where(
        taken[:, None], committed[row], pick(committed, prefill_row)[None, :].expand(slots, width)
    )

    stalled = delivering & (raw <= 0) & (after < model_len)
    exhausted = delivering & (raw <= 0) & (after >= model_len)
    generated = plan["generated"]
    count = torch.clamp(torch.minimum(raw, word("max_tokens") - generated), min=0)
    stops = buffers["requests"][
        :, layout["request"]["stops"] : layout["request"]["stops"] + layout["stop_tokens"]
    ]
    position = torch.arange(width, device=device)
    stopping = (tokens == buffers["serve_eos"][0]) | (
        (tokens[:, :, None] == stops[:, None, :]) & (stops[:, None, :] >= 0)
    ).any(2)
    stopping = stopping & (position[None, :] < count[:, None]) & (word("ignore_eos") == 0)[:, None]
    stopped = stopping.any(1)
    count = torch.where(stopped, stopping.int().argmax(1).int() + 1, count)
    count = torch.where(delivering & (raw > 0), count, 0)
    generated = generated + count
    emitted = count > 0
    stop_done = emitted & stopped
    length_done = emitted & ~stopped & (generated >= word("max_tokens"))
    finished = plan["cancelled"] | stalled | exhausted | stop_done | length_done
    active = plan["active"] & ~finished

    reasons = {name: torch.full_like(index, contract.DONE.index(name)) for name in contract.DONE}
    kinds = {name: torch.full_like(index, contract.EVENTS.index(name)) for name in contract.EVENTS}
    zero = torch.zeros_like(index)
    reported = plan["reported"]
    first_kind = torch.where(
        plan["cancelled"] | stalled | exhausted,
        kinds["done"],
        torch.where(reported, kinds["starved"], kinds["tokens"]),
    )
    first_reason = torch.where(
        plan["cancelled"], reasons["cancelled"], torch.where(stalled, reasons["stalled"], reasons["length"])
    )
    is_tokens = first_kind == kinds["tokens"]
    first_context = torch.where(is_tokens, after, torch.where(reported, plan["starved_context"], generated))
    first = _event(
        first_kind,
        index,
        plan["ident"],
        torch.where(is_tokens, count, zero),
        first_context,
        first_reason,
        torch.where(reported, plan["held"], zero),
        torch.where(reported, plan["needed"], zero),
        torch.where(is_tokens[:, None], tokens, 0),
    )
    second = _event(
        kinds["done"],
        index,
        plan["ident"],
        zero,
        generated,
        torch.where(stop_done, reasons["stop"], reasons["length"]),
        zero,
        zero,
        torch.zeros_like(tokens),
    )
    valid = torch.stack(
        [plan["cancelled"] | stalled | exhausted | reported | emitted, stop_done | length_done], 1
    )
    records = torch.stack([first, second], 1).flatten(0, 1)
    valid = valid.flatten()
    capacity = buffers["events"].shape[0]
    ev_index = torch.arange(capacity, device=device)
    ev_tri = ev_index[:, None] >= ev_index[None, :]
    prefix = (valid[None, :] & ev_tri).sum(1)
    ev_hit = valid[None, :] & ((prefix - 1)[None, :] == ev_index[:, None])
    has_ev = ev_hit.any(1)
    src_ev = ev_hit.int().argmax(1)
    buffers["events"].copy_(torch.where(has_ev[:, None], records[src_ev], 0))
    written = prefix[-1].int()
    buffers["counters"][layout["counter"]["written"]] = written

    buffers["progress"].copy_(torch.where(prefilled < plan["prompt"], prefilled, after))
    buffers["serve_active"].copy_(active.int())
    buffers["serve_id"].copy_(plan["ident"])
    buffers["serve_prefilled"].copy_(prefilled)
    buffers["serve_generated"].copy_(generated)
    buffers["serve_starved_at"].copy_(plan["starved_at"])
    return written
