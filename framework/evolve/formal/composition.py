from ..library.data import digest, require

LINK = """#[total]
fn commit<S, B, T, V, E, F, G>(input: S, left: u64, produce: F, consume: G) -> (T, V, E, u64)
where
    F: FnOnce(S, u64) -> B,
    G: FnOnce(B) -> (T, V, E, u64),
    requires { 0 < left }
    requires { F-FnOnce.pre produce (input, left) }
    requires { (mid : B) → F-FnOnce.post produce (input, left) mid → G-FnOnce.pre consume mid }
    requires {
        (mid : B) → (out : T × V × E × \u2115) →
        F-FnOnce.post produce (input, left) mid → G-FnOnce.post consume mid out →
        out.3 < left
    }
    ensures { result.3 < left }
    ensures {
        (mid : B) × F-FnOnce.post produce (input, left) mid × G-FnOnce.post consume mid result
    }
{
    consume(produce(input, left))
}
"""

DRIVER = """#[total]
fn main() -> u8
    ensures { result ≡ 0 }
{
    let produce = |n: u64, budget: u64| -> (u8,u64,u64)
        requires { 0 < budget }
        requires { n ≡ COUNT }
        ensures { result.0 ≡ 0 }
        ensures { result.1 + 1 ≡ budget }
        ensures { result.2 ≡ n }
    { (admitted(),budget-1,n) };
    let consume = |r: (u8,u64,u64)| -> (u64,u8,bool,u64)
        requires { r.0 ≡ 0 }
        requires { r.2 ≡ COUNT }
        ensures { result.0 ≡ r.2 }
        ensures { result.1 ≡ r.0 }
        ensures { result.2 ≡ true }
        ensures { result.3 ≡ r.1 }
    { (r.2,r.0,true,r.1) };
    let (count, status, sealed, remaining) = commit(COUNTu64,1u64,produce,consume);
    if count == COUNT && sealed && remaining == 0 { status } else { 1 }
}
"""


def law():
    return digest((LINK + DRIVER).encode())


def finish(code, calls):
    require(calls, "Empty composition")
    body = "\n    ".join([*calls, "0"])
    code.extend(
        [
            LINK,
            "#[total]\nfn admitted() -> u8\n    ensures { result ≡ 0 }\n{\n    " + body + "\n}\n",
            DRIVER.replace("COUNT", str(len(calls))),
        ]
    )
    text = "\n\n".join(code)
    require(len(text.encode()) <= 256 * 1024, "Native obligation budget exceeded")
    return text
