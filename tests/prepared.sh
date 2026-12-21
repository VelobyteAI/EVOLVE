set -euo pipefail
scratch="$(mktemp -d "${TMPDIR:-/tmp}/evolve-prepared.XXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT
kit="/opt/evolve/rattle-3237c1496bb7"
bwrap="${EVOLVE_BWRAP:-/usr/bin/bwrap}"
proof="$(sha256sum "$ANTT" | cut -c1-64)"
"$bwrap" --unshare-all --new-session --die-with-parent --cap-drop ALL --clearenv \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --proc /proc --dev /dev --dir /tools --ro-bind "$(command -v node)" /tools/node \
  --dir "$kit" --ro-bind "$EVOLVE_SDK_DIR" "$kit/sdk" --ro-bind "$EVOLVE_SOURCE" "$kit/source" \
  --ro-bind "$ANTT" "$kit/antt" --ro-bind "$bwrap" "$kit/bwrap" --bind "$scratch" /tmp \
  --dir /project --ro-bind "$PWD/framework" /project/framework --chdir /project \
  --setenv PATH /tools:/usr/bin:/bin --setenv HOME /tmp --setenv TMPDIR /tmp \
  --setenv EVOLVE_PREPARED_ANTT_SHA256 "$proof" --setenv CI true \
  -- bash -euo pipefail -c '
    if EVOLVE_PREPARED_ANTT_SHA256="$(printf "%064d" 0)" bash framework/toolchain/setup.sh /tmp/invalid > /tmp/denied 2>&1; then
      exit 1
    fi
    test ! -e /tmp/invalid
    bash framework/toolchain/setup.sh /tmp/verified
    source /tmp/verified/env
    test -x "$ANTT" && test -x "$EVOLVE_SDK_DIR/rattle" && test -x "$EVOLVE_BWRAP"
    test -d "$EVOLVE_SOURCE/antt/lib"
    "$ANTT" --help > /tmp/usage 2>&1 || grep -q "antt check" /tmp/usage
    echo "Prepared tools verified in a private offline namespace"
  '
