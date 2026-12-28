toolchain_tag="rattle-3237c1496bb7-linux-x86_64"
toolchain_asset="rattle-sdk-1a4905df3398.tar.zst"
toolchain_asset_sha="15c606e0a9786a95e1ca3583ee4d4f238641474352d72218d2d6a04f2368b883"
toolchain_release_sha="1a4905df3398b8d45be753b3dc6a8dca33905c5ad09e8c05b09c300a0d1ee9ec"
toolchain_library_crates="core,os,access,global,alloc,heap,std"
toolchain_out="bazel-out/k8-fastbuild/bin"
toolchain_threads="${EVOLVE_THREADS:-$(nproc)}"

toolchain_fail() {
  echo "evolve: $1" >&2
  exit 1
}

toolchain_fetch() {
  local dest="$1" repo="$2" scratch
  [ ! -e "$dest" ] || toolchain_fail "toolchain destination already exists: $dest"
  mkdir -p "$(dirname "$dest")"
  scratch="$(mktemp -d "$(dirname "$dest")/evolve-toolchain.XXXXXX")"
  gh release download "$toolchain_tag" -R "$repo" -p "$toolchain_asset" -O "$scratch/$toolchain_asset"
  printf '%s  %s\n' "$toolchain_asset_sha" "$scratch/$toolchain_asset" | sha256sum -c --quiet
  mkdir -p "$scratch/unpacked"
  tar --zstd --no-same-owner -xf "$scratch/$toolchain_asset" -C "$scratch/unpacked"
  rm -f "$scratch/$toolchain_asset"
  local root="$scratch/unpacked"
  [ -f "$root/release.json" ] || root="$(find "$scratch/unpacked" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  [ -f "$root/release.json" ] || toolchain_fail "toolchain archive has no release.json"
  mv "$root" "$dest"
  rm -rf "$scratch"
}

toolchain_prepare() {
  local sdk="$1" work="$2"
  [ -x "$sdk/rattle" ] && [ -f "$sdk/release.json" ] || toolchain_fail "no Rattle toolchain at $sdk"
  (
    cd "$sdk" \
      && printf '%s  release.json\n' "$toolchain_release_sha" | sha256sum -c --quiet \
      && jq -r '.files | to_entries[] | "\(.value | ltrimstr("sha256:"))  \(.key)"' release.json | sha256sum -c --quiet \
      && diff <(jq -r '.files | keys[]' release.json | LC_ALL=C sort) \
        <(find . ! -type d ! -path ./release.json | sed 's|^\./||' | LC_ALL=C sort) > /dev/null
  ) || toolchain_fail "the Rattle toolchain at $sdk is not the pinned release"
  mkdir -p "$work/sdk" "$work/$toolchain_out"
  ln -sfn "$sdk/bazel-out" "$work/sdk/bazel-out"
  ln -sfn "$sdk/external" "$work/sdk/external"
}

toolchain_open() {
  toolchain_prepare "$1" "$2"
  toolchain_settings "$1" "$2"
}

toolchain_settings() {
  toolchain_sdk="$1"
  toolchain_work="$2"
  local rebase='map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/|external/)"; "\(.p)sdk/\(.q)"))[]'
  mapfile -t toolchain_std_interfaces < <(jq -r ".actions[0][7:11] | $rebase" "$toolchain_sdk/release.json")
  mapfile -t toolchain_std_layouts < <(jq -r ".actions[0][11:15] | $rebase" "$toolchain_sdk/release.json")
  mapfile -t toolchain_logic < <(jq -r ".actions[1][7:-4] | $rebase" "$toolchain_sdk/release.json")
}

toolchain_reserved() {
  case ",$toolchain_library_crates,sdk," in
    *",$1,"*) return 0 ;;
  esac
  return 1
}

toolchain_step() {
  (cd "$toolchain_work" && "$toolchain_sdk/rattle" "$@") || toolchain_fail "rattle $1 refused crate $3"
}

