validate_key_name() {
  local key="$1"
  [[ "$key" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || die "invalid implementation KEY: $key"
}

validate_caller_crate_name() {
  local crate="$1"
  [[ "$crate" =~ ^[a-z][a-z0-9_]*$ ]] || die "invalid caller crate name: $crate"
  case "$crate" in
    core|os|access|global|alloc|heap|std|cli|entry|connector|candidate)
      die "reserved caller crate name: $crate"
      ;;
  esac
}

detect_candidate_mode() {
  local cand_dir="$1"
  not_symlink "$cand_dir" && [ -d "$cand_dir" ] || die "missing candidate directory: $cand_dir"
  check_tree "$cand_dir"
  if [ -e "$cand_dir/src/lib.rt" ] || [ -L "$cand_dir/src/lib.rt" ]; then
    [ ! -L "$cand_dir/src/lib.rt" ] && [ -f "$cand_dir/src/lib.rt" ] || die "invalid src/lib.rt in candidate: $cand_dir"
    printf 'crate\n'
  else
    printf 'delta\n'
  fi
}

validate_whole_candidate_dir() {
  local cand_dir="$1" entry name
  not_symlink "$cand_dir" && [ -d "$cand_dir" ] || die "missing candidate directory: $cand_dir"
  check_tree "$cand_dir"
  (cd -- "$cand_dir" && find . -mindepth 1 -maxdepth 1 -print0) > "$work/.list"
  while IFS= read -r -d '' entry; do
    name="${entry#./}"
    case "$name" in
      src|proofs|specs|lemmas)
        [ ! -L "$cand_dir/$name" ] && [ -d "$cand_dir/$name" ] || die "invalid $name path in candidate: $cand_dir"
        ;;
      *)
        die "disallowed entry in candidate: $name"
        ;;
    esac
  done < "$work/.list"
  rm -f "$work/.list"
  [ ! -L "$cand_dir/src" ] && [ -d "$cand_dir/src" ] || die "missing src directory in candidate: $cand_dir"
  [ ! -L "$cand_dir/src/lib.rt" ] && [ -f "$cand_dir/src/lib.rt" ] || die "missing src/lib.rt in candidate: $cand_dir"
  [ ! -L "$cand_dir/proofs" ] && [ -d "$cand_dir/proofs" ] || die "missing proofs directory in candidate: $cand_dir"
  [ ! -L "$cand_dir/proofs/Lib.antt" ] && [ -f "$cand_dir/proofs/Lib.antt" ] || die "missing proofs/Lib.antt in candidate: $cand_dir"
}

stage_whole_candidate() {
  local cand_dir="$1"
  validate_whole_candidate_dir "$cand_dir"
  mkdir -p "$work/candidate/"{src,proofs} "$work/$bin_root/candidate"
  copy_layer "$cand_dir/src" "$work/candidate/src"
  copy_layer "$cand_dir/proofs" "$work/candidate/proofs"
  if [ -d "$cand_dir/specs" ]; then
    mkdir -p "$work/candidate/specs"
    copy_layer "$cand_dir/specs" "$work/candidate/specs"
  fi
  if [ -d "$cand_dir/lemmas" ]; then
    mkdir -p "$work/candidate/lemmas"
    copy_layer "$cand_dir/lemmas" "$work/candidate/lemmas"
  fi
}

