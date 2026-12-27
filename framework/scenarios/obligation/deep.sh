here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
"$EVOLVE" ask --depth 1 -p "$here/problem" -l "$here/fused.log" plan 2>&1
printf 'log\n' | "$EVOLVE" ask -p "$here/problem" -l "$here/fused.log" - 2>&1
