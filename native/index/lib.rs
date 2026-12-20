//! Immutable prefix trie over interned operation IDs. The caller owns all storage
//! passed through the ABI. Only match positions are returned, never executable code.
use std::collections::HashMap;
use std::slice;

const DEPTH: usize = 32;
const NONE: usize = usize::MAX;

#[derive(Default)]
struct Node {
    edges: HashMap<u32, usize>,
    pattern: Option<u32>,
}

pub struct Trie(Vec<Node>);

impl Trie {
    fn new() -> Self {
        Self(vec![Node::default()])
    }

    fn insert(&mut self, path: &[u32], id: u32) -> Option<()> {
        if path.is_empty() || path.len() > DEPTH {
            return None;
        }
        let mut node = 0;
        for key in path {
            if let Some(next) = self.0[node].edges.get(key) {
                node = *next;
            } else {
                let next = self.0.len();
                self.0.push(Node::default());
                self.0[node].edges.insert(*key, next);
                node = next;
            }
        }
        if self.0[node].pattern.replace(id).is_some() {
            return None;
        }
        Some(())
    }

    fn decode(words: &[u32]) -> Option<Self> {
        let mut trie = Self::new();
        let mut rest = words;
        let mut sequence = 0;
        while let Some((&len, tail)) = rest.split_first() {
            let split = len as usize;
            trie.insert(tail.get(..split)?, sequence)?;
            rest = tail.get(split..)?;
            sequence = sequence.checked_add(1)?;
        }
        Some(trie)
    }

    fn scan(&self, input: &[u32], starts: usize, out: &mut [Hit]) -> usize {
        let mut count = 0;
        for i in 0..starts {
            let mut node = 0;
            for key in input[i..].iter().take(DEPTH) {
                let Some(next) = self.0[node].edges.get(key) else {
                    break;
                };
                node = *next;
                if let Some(pattern) = self.0[node].pattern {
                    let Some(hit) = out.get_mut(count) else {
                        return NONE;
                    };
                    *hit = Hit {
                        start: i as u32,
                        pattern,
                    };
                    count += 1;
                }
            }
        }
        count
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
#[repr(C)]
pub struct Hit {
    start: u32,
    pattern: u32,
}

/// # Safety
/// `words` must point to len readable aligned u32 words. Returns an owned trie
/// or null on invalid encoding. Each path is length-prefixed.
#[no_mangle]
pub unsafe extern "C" fn vs_trie_new(words: *const u32, len: usize) -> *mut Trie {
    if words.is_null() || len > isize::MAX as usize / 4 {
        return std::ptr::null_mut();
    }
    let words = unsafe { slice::from_raw_parts(words, len) };
    Trie::decode(words).map_or(std::ptr::null_mut(), |t| Box::into_raw(Box::new(t)))
}

/// # Safety
/// The handle must be live. Input and output must be aligned, disjoint and
/// valid for their respective lengths. The trie may be queried concurrently.
#[no_mangle]
pub unsafe extern "C" fn vs_trie_scan(
    trie: *const Trie,
    input: *const u32,
    len: usize,
    starts: usize,
    out: *mut Hit,
    capacity: usize,
) -> usize {
    if trie.is_null()
        || input.is_null()
        || out.is_null()
        || starts > len
        || len > u32::MAX as usize
        || len > isize::MAX as usize / 4
        || capacity > isize::MAX as usize / std::mem::size_of::<Hit>()
    {
        return NONE;
    }
    unsafe {
        (*trie).scan(
            slice::from_raw_parts(input, len),
            starts,
            slice::from_raw_parts_mut(out, capacity),
        )
    }
}

/// # Safety
/// Called once after outstanding readers have finished, with a live handle.
#[no_mangle]
pub unsafe extern "C" fn vs_trie_release(trie: *mut Trie) {
    if !trie.is_null() {
        unsafe {
            drop(Box::from_raw(trie));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn malformed_and_duplicate() {
        assert!(Trie::decode(&[0]).is_none());
        assert!(Trie::decode(&[2, 3]).is_none());
        assert!(Trie::decode(&[1, 2, 1, 2]).is_none());
        assert!(Trie::decode(&[33; 34]).is_none());
    }

    #[test]
    fn overlapping_prefixes_match_reference() {
        let mut trie = Trie::new();
        let patterns = [vec![1], vec![1, 2], vec![2, 1], vec![1, 2, 1]];
        for (i, p) in patterns.iter().enumerate() {
            trie.insert(p, i as u32).unwrap();
        }
        let mut hits = [Hit::default(); 64];
        for bits in 0..1024 {
            let sequence: Vec<u32> = (0..10).map(|i| 1 + ((bits >> i) & 1u32)).collect();
            let mut expected = Vec::new();
            for i in 0..sequence.len() {
                for (j, p) in patterns.iter().enumerate() {
                    if sequence[i..].starts_with(p) {
                        expected.push(Hit {
                            start: i as u32,
                            pattern: j as u32,
                        });
                    }
                }
            }
            let n = trie.scan(&sequence, sequence.len(), &mut hits);
            assert_eq!(expected, &hits[..n]);
        }
    }
}
