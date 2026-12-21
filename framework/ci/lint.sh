set -euo pipefail
bash -n evolve
while IFS= read -r -d '' path; do
    case "$path" in
        *.mjs) node --check "$path" ;;
        *.sh) bash -n "$path" ;;
        *.json) jq -e 'type == "object" or type == "array"' "$path" >/dev/null ;;
    esac
done < <(find framework library examples tests -type f -print0)
node framework/ci/lint.mjs
if command -v ruby >/dev/null; then
    ruby -ryaml -e 'ARGV.each { |f| YAML.safe_load_file(f) }' .github/workflows/*.yml
else
    python3 -B -c 'import sys,yaml
for path in sys.argv[1:]:
    yaml.safe_load(open(path, encoding="utf-8"))' .github/workflows/*.yml
fi
