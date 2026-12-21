connector_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
[ ! -L "$connector_dir/sdk.sh" ] && [ -f "$connector_dir/sdk.sh" ] || { echo "missing framework/connector/sdk.sh" >&2; exit 1; }
[ ! -L "$connector_dir/candidate.sh" ] && [ -f "$connector_dir/candidate.sh" ] || { echo "missing framework/connector/candidate.sh" >&2; exit 1; }
source "$connector_dir/sdk.sh"
source "$connector_dir/candidate.sh"

validate_implementation_key() {
  local key="$1"
  local impl_root="$repo_root/library/implementations"
  local cand_dir="$impl_root/$key"
  validate_key_name "$key"
  not_symlink "$repo_root/library" && [ -d "$repo_root/library" ] || die "invalid library directory"
  not_symlink "$impl_root" && [ -d "$impl_root" ] || die "missing library/implementations directory"
  not_symlink "$cand_dir" && [ -d "$cand_dir" ] || die "missing implementation directory: library/implementations/$key"
  check_tree "$cand_dir"
  local mode
  mode="$(detect_candidate_mode "$cand_dir")"
  if [ "$mode" = "crate" ]; then
    validate_whole_candidate_dir "$cand_dir"
  fi
}

assemble_cell_dir() {
  copy_layer "$repo_root/framework/contracts/cell/$1" "$work/cell/$1" "$2"
  copy_layer "$repo_root/library/$1" "$work/cell/$1" "$2"
}

prepare_connector_workspace() {
  local key="${1:-}"
  not_symlink "$repo_root/framework" && [ -d "$repo_root/framework" ] || die "invalid framework directory"
  not_symlink "$repo_root/framework/contracts" && [ -d "$repo_root/framework/contracts" ] || die "invalid framework/contracts directory"
  not_symlink "$repo_root/framework/connector" && [ -d "$repo_root/framework/connector" ] || die "invalid framework/connector directory"
  not_symlink "$repo_root/library" && [ -d "$repo_root/library" ] || die "invalid library directory"
  check_tree \
    "$repo_root/framework/contracts/cell" \
    "$repo_root/library/src" \
    "$repo_root/library/specs" \
    "$repo_root/library/proofs" \
    "$repo_root/framework/connector"

  mkdir -p "$work/cell/"{src,specs,proofs} "$work/$bin_root/cell"

  assemble_cell_dir src lib.rt
  { head -n 1 "$repo_root/library/src/lib.rt"; cat "$repo_root/framework/contracts/cell/src/lib.rt"; tail -n +2 "$repo_root/library/src/lib.rt"; } > "$work/cell/src/lib.rt"
  assemble_cell_dir specs Lib.antt
  cat "$repo_root/framework/contracts/cell/specs/Lib.antt" "$repo_root/library/specs/Lib.antt" > "$work/cell/specs/Lib.antt"
  assemble_cell_dir proofs Lib.antt
  cp -- "$repo_root/library/proofs/Lib.antt" "$work/cell/proofs/Lib.antt"

  connector_base_crate="cell"
  connector_law_mod="Rattle.cell.specs.SessionBody"
  connector_mode="bootstrap"

  if [ -n "$key" ]; then
    validate_implementation_key "$key"
    local cand_dir="$repo_root/library/implementations/$key"
    connector_mode="$(detect_candidate_mode "$cand_dir")"
    if [ "$connector_mode" = "crate" ]; then
      stage_whole_candidate "$cand_dir"
      install_connector_crate candidate "$connector_law_mod"
      connector_crates=(cell candidate connector)
    else
      apply_delta_candidate "$cand_dir" cell "$repo_root/library" "$repo_root/framework/contracts/cell"
      install_connector_crate bootstrap "$connector_law_mod" "cell::session::process_stream"
      connector_crates=(cell connector)
    fi
  else
    install_connector_crate bootstrap "$connector_law_mod" "cell::session::process_stream"
    connector_crates=(cell connector)
  fi
}

