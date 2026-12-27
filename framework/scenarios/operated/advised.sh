here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
"$EVOLVE" -L "$here/../ranged/library" -L "$here/../candidates/library" admit capped plans 2>&1 | grep -E '^(evolve:|\(verified)'
