#!/usr/bin/env bash

sandbox() {
  bwrap --unshare-all --die-with-parent --new-session --clearenv \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/sbin /sbin \
    --symlink usr/lib /lib --symlink usr/lib64 /lib64 --ro-bind-try /etc/ld.so.cache /etc/ld.so.cache \
    --dev /dev --proc /proc --tmpfs /tmp \
    --ro-bind "$PWD" "$PWD" --ro-bind "$sdk" "$sdk" --bind "$scratch" "$scratch" --chdir "$PWD" \
    --setenv PATH /usr/local/bin:/usr/bin --setenv HOME "$scratch" --setenv LC_ALL C.UTF-8 \
    --setenv EVOLVE_SDK_DIR "$sdk" --setenv EVOLVE_HOME "$scratch/home" --setenv TMPDIR "$scratch/tmp" \
    --setenv EVOLVE_HOST "${EVOLVE_HOST:-}" \
    "$@"
}
