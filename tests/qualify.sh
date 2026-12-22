set -euo pipefail
bash framework/ci/lint.sh
if [[ "${EVOLVE_CHECK_PREPARED:-}" = 1 ]]; then bash tests/prepared.sh; fi
bash tests/foundation.sh
node --test --test-concurrency=1 tests/*.test.mjs
node tests/rehearse.mjs
if [[ -n "${EVOLVE_TRIAL_DIR:-}" ]]; then
  for subject in worker program; do
    EVOLVE_CORE_LOG="$EVOLVE_TRIAL_DIR/$subject.log" bash tests/foundation.sh "$EVOLVE_TRIAL_DIR/$subject"
  done
fi
