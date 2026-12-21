#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd -- "$repo_root"

die() { echo "$1" >&2; exit 1; }

not_symlink() {
  local p="$1"
  while [ "${#p}" -gt 1 ] && [ "${p%/}" != "$p" ]; do p="${p%/}"; done
  [ ! -L "$p" ]
}

for req_cmd in bash node jq iconv sha256sum; do
  command -v "$req_cmd" >/dev/null 2>&1 || die "missing required command: $req_cmd"
done

check_text() {
  local f="$1" raw clean
  raw="$(wc -c < "$f")"
  clean="$(LC_ALL=C tr -d '\0' < "$f" | wc -c)"
  [ "$raw" -eq "$clean" ] || die "disallowed NUL byte in $f"
  iconv -f UTF-8 -t UTF-8 "$f" >/dev/null 2>&1 || die "invalid UTF-8 text in $f"
}

check_rt() {
  check_text "$1"
  ! LC_ALL=C grep -q -F -e '//' -e '/*' -e '*/' -- "$1" || die "disallowed comment in $1"
}

check_antt() {
  check_text "$1"
  ! LC_ALL=C grep -q -F -e '--' -e '{-' -e '-}' -e '//' -e '/*' -e '*/' -- "$1" || die "disallowed comment in $1"
}

check_yaml() {
  check_text "$1"
  ! LC_ALL=C grep -q $'^\t' -- "$1" || die "disallowed tab indentation in $1"
  if command -v python3 >/dev/null 2>&1 && python3 -B -c 'import yaml' >/dev/null 2>&1; then
    PYTHONDONTWRITEBYTECODE=1 python3 -B -c 'import sys, yaml
s = open(sys.argv[1], encoding="utf-8", newline="").read()
yaml.safe_load(s)
p = 0
for t in yaml.scan(s, Loader=yaml.SafeLoader):
    if "#" in s[p:t.start_mark.index] or (isinstance(t, yaml.ScalarToken) and t.style in ("|", ">") and "#" in s[t.start_mark.index:t.end_mark.index].split("\n", 1)[0]):
        sys.exit(f"disallowed comment in {sys.argv[1]}")
    p = max(p, t.end_mark.index)
if "#" in s[p:]:
    sys.exit(f"disallowed comment in {sys.argv[1]}")' "$1"
  elif command -v ruby >/dev/null 2>&1; then
    ruby -ryaml -e 'YAML.load_file(ARGV[0])' "$1"
  else
    die "missing YAML parser for $1"
  fi
}

check_python() {
  check_text "$1"
  command -v python3 >/dev/null 2>&1 || die "missing python3 for $1"
  PYTHONDONTWRITEBYTECODE=1 python3 -B -c 'import ast, io, sys, tokenize
b = open(sys.argv[1], "rb").read()
ast.parse(b, sys.argv[1])
for t in tokenize.tokenize(io.BytesIO(b).readline):
    if t.type == tokenize.COMMENT and not (t.start == (1, 0) and t.string.startswith("#!") and "#" not in t.string[2:]):
        sys.exit(f"disallowed comment in {sys.argv[1]}:{t.start[0]}")' "$1"
}

check_shell() {
  check_text "$1"
  bash -n "$1"
  local pp orig_h pp_h shebang=0 first_line
  pp="$(bash --pretty-print "$1")" || die "invalid shell syntax in $1"
  orig_h="$(LC_ALL=C tr -cd '#' < "$1" | wc -c)"
  pp_h="$(LC_ALL=C tr -cd '#' <<< "$pp" | wc -c)"
  IFS= read -r first_line < "$1" || true
  if [[ "$first_line" == '#!'* ]] && [[ "${first_line#\#!}" != *'#'* ]]; then
    shebang=1
  fi
  [ "$((orig_h - shebang))" -le "$pp_h" ] || die "disallowed comment in $1"
}

check_js() {
  check_text "$1"
  node --check "$1"
  node --expose-internals -e 'const fs = require("node:fs");
const acorn = require("internal/deps/acorn/acorn/dist/acorn");
const s = fs.readFileSync(process.argv[1], "utf8");
acorn.parse(s, {
  ecmaVersion: "latest",
  sourceType: "module",
  allowHashBang: true,
  onComment: (blk, txt, start) => {
    if (!(start === 0 && !blk && s.startsWith("#!") && !/(\/\/|\/\*)/.test(txt))) {
      console.error(`disallowed comment in ${process.argv[1]}`);
      process.exit(1);
    }
  },
});' "$1"
}