toolchain_antt() {
  local option="$1" base="$2" prefix="$3" only="${4:-}" file
  [ -d "$toolchain_work/$base" ] || return 0
  while IFS= read -r file; do
    [ -z "$only" ] || [[ "$file" == $only.antt || "$file" == $only/* ]] || continue
    printf -- '%s\n%s%s=%s/%s\n' "$option" "$prefix" "$file" "$base" "$file"
  done < <(cd "$toolchain_work/$base" && find -L . -type f -name '*.antt' | sed 's|^\./||' | LC_ALL=C sort)
}

toolchain_place() {
  mkdir -p "$1"
  ln -sfn "$(cd "$3" && pwd)" "$1/$2"
}

toolchain_crate() {
  local kind="$1" name="$2" source="$3" dep spec=--antt
  shift 3
  local out="$toolchain_out/$name/$name" root="$name/src/lib.rt"
  [ "$kind" = lib ] || { root="$name/src/main.rt"; spec=--spec; }
  rm -rf "$toolchain_work/$toolchain_out/$name"
  mkdir -p "$toolchain_work/$toolchain_out/$name"
  local -a interfaces=() layouts=() contracts=() specs=() proofs=()
  for dep in "$@"; do
    interfaces+=(--interface "$toolchain_out/$dep/$dep.rti")
    layouts+=(--codegen-interface "$toolchain_out/$dep/$dep.rtc")
    contracts+=(--contracts "$toolchain_out/$dep/$dep.contracts")
  done
  mapfile -t specs < <(
    toolchain_antt "$spec" "$name/specs" ""
    toolchain_antt "$spec" "$name/lemmas" "Lemmas/"
    toolchain_antt "$spec" "$name/proofs" "../proofs/" Impls
  )
  mapfile -t proofs < <(toolchain_antt --antt "$name/proofs" "")
  if [ "$kind" = lib ]; then
    toolchain_step interface --crate-name "$name" --threads 1 --output "$out.rti" \
      "${toolchain_std_interfaces[@]}" "${interfaces[@]}" "$root"
    toolchain_step bodies --crate-name "$name" --threads 1 --output "$out.rtb" \
      "${toolchain_std_interfaces[@]}" "${interfaces[@]}" "${toolchain_std_layouts[@]}" "${layouts[@]}" \
      --export-output "$out.rtg" "$root"
    toolchain_step codegen-interface --crate-name "$name" --threads 1 --output "$out.rtc" \
      "${toolchain_std_interfaces[@]}" "${interfaces[@]}" "${toolchain_std_layouts[@]}" "${layouts[@]}" "$root"
    toolchain_step contracts --crate-name "$name" --threads 1 --library-crates "$toolchain_library_crates" \
      --output "$out.contracts" "${toolchain_logic[@]}" "${interfaces[@]}" "${toolchain_std_layouts[@]}" \
      "${layouts[@]}" "${contracts[@]}" "${specs[@]}" "$root"
    toolchain_step theorem --crate-name "$name" --threads "$toolchain_threads" \
      --library-crates "$toolchain_library_crates" --output "$out.theorem" "${toolchain_logic[@]}" \
      "${interfaces[@]}" "${toolchain_std_layouts[@]}" "${layouts[@]}" "${contracts[@]}" \
      --contracts "$out.contracts" "${proofs[@]}" "$root"
  else
    toolchain_step bodies --crate-name "$name" --threads 1 --output "$out.rtb" \
      "${toolchain_std_interfaces[@]}" "${interfaces[@]}" "${toolchain_std_layouts[@]}" "${layouts[@]}" \
      --export-output "$out.rtg" "$root"
    toolchain_step theorem --crate-name "$name" --threads "$toolchain_threads" \
      --library-crates "$toolchain_library_crates" --output "$out.theorem" "${toolchain_logic[@]}" \
      "${interfaces[@]}" "${toolchain_std_layouts[@]}" "${layouts[@]}" "${contracts[@]}" "${specs[@]}" \
      "${proofs[@]}" "$root"
  fi
}

toolchain_shown() {
  local out="$toolchain_out/$1/$1" part
  (
    cd "$2"
    for part in rti rtc rtg contracts.below contracts.layouts contracts.records; do
      [ ! -f "$out.$part" ] || printf '%s %s\n' "$part" "$(sha256sum < "$out.$part")"
    done
    cd "$1"
    for part in specs lemmas proofs/Impls proofs/Impls.antt; do
      [ ! -e "$part" ] || find -L "$part" -type f -name '*.antt' -print0
    done | LC_ALL=C sort -z | xargs -0 -r sha256sum
  )
}

toolchain_link() {
  local main="$1" crates
  shift
  crates="$(printf '%s\n' "$@" | jq -R . | jq -s .)"
  local -a args=()
  mapfile -t args < <(jq -r --arg main "$main" --argjson crates "$crates" '
    .actions[2] | reduce .[] as $i ([];
      if $i == "candidate" then . + [$main]
      elif $i == "bazel-out/k8-fastbuild/bin/candidate/candidate.verdict" then
        . + ["bazel-out/k8-fastbuild/bin/\($main)/\($main).verdict"]
      elif $i == "bazel-out/k8-fastbuild/bin/candidate/candidate.rtb" then
        . + ($crates | to_entries | map((if .key == 0 then [] else ["--bodies"] end)
              + ["bazel-out/k8-fastbuild/bin/\(.value)/\(.value).rtb"]) | add)
      elif $i == "bazel-out/k8-fastbuild/bin/candidate/candidate.theorem" then
        . + ($crates | map("bazel-out/k8-fastbuild/bin/\(.)/\(.).theorem"))
      else . + [$i] end
    ) | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/k8-fastbuild/bin/external/|external/)"; "\(.p)sdk/\(.q)"))[]
  ' "$toolchain_sdk/release.json")
  rm -rf "$toolchain_work/$toolchain_out/$main/$main.verdict" "$toolchain_work/$toolchain_out/$main/$main.verdict.cache"
  (cd "$toolchain_work" && "$toolchain_sdk/rattle" "${args[@]}") || toolchain_fail "rattle verdict refused $main"
  printf '%s\n' "$toolchain_work/$toolchain_out/$main/$main.verdict"
}
