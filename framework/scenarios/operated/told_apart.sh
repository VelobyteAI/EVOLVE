at="$OUT/told"
mkdir -p "$at/now" "$at/later"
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
cp -r "$at/now/." "$at/later"
sed -i 's/^  (mean fold /  (mean added () (fn Bytes Bytes))\n&/' "$at/later/words/package.evolve"
printf '\nabbrev pub added : List ℕ → List ℕ\nadded x = x\n' >> "$at/later/words/specs/Lib.antt"
cp -r "$at/now" "$at/changed"
sed -i 's/^join x y = x ++ y$/join x y = y ++ x/' "$at/changed/words/specs/Lib.antt"
ask() { "$EVOLVE" -L "$at/$1" statements "$2" 2>&1; }
ask now first | tee "$at/said"
wanted="$(head -n 1 "$at/said" | cut -d' ' -f1)"
compared() {
  local got
  got="$(ask "$1" "$2")"
  [ "$(head -n 1 <<< "$got" | cut -d' ' -f1)" = "$wanted" ] && printf '%s, %s: the same, %s\n' "$1" "$2" "$(tail -n 1 <<< "$got")" \
    || printf '%s, %s: another, %s\n' "$1" "$2" "$(tail -n 1 <<< "$got")"
}
compared now renamed
compared now turned
compared now weaker
compared now larger_yet
compared later first
compared changed first
rm -r "$at"
