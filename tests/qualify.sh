set -euo pipefail
bash framework/ci/lint.sh
if [[ "${EVOLVE_CHECK_PREPARED:-}" = 1 ]]; then bash tests/prepared.sh; fi
bash tests/foundation.sh
node --test --test-concurrency=1 tests/*.test.mjs
node tests/rehearse.mjs
