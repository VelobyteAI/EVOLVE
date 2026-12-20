import torch

from evolve.vendor.serving_adapter import contract

from . import delivery
from .delivery import pick


def covering(cases, entry, **needed):
    chosen = [
        case
        for case in sorted(cases)
        if case.entry == entry and all(getattr(case, axis) >= value for axis, value in needed.items())
    ]
    if not chosen:
        raise ValueError(f"No {entry} case covers {needed} for the serve case")
    return min(chosen, key=lambda case: (case.rows, case.context, case.tokens))


def entry(program, case):
    cases = program.spec.cases
    return contract.Serving(
        cases=(
            covering(cases, "step", rows=case.rows, context=case.context),
            covering(cases, "prefill", tokens=case.tokens, context=case.context),
        ),
        plan=lambda kv, state, buffers: admit_and_plan(program.spec, case, state, buffers),
        deliver=lambda kv, state, buffers, plan: delivery.deliver(program.spec, state, buffers, plan),
    )


def _pages(tokens, page_tokens):
    return (tokens + page_tokens - 1) // page_tokens


def _inputs(spec, requests, layout, slot_rows):
    gathered = requests[slot_rows]
    for declared, (word, size) in zip(spec.inputs, layout["inputs"], strict=True):
        words = -(-size // 4)
        dense = torch.contiguous_format
        raw = gathered[:, word : word + words].clone(memory_format=dense).view(torch.uint8)[:, :size]
        raw = raw.clone(memory_format=dense)
        yield declared.name, raw.view(declared.dtype).reshape(slot_rows.shape[0], *declared.shape)


def admit_and_plan(spec, case, state, buffers):
    limits, page_tokens = spec.limits, spec.paged.page_tokens
    slots, rows, model_len = buffers["requests"].shape[0], buffers["kind"].shape[0], limits.model_len
    width = buffers["committed"].shape[1]
    layout = contract.Queues(contract.stop_tokens(spec, buffers["requests"].shape[1])).layout(spec)
    requests, counters, field = buffers["requests"], buffers["counters"], layout["request"]
    device = requests.device
    index = torch.arange(slots, device=device)

    def word(name):
        return requests[:, field[name]]

    submitted, admitted = counters[layout["counter"]["submitted"]], counters[layout["counter"]["admitted"]]
    arriving = index < submitted - admitted
    submitted_slots = buffers["submit"][(admitted + index) % slots]
    fresh = (arriving[:, None] & (submitted_slots[:, None] == index[None, :])).any(0)
    active = (buffers["serve_active"] != 0) | fresh
    ident = torch.where(fresh, word("id"), buffers["serve_id"])
    prefilled = torch.where(fresh, word("cached"), buffers["serve_prefilled"])
    generated = torch.where(fresh, 0, buffers["serve_generated"])
    starved_at = torch.where(fresh, -1, buffers["serve_starved_at"])
    counters[layout["counter"]["admitted"]] = submitted
    cancelled = active & (buffers["cancel"] == ident)
    active = active & ~cancelled

    prompt, held = word("prompt"), buffers["granted"]
    decode_on, prefill_on = buffers["serve_parts"][0] != 0, buffers["serve_parts"][1] != 0
    prefilling = active & (prefilled < prompt)
    start = buffers["serve_rotation"][0]
    order = (start + index) % slots
    inv_order = (index - start) % slots
    first = torch.where(prefilling, inv_order, slots).min()
    has_prefill = (first < slots) & prefill_on
    prefill_slot = ((start + first) % slots).long()

    context = state[contract.CONTEXT_STATE][:slots]
    reach = torch.clamp(context + width, max=model_len)
    decoding = active & ~prefilling
    decode_starved = decoding & (_pages(reach, page_tokens) > held)
    ready = (decoding & ~decode_starved)[order]
    tri = index[:, None] >= index[None, :]
    prefix = (ready[None, :] & tri).sum(1)
    limit = min(limits.rows, rows)
    capacity = torch.where(decode_on, torch.where(has_prefill, limit - 1, limit), 0)
    take = ready & (prefix <= capacity)
    taken = take[inv_order]
    row_of = (prefix - 1)[inv_order]
    used = torch.minimum(prefix[-1], capacity.long())

    done, left = pick(prefilled, prefill_slot), pick(prompt, prefill_slot) - pick(prefilled, prefill_slot)
    asked = pick(word("chunk"), prefill_slot)
    chunk = torch.clamp(torch.minimum(torch.where(asked > 0, asked, left), left), max=case.tokens)
    prefill_needs = _pages(done + chunk, page_tokens)
    prefill_starved = has_prefill & (prefill_needs > pick(held, prefill_slot))
    prefilled_now = has_prefill & ~prefill_starved
    is_prefill_slot = (index == prefill_slot) & has_prefill

    starved = decode_starved | (is_prefill_slot & prefill_starved)
    starved_context = torch.where(decode_starved, context, prefilled)
    needed = torch.where(decode_starved, _pages(reach, page_tokens), prefill_needs)
    reported = starved & (starved_at != starved_context)
    starved_at = torch.where(starved, starved_context, starved_at)

    target_row = torch.where(taken, row_of, rows).long()
    row_index = torch.arange(rows, device=device)
    prefill_row = torch.where(prefilled_now, used, 0)
    is_prefill_row = (row_index == used) & prefilled_now
    row_hit = taken[None, :] & (row_of[None, :] == row_index[:, None])
    has_decode = row_hit.any(1)
    decode_slot = row_hit.int().argmax(1)
    kind = torch.where(
        is_prefill_row,
        contract.KIND_PREFILL,
        torch.where(has_decode, contract.KIND_DECODE, contract.KIND_INACTIVE),
    ).to(torch.int32)
    slot_rows = torch.where(
        is_prefill_row, prefill_slot.int(), torch.where(has_decode, decode_slot.int(), 0)
    )
    context_rows = torch.where(is_prefill_row, done, torch.where(has_decode, context[decode_slot], 0))
    final = (done + chunk == pick(prompt, prefill_slot)).int()
    decode_rows = kind == contract.KIND_DECODE
    pages = buffers["pages"][slot_rows.long()]
    page = torch.arange(pages.shape[1], device=device)
    live = (kind != contract.KIND_INACTIVE)[:, None] & (page[None, :] < held[slot_rows.long()][:, None])
    position = done + torch.arange(buffers["tokens"].shape[0], device=device)
    prompt_tokens = pick(buffers["prompts"], prefill_slot)[position.clamp(max=model_len - 1)]
    prompt_tokens = torch.where((position - done < chunk) & prefilled_now, prompt_tokens, 0)

    buffers["kind"].copy_(kind)
    buffers["slot"].copy_(slot_rows)
    buffers["context"].copy_(context_rows)
    buffers["continued"].copy_(decode_rows.int())
    buffers["new_tokens"].copy_(torch.where(is_prefill_row, chunk, 0))
    buffers["token_start"].zero_()
    buffers["final"].copy_(torch.where(is_prefill_row, final, 0))
    buffers["draft_len"].copy_(torch.where(decode_rows, width - 1, 0).int())
    buffers["block_table"].copy_(torch.where(live, pages, 0))
    buffers["tokens"].copy_(prompt_tokens)
    buffers["prefill_row"].copy_(prefill_row.int().reshape(1))
    for name, values in _inputs(spec, requests, layout, slot_rows.long()):
        buffers[name].copy_(values)
    buffers["serve_rotation"].copy_(((start + 1) % slots).reshape(1))
    return dict(
        active=active,
        ident=ident,
        prefilled=prefilled,
        generated=generated,
        starved_at=starved_at,
        cancelled=cancelled,
        taken=taken,
        target_row=target_row,
        prefill_slot=prefill_slot,
        prefill_row=prefill_row,
        is_prefill_slot=is_prefill_slot,
        prefilled_now=prefilled_now,
        chunk=chunk,
        done=done,
        reported=reported,
        starved_context=starved_context,
        needed=needed,
        held=held,
        prompt=prompt,
    )
