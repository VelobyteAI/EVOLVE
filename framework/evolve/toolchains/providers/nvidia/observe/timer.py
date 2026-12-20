import triton
import triton.language as tl


@triton.jit
def read_clock(dest):
    ticks = tl.inline_asm_elementwise(
        "mov.u64 $0, %globaltimer;", constraints="=l", args=[], dtype=tl.int64, is_pure=False, pack=1
    )
    tl.store(dest, ticks)
