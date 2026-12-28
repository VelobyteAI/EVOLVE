#!/usr/bin/env bash

sandbox() {
  local setting
  local -a own=()
  for setting in "${prover_settings[@]}"; do own+=(--ro-bind "${!setting}" "${!setting}" --setenv "$setting" "${!setting}"); done
  bwrap --unshare-all --die-with-parent --new-session --clearenv \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/sbin /sbin \
    --symlink usr/lib /lib --symlink usr/lib64 /lib64 --ro-bind-try /etc/ld.so.cache /etc/ld.so.cache \
    --dev /dev --proc /proc --tmpfs /tmp \
    --ro-bind "$PWD" "$PWD" --ro-bind "$sdk" "$sdk" --bind "$scratch" "$scratch" --chdir "$PWD" \
    --setenv PATH /usr/local/bin:/usr/bin --setenv HOME "$scratch" --setenv LC_ALL C.UTF-8 \
    --setenv EVOLVE_SDK_DIR "$sdk" --setenv EVOLVE_HOME "$scratch/home" --setenv TMPDIR "$scratch/tmp" \
    --setenv EVOLVE_ENGINES "" --setenv EVOLVE_FROM_NOTHING 1 --setenv EVOLVE_HOST "${EVOLVE_HOST:-}" "${own[@]}" \
    "$@"
}

sandbox_help() {
  printf 'what others wrote is proved in isolation, and that cannot be had here, so nothing was added.\n'
  if ! command -v bwrap > /dev/null; then
    printf 'Install bubblewrap.\n'
  elif [ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2> /dev/null || true)" = 1 ]; then
    printf 'This system allows namespaces only to programs with an AppArmor profile, which is the default of Ubuntu, and bwrap has none that grants them. Ubuntu has one ready, and its administrator turns it on with three commands:\n  https://github.com/VelobyteAI/EVOLVE/blob/main/docs/guide.md#give-ubuntus-bwrap-a-sandbox\n'
  else
    printf 'bwrap cannot start a namespace here.\n'
  fi
  printf 'To read a package first and decide for yourself: evolve fetch NEW_DIR NAME --unproved\n'
}