apply_delta_candidate() {
  local cand_dir="$1" target_crate="$2" base_root="$3" contract_root="${4:-}"
  local entry name rel replaced=0
  not_symlink "$cand_dir" && [ -d "$cand_dir" ] || die "missing delta candidate directory: $cand_dir"
  check_tree "$cand_dir"
  (cd -- "$cand_dir" && find . -mindepth 1 -maxdepth 1 -print0) > "$work/.list"
  while IFS= read -r -d '' entry; do
    name="${entry#./}"
    case "$name" in
      src|proofs)
        [ ! -L "$cand_dir/$name" ] && [ -d "$cand_dir/$name" ] || die "invalid $name path in delta candidate: $cand_dir"
        ;;
      *)
        die "disallowed entry in delta candidate: $name"
        ;;
    esac
  done < "$work/.list"
  rm -f "$work/.list"

  if [ -d "$cand_dir/src" ]; then
    (cd -- "$cand_dir/src" && find . -mindepth 1 -print0) > "$work/.list"
    while IFS= read -r -d '' rel; do
      rel="${rel#./}"
      [[ "$rel" != */* ]] || die "disallowed nested path in delta src: $rel"
      [ ! -L "$cand_dir/src/$rel" ] && [ -f "$cand_dir/src/$rel" ] || die "disallowed entry in delta src: $rel"
      [[ "$rel" =~ ^[A-Za-z0-9_]+\.rt$ ]] || die "disallowed filename in delta src: $rel"
      [ "$rel" != "lib.rt" ] || die "delta candidate may not replace crate root src/lib.rt"
      [ ! -L "$base_root/src/$rel" ] && [ -f "$base_root/src/$rel" ] || die "delta src module does not exist in base crate: $rel"
      if [ -n "$contract_root" ] && { [ -e "$contract_root/src/$rel" ] || [ -L "$contract_root/src/$rel" ]; }; then
        die "delta candidate may not replace contract source: $rel"
      fi
      cp -- "$cand_dir/src/$rel" "$work/$target_crate/src/$rel"
      replaced=$((replaced + 1))
    done < "$work/.list"
    rm -f "$work/.list"
  fi

  if [ -d "$cand_dir/proofs" ]; then
    (cd -- "$cand_dir/proofs" && find . -mindepth 1 -print0) > "$work/.list"
    while IFS= read -r -d '' rel; do
      rel="${rel#./}"
      [[ "$rel" != */* ]] || die "disallowed nested path in delta proofs: $rel"
      [ ! -L "$cand_dir/proofs/$rel" ] && [ -f "$cand_dir/proofs/$rel" ] || die "disallowed entry in delta proofs: $rel"
      [[ "$rel" =~ ^[A-Za-z0-9_]+\.antt$ ]] || die "disallowed filename in delta proofs: $rel"
      [ "$rel" != "Impls.antt" ] || die "delta candidate may not replace proofs/Impls.antt"
      [ ! -L "$base_root/proofs/$rel" ] && [ -f "$base_root/proofs/$rel" ] || die "delta proof module does not exist in base crate: $rel"
      if [ -n "$contract_root" ] && [ "$rel" != "Lib.antt" ] && { [ -e "$contract_root/proofs/$rel" ] || [ -L "$contract_root/proofs/$rel" ]; }; then
        die "delta candidate may not replace contract proof: $rel"
      fi
      if [ -n "$contract_root" ] && [ "$rel" = "Lib.antt" ]; then
        grep -qx 'pub mod Chain' "$cand_dir/proofs/$rel" || die "delta proofs/Lib.antt must preserve pub mod Chain"
      fi
      cp -- "$cand_dir/proofs/$rel" "$work/$target_crate/proofs/$rel"
      replaced=$((replaced + 1))
    done < "$work/.list"
    rm -f "$work/.list"
  fi

  [ "$replaced" -gt 0 ] || die "delta candidate contains no replacement files"
}

render_protected_source() {
  local src="$1" dst="$2" law_path="$3" call_target="${4:-}"
  local content
  content="$(cat -- "$src")"
  content="${content//Rattle.cell.specs.SessionBody/$law_path}"
  if [ -n "$call_target" ]; then
    content="${content//cell::session::process_stream/$call_target}"
  fi
  printf '%s\n' "$content" > "$dst"
}

install_connector_crate() {
  local tpl="$1" law_path="$2" call_target="${3:-}"
  local src_dir="$repo_root/framework/connector/$tpl"
  mkdir -p "$work/connector/"{src,proofs} "$work/$bin_root/connector"
  copy_layer "$src_dir/proofs" "$work/connector/proofs"
  if [ "$law_path" = "Rattle.cell.specs.SessionBody" ] && { [ -z "$call_target" ] || [ "$call_target" = "cell::session::process_stream" ]; }; then
    copy_layer "$src_dir/src" "$work/connector/src"
  else
    render_protected_source "$src_dir/src/lib.rt" "$work/connector/src/lib.rt" "$law_path" "$call_target"
    grep -Fq "from ${law_path} use Processed" "$work/connector/src/lib.rt" || die "failed to bind caller law in connector"
    ! grep -Fq "Rattle.cell.specs.SessionBody" "$work/connector/src/lib.rt" || die "unexpected cell law left in connector"
    if [ "$tpl" = "bootstrap" ]; then
      grep -Fq "${call_target}(input)" "$work/connector/src/lib.rt" || die "failed to bind caller entry in connector"
      ! grep -Fq "cell::session::process_stream" "$work/connector/src/lib.rt" || die "unexpected cell call left in connector"
    fi
  fi
}

install_entry_crate() {
  local law_path="$1" f
  mkdir -p "$work/entry/"{src,proofs} "$work/$bin_root/entry"
  copy_layer "$repo_root/framework/entry/proofs" "$work/entry/proofs"
  if [ "$law_path" = "Rattle.cell.specs.SessionBody" ]; then
    copy_layer "$repo_root/framework/entry/src" "$work/entry/src"
  else
    render_protected_source "$repo_root/framework/entry/src/main.rt" "$work/entry/src/main.rt" "$law_path"
    grep -Fq "from ${law_path} use Processed" "$work/entry/src/main.rt" || die "failed to bind caller law in entry"
    ! grep -Fq "Rattle.cell.specs.SessionBody" "$work/entry/src/main.rt" || die "unexpected cell law left in entry"
    (cd -- "$work/entry/proofs" && find . -type f -name '*.antt' -print0) > "$work/.list"
    while IFS= read -r -d '' f; do
      f="${f#./}"
      if grep -Fq "Rattle.cell.specs.SessionBody" "$work/entry/proofs/$f"; then
        render_protected_source "$work/entry/proofs/$f" "$work/entry/proofs/$f" "$law_path"
      fi
    done < "$work/.list"
    rm -f "$work/.list"
  fi
}
