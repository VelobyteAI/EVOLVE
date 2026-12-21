install_verify_additive_step() {
  local _ivas_repo="$1" _ivas_base="$2" _ivas_head="$3" _ivas_file="$4"
  local -n _ivas_key_out="$5"
  local _ivas_meta _ivas_path _ivas_om _ivas_nm _ivas_os _ivas_ns _ivas_st
  local _ivas_rel _ivas_key _ivas_count=0
  _ivas_key_out=""
  git_io_diff_raw "$_ivas_repo" "$_ivas_base" "$_ivas_head" "$_ivas_file"
  while IFS= read -r -d '' _ivas_meta; do
    IFS= read -r -d '' _ivas_path || die "malformed git diff record"
    _ivas_meta="${_ivas_meta#:}"
    IFS=' ' read -r _ivas_om _ivas_nm _ivas_os _ivas_ns _ivas_st <<< "$_ivas_meta"
    case "$_ivas_st" in
      R*|C*) IFS= read -r -d '' _ || die "malformed git rename record" ;;
    esac
    [ "$_ivas_st" = "A" ] || die "non-additive implementation history ($_ivas_st) at $_ivas_path in $_ivas_head"
    [ "$_ivas_nm" = "100644" ] || die "disallowed file mode $_ivas_nm at $_ivas_path in $_ivas_head"
    [[ "$_ivas_path" == library/implementations/*/* ]] || die "implementation commit touches disallowed path $_ivas_path in $_ivas_head"
    _ivas_rel="${_ivas_path#library/implementations/}"
    _ivas_key="${_ivas_rel%%/*}"
    valid_impl_key "$_ivas_key" || die "invalid implementation KEY $_ivas_key in $_ivas_head"
    if [ -z "$_ivas_key_out" ]; then
      _ivas_key_out="$_ivas_key"
    elif [ "$_ivas_key_out" != "$_ivas_key" ]; then
      die "multiple implementation keys in single commit $_ivas_head: $_ivas_key_out and $_ivas_key"
    fi
    _ivas_count=$((_ivas_count + 1))
  done < "$_ivas_file"
  [ "$_ivas_count" -gt 0 ] && [ -n "$_ivas_key_out" ] || die "empty implementation diff in $_ivas_head"
}

install_commit_tree() {
  local ict_repo="$1" ict_tree="$2" ict_parent="$3" ict_msg="$4"
  local -a ict_args=(commit-tree "$ict_tree")
  [ -z "$ict_parent" ] || ict_args+=(-p "$ict_parent")
  GIT_AUTHOR_NAME="EVOLVE Local Replay" \
  GIT_AUTHOR_EMAIL="evolve-replay@local.invalid" \
  GIT_AUTHOR_DATE="@0 +0000" \
  GIT_COMMITTER_NAME="EVOLVE Local Replay" \
  GIT_COMMITTER_EMAIL="evolve-replay@local.invalid" \
  GIT_COMMITTER_DATE="@0 +0000" \
  run_bounded_git_at "$ict_repo" "${ict_args[@]}" -m "$ict_msg"
}

install_base_check() {
  local dst="$1"
  set_step_deadline
  run_bounded env EVOLVE_DEADLINE="$effective_deadline" bash "$check_sh" "$sdk_dir" "$source_tar" "$dst"
  [ ! -e "$dst/.evolve" ] && [ ! -L "$dst/.evolve" ] || die "unexpected store state without implementations"
  [ -z "$(find "$dst" \( -name '.tmp-*' -o -name '.evolve.*' -o -name '*grant*' \) -print -quit)" ] || die "unexpected partial output or grant in cold store"
  remaining_budget >/dev/null
}

install_cold_replay() {
  local work="$1" stage_out="$2" in_git="$3"
  local checkout_oid="" checkout_tree="" impl_root_info="" impl_tree_meta="" impl_tree_oid="" is_shallow="" bad_empty=""
  local entry="" meta="" mode="" obj_type="" obj_sha="" name="" checkout_pkg_count=0
  local cur_oid="" cur_tree="" parents="" first_parent="" step_key="" src_pkg_info="" expected_pkg_info=""
  local obj_fmt="" tmp_repo="" tpl_dir="" pkgs_dir="" c0_tree="" c0_msg="" c0_oid=""
  local i=0 key="" src_commit="" src_parent="" src_tree="" pkg_tree=""
  local r_prev="" r_prev_tree="" r_cur_tree="" r_pkg_info="" r_msg="" r_cur="" r_tree="" r_impl_info=""
  local admitted_count=0 pf_json="" admit_json="" lineage_lines="" art_hex="" rcp_hex="" prf_hex="" checked_files=0
  local -A checkout_pkg_tree=() seen_keys=()
  local -a pkg_keys=() pkg_src_commits=() pkg_src_parents=() pkg_src_trees=() pkg_tree_oids=()

  if [ "$in_git" -eq 0 ]; then
    [ ! -e "$repo_root/library/implementations" ] && [ ! -L "$repo_root/library/implementations" ] || die "unverifiable implementations outside git repository"
    install_base_check "$stage_out"
    return 0
  fi

  git_io_safe_git() {
    run_bounded_git_at "$@"
  }

  check_no_git_grafts "$repo_root"
  git_io_verify_repo "$repo_root"
  checkout_oid="$(run_bounded_git rev-parse --verify --quiet --end-of-options 'HEAD^{commit}')" || die "unresolved checkout HEAD"
  valid_oid "$checkout_oid" || die "invalid checkout HEAD oid"
  checkout_tree="$(git_io_commit_tree "$repo_root" "$checkout_oid")"
  run_bounded_git status --porcelain=v1 -z --untracked-files=all --ignored=matching > "$work/status.raw" || die "git status failed"
  [ ! -s "$work/status.raw" ] || die "checkout is not clean"

  impl_root_info="$(git_io_tree_entry_info "$repo_root" "$checkout_tree" "library/implementations")"
  if [ -z "$impl_root_info" ]; then
    [ ! -e "$repo_root/library/implementations" ] && [ ! -L "$repo_root/library/implementations" ] || die "untracked library/implementations in checkout"
    is_shallow="$(run_bounded_git rev-parse --is-shallow-repository)" || die "failed to check shallow repository state"
    if [ "$is_shallow" = "false" ]; then
      run_bounded_git rev-list -n 1 --first-parent "$checkout_oid" -- "library/implementations" > "$work/hist-impl.txt"
      [ ! -s "$work/hist-impl.txt" ] || die "non-additive implementation history for empty library/implementations"
    fi
    install_base_check "$stage_out"
    return 0
  fi

  [[ "$impl_root_info" == "040000 tree "*$'\t'"library/implementations" ]] || die "invalid library/implementations entry in checkout tree"
  impl_tree_meta="${impl_root_info%%$'\t'*}"
  IFS=' ' read -r _ _ impl_tree_oid <<< "$impl_tree_meta"
  valid_oid "$impl_tree_oid" || die "invalid library/implementations tree oid"
  [ ! -L "$repo_root/library/implementations" ] && [ -d "$repo_root/library/implementations" ] || die "missing library/implementations directory"
  bad_empty="$(find "$repo_root/library/implementations" -type d -empty -print -quit)"
  [ -z "$bad_empty" ] || die "empty directory in library/implementations: $bad_empty"
  is_shallow="$(run_bounded_git rev-parse --is-shallow-repository)" || die "failed to check shallow repository state"
  [ "$is_shallow" = "false" ] || die "unverifiable shallow repository history"

  run_bounded_git ls-tree -z -- "$impl_tree_oid" > "$work/checkout-pkgs.raw"
  while IFS= read -r -d '' entry; do
    meta="${entry%%$'\t'*}"
    name="${entry#*$'\t'}"
    IFS=' ' read -r mode obj_type obj_sha <<< "$meta"
    [ "$mode" = "040000" ] && [ "$obj_type" = "tree" ] || die "disallowed entry directly under library/implementations: $name"
    valid_impl_key "$name" || die "invalid implementation KEY in checkout: $name"
    valid_oid "$obj_sha" || die "invalid package tree oid for $name"
    checkout_pkg_tree["$name"]="$obj_sha"
    checkout_pkg_count=$((checkout_pkg_count + 1))
  done < "$work/checkout-pkgs.raw"
  [ "$checkout_pkg_count" -gt 0 ] || die "empty library/implementations tree"

  run_bounded_git -c log.showSignature=false log --first-parent --reverse --no-decorate --no-notes --format='%H %T %P' "$checkout_oid" -- "library/implementations" > "$work/impl-commits.txt"
  while IFS=' ' read -r cur_oid cur_tree parents; do
    [ -n "$cur_oid" ] || continue
    remaining_budget >/dev/null
    valid_oid "$cur_oid" || die "invalid commit oid in history"
    valid_oid "$cur_tree" || die "invalid tree oid in history"
    [ -n "$parents" ] || die "unverifiable history: root commit contains library/implementations"
    first_parent="${parents%% *}"
    valid_oid "$first_parent" || die "invalid parent commit oid in history"
    install_verify_additive_step "$repo_root" "$first_parent" "$cur_oid" "$work/step.raw" step_key
    [ -z "${seen_keys[$step_key]:-}" ] || die "non-additive implementation history: duplicate key $step_key"
    [ -n "${checkout_pkg_tree[$step_key]:-}" ] || die "non-additive implementation history: package missing from checkout: $step_key"
    expected_pkg_info="040000 tree ${checkout_pkg_tree[$step_key]}"$'\t'"library/implementations/$step_key"
    src_pkg_info="$(git_io_tree_entry_info "$repo_root" "$cur_tree" "library/implementations/$step_key")"
    [ "$src_pkg_info" = "$expected_pkg_info" ] || die "non-additive implementation history: package tree changed after admission: $step_key"
    seen_keys["$step_key"]=1
    pkg_keys+=("$step_key")
    pkg_src_commits+=("$cur_oid")
    pkg_src_parents+=("$first_parent")
    pkg_src_trees+=("$cur_tree")
    pkg_tree_oids+=("${checkout_pkg_tree[$step_key]}")
  done < "$work/impl-commits.txt"
  [ "${#pkg_keys[@]}" -gt 0 ] || die "missing additive implementation history"
  [ "${#pkg_keys[@]}" -eq "$checkout_pkg_count" ] || die "implementation history does not cover all checkout packages"

  set_step_deadline
  run_bounded env EVOLVE_DEADLINE="$effective_deadline" bash "$check_sh" "$sdk_dir" "$source_tar" "$stage_out"
  [ ! -e "$stage_out/.evolve" ] && [ ! -L "$stage_out/.evolve" ] || die "unexpected store state after base check"
  remaining_budget >/dev/null

  set_step_deadline
  obj_fmt="$(run_bounded_git rev-parse --show-object-format)" || die "failed to detect git object format"
  tmp_repo="$work/replay"
  tpl_dir="$work/empty-tpl"
  pkgs_dir="$work/pkgs"
  mkdir -m 0700 -- "$tmp_repo" "$tpl_dir"
  run_bounded env GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=/bin/false GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
    git -c init.defaultBranch=main init -q --template="$tpl_dir" --object-format="$obj_fmt" "$tmp_repo"
  git_io_export_tree "$repo_root" "$checkout_tree" "$tmp_repo"
  [ ! -L "$tmp_repo/library/implementations" ] && [ -d "$tmp_repo/library/implementations" ] || die "missing exported library/implementations"
  mv -- "$tmp_repo/library/implementations" "$pkgs_dir"
  run_bounded_git_at "$tmp_repo" add --force -A -- .
  c0_tree="$(run_bounded_git_at "$tmp_repo" write-tree)" || die "failed to write replay framework base tree"
  valid_oid "$c0_tree" || die "invalid replay framework base tree oid"
  [ -z "$(git_io_tree_entry_info "$tmp_repo" "$c0_tree" "library/implementations")" ] || die "unexpected library/implementations in replay base tree"
  c0_msg="$(printf 'requalify base framework\n\nFramework-Checkout-Commit: %s\nFramework-Checkout-Tree: %s\n' "$checkout_oid" "$checkout_tree")"
  c0_oid="$(install_commit_tree "$tmp_repo" "$c0_tree" "" "$c0_msg")"
  valid_oid "$c0_oid" || die "invalid replay framework base commit oid"
  run_bounded_git_at "$tmp_repo" update-ref HEAD "$c0_oid"

  r_prev="$c0_oid"
  r_prev_tree="$c0_tree"
  lineage_lines="$work/lineage-entries.jsonl"
  : > "$lineage_lines"
  for ((i = 0; i < ${#pkg_keys[@]}; i++)); do
    key="${pkg_keys[$i]}"
    src_commit="${pkg_src_commits[$i]}"
    src_parent="${pkg_src_parents[$i]}"
    src_tree="${pkg_src_trees[$i]}"
    pkg_tree="${pkg_tree_oids[$i]}"
    expected_pkg_info="040000 tree $pkg_tree"$'\t'"library/implementations/$key"

    set_step_deadline
    mkdir -p -- "$tmp_repo/library/implementations"
    [ ! -L "$pkgs_dir/$key" ] && [ -d "$pkgs_dir/$key" ] || die "missing exported package directory: $key"
    mv -- "$pkgs_dir/$key" "$tmp_repo/library/implementations/$key"
    run_bounded_git_at "$tmp_repo" add --force -- "library/implementations/$key"
    r_cur_tree="$(run_bounded_git_at "$tmp_repo" write-tree)" || die "failed to write replay tree for $key"
    valid_oid "$r_cur_tree" || die "invalid replay tree oid for $key"
    r_pkg_info="$(git_io_tree_entry_info "$tmp_repo" "$r_cur_tree" "library/implementations/$key")"
    [ "$r_pkg_info" = "$expected_pkg_info" ] || die "replay package tree mismatch for $key"
    r_msg="$(printf 'requalify library/implementations/%s\n\nPackage-Key: %s\nSource-Commit: %s\nSource-Parent: %s\nSource-Tree: %s\nPackage-Tree: %s\nFramework-Checkout-Commit: %s\nFramework-Checkout-Tree: %s\n' \
      "$key" "$key" "$src_commit" "$src_parent" "$src_tree" "$pkg_tree" "$checkout_oid" "$checkout_tree")"
    r_cur="$(install_commit_tree "$tmp_repo" "$r_cur_tree" "$r_prev" "$r_msg")"
    valid_oid "$r_cur" || die "invalid replay commit oid for $key"

    admitted_count=$((admitted_count + 1))
    pf_json="$(run_bounded env EVOLVE_DEADLINE="$effective_deadline" "$tmp_repo/evolve" preflight "$r_prev" "$r_cur")" || die "replay preflight failed: $key ($src_commit)"
    jq -e --arg key "$key" --arg base "$r_prev" --arg head "$r_cur" \
      '.lane == "implementation" and .key == $key and .base == $base and .head == $head' <<< "$pf_json" >/dev/null || die "invalid replay preflight output: $key"
    admit_json="$(run_bounded env EVOLVE_DEADLINE="$effective_deadline" "$tmp_repo/evolve" admit "$stage_out" "$r_prev" "$r_cur")" || die "replay admit failed: $key ($src_commit)"
    jq -e --argjson gen "$admitted_count" --arg base "$r_prev" --arg head "$r_cur" \
      '.accepted == true and .generation == $gen and .base == $base and .head == $head and (.member | type == "string" and length == 64) and (.law | type == "string" and length == 64) and (.artifact | type == "string" and length == 64) and (.snapshot | type == "string" and length == 64) and (.receipt_sha256 | type == "string" and length == 64)' <<< "$admit_json" >/dev/null || die "invalid replay admit output: $key"
    remaining_budget >/dev/null

    jq -cn \
      --argjson gen "$admitted_count" \
      --arg key "$key" \
      --arg src_commit "$src_commit" \
      --arg src_parent "$src_parent" \
      --arg src_tree "$src_tree" \
      --arg pkg_tree "$pkg_tree" \
      --arg replay_base "$r_prev" \
      --arg replay_head "$r_cur" \
      --arg replay_base_tree "$r_prev_tree" \
      --arg replay_head_tree "$r_cur_tree" \
      --argjson admit "$admit_json" \
      '{
        generation: $gen,
        key: $key,
        source_commit: $src_commit,
        source_parent: $src_parent,
        source_tree: $src_tree,
        package_tree: $pkg_tree,
        replay_base: $replay_base,
        replay_head: $replay_head,
        replay_base_tree: $replay_base_tree,
        replay_head_tree: $replay_head_tree,
        member: $admit.member,
        law: $admit.law,
        artifact: $admit.artifact,
        snapshot: $admit.snapshot,
        receipt_sha256: $admit.receipt_sha256
      }' >> "$lineage_lines"

    run_bounded_git_at "$tmp_repo" update-ref HEAD "$r_cur"
    r_prev="$r_cur"
    r_prev_tree="$r_cur_tree"
  done

  [ -z "$(find "$pkgs_dir" -mindepth 1 -print -quit)" ] || die "unreplayed package remaining"
  r_tree="$(git_io_commit_tree "$tmp_repo" "$r_prev")"
  [ "$r_tree" = "$checkout_tree" ] || die "replay tree coverage mismatch"
  r_impl_info="$(git_io_tree_entry_info "$tmp_repo" "$r_tree" "library/implementations")"
  [ -n "$r_impl_info" ] && [ "$r_impl_info" = "$impl_root_info" ] || die "replay implementation tree mismatch"
  [ ! -L "$stage_out/.evolve" ] && [ -d "$stage_out/.evolve" ] && [ ! -L "$stage_out/.evolve/state.json" ] && [ -f "$stage_out/.evolve/state.json" ] || die "missing cold store state"
  jq -e --argjson n "$admitted_count" --slurpfile lin "$lineage_lines" \
    'type == "object"
     and .generation == $n
     and (.entries | type == "array" and length == $n)
     and (.records | type == "object" and length == $n)
     and ($lin | length == $n)
     and ([range(0; $n) as $i | ($lin[$i].member == (.entries[$n - 1 - $i][0])) and (.records[$lin[$i].member].receipt_sha256 == $lin[$i].receipt_sha256)] | all)' \
    "$stage_out/.evolve/state.json" >/dev/null || die "cold store admitted state mismatch"

  jq -r '.entries[] as $e | .records[$e[0]] as $r | [$e[3], $r.receipt_sha256, $r.proof_manifest_sha256] | @tsv' \
    "$stage_out/.evolve/state.json" > "$work/store-files.tsv"
  while IFS=$'\t' read -r art_hex rcp_hex prf_hex; do
    [ ! -L "$stage_out/.evolve/images/$art_hex" ] && [ -f "$stage_out/.evolve/images/$art_hex" ] && [ -x "$stage_out/.evolve/images/$art_hex" ] || die "missing cold store image: $art_hex"
    [ ! -L "$stage_out/.evolve/receipts/$rcp_hex" ] && [ -f "$stage_out/.evolve/receipts/$rcp_hex" ] || die "missing cold store receipt: $rcp_hex"
    [ ! -L "$stage_out/.evolve/proofs/$prf_hex" ] && [ -f "$stage_out/.evolve/proofs/$prf_hex" ] || die "missing cold store proof: $prf_hex"
    checked_files=$((checked_files + 1))
  done < "$work/store-files.tsv"
  [ "$checked_files" -eq "$admitted_count" ] || die "cold store artifact count mismatch"

  jq -n \
    --arg checkout_commit "$checkout_oid" \
    --arg checkout_tree "$checkout_tree" \
    --arg framework_base_commit "$c0_oid" \
    --arg framework_base_tree "$c0_tree" \
    --arg final_replay_commit "$r_prev" \
    --arg final_replay_tree "$r_tree" \
    --arg implementations_tree "$impl_tree_oid" \
    --slurpfile admissions "$lineage_lines" \
    '{
      schema: "evolve.local.replay.lineage.v1",
      checkout_commit: $checkout_commit,
      checkout_tree: $checkout_tree,
      framework_base_commit: $framework_base_commit,
      framework_base_tree: $framework_base_tree,
      final_replay_commit: $final_replay_commit,
      final_replay_tree: $final_replay_tree,
      implementations_tree: $implementations_tree,
      admissions: $admissions
    }' > "$work/lineage.json"
  install -m 0600 -- "$work/lineage.json" "$stage_out/.evolve/lineage.json"
  [ -z "$(find "$stage_out" \( -name '.tmp-*' -o -name '.evolve.*' -o -name '*grant*' \) -print -quit)" ] || die "unexpected partial output or grant in cold store"
  remaining_budget >/dev/null
}
