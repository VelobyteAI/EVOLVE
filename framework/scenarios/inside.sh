stay_inside() {
  local tool
  mkdir -p "$1"
  for tool in gh curl; do
    printf '#!/usr/bin/env bash\nprintf "a test has no %s of its own and asked it for: %%s\\n" "$*" >&2\nexit 1\n' "$tool" > "$1/$tool"
    chmod +x "$1/$tool"
  done
  export PATH="$1:$PATH"
}
