git_io_die() {
  echo "$1" >&2
  exit 1
}

git_io_not_symlink() {
  local p="$1"
  while [ "${#p}" -gt 1 ] && [ "${p%/}" != "$p" ]; do p="${p%/}"; done
  [ ! -L "$p" ]
}

git_io_safe_git() {
  local repo="$1"
  shift
  GIT_TERMINAL_PROMPT=0 \
  GIT_ASKPASS=/bin/false \
  GIT_CONFIG_GLOBAL=/dev/null \
  GIT_CONFIG_NOSYSTEM=1 \
  git -C "$repo" \
    -c safe.directory="$repo" \
    -c core.autocrlf=false \
    -c core.symlinks=false \
    -c core.quotePath=false \
    -c core.fsmonitor=false \
    -c diff.renames=false \
    -c diff.renameLimit=0 \
    -c diff.mnemonicPrefix=false \
    "$@"
}

git_io_verify_repo() {
  local repo="$1" top resolved_repo
  git_io_not_symlink "$repo" && [ -d "$repo" ] || git_io_die "invalid repository directory"
  resolved_repo="$(cd -- "$repo" && pwd -P)"
  top="$(git_io_safe_git "$resolved_repo" rev-parse --show-toplevel 2>/dev/null)" || git_io_die "not a git repository: $resolved_repo"
  [ "$top" = "$resolved_repo" ] || git_io_die "repository root mismatch: $top != $resolved_repo"
}

git_io_valid_ref_arg() {
  local ref="$1"
  [ -n "$ref" ] || return 1
  case "$ref" in
    -*|*..*) return 1 ;;
  esac
  [[ ! "$ref" =~ [[:space:][:cntrl:]] ]]
}

git_io_resolve_ancestral_pair() {
  local gi_repo="$1" gi_base_ref="$2" gi_head_ref="$3"
  local -n _gi_base_oid="$4" _gi_head_oid="$5"
  git_io_valid_ref_arg "$gi_base_ref" || git_io_die "invalid BASE ref"
  git_io_valid_ref_arg "$gi_head_ref" || git_io_die "invalid HEAD ref"
  _gi_base_oid="$(git_io_safe_git "$gi_repo" rev-parse --verify --quiet --end-of-options "${gi_base_ref}^{commit}")" || git_io_die "unresolved BASE commit: $gi_base_ref"
  _gi_head_oid="$(git_io_safe_git "$gi_repo" rev-parse --verify --quiet --end-of-options "${gi_head_ref}^{commit}")" || git_io_die "unresolved HEAD commit: $gi_head_ref"
  [[ "$_gi_base_oid" =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]] || git_io_die "invalid resolved BASE oid"
  [[ "$_gi_head_oid" =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]] || git_io_die "invalid resolved HEAD oid"
  git_io_safe_git "$gi_repo" merge-base --is-ancestor "$_gi_base_oid" "$_gi_head_oid" || git_io_die "BASE is not an ancestor of HEAD"
}

git_io_diff_raw() {
  local repo="$1" base_oid="$2" head_oid="$3" out_file="$4"
  git_io_safe_git "$repo" diff-tree -r --raw -z --no-renames "$base_oid" "$head_oid" > "$out_file"
}

git_io_list_tree() {
  local repo="$1" tree_oid="$2" out_file="$3"
  shift 3
  git_io_safe_git "$repo" ls-tree -r -l -z --full-tree "$tree_oid" -- "$@" > "$out_file"
}

git_io_list_tree_entries() {
  local repo="$1" tree_oid="$2" out_file="$3"
  git_io_safe_git "$repo" ls-tree -z -- "$tree_oid" > "$out_file"
}

git_io_tree_entry_info() {
  local repo="$1" tree_oid="$2" path="$3" entry=""
  if IFS= read -r -d '' entry < <(git_io_safe_git "$repo" ls-tree -z -- "$tree_oid" "$path"); then
    printf '%s\n' "$entry"
  fi
}

git_io_commit_tree() {
  local repo="$1" commit_oid="$2" tree_oid
  tree_oid="$(git_io_safe_git "$repo" rev-parse --verify --quiet --end-of-options "${commit_oid}^{tree}")" || git_io_die "unresolved commit tree: $commit_oid"
  [[ "$tree_oid" =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]] || git_io_die "invalid resolved tree oid"
  printf '%s\n' "$tree_oid"
}

