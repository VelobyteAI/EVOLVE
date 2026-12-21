valid_key_name() {
  local LC_ALL=C
  local key="$1"
  [[ "$key" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]] || return 1
  [[ "$key" != *..* ]] || return 1
  [[ "$key" != *. ]] || return 1
  return 0
}

valid_stem() {
  local LC_ALL=C
  local stem="$1"
  [[ "$stem" != */* ]] || return 1
  [[ "$stem" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$ ]]
}

check_text() {
  local f="$1" label="${2:-$1}" raw clean
  command -v iconv >/dev/null 2>&1 || die "missing required command: iconv"
  raw="$(wc -c < "$f")"
  clean="$(LC_ALL=C tr -d '\0' < "$f" | wc -c)"
  [ "$raw" -eq "$clean" ] || die "disallowed NUL byte in $label"
  iconv -f UTF-8 -t UTF-8 "$f" >/dev/null 2>&1 || die "invalid UTF-8 text in $label"
}

check_rt() {
  local f="$1" label="${2:-$1}"
  check_text "$f" "$label"
  ! LC_ALL=C grep -q -F -e '//' -e '/*' -e '*/' -- "$f" || die "disallowed comment in $label"
}

check_antt() {
  local f="$1" label="${2:-$1}"
  check_text "$f" "$label"
  ! LC_ALL=C grep -q -F -e '--' -e '{-' -e '-}' -e '//' -e '/*' -e '*/' -- "$f" || die "disallowed comment in $label"
}

check_json() {
  local f="$1" label="${2:-$1}"
  check_text "$f" "$label"
  ! LC_ALL=C grep -q -F -e '//' -e '/*' -e '*/' -- "$f" || die "disallowed comment in $label"
  jq -e 'type == "object"' "$f" >/dev/null 2>&1 || die "invalid JSON object in $label"
}

check_by_kind() {
  local kind="$1" f="$2" label="${3:-$2}"
  case "$kind" in
    rt) check_rt "$f" "$label" ;;
    antt) check_antt "$f" "$label" ;;
    json) check_json "$f" "$label" ;;
    *) die "internal error: unknown kind $kind" ;;
  esac
}

classify_impl_relpath() {
  local rel="$1"
  local -n _cir_kind="$2"
  local stem
  case "$rel" in
    manifest.json)
      _cir_kind="json"
      return 0
      ;;
    src/*.rt)
      stem="${rel#src/}"
      stem="${stem%.rt}"
      valid_stem "$stem" || return 1
      _cir_kind="rt"
      return 0
      ;;
    proofs/*.antt|specs/*.antt|lemmas/*.antt)
      stem="${rel#*/}"
      stem="${stem%.antt}"
      valid_stem "$stem" || return 1
      _cir_kind="antt"
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}