check_json() {
  check_text "$1"
  ! LC_ALL=C grep -q -F -e '//' -e '/*' -e '*/' -- "$1" || die "disallowed comment in $1"
  jq -e 'type == "object"' "$1" >/dev/null 2>&1 || die "invalid JSON object in $1"
}

valid_key_name() {
  [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]] && [[ "$1" != *..* ]] && [[ "$1" != *. ]]
}

valid_stem() {
  [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$ ]]
}

check_crate_file() {
  case "$1" in
    *.md) [[ "$1" != */* ]] || die "disallowed nested doc: $1"; check_text "$2" ;;
    src/*.rt) check_rt "$2" ;;
    specs/*.antt|proofs/*.antt|lemmas/*.antt) check_antt "$2" ;;
    *) die "disallowed crate file: $2" ;;
  esac
}

not_symlink "$repo_root" && [ -d "$repo_root" ] || die "invalid repository root"
for req_dir in .github framework library; do
  not_symlink "$req_dir" && [ -d "$req_dir" ] || die "missing directory: $req_dir"
done

while IFS= read -r -d '' top; do
  name="${top#./}"
  case "$name" in
    .git) continue ;;
    .github|framework|library) [ -d "$name" ] || die "invalid directory: $name" ;;
    .gitignore|LICENSE|LICENSE.txt|NOTICE|NOTICE.txt|*.md)
      [ -f "$name" ] || die "invalid root file: $name"
      check_text "$name"
      ;;
    evolve) [ -f "$name" ] && [ -x "$name" ] || die "invalid root executable: $name"; check_shell "$name" ;;
    *) die "disallowed top-level entry: $name" ;;
  esac
done < <(find . -mindepth 1 -maxdepth 1 -print0)

bad_type="$(find . -path './.git' -prune -o -not -type f -not -type d -print -quit)"
[ -z "$bad_type" ] || die "disallowed non-regular/non-dir entry: $bad_type"

bad_artifact="$(find .github framework library \( \
  -name '__pycache__' -o -name 'bazel-out' -o -name 'target' \
  -o -name '*.pyc' -o -name '*.pyo' -o -name '*.o' -o -name '*.a' -o -name '*.so' -o -name '*.dylib' \
  -o -name '*.rtb' -o -name '*.rti' -o -name '*.rtc' -o -name '*.rtg' \
  -o -name '*.contracts' -o -name '*.theorem' -o -name '*.verdict' \
  -o -name '*.orig' -o -name '*.rej' -o -name '*.bak' -o -name '*.tmp' -o -name '*~' -o -name '.DS_Store' \
  -o -name 'source-hashes.txt' -o -name 'proof-hashes.txt' -o -name 'build-commands.txt' -o -name 'evolve' \
\) -print -quit)"
[ -z "$bad_artifact" ] || die "disallowed legacy artifact: $bad_artifact"

while IFS= read -r -d '' exec_file; do
  case "$exec_file" in
    *.sh|*.py|*.mjs) ;;
    *) die "unexpected executable file: $exec_file" ;;
  esac
done < <(find .github framework library -type f -perm /111 -print0)

while IFS= read -r -d '' d; do
  case "$d" in
    .github|.github/workflows|framework|framework/bench|framework/ci|framework/launch) ;;
    framework/entry|framework/entry/src|framework/entry/proofs) ;;
    framework/connector|framework/connector/bootstrap|framework/connector/bootstrap/src|framework/connector/bootstrap/proofs|framework/connector/candidate|framework/connector/candidate/src|framework/connector/candidate/proofs) ;;
    framework/contracts) ;;
    framework/contracts/*)
      sub="${d#framework/contracts/}"; crate="${sub%%/*}"
      [[ "$crate" =~ ^[a-z][a-z0-9_]*$ ]] || die "invalid contracts crate: $d"
      case "${sub#"$crate"}" in ""|/src|/specs|/proofs|/lemmas|/specs/*|/proofs/*|/lemmas/*) ;; *) die "disallowed directory in contracts: $d" ;; esac
      ;;
    framework/registry|framework/objective|framework/authority) ;;
    framework/registry/*|framework/objective/*|framework/authority/*)
      case "${d#framework/*/}" in src|specs|proofs|lemmas|specs/*|proofs/*|lemmas/*) ;; *) die "disallowed directory in caller crate: $d" ;; esac
      ;;
    library|library/src|library/specs|library/proofs|library/implementations) ;;
    library/implementations/*)
      sub="${d#library/implementations/}"; key="${sub%%/*}"
      valid_key_name "$key" || die "invalid implementation KEY directory: $d"
      case "${sub#"$key"}" in ""|/src|/proofs|/specs|/lemmas) ;; *) die "disallowed nested directory in implementation bundle: $d" ;; esac
      ;;
    *) die "disallowed directory: $d" ;;
  esac
done < <(find .github framework library -type d -print0)

wf_count=0
py_lines=0
while IFS= read -r -d '' f; do
  case "$f" in
    .github/CODEOWNERS|framework/entry/*.md|framework/connector/*.md) check_text "$f" ;;
    .github/workflows/*.yml|.github/workflows/*.yaml)
      [[ "${f#.github/workflows/}" != */* ]] || die "disallowed nested workflow: $f"
      [ -s "$f" ] || die "empty workflow: $f"
      wf_count=$((wf_count + 1)); check_yaml "$f"
      ;;
    framework/ci/*.json) check_json "$f" ;;
    framework/ci/*.mjs|framework/bench/*.mjs) check_js "$f" ;;
    framework/ci/*.sh|framework/bench/*.sh|framework/entry/*.sh|framework/connector/*.sh) check_shell "$f" ;;
    framework/launch/*.py|framework/bench/*.py) check_python "$f"; py_lines=$((py_lines + $(awk 'END{print NR}' "$f"))) ;;
    framework/entry/src/*.rt|framework/connector/bootstrap/src/*.rt|framework/connector/candidate/src/*.rt|library/src/*.rt) check_rt "$f" ;;
    framework/entry/proofs/*.antt|framework/connector/bootstrap/proofs/*.antt|framework/connector/candidate/proofs/*.antt|library/specs/*.antt|library/proofs/*.antt) check_antt "$f" ;;
    framework/contracts/*/*) sub="${f#framework/contracts/}"; check_crate_file "${sub#*/}" "$f" ;;
    framework/registry/*|framework/objective/*|framework/authority/*) check_crate_file "${f#framework/*/}" "$f" ;;
    library/implementations/*/*)
      sub="${f#library/implementations/}"; rel="${sub#*/}"
      case "$rel" in
        manifest.json) check_json "$f" ;;
        src/*.rt)
          stem="${rel#src/}"; stem="${stem%.rt}"
          [[ "$stem" != */* ]] && valid_stem "$stem" || die "invalid implementation source: $f"
          check_rt "$f"
          ;;
        proofs/*.antt|specs/*.antt|lemmas/*.antt)
          stem="${rel#*/}"; stem="${stem%.antt}"
          [[ "$stem" != */* ]] && valid_stem "$stem" || die "invalid implementation proof/spec: $f"
          check_antt "$f"
          ;;
        *) die "disallowed file in implementation bundle: $f" ;;
      esac
      ;;
    *) die "disallowed file role: $f" ;;
  esac
done < <(find .github framework library -type f -print0)

[ "$wf_count" -gt 0 ] || die "missing workflow files"
[ "$py_lines" -ge 0 ] && [ "$py_lines" -le 1000 ] || die "python line budget exceeded ($py_lines)"
if command -v actionlint >/dev/null 2>&1; then
  actionlint -ignore 'label.+graphide' .github/workflows/* >&2
fi

while IFS= read -r -d '' f; do
  ! LC_ALL=C grep -q -E 'library/implementations/[A-Za-z0-9._-]' -- "$f" || die "hard-coded implementation path in $f"
  case "$f" in
    framework/ci/*) ;;
    *) ! LC_ALL=C grep -q -E '[m]anifest\.json' -- "$f" || die "untrusted manifest reference in $f" ;;
  esac
done < <(find framework -type f \( -name '*.sh' -o -name '*.py' -o -name '*.mjs' -o -name '*.rt' -o -name '*.antt' \) -print0)

while IFS= read -r -d '' f; do
  ! LC_ALL=C grep -q -E '[0-9a-fA-F]{64}' -- "$f" || die "unexpected 64-hex identity constant in $f"
done < <(find framework/launch framework/registry framework/objective framework/authority framework/contracts framework/entry/src framework/connector/bootstrap framework/connector/candidate library/src -type f -print0)
