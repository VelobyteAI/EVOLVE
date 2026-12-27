#!/usr/bin/env bash

package_file='(package\.evolve|Lib\.lean)'
prover_builds=""
prover_is_shared=""
lean_version=4.37.1
lean_archive_sha=dd354d8f12414de3ca9c53290c70c38f4272bd6d6c9b659da24fd3438873bea1
export EVOLVE_LEAN_DIR="${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}"
prover_settings=(EVOLVE_LEAN_DIR)
prover_packages=()
lean_ready=""
lake_path=""
lake_word=""
lean_base=""
lake_place="$([ -z "$host" ] || host_says lake)"
[ -z "$lake_place" ] || lake_place="$host/$lake_place"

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
  local dest="$1" scratch version sum="$lean_archive_sha"
  local -a modules=()
  [ ! -e "$dest" ] || fail "$dest already exists"
  version="$(lean_wanted)"
  [[ "$version" =~ ^4\.[0-9]+\.[0-9]+(-rc[0-9]+)?$ ]] || fail "not a release of Lean 4: $version"
  [ "$version" = "$lean_version" ] || sum="$(curl -fsSL --proto =https --retry 5 "https://api.github.com/repos/leanprover/lean4/releases/tags/v$version" \
    | jq -er --arg name "lean-$version-linux.tar.zst" '.assets[] | select(.name == $name) | .digest | ltrimstr("sha256:")')" || fail "there is no Lean $version to fetch"
  mkdir -p "$(dirname "$dest")"
  scratch="$(mktemp -d "$(dirname "$dest")/evolve-lean.XXXXXX")"
  curl -fsSL --proto =https --retry 5 -o "$scratch/archive" \
    "https://github.com/leanprover/lean4/releases/download/v$version/lean-$version-linux.tar.zst" || fail "Lean could not be fetched"
  printf '%s  %s\n' "$sum" "$scratch/archive" | sha256sum -c --quiet || fail "what arrived is not Lean $version"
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
  lean_base="$({ lean_identity; for one in "${closure[@]}"; do sha256sum "$built/${one//.//}".olean* | sed "s|$built/||"; done; } | sha256sum | cut -d' ' -f1)"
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

compile_lean() {
  local name="$1" stage="$2" used own="$root/framework/provers/lean"
  shift 2
  rm -rf "$stage"
  mkdir -p "$stage/compiled/source/Evolve" "$stage/compiled/below/Evolve" "$stage/compiled/written" "$stage/judged"
  cp -L "$(package_dir "$name")/Lib.lean" "$stage/compiled/source/Evolve/$name.lean" 2> /dev/null || fail "the package $name has no Lib.lean"
  for used in "$@"; do
    cp -L "$work/$toolchain_out/$used/$used.olean" "$stage/compiled/below/Evolve/$used.olean"
    cp -L "$work/$toolchain_out/$used/$used.text" "$stage/judged/$used.text"
  done
  confined "$stage/compiled" "$stage/compiled/written" "$stage/compiled/below" \
    "$EVOLVE_LEAN_DIR/bin/lean" -R source -o "written/$name.olean" "source/Evolve/$name.lean" >&2 || fail "Lean refused package $name (status $?)"
  [ -f "$stage/compiled/written/$name.olean" ] && [ ! -L "$stage/compiled/written/$name.olean" ] || fail "Lean refused package $name: it left no compiled file"
  confined "$stage/compiled" "" "" "$EVOLVE_LEAN_DIR/bin/lean" --run "$own/Export.lean" "written/$name.olean" | head -c 268435456 > "$stage/judged/$name.text" \
    || fail "Lean refused package $name: it cannot be written out"
}

judge_lean() {
  local stage="$1"
  shift
  confined "$stage/judged" "" "" "$EVOLVE_LEAN_DIR/bin/lean" --run "$root/framework/provers/lean/Judge.lean" $lake_word "$@"
}

lean_stamp() {
  local used
  {
    lean_identity
    printf '%s\n' "$lean_base"
    cat "$root"/framework/provers/lean/{Export,Judge}.lean | sha256sum
    (cd "$(package_dir "$1")" && sha256sum package.evolve Lib.lean)
    for used in "${@:2}"; do cat "$home/stamps/$used"; done
  } | sha256sum | cut -d' ' -f1
}

lean_package() {
  local name="$1" stamp used out stage="$home/lean/$1"
  [ -z "${proved[$name]:-}" ] || return 0
  screen_package "$name"
  closure_of "$name"
  local -a below=("${closure[@]:0:${#closure[@]}-1}")
  for used in "${below[@]}"; do lean_package "$used"; done
  out="$work/$toolchain_out/$name"
  [ -z "$lake_place" ] || open_lean
  stamp="$(lean_stamp "$name" "${below[@]}")" || fail "the package $name has no Lib.lean"
  if [ "$(cat "$home/stamps/$name" 2> /dev/null || true)" != "$stamp" ] || [ ! -f "$out/$name.theorem" ]; then
    open_lean
    rm -rf "$out" "$home/stamps/$name"
    compile_lean "$name" "$stage" "${below[@]}"
    cp "$(package_dir "$name")/package.evolve" "$stage/judged/package.evolve"
    judge_lean "$stage" "$name" package.evolve "${below[@]}" > "$stage/said" || fail "Lean refused package $name (status $?)"
    mkdir -p "$out" "$home/stamps"
    mv "$stage/compiled/written/$name.olean" "$out/$name.olean"
    mv "$stage/judged/$name.text" "$out/$name.text"
    mv "$stage/said" "$out/$name.theorem"
    printf '%s\n' "$stamp" > "$home/stamps/$name"
    rm -rf "$stage"
  fi
  proved[$name]=1
}

prove_ahead() {
  :
}

verify_package() {
  lean_package "$1"
}

declare_package() {
  local name="$1" used stage="$home/lean/$1" dir
  local -a uses=() all=()
  dir="$(package_dir "$name")"
  [ -f "$dir/Lib.lean" ] || fail "the package $name has no Lib.lean"
  open_lean
  mapfile -t uses < <(sed -nE 's/^(public )?import Evolve\.([a-z][a-z0-9_]*)$/\2/p' "$dir/Lib.lean")
  for used in "${uses[@]}"; do
    lean_package "$used"
    closure_of "$used"
    all+=("${closure[@]}")
  done
  mapfile -t all < <(printf '%s\n' "${all[@]}" | sed '/^$/d' | LC_ALL=C sort -u)
  compile_lean "$name" "$stage" "${all[@]}"
  judge_lean "$stage" "$name" - "${all[@]}" > "$stage/declared" || fail "Lean refused package $name"
  cp "$stage/declared" "$dir/package.evolve"
  rm -rf "$stage"
  printf '(wrote %s)\n' "$dir/package.evolve"
}

realize() {
  fail "a program is realized from packages that Rattle proves. Those that Lean proves hold definitions and facts"
}

rebuild() {
  realize
}
