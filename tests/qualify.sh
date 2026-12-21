set -euo pipefail
bash framework/ci/lint.sh
node --test --test-concurrency=1 tests/*.test.mjs
node tests/rehearse.mjs
