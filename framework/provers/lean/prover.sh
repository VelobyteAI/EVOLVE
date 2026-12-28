#!/usr/bin/env bash

package_file='(package\.evolve|Lib\.lean)'
prover_builds=""
prover_unpacks=1
prover_is_shared=1
lean_version=4.37.1
lean_archive_sha=dd354d8f12414de3ca9c53290c70c38f4272bd6d6c9b659da24fd3438873bea1
export EVOLVE_LEAN_DIR="${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}"
prover_settings=(EVOLVE_LEAN_DIR)
prover_packages=()
lean_ready=""
lake_path=""
lake_word=""
lean_base=""
declare -gA lean_stamps=()
lake_place="$([ -z "$host" ] || host_says lake)"
[ -z "$lake_place" ] || lake_place="$host/$lake_place"
prover_reads_beside="$lake_place"

proved_here() {
  grep -lxF '  (in lean)' -- "$@" || true
}

proofs_of() {
  printf '%s\n' "$1"
}

lean_wanted() {
  if [ -n "$lake_place" ]; then sed 's/.*:v\{0,1\}//' "$lake_place/lean-toolchain"; else printf '%s\n' "$lean_version"; fi
}

prover_fetch() {
  local dest="$1" scratch version sum="$lean_archive_sha" from="${EVOLVE_LEAN_ARCHIVE:-}"
  local -a modules=()
  [ ! -e "$dest" ] || fail "$dest already exists"
  version="$(lean_wanted)"
  [[ "$version" =~ ^4\.[0-9]+\.[0-9]+(-rc[0-9]+)?$ ]] || fail "not a release of Lean 4: $version"
  [ "$version" = "$lean_version" ] || sum="$(curl -fsSL --proto =https --retry 5 "https://api.github.com/repos/leanprover/lean4/releases/tags/v$version" \
    | jq -er --arg name "lean-$version-linux.tar.zst" '.assets[] | select(.name == $name) | .digest | ltrimstr("sha256:")')" || fail "there is no Lean $version to fetch"
  mkdir -p "$(dirname "$dest")"
  scratch="$(mktemp -d "$(dirname "$dest")/evolve-lean.XXXXXX")"
  from="${from:-https://github.com/leanprover/lean4/releases/download/v$version/lean-$version-linux.tar.zst}"
  if [ -f "$from" ]; then
    ln -s "$(realpath "$from")" "$scratch/archive"
  else
    curl -fsSL --proto =https --retry 5 -o "$scratch/archive" "$from" || { rm -rf "$scratch"; fail "Lean could not be fetched from $from"; }
  fi
  printf '%s  %s\n' "$sum" "$scratch/archive" | sha256sum -c --quiet || { rm -rf "$scratch"; fail "what arrived is not Lean $version"; }
  mkdir "$scratch/lean"
  tar --zstd --no-same-owner --strip-components=1 -xf "$scratch/archive" -C "$scratch/lean"
  printf '%s\n' "$sum" > "$scratch/lean/evolve.pin"
  mv "$scratch/lean" "$dest"
  rm -rf "$scratch"
  [ -n "$lake_place" ] || return 0
  mapfile -t modules < <(cat "$repository/$shelf"/*/Lib.lean 2> /dev/null | sed -nE 's/^(public )?import ([A-Za-z0-9_.]+)$/\2/p' | grep -v '^Evolve\.' | LC_ALL=C sort -u)
  (
    cd "$lake_place"
    export PATH="$dest/bin:$PATH"
    ! grep -q '"name": *"mathlib"' lake-manifest.json || lake exe cache get
    mapfile -t -O "${#modules[@]}" modules < <(host_says base)
    [ "${#modules[@]}" -eq 0 ] || lake build "${modules[@]/#/+}"
  ) >&2 || fail "what $lake_place depends on could not be built"
  lake_paths "$dest/bin/lake" > "$dest/evolve.paths"
}

lake_paths() {
  local one here paths
  here="$(cd "$lake_place" && pwd -P)"
  lean_identity
  paths="$(cd "$lake_place" && PATH="$(dirname "$1"):$PATH" "$1" env printenv LEAN_SYSROOT LEAN_PATH)" || fail "lake env does not work in $lake_place, so build that project first"
  printf '%s\n' "${paths%%$'\n'*}"
  while IFS= read -r one; do
    [ ! -d "$one" ] || [[ "$one" == "$here/.lake/build/"* ]] || (cd "$one" && pwd -P)
  done < <(tr ':' '\n' <<< "${paths#*$'\n'}")
}

open_lean() {
  local here
  local -a paths=()
  [ -z "$lean_ready" ] || return 0
  if [ -n "$lake_place" ]; then
    [ -f "$lake_place/lean-toolchain" ] && [ -f "$lake_place/lake-manifest.json" ] || fail "$lake_place has no lean-toolchain and lake-manifest.json"
    here="$EVOLVE_LEAN_DIR/evolve.paths"
    if [ -f "$here" ] && [ "$(head -n 2 "$here")" = "$(lean_identity)" ]; then
      mapfile -t paths < "$here"
    else
      command -v lake > /dev/null || fail "no lake on the path, and no Lean for this project at $EVOLVE_LEAN_DIR; run: evolve toolchain $EVOLVE_LEAN_DIR"
      mapfile -t paths < <(lake_paths "$(command -v lake)")
      [ "${#paths[@]}" -gt 2 ] || exit 1
    fi
    EVOLVE_LEAN_DIR="${paths[2]}"
    [[ "$("$EVOLVE_LEAN_DIR/bin/lean" --version)" == *"version $(lean_wanted),"* ]] || fail "the Lean at $EVOLVE_LEAN_DIR is not the one that $lake_place/lean-toolchain names"
    lake_path="$(printf ':%s' "${paths[@]:3}")"
    lake_word=--lake
    open_base
  else
    [ "$(cat "$EVOLVE_LEAN_DIR/evolve.pin" 2> /dev/null || true)" = "$lean_archive_sha" ] \
      || fail "no Lean $lean_version at $EVOLVE_LEAN_DIR; set EVOLVE_LEAN_DIR or run: evolve toolchain $EVOLVE_LEAN_DIR"
  fi
  lean_ready=1
}

open_base() {
  local built one place
  local -a modules=() closure=()
  mapfile -t modules < <(host_says base)
  [ "${#modules[@]}" -gt 0 ] || return 0
  built="$(cd "$lake_place/.lake/build/lib/lean" 2> /dev/null && pwd -P)" || fail "$lake_place is not built, so its modules cannot be a base"
  mapfile -t closure < <(LEAN_PATH="$built$lake_path" "$EVOLVE_LEAN_DIR/bin/lean" --run "$root/framework/provers/lean/Closure.lean" "$built" "${modules[@]}" | LC_ALL=C sort)
  [ "${#closure[@]}" -gt 0 ] || fail "the base of this project cannot be read"
  lean_base="$({ lean_identity; cat "$root"/framework/provers/lean/{Closure,Report}.lean | sha256sum; for one in "${closure[@]}"; do sha256sum "$built/${one//.//}".olean* | sed "s|$built/||"; done; } | sha256sum | cut -d' ' -f1)"
  place="$home/lean_base/$lean_base"
  if [ ! -f "$place/checked" ]; then
    rm -rf "$home/lean_base"
    mkdir -p "$place/below"
    for one in "${closure[@]}"; do
      mkdir -p "$(dirname "$place/below/${one//.//}")"
      cp "$built/${one//.//}".olean* "$(dirname "$place/below/${one//.//}")/"
    done
    printf '(checks the base of this project once: %s modules)\n' "${#closure[@]}" >&2
    confined "$place" "" "$place/below" "$EVOLVE_LEAN_DIR/bin/lean" --run "$root/framework/provers/lean/Report.lean" --recheck "${modules[@]}" > "$place/report" \
      && [ "$(tail -n 1 "$place/report" | jq -r .rechecked_by_the_kernel)" = true ] || fail "Lean's kernel does not accept the base of this project: $(tail -n 1 "$place/report" | jq -c .refused)"
    mv "$place/report" "$place/checked"
  fi
  lake_path=":$place/below$lake_path"
}

lean_identity() {
  if [ -n "$lake_place" ]; then
    (cd "$lake_place" && sha256sum lean-toolchain lake-manifest.json)
  else
    printf '%s\n' "$lean_archive_sha"
  fi
}

confined() {
  local stage="$1" writes="$2" path="$3$lake_path"
  local -a also=()
  shift 3
  [ -z "$lake_place" ] || also=(--ro-bind "$lake_place" "$lake_place")
  [ -z "$lean_base" ] || also+=(--ro-bind "$home/lean_base/$lean_base" "$home/lean_base/$lean_base")
  if bwrap --unshare-all --ro-bind / / true 2> /dev/null; then
    bwrap --unshare-all --die-with-parent --new-session --clearenv --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
      --symlink usr/lib64 /lib64 --ro-bind-try /etc/ld.so.cache /etc/ld.so.cache --dev /dev --proc /proc --tmpfs /tmp \
      --ro-bind "$EVOLVE_LEAN_DIR" "$EVOLVE_LEAN_DIR" --ro-bind "$root/framework/provers/lean" "$root/framework/provers/lean" \
      "${also[@]}" --ro-bind "$stage" "$stage" ${writes:+--bind "$writes" "$writes"} --chdir "$stage" --setenv LEAN_PATH "$path" --setenv LEAN_ABORT_ON_PANIC 1 "$@" < /dev/null
  elif [ -n "${EVOLVE_TRUST_LEAN:-}" ]; then
    (cd "$stage" && LEAN_PATH="$path" LEAN_ABORT_ON_PANIC=1 "$@" < /dev/null)
  else
    fail "a Lean file can run programs while it is checked, so it is checked in isolation, and that cannot be had here. Install bubblewrap, or see docs/lean.md. If you trust every Lean file here, set EVOLVE_TRUST_LEAN=1"
  fi
}

compiled_at() {
  if [ -f "$home/lean/$1/written/$1.olean" ]; then printf '%s\n' "$home/lean/$1/written/$1.olean"; else printf '%s\n' "$work/$toolchain_out/$1/$1.olean"; fi
}

compile_lean() {
  local name="$1" stage="$home/lean/$1" used
  shift
  rm -rf "$stage"
  mkdir -p "$stage/source/Evolve" "$stage/below/Evolve" "$stage/written"
  cp -L "$(package_dir "$name")/Lib.lean" "$stage/source/Evolve/$name.lean" 2> /dev/null || fail "the package $name has no Lib.lean"
  for used in "$@"; do cp -L "$(compiled_at "$used")" "$stage/below/Evolve/$used.olean"; done
  confined "$stage" "$stage/written" "$stage/below" \
    "$EVOLVE_LEAN_DIR/bin/lean" -R source -o "written/$name.olean" "source/Evolve/$name.lean" >&2 || fail "Lean refused package $name (status $?)"
  [ -f "$stage/written/$name.olean" ] && [ ! -L "$stage/written/$name.olean" ] || fail "Lean refused package $name: it left no compiled file"
  confined "$stage" "" "" "$EVOLVE_LEAN_DIR/bin/lean" --run "$root/framework/provers/lean/Export.lean" "written/$name.olean" \
    | head -c 268435456 > "$home/lean_judged/$name.text" || fail "Lean refused package $name: it cannot be written out"
}

judge_lean() {
  confined "$home/lean_judged" "" "" "$EVOLVE_LEAN_DIR/bin/lean" --run "$root/framework/provers/lean/Judge.lean" $lake_word
}

lean_stamp() {
  local used
  {
    lean_identity
    printf '%s\n' "$lean_base"
    cat "$root"/framework/provers/lean/{Export,Judge}.lean | sha256sum
    (cd "$(package_dir "$1")" && sha256sum package.evolve Lib.lean)
    for used in "${@:2}"; do printf '%s\n' "${lean_stamps[$used]}"; done
  } | sha256sum | cut -d' ' -f1
}

in_order() {
  local name used
  local -A seen=()
  ordered=()
  for name in "$@"; do
    closure_of "$name"
    [ "${closure[-1]}" = "$name" ] || fail "what $name rests on is not known"
    for used in "${closure[@]}"; do
      [ -z "${seen[$used]:-}" ] || continue
      seen[$used]=1
      ordered+=("$used")
    done
  done
}

lean_attest() {
  local stamp="${lean_stamps[$1]:-}"
  [ -n "$stamp" ] && [ "$(cat "$home/stamps/$1" 2> /dev/null || true)" = "$stamp" ] \
    && [ "$(cat "$work/$toolchain_out/$1/$1.theorem" 2> /dev/null || true)" = "(verified $1)" ] \
    || fail "no proof of $1 is at hand, so nothing is claimed about it"
}

lean_packages() {
  local name out
  local -a ordered=() all=() below=()
  [ -z "$lake_place" ] || open_lean
  learn_closures "$@"
  in_order "$@"
  all=("${ordered[@]}")
  learn_closures "${all[@]}"
  rm -rf "$home/lean" "$home/lean_judged"
  mkdir -p "$home/lean" "$home/lean_judged" "$home/stamps"
  for name in "${all[@]}"; do
    [ -n "${proved[$name]:-}" ] || screen_package "$name"
    closure_of "$name"
    below=("${closure[@]:0:${#closure[@]}-1}")
    out="$work/$toolchain_out/$name"
    lean_stamps[$name]="$(lean_stamp "$name" "${below[@]}")" || fail "the package $name has no Lib.lean"
    if [ "$(cat "$home/stamps/$name" 2> /dev/null || true)" = "${lean_stamps[$name]}" ] && [ -f "$out/$name.theorem" ]; then
      cp -L "$out/$name.text" "$home/lean_judged/$name.text"
      printf '%s =\n' "$name" >> "$home/lean_judged/plan"
      continue
    fi
    open_lean
    rm -rf "$out" "$home/stamps/$name"
    compile_lean "$name" "${below[@]}"
    cp -L "$(package_dir "$name")/package.evolve" "$home/lean_judged/$name.evolve"
    printf '%s %s\n' "$name" "$name.evolve ${below[*]}" | sed 's/ $//' >> "$home/lean_judged/plan"
    fresh+=("$name")
  done
}

settle_packages() {
  local name out status=0
  local -a fresh=()
  lean_packages "$@"
  if [ "${#fresh[@]}" -gt 0 ]; then
    judge_lean > "$home/lean_said" || status=$?
    for name in "${fresh[@]}"; do
      grep -qxF "(verified $name)" "$home/lean_said" || fail "Lean refused package $name (status $status)"
      out="$work/$toolchain_out/$name"
      mkdir -p "$out"
      mv "$home/lean/$name/written/$name.olean" "$out/$name.olean"
      mv "$home/lean_judged/$name.text" "$out/$name.text"
      printf '(verified %s)\n' "$name" > "$out/$name.theorem"
      printf '%s\n' "${lean_stamps[$name]}" > "$home/stamps/$name"
    done
  fi
  for name in "$@"; do
    lean_attest "$name"
    proved[$name]=1
  done
}

prove_ahead() {
  settle_packages "$@"
}

judge_together() {
  :
}

verify_package() {
  [ -n "${proved[$1]:-}" ] || settle_packages "$1"
  lean_attest "$1"
}

declare_package() {
  local name="$1" dir
  local -a uses=() ordered=() fresh=()
  dir="$(package_dir "$name")"
  [ -f "$dir/Lib.lean" ] || fail "the package $name has no Lib.lean"
  open_lean
  mapfile -t uses < <(sed -nE 's/^(public )?import Evolve\.([a-z][a-z0-9_]*)$/\2/p' "$dir/Lib.lean")
  [ "${#uses[@]}" -eq 0 ] || settle_packages "${uses[@]}"
  lean_packages "${uses[@]}"
  in_order "${uses[@]}"
  compile_lean "$name" "${ordered[@]}"
  printf '%s %s\n' "$name" "- ${ordered[*]}" | sed 's/ $//' >> "$home/lean_judged/plan"
  judge_lean > "$home/lean_said" || fail "Lean refused package $name"
  cp "$home/lean_said" "$dir/package.evolve"
  printf '(wrote %s)\n' "$dir/package.evolve"
}

realize() {
  fail "a program is realized from packages that Rattle proves. Those that Lean proves hold definitions and facts"
}

rebuild() {
  realize
}
