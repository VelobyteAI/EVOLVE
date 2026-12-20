#!/usr/bin/env bash
set -euo pipefail
: "${RUNNER_TEMP:?CI temporary storage required}"
: "${GITHUB_ENV:?CI environment file required}"
: "${GH_TOKEN:?Repository read access required}"
asset=https://api.github.com/repos/VelobyteAI/EVOLVE/releases/assets/911383185
archive=$(mktemp "$RUNNER_TEMP/rattle.XXXXXXXX.zst")
printf 'Authorization: Bearer %s\n' "$GH_TOKEN" | curl --disable --fail --silent --show-error \
    --location --proto '=https' --retry 3 --max-time 180 --max-filesize 38008898 \
    --header @- --header 'Accept: application/octet-stream' "$asset" --output "$archive"
printf 'EVOLVE_RATTLE_ARCHIVE=%s\n' "$archive" >> "$GITHUB_ENV"
