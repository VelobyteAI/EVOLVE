home="$OUT/once_home"
rm -rf "$OUT/once" "$home"
mkdir -p "$OUT/once"
"$EVOLVE" keep "$OUT/once_proofs" > /dev/null 2>&1
part() {
  mkdir -p "$OUT/once/$1/specs" "$OUT/once/$1/src" "$OUT/once/$1/proofs"
  printf '(package %s\n  (use %s)\n  (mean %s () (fn Bytes Bytes))\n  (impl %s_run ((x Bytes)) () (%s x) Bytes total))\n' "$1" "$2" "$3" "$3" "$3" > "$OUT/once/$1/package.evolve"
  printf 'from Rattle.%s.specs use %s\nfrom RattleGenerated.Prelude use List, ℕ\n\nabbrev pub %s : List ℕ → List ℕ\n%s x = %s\n' "$4" "$5" "$3" "$3" "$6" > "$OUT/once/$1/specs/Lib.antt"
  printf '#![targets("x86_64-linux")]\n\n#[total]\npub fn %s_run(x: &Vec<u8>) -> Vec<u8>\n    ensures { result ≡ specs.%s x.now }\n{\n    %s\n}\n' "$3" "$3" "$7" > "$OUT/once/$1/src/lib.rt"
  printf 'from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\n\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n' > "$OUT/once/$1/proofs/Lib.antt"
}
part trial_inner text lower text fold 'fold x' 'text::fold_loop(x)'
part trial_outer 'text trial_inner' lower_again trial_inner lower 'lower (lower x)' 'trial_inner::lower_run(&trial_inner::lower_run(x))'
export EVOLVE_LIBRARY="$OUT/once" EVOLVE_HOME="$home"
"$EVOLVE" kept "$OUT/once_proofs" > /dev/null
proves() {
  printf '%s\n' "$1"
  "$EVOLVE" admit trial_inner trial_outer > "$OUT/once_said" 2>&1 || tail -n 20 "$OUT/once_said"
  sed -n 's/^(proves /  (proves /p' "$OUT/once_said" | LC_ALL=C sort
}
proves 'new'
proves 'nothing changed'
part trial_inner text lower text fold 'fold x' 'let lowered = text::fold_loop(x);
    lowered'
proves 'another body'
part trial_inner text lower text fold 'fold x' 'text::fold_loop(x)'
proves 'the first body again'
part trial_inner text lower text twice 'twice x' 'text::twice_copy(x)'
proves 'another statement'
"$EVOLVE" keep "$OUT/once_new" --beyond "$OUT/once_proofs" | sed 's/[0-9][0-9]*/N/'
tar -xOf "$OUT/once_new" small.tar.zst | tar --zstd -tf - | grep '^stamps/' | LC_ALL=C sort
"$EVOLVE" keep "$OUT/once_none" --beyond "$OUT/once_new" 2>&1 | grep -c '^(kept ' || true
rm -rf "$OUT/once_new" "$OUT/once_none"
rm -rf "$OUT/once" "$OUT/once_proofs" "$OUT/once_said" "$home"