prepare_caller_workspace() {
  local caller_dir="$1" cand_dir="${2:-}" caller_crate
  not_symlink "$repo_root/framework" && [ -d "$repo_root/framework" ] || die "invalid framework directory"
  not_symlink "$repo_root/framework/connector" && [ -d "$repo_root/framework/connector" ] || die "invalid framework/connector directory"
  check_tree "$repo_root/framework/connector"

  not_symlink "$caller_dir" && [ -d "$caller_dir" ] || die "invalid caller directory"
  caller_crate="$(basename -- "$caller_dir")"
  validate_caller_crate_name "$caller_crate"

  not_symlink "$caller_dir/src" && [ -d "$caller_dir/src" ] || die "missing src directory in caller crate $caller_crate"
  not_symlink "$caller_dir/specs" && [ -d "$caller_dir/specs" ] || die "missing specs directory in caller crate $caller_crate"
  not_symlink "$caller_dir/proofs" && [ -d "$caller_dir/proofs" ] || die "missing proofs directory in caller crate $caller_crate"
  check_tree "$caller_dir/src" "$caller_dir/specs" "$caller_dir/proofs"
  [ ! -L "$caller_dir/src/lib.rt" ] && [ -f "$caller_dir/src/lib.rt" ] || die "missing src/lib.rt in caller crate $caller_crate"
  [ ! -L "$caller_dir/specs/Lib.antt" ] && [ -f "$caller_dir/specs/Lib.antt" ] || die "missing specs/Lib.antt in caller crate $caller_crate"
  if [ ! -f "$caller_dir/specs/Wire.antt" ] && [ ! -f "$caller_dir/specs/Wire/Lib.antt" ]; then
    die "missing specs/Wire.antt in caller crate $caller_crate"
  fi
  [ ! -L "$caller_dir/proofs/Lib.antt" ] && [ -f "$caller_dir/proofs/Lib.antt" ] || die "missing proofs/Lib.antt in caller crate $caller_crate"

  mkdir -p "$work/$caller_crate/"{src,specs,proofs} "$work/$bin_root/$caller_crate"
  copy_layer "$caller_dir/src" "$work/$caller_crate/src"
  copy_layer "$caller_dir/specs" "$work/$caller_crate/specs"
  copy_layer "$caller_dir/proofs" "$work/$caller_crate/proofs"
  if [ -e "$caller_dir/lemmas" ] || [ -L "$caller_dir/lemmas" ]; then
    not_symlink "$caller_dir/lemmas" && [ -d "$caller_dir/lemmas" ] || die "invalid lemmas path in caller crate $caller_crate"
    check_tree "$caller_dir/lemmas"
    mkdir -p "$work/$caller_crate/lemmas"
    copy_layer "$caller_dir/lemmas" "$work/$caller_crate/lemmas"
  fi

  connector_base_crate="$caller_crate"
  connector_law_mod="Rattle.${caller_crate}.specs.Wire"
  connector_mode="bootstrap"

  if [ -n "$cand_dir" ]; then
    connector_mode="$(detect_candidate_mode "$cand_dir")"
    if [ "$connector_mode" = "crate" ]; then
      stage_whole_candidate "$cand_dir"
      install_connector_crate candidate "$connector_law_mod"
      connector_crates=("$caller_crate" candidate connector)
    else
      apply_delta_candidate "$cand_dir" "$caller_crate" "$caller_dir"
      install_connector_crate bootstrap "$connector_law_mod" "${caller_crate}::process_stream"
      connector_crates=("$caller_crate" connector)
    fi
  else
    install_connector_crate bootstrap "$connector_law_mod" "${caller_crate}::process_stream"
    connector_crates=("$caller_crate" connector)
  fi
}

compile_connector_stack() {
  local base="${connector_base_crate:-cell}"
  compile_lib "$base"
  if [ "${connector_mode:-}" = "crate" ]; then
    compile_lib candidate "$base"
    compile_lib connector "$base" candidate
  else
    compile_lib connector "$base"
  fi
  connector_dep_ifaces=(--interface "$bin_root/$base/$base.rti" --interface "$bin_root/connector/connector.rti")
  connector_dep_codegen=(--codegen-interface "$bin_root/$base/$base.rtc" --codegen-interface "$bin_root/connector/connector.rtc")
  connector_dep_contracts=(--contracts "$bin_root/$base/$base.contracts" --contracts "$bin_root/connector/connector.contracts")
}
