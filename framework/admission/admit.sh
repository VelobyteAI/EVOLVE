#!/usr/bin/env bash
set -euo pipefail

stop() {
  echo "admission: $1" >&2
  exit 1
}

origin() {
  if [ -n "${GH_TOKEN:-}" ]; then
    GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="http.${GITHUB_SERVER_URL}/.extraheader" \
      GIT_CONFIG_VALUE_0="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)" git "$@"
  else
    git "$@"
  fi
}

tip() {
  origin ls-remote origin "refs/heads/$branch" | cut -f1
}

sandbox() {
  bwrap --unshare-all --die-with-parent --new-session --clearenv \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/sbin /sbin \
    --symlink usr/lib /lib --symlink usr/lib64 /lib64 --ro-bind-try /etc/ld.so.cache /etc/ld.so.cache \
    --dev /dev --proc /proc --tmpfs /tmp \
    --ro-bind "$PWD" "$PWD" --ro-bind "$sdk" "$sdk" --bind "$scratch" "$scratch" --chdir "$PWD" \
    --setenv PATH /usr/local/bin:/usr/bin --setenv HOME "$scratch" --setenv LC_ALL C.UTF-8 \
    --setenv EVOLVE_SDK_DIR "$sdk" --setenv EVOLVE_HOME "$scratch/home" --setenv TMPDIR "$scratch/tmp" \
    "$@"
}

report() {
  local body
  body="$(printf '**EVOLVE admission: %s**\n\n```\n%s\n```\n' "$1" "$(printf '%s\n' "$2" | tr -d '`' | tail -n 60 | cut -c1-400)")"
  printf '%s\n' "$body" | sed 's/^/| /'
  printf '%s\n' "$body" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
  [ -z "${GH_TOKEN:-}" ] || gh api -X POST "repos/$GITHUB_REPOSITORY/issues/$pull/comments" -f body="$body" > /dev/null || true
}

main() {
  [ "${GITHUB_ACTIONS:-}" = true ] || stop "this decides a pull request inside GitHub Actions and rewrites its checkout"
  [ "$#" -eq 3 ] || stop "usage: admit.sh PULL HEAD BRANCH"
  pull="$1"
  branch="$3"
  local head="$2" policy="" base now lane tree reply status merged package attempt
  local -a packages=()
  [[ "$pull" =~ ^[1-9][0-9]*$ && "$head" =~ ^[0-9a-f]{40}$ && "$branch" =~ ^[A-Za-z0-9._/-]+$ ]] \
    || stop "malformed request"
  command -v bwrap > /dev/null || stop "the runner has no bubblewrap to isolate verification in"
  sdk="$(cd "${EVOLVE_SDK_DIR:?}" && pwd -P)"
  scratch="$(mktemp -d "${RUNNER_TEMP:-/tmp}/evolve-admission.XXXXXX")"
  trap 'rm -rf "$scratch" || true' EXIT
  mkdir -p "$scratch/tmp"
  sandbox true || stop "bubblewrap cannot start a namespace on this runner, so nothing can be verified in isolation"
  for attempt in 1 2 3 4 5 6; do
    for package in "${packages[@]}"; do
      rm -rf "library/$package"
    done
    base="$(tip)"
    [[ "$base" =~ ^[0-9a-f]{40}$ ]] || stop "no branch $branch"
    origin fetch -q --no-tags origin "$base" "$head"
    git checkout -q --force --detach "$base"
    now="$(git rev-parse "$base:framework" "$base:evolve" "$base:.github" | sha256sum)"
    [ -z "$policy" ] || [ "$policy" = "$now" ] || stop "the framework changed while this ran; run it again"
    policy="$now"
    lane="$(./evolve lane "$base" "$head")"
    if [[ "$lane" != machine\ * ]]; then
      report "left for review" "${lane#review }"
      return 0
    fi
    read -r -a packages <<< "${lane#machine }"
    for package in "${packages[@]}"; do
      [[ "$package" =~ ^[a-z][a-z0-9_]*$ ]] || stop "malformed package name"
      git checkout -q "$head" -- "library/$package"
    done
    tree="$(git write-tree)"
    if ! reply="$(sandbox ./evolve lint 2>&1)"; then
      report "refused" "$reply"
      return 1
    fi
    status=0
    reply="$(sandbox ./evolve admit --eligible "${packages[@]}" 2>&1)" || status=$?
    if [ "$status" -eq 3 ]; then
      report "left for review" "$reply"
      return 0
    fi
    if [ "$status" -ne 0 ]; then
      report "refused" "$reply"
      return 1
    fi
    for package in "${packages[@]}"; do
      if ! grep -qx "(verified $package)" <<< "$reply"; then
        report "refused" "the verification did not confirm $package"
        return 1
      fi
    done
    [ "$(tip)" = "$base" ] || continue
    if [ "${EVOLVE_ADMISSION_PAUSED:-}" = true ]; then
      report "verified, and publication is paused" "$reply"
      return 0
    fi
    if [ "$(gh api "repos/$GITHUB_REPOSITORY/pulls/$pull" --jq .base.ref)" != "$branch" ]; then
      report "refused" "the pull request no longer targets $branch"
      return 1
    fi
    if ! merged="$(gh api -X PUT "repos/$GITHUB_REPOSITORY/pulls/$pull/merge" -f sha="$head" \
      -f merge_method=squash -f commit_title="Admit ${packages[*]} (#$pull)" \
      -f commit_message="Verified against $base by the admission workflow." --jq .sha)"; then
      [ "$(tip)" = "$base" ] || continue
      report "verified, and GitHub declined the merge" "$reply"
      return 1
    fi
    origin fetch -q --no-tags origin "$merged" || true
    if [ "$(git rev-parse "$merged^" 2> /dev/null)" != "$base" ] \
      || [ "$(git rev-parse "$merged^{tree}" 2> /dev/null)" != "$tree" ]; then
      report "MERGED A TREE THAT WAS NOT VERIFIED" "merge $merged; verified base $base and tree $tree"
      return 1
    fi
    report "admitted as $merged" "$reply"
    return 0
  done
  stop "the base branch kept moving"
}

main "$@"
