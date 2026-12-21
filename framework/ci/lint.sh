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
elif command -v bun >/dev/null; then
    bun -e 'for (const f of process.argv.slice(1)) Bun.YAML.parse(await Bun.file(f).text())' .github/workflows/*.yml
else
    yamllint -d relaxed .github/workflows/*.yml
fi