git_io_export_file() {
  local repo="$1" tree_oid="$2" rel_path="$3" dest="$4"
  local info meta mode obj_type obj_sha path
  git_io_valid_rel_path "$rel_path" || git_io_die "invalid git path: $rel_path"
  info="$(git_io_tree_entry_info "$repo" "$tree_oid" "$rel_path")"
  [ -n "$info" ] || git_io_die "missing git file: $rel_path"
  meta="${info%%$'\t'*}"
  path="${info#*$'\t'}"
  IFS=' ' read -r mode obj_type obj_sha <<< "$meta"
  [ "$path" = "$rel_path" ] || git_io_die "unexpected git path: $path"
  [ "$obj_type" = "blob" ] || git_io_die "disallowed git object type $obj_type at $rel_path"
  [ "$mode" = "100644" ] || [ "$mode" = "100755" ] || git_io_die "disallowed git mode $mode at $rel_path"
  git_io_blob_to_file "$repo" "$obj_sha" "$dest"
}

git_io_blob_size() {
  local repo="$1" blob_oid="$2"
  git_io_safe_git "$repo" cat-file -s "$blob_oid"
}

git_io_blob_to_file() {
  local repo="$1" blob_oid="$2" dest="$3"
  git_io_safe_git "$repo" cat-file blob "$blob_oid" > "$dest"
}

git_io_valid_rel_path() {
  local rel="$1" seg
  local -a parts=()
  [ -n "$rel" ] || return 1
  [[ "$rel" != /* ]] || return 1
  [[ "$rel" != */ ]] || return 1
  [[ "$rel" != *//* ]] || return 1
  IFS='/' read -r -a parts <<< "$rel"
  for seg in "${parts[@]}"; do
    case "$seg" in
      ""|"."|".."|".git") return 1 ;;
    esac
  done
  return 0
}

git_io_export_tree() {
  local repo="$1" tree_oid="$2" dest_dir="$3"
  shift 3
  local list_file shas_file entry meta mode obj_type obj_sha path perm
  local -a exp_paths=() exp_shas=() exp_perms=()
  git_io_not_symlink "$dest_dir" && [ -d "$dest_dir" ] || git_io_die "invalid export directory"
  list_file="$(mktemp "$dest_dir/.ls-tree.XXXXXX")"
  shas_file="$(mktemp "$dest_dir/.shas.XXXXXX")"
  if [ "$#" -gt 0 ]; then
    git_io_safe_git "$repo" ls-tree -r -z --full-tree "$tree_oid" -- "$@" > "$list_file"
  else
    git_io_safe_git "$repo" ls-tree -r -z --full-tree "$tree_oid" > "$list_file"
  fi
  while IFS= read -r -d '' entry; do
    meta="${entry%%$'\t'*}"
    path="${entry#*$'\t'}"
    IFS=' ' read -r mode obj_type obj_sha <<< "$meta"
    [ "$obj_type" = "blob" ] || { rm -f -- "$list_file" "$shas_file"; git_io_die "disallowed git object type $obj_type at $path"; }
    case "$mode" in
      100644) perm="0644" ;;
      100755) perm="0755" ;;
      *) rm -f -- "$list_file" "$shas_file"; git_io_die "disallowed git mode $mode at $path" ;;
    esac
    git_io_valid_rel_path "$path" || { rm -f -- "$list_file" "$shas_file"; git_io_die "invalid git path: $path"; }
    exp_paths+=("$path")
    exp_shas+=("$obj_sha")
    exp_perms+=("$perm")
    printf '%s\n' "$obj_sha" >> "$shas_file"
  done < "$list_file"
  if [ "${#exp_paths[@]}" -gt 0 ]; then
    git_io_safe_git "$repo" cat-file --batch < "$shas_file" | python3 -B -c '
import os, sys
dest, list_path = sys.argv[1], sys.argv[2]
raw = open(list_path, "rb").read()
entries = [e for e in raw.split(b"\x00") if e]
stdin = sys.stdin.buffer
for entry in entries:
    meta, rel_b = entry.split(b"\t", 1)
    mode_b, obj_type_b, sha_b = meta.split(b" ")
    rel = rel_b.decode("utf-8")
    hdr = stdin.readline()
    parts = hdr.rstrip(b"\n").split(b" ")
    if len(parts) != 3 or parts[0] != sha_b or parts[1] != b"blob":
        raise SystemExit(f"unexpected cat-file header: {hdr!r}")
    size = int(parts[2])
    out_path = os.path.join(dest, rel)
    parent = os.path.dirname(out_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    rem = size
    with open(out_path, "wb") as f:
        while rem > 0:
            chunk = stdin.read(min(rem, 65536))
            if not chunk:
                raise SystemExit("unexpected EOF in git cat-file --batch")
            f.write(chunk)
            rem -= len(chunk)
    nl = stdin.read(1)
    if nl != b"\n":
        raise SystemExit("missing trailing newline in git cat-file --batch")
    os.chmod(out_path, 0o755 if mode_b == b"100755" else 0o644)
if stdin.read(1):
    raise SystemExit("trailing bytes in git cat-file --batch")
' "$dest_dir" "$list_file"
  fi
  rm -f -- "$list_file" "$shas_file"
}
