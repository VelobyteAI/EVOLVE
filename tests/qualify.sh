set -euo pipefail
bash framework/ci/lint.sh
bash tests/foundation.sh
node --test --test-concurrency=1 tests/*.test.mjs
node tests/rehearse.mjs
