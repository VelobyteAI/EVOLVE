at="$OUT/told"
mkdir -p "$at/now"
cp -r library/text "$at/now/words"
sed -i 's/^(package text$/(package words/' "$at/now/words/package.evolve"
write() {
  mkdir -p "$at/now/$1"
  printf '(package %s (use words) %s)\n' "$1" "$2" > "$at/now/$1/package.evolve"
}
write first '(know pads ((x Bytes) (y Bytes)) ((same (words.fold x) x) (same (words.clean y) y)) ((same (words.join x y) (words.join y x))))'
write renamed '(know fills ((b Bytes) (a Bytes)) ((same (words.clean a) a) (same (words.fold b) b)) ((same (words.join b a) (words.join a b))))'
write turned '(know pads ((x Bytes) (y Bytes)) ((same (words.fold y) y) (same (words.clean x) x)) ((same (words.join x y) (words.join y x))))'
write weaker '(know pads ((x Bytes) (y Bytes)) ((same (words.fold x) x)) ((same (words.join x y) (words.join y x))))'
write larger_yet '(mean More () Type) (know pads ((x Bytes) (y Bytes)) ((same (words.fold x) x) (same (words.clean y) y)) ((same (words.join x y) (words.join y x))))'
mkdir -p "$at/now/below/specs"
printf '(package below (use words) (mean turned () (fn Bytes Bytes)))\n' > "$at/now/below/package.evolve"
printf 'from RattleGenerated.Prelude use List, ℕ\nfrom Rattle.words.specs.Extra use\n  twist\n\nabbrev pub turned : List ℕ → List ℕ\nturned x = twist x\n' > "$at/now/below/specs/Lib.antt"
printf 'from RattleGenerated.Prelude use List, ℕ, ◌++◌\n\nabbrev pub twist : List ℕ → List ℕ\ntwist x = x\n' > "$at/now/words/specs/Extra.antt"
mkdir -p "$at/now/on_below"
printf '(package on_below (use below) (know keeps ((x Bytes)) () ((same (below.turned x) x))))\n' > "$at/now/on_below/package.evolve"
cp -r "$at/now" "$at/proved"
printf '\n' >> "$at/proved/words/proofs/Lib.antt"
cp -r "$at/now" "$at/changed"
sed -i 's/^twist x = x$/twist x = x ++ x/' "$at/changed/words/specs/Extra.antt"
ask() { "$EVOLVE" -L "$at/$1" statements "$2" 2>&1; }
ask now first > "$at/said"
sed -E 's/^[0-9a-f]{64} /IDENTITY /' "$at/said"
wanted="$(sed -n 2p "$at/said" | cut -d' ' -f1)"
compared() {
  local got
  got="$(ask "$1" "$2")"
  [ "$(sed -n 2p <<< "$got" | cut -d' ' -f1)" = "$wanted" ] && printf '%s, %s: the same, %s\n' "$1" "$2" "$(tail -n 1 <<< "$got")" \
    || printf '%s, %s: another, %s\n' "$1" "$2" "$(tail -n 1 <<< "$got")"
}
compared now renamed
compared now turned
compared now weaker
compared now larger_yet
compared proved first
compared changed first
wanted="$(ask now on_below | sed -n 2p | cut -d' ' -f1)"
compared proved on_below
compared changed on_below
rm -r "$at"
