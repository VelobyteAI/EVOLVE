//! Common Rust-dialect matcher for comparing rustc with a Rattle build.
//! Little-endian frames carry word counts and words. The first frame is a
//! sequence of length-prefixed paths. Later frames start with a scan bound.

use std::collections::HashMap;
use std::io::{self, Read, Write};

const NO_LABEL: u32 = u32::MAX;
const DEPTH: usize = 32;
const MAX_WORDS: usize = 4_000_000;

struct Table {
    edges: HashMap<u64, usize>,
    labels: Vec<u32>,
}

fn edge(node: usize, op: u32) -> u64 {
    ((node as u64) << 32) | op as u64
}

fn build(words: &[u32]) -> Option<Table> {
    let mut table = Table {
        edges: HashMap::new(),
        labels: vec![NO_LABEL],
    };
    let mut index = 0;
    let mut label = 0;
    while index < words.len() {
        let len = words[index] as usize;
        index += 1;
        if len == 0 || len > DEPTH || index + len > words.len() {
            return None;
        }
        let mut node = 0;
        for &op in &words[index..index + len] {
            let key = edge(node, op);
            if let Some(&target) = table.edges.get(&key) {
                node = target;
            } else {
                node = table.labels.len();
                table.labels.push(NO_LABEL);
                table.edges.insert(key, node);
            }
        }
        if table.labels[node] != NO_LABEL {
            return None;
        }
        table.labels[node] = label;
        index += len;
        label += 1;
    }
    Some(table)
}

fn scan(table: &Table, bound: usize, program: &[u32]) -> Option<Vec<u32>> {
    if program.len() > 16384 || bound > program.len() {
        return None;
    }
    let mut found = Vec::new();
    for offset in 0..bound {
        let mut node = 0;
        for &op in program[offset..].iter().take(DEPTH) {
            let Some(&target) = table.edges.get(&edge(node, op)) else {
                break;
            };
            node = target;
            let label = table.labels[node];
            if label != NO_LABEL {
                found.push(offset as u32);
                found.push(label);
            }
        }
    }
    Some(found)
}

fn receive() -> Option<Vec<u32>> {
    let mut input = io::stdin().lock();
    let mut header = [0u8; 4];
    input.read_exact(&mut header).ok()?;
    let count = u32::from_le_bytes(header) as usize;
    if count > MAX_WORDS {
        return None;
    }
    let mut bytes = vec![0u8; count * 4];
    input.read_exact(&mut bytes).ok()?;
    let mut words = Vec::with_capacity(count);
    for i in 0..count {
        let j = 4 * i;
        words.push(u32::from_le_bytes([
            bytes[j],
            bytes[j + 1],
            bytes[j + 2],
            bytes[j + 3],
        ]));
    }
    Some(words)
}

fn send(words: &[u32]) -> Option<()> {
    let mut bytes = Vec::with_capacity(words.len() * 4 + 4);
    bytes.extend_from_slice(&(words.len() as u32).to_le_bytes());
    for &word in words {
        bytes.extend_from_slice(&word.to_le_bytes());
    }
    io::stdout().write_all(&bytes).ok()?;
    io::stdout().flush().ok()
}

fn run() -> Option<()> {
    let paths = receive()?;
    let table = build(&paths)?;
    send(&[])?;
    loop {
        let query = receive()?;
        if query.is_empty() {
            return Some(());
        }
        let hits = scan(&table, query[0] as usize, &query[1..])?;
        send(&hits)?;
    }
}

fn main() {
    if run().is_none() {
        std::process::exit(2);
    }
}
