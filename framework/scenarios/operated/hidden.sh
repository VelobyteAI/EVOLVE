home="${EVOLVE_HOME:-$(dirname "$EVOLVE")/.evolve}"
mine="$OUT/hidden/labels"
rm -rf "$OUT/hidden"
mkdir -p "$mine/specs" "$mine/src" "$mine/proofs"
cat > "$mine/package.evolve" << 'EOF'
(package labels
  (use)
  (mean Label () Type)
  (mean wide () (fn Label Nat))
  (mean widest () (fn Label Nat))
  (know widest_wide ((label Label)) () ((same (widest label) (wide label))))
  (impl wide_read ((label Label)) () (wide label) Nat total)
  (impl widest_read ((label Label)) () (widest label) Nat total)
  (recast widest_read_wide widest_read () (widest_wide wide_read)
    ((rewrite (yield) labels.widest_wide 0 forth))))
EOF
cat > "$mine/specs/Lib.antt" << 'EOF'
pub from Rattle.labels.types use Label
from RattleGenerated.Prelude use ℕ, ◌≡◌, refl

abbrev pub wide : Label → ℕ
wide label = label.count

abbrev pub widest : Label → ℕ
widest label = label.count

pub widest_wide : (label : Label) → widest label ≡ wide label
widest_wide label = refl
EOF
sed 's/^@/#/' > "$mine/src/lib.rt" << 'EOF'
@![targets("x86_64-linux")]

@[derive(Drop)]
pub struct Label {
    pub text: String,
    pub count: u64,
}

@[total]
pub fn wide_read(label: &Label) -> u64
    ensures { result ≡ specs.wide label.now }
{
    label.count
}

@[total]
pub fn widest_read(label: &Label) -> u64
    ensures { result ≡ specs.widest label.now }
{
    label.count
}
EOF
printf 'from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\n\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n' > "$mine/proofs/Lib.antt"
export EVOLVE_LIBRARY="$OUT/hidden"
"$EVOLVE" admit labels 2>&1 | tail -n 12
before="$(stat -c %Y "$home/stamps/labels_bound")"
"$EVOLVE" admit labels > /dev/null
[ "$(stat -c %Y "$home/stamps/labels_bound")" = "$before" ] && printf 'proved once\n'
rm -f "$OUT/hidden_proofs"
"$EVOLVE" keep "$OUT/hidden_proofs" > /dev/null
home="$OUT/hidden_home"
export EVOLVE_HOME="$home"
"$EVOLVE" kept "$OUT/hidden_proofs" > /dev/null
before="$(stat -c %Y "$home/stamps/labels_bound")"
"$EVOLVE" admit labels > /dev/null
[ "$(stat -c %Y "$home/stamps/labels_bound")" = "$before" ] && printf 'taken along\n'
rm -rf "$OUT/hidden" "$OUT/hidden_home" "$OUT/hidden_proofs"
