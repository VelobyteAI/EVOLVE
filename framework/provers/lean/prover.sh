#!/usr/bin/env bash

package_file='(package\.evolve|Lib\.lean)'
prover_builds=""
prover_is_shared=""
lean_version=4.37.1
lean_archive_sha=dd354d8f12414de3ca9c53290c70c38f4272bd6d6c9b659da24fd3438873bea1
export EVOLVE_LEAN_DIR="${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}"
prover_settings=(EVOLVE_LEAN_DIR)
prover_packages=()

proved_here() {
  grep -lxF '  (in lean)' -- "$@" || true
}

proofs_of() {
  printf '%s\n' "$1"
}

prover_fetch() {
  local dest="$1" scratch
  [ ! -e "$dest" ] || fail "$dest already exists"
  mkdir -p "$(dirname "$dest")"
  scratch="$(mktemp -d "$(dirname "$dest")/evolve-lean.XXXXXX")"
  curl -fsSL --proto =https --retry 5 -o "$scratch/archive" \
    "https://github.com/leanprover/lean4/releases/download/v$lean_version/lean-$lean_version-linux.tar.zst" || fail "Lean could not be fetched"
  printf '%s  %s\n' "$lean_archive_sha" "$scratch/archive" | sha256sum -c --quiet || fail "what arrived is not the pinned Lean"
  mkdir "$scratch/lean"
  tar --zstd --no-same-owner --strip-components=1 -xf "$scratch/archive" -C "$scratch/lean"
  printf '%s\n' "$lean_archive_sha" > "$scratch/lean/evolve.pin"
  mv "$scratch/lean" "$dest"
  rm -rf "$scratch"
}

open_lean() {
  [ "$(cat "$EVOLVE_LEAN_DIR/evolve.pin" 2> /dev/null || true)" = "$lean_archive_sha" ] \
    || fail "no Lean $lean_version at $EVOLVE_LEAN_DIR; set EVOLVE_LEAN_DIR or run: evolve toolchain $EVOLVE_LEAN_DIR"
}

confined() {
  local stage="$1" writes="$2" path="$3"
  shift 3
  if bwrap --unshare-all --ro-bind / / true 2> /dev/null; then
    bwrap --unshare-all --die-with-parent --new-session --clearenv --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
      --symlink usr/lib64 /lib64 --ro-bind-try /etc/ld.so.cache /etc/ld.so.cache --dev /dev --proc /proc --tmpfs /tmp \
      --ro-bind "$EVOLVE_LEAN_DIR" "$EVOLVE_LEAN_DIR" --ro-bind "$root/framework/provers/lean" "$root/framework/provers/lean" \
      --ro-bind "$stage" "$stage" ${writes:+--bind "$writes" "$writes"} --chdir "$stage" --setenv LEAN_PATH "$path" "$@" < /dev/null
  elif [ -n "${EVOLVE_TRUST_LEAN:-}" ]; then
    (cd "$stage" && LEAN_PATH="$path" "$@" < /dev/null)
  else
    fail "a Lean file can run programs while it is checked, so it is checked in isolation, and that cannot be had here. Install bubblewrap, or see docs/lean.md. If you trust every Lean file here, set EVOLVE_TRUST_LEAN=1"
  fi
}

compile_lean() {
  local name="$1" stage="$2" used
  shift 2
  rm -rf "$stage"
  mkdir -p "$stage/source/Evolve" "$stage/below/Evolve" "$stage/written" "$stage/judged/Evolve"
  cp -L "$(package_dir "$name")/Lib.lean" "$stage/source/Evolve/$name.lean" 2> /dev/null || fail "the package $name has no Lib.lean"
  for used in "$@"; do cp -L "$work/$toolchain_out/$used/$used.olean" "$stage/below/Evolve/$used.olean"; done
  confined "$stage" "$stage/written" "$stage/below" "$EVOLVE_LEAN_DIR/bin/lean" -R source -o "written/$name.olean" "source/Evolve/$name.lean" >&2 \
    || fail "Lean refused package $name (status $?)"
  [ -f "$stage/written/$name.olean" ] && [ ! -L "$stage/written/$name.olean" ] || fail "Lean refused package $name: it left no compiled file"
  cp "$stage"/below/Evolve/* "$stage/judged/Evolve/" 2> /dev/null || true
  cp "$stage/written/$name.olean" "$stage/judged/Evolve/$name.olean"
}

judge_lean() {
  local stage="$1"
  shift
  confined "$stage" "" "$stage/judged" "$EVOLVE_LEAN_DIR/bin/lean" --run "$root/framework/provers/lean/Judge.lean" "$@"
}

lean_stamp() {
  local used
  {
    printf '%s\n' "$lean_archive_sha"
    sha256sum < "$root/framework/provers/lean/Judge.lean"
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
  stamp="$(lean_stamp "$name" "${below[@]}")" || fail "the package $name has no Lib.lean"
  if [ "$(cat "$home/stamps/$name" 2> /dev/null || true)" != "$stamp" ] || [ ! -f "$out/$name.theorem" ]; then
    open_lean
    rm -rf "$out" "$home/stamps/$name"
    compile_lean "$name" "$stage" "${below[@]}"
    cp "$(package_dir "$name")/package.evolve" "$stage/package.evolve"
    judge_lean "$stage" "$name" package.evolve "${below[@]}" > "$stage/said" || fail "Lean refused package $name (status $?)"
    mkdir -p "$out" "$home/stamps"
    mv "$stage/judged/Evolve/$name.olean" "$out/$name.olean"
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
  judge_lean "$stage" "$name" - > "$stage/declared" || fail "Lean refused package $name"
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
