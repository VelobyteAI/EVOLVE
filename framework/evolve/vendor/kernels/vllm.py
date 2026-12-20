from importlib.metadata import version

from ...library.data import require

default = True


def revision():
    require(version("vllm") == "0.34.0", "Install the pinned vLLM kernels")
    from vllm import _version

    return dict(vllm=version("vllm"), source=_version.__commit_id__, triton=version("triton"))


def prepare(worker, frame, history):
    return ()


def apply(worker, frame, q, k, v, keys, values, scale):
    import torch
    from vllm import _custom_ops as ops
    from vllm.v1.attention.ops.triton_unified_attention import unified_attention

    ops.reshape_and_cache_flash(k, v, keys, values, frame.slots, "auto", worker.scale, worker.scale)
    out = torch.empty_like(q)
    unified_attention(
        q=q,
        k=keys,
        v=values,
        out=out,
        cu_seqlens_q=frame.starts,
        max_seqlen_q=frame.width,
        seqused_k=frame.lengths,
        max_seqlen_k=worker.contract.context,
        softmax_scale=scale,
        causal=True,
        window_size=(-1, -1),
        block_table=frame.table,
        softcap=0,
        q_descale=None,
        k_descale=None,
        v_descale=None,
    )

    return out
