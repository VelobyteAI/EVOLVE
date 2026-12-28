rm -rf "$OUT/steady" "$OUT/steady_home" "$OUT/steady_tools"
mkdir -p "$OUT/steady" "$OUT/steady_tools"
"$EVOLVE" keep "$OUT/steady_proofs" > /dev/null 2>&1
level() {
  local name="trial_level_$1" below="$2" call="$3" says="$4" uses="$5" root="$OUT/steady/trial_level_$1"
  mkdir -p "$root/specs" "$root/src" "$root/proofs"
  printf '(package %s\n  (use %s)\n  (mean level_%s () (fn Bytes Bytes))\n  (impl level_%s_run ((x Bytes)) () (level_%s x) Bytes total))\n' "$name" "$uses" "$1" "$1" "$1" > "$root/package.evolve"
  printf 'from Rattle.%s.specs use %s\nfrom RattleGenerated.Prelude use List, ℕ\n\nabbrev pub level_%s : List ℕ → List ℕ\nlevel_%s x = %s x\n' "$below" "$says" "$1" "$1" "$says" > "$root/specs/Lib.antt"
  printf '#![targets("x86_64-linux")]\n\n#[total]\npub fn level_%s_run(x: &Vec<u8>) -> Vec<u8>\n    ensures { result ≡ specs.level_%s x.now }\n{\n    %s::%s(x)\n}\n' "$1" "$1" "$below" "$call" > "$root/src/lib.rt"
  printf 'from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\n\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n' > "$root/proofs/Lib.antt"
}
level a text fold_loop fold text
under=a
for here in b c d e f g h; do
  level "$here" "trial_level_$under" "level_${under}_run" "level_$under" "text trial_level_$under"
  under="$here"
done
for tool in sha256sum sed grep find sort xargs cut cat jq tar cp rm mkdir; do
  printf '#!/bin/sh\nprintf "%%s\\n" %s >> "$STEADY_COUNT"\nexec %s "$@"\n' "$tool" "$(command -v "$tool")" > "$OUT/steady_tools/$tool"
  chmod +x "$OUT/steady_tools/$tool"
done
export EVOLVE_LIBRARY="$OUT/steady" EVOLVE_HOME="$OUT/steady_home" STEADY_COUNT="$OUT/steady_count"
"$EVOLVE" kept "$OUT/steady_proofs" > /dev/null
started() {
  : > "$STEADY_COUNT"
  PATH="$OUT/steady_tools:$PATH" "$EVOLVE" admit "$1" > "$OUT/steady_said" 2>&1 || tail -n 5 "$OUT/steady_said" >&2
  wc -l < "$STEADY_COUNT"
}
for name in trial_level_b trial_level_h trial_level_b trial_level_h; do
  "$EVOLVE" admit "$name" 2> /dev/null | tail -n 1
done
compare() {
  local short long
  short="$(started trial_level_b)"
  long="$(started trial_level_h)"
  if [ "$short" -gt 0 ] && [ "$long" -eq "$short" ]; then
    printf '%s starts as many programs on eight levels as on two\n' "$1"
  else
    printf '%s starts %s programs on two levels and %s on eight\n' "$1" "$short" "$long"
  fi
}
compare 'a package with nothing to do'
sed -i 's/^    text::fold_loop(x)$/    let folded = text::fold_loop(x);\n    folded/' "$OUT/steady/trial_level_a/src/lib.rt"
"$EVOLVE" admit trial_level_a 2>&1 | grep -E '^\((proves|verified) ' | sed 's/^/  /'
compare 'a package above a new body'
rm -rf "$OUT/steady" "$OUT/steady_home" "$OUT/steady_tools" "$OUT/steady_proofs" "$OUT/steady_count" "$OUT/steady_said"
