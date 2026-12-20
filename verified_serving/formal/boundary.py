"""Generate numeric precondition checks from a bound contract, never from user code."""

from ..runtime.contract import Contract


def emit(spec: Contract):
    # A content ID and checked nonnegative integer literals are the only
    # interpolations. No model text or provider names enter the verifier.
    return f"""#![targets("x86_64-linux")]

// Step boundary {spec.id}
// The accelerator owes the actual token and state semantics.

#[total]
pub fn token(value: u64) -> bool
    ensures {{ (result ≡ true) → (value < {spec.vocabulary}) }}
    ensures {{ (value < {spec.vocabulary}) → (result ≡ true) }}
{{
    value < {spec.vocabulary}
}}

#[total]
pub fn batch(rows: u64) -> bool
    ensures {{ (result ≡ true) → (0 < rows) × (rows ≤ {spec.capacity}) }}
    ensures {{ (0 < rows) → (rows ≤ {spec.capacity}) → (result ≡ true) }}
{{
    rows > 0 && rows <= {spec.capacity}
}}

#[total]
pub fn request(prompt: u64, limit: u64) -> bool
    ensures {{ (result ≡ true) → (0 < prompt) × (0 < limit) × (prompt + limit ≤ {spec.context}) }}
    ensures {{ (0 < prompt) → (0 < limit) → (prompt + limit ≤ {spec.context}) → (result ≡ true) }}
{{
    if prompt == 0 || limit == 0 || prompt > {spec.context} {{
        return false;
    }}
    limit <= {spec.context} - prompt
}}

#[total]
pub fn transfer(bytes: u64) -> bool
    ensures {{ (result ≡ true) → (0 < bytes) × (bytes ≤ {spec.max_transfer_bytes}) }}
    ensures {{ (0 < bytes) → (bytes ≤ {spec.max_transfer_bytes}) → (result ≡ true) }}
{{
    bytes > 0 && bytes <= {spec.max_transfer_bytes}
}}
"""
