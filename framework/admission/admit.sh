#!/usr/bin/env bash
set -euo pipefail

stop() {
  echo "admission: $1" >&2
  exit 1
}

gate="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
[ "$gate" = "$(pwd -P)" ] || export EVOLVE_HOST="$PWD"
source "$gate/framework/admission/sandbox.sh"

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

settled() {
  printf '<!-- evolve decided %s -->' "$1"
}

pick() {
  local number head
  local -a chosen=()
  while read -r number head; do
    [[ "$number" =~ ^[1-9][0-9]*$ && "$head" =~ ^[0-9a-f]{40}$ ]] || continue
    [ "${#chosen[@]}" -lt "$1" ] || break
    ! gh api --paginate "repos/$GITHUB_REPOSITORY/issues/$number/comments?per_page=100" \
      --jq '.[] | select(.user.login == "github-actions[bot]") | .body' | grep -F -- "$(settled "$head")" > /dev/null || continue
    chosen+=("$number")
  done < <(gh api --paginate "repos/$GITHUB_REPOSITORY/pulls?state=open&base=$home&per_page=100" \
    --jq '.[] | select(.draft | not) | "\(.number) \(.head.sha)"' | shuf)
  printf '%s\n' "${chosen[@]}" | sed '/^$/d; s/.*/"&"/' | paste -sd, | sed 's/.*/[&]/' > "$decision"
  [ -s "$decision" ] || printf '[]\n' > "$decision"
  cat "$decision"
}

field() {
  sed -n "s/^$1 //p" "$decision" | head -n 1
}

settle() {
  {
    printf 'verdict %s\npull %s\nhead %s\nbranch %s\nbase %s\ntree %s\npackages %s\n' \
      "$1" "$pull" "$head" "$branch" "$base" "$tree" "${packages[*]}"
    printf '%s\n' "$2" | tr -d '`' | tail -n 60 | cut -c1-400 | sed 's/^/| /'
  } > "$decision"
  sed 's/^/| /' "$decision"
}

report() {
  local body
  body="$(printf '**EVOLVE admission: %s**\n\n```\n%s\n```\n%s\n' "$1" "$(sed -n 's/^| //p' "$decision")" "${2-$(settled "$(field head)")}")"
  printf '%s\n' "$body" | sed 's/^/| /'
  printf '%s\n' "$body" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
  gh api -X POST "repos/$GITHUB_REPOSITORY/issues/$(field pull)/comments" -f body="$body" > /dev/null || true
}

standing() {
  local state draft target
  read -r state draft target < <(gh api "repos/$GITHUB_REPOSITORY/pulls/$pull" --jq '[.state, .draft, .base.ref] | @tsv') || return 1
  if [ "$state" = closed ]; then
    printf 'closed\n'
  elif [ "$state" = open ] && [ "$draft" = true ]; then
    printf 'draft\n'
  elif [ "$state" = open ] && [ "$draft" = false ]; then
    if [ "$target" = "$home" ]; then printf 'wanted\n'; else printf 'elsewhere\n'; fi
  else
    return 1
  fi
}

trusted() {
  local login authors
  authors="$("$gate/evolve" host author)"
  ! grep -qxF '*' <<< "$authors" || return 0
  login="$(gh api "repos/$GITHUB_REPOSITORY/pulls/$pull" --jq .user.login)"
  [[ "$login" =~ ^[A-Za-z0-9-]+$ ]] || return 1
  ! grep -qixF -e "$login" <<< "$authors" || return 0
  [[ "$(gh api "repos/$GITHUB_REPOSITORY/collaborators/$login/permission" --jq .permission)" =~ ^(admin|write)$ ]]
}

decide() {
  local head base="" tree="" lane reply status=0 package shelf state
  local -a packages=()
  pull="$1"
  [[ "$pull" =~ ^[1-9][0-9]*$ ]] || stop "malformed request"
  head="$(gh api "repos/$GITHUB_REPOSITORY/pulls/$pull" --jq .head.sha)"
  branch="$home"
  [[ "$head" =~ ^[0-9a-f]{40}$ && "$branch" =~ ^[A-Za-z0-9._/-]+$ ]] || stop "malformed pull request"
  state="$(standing)" || stop "cannot tell whether the pull request is still wanted"
  case "$state" in
    wanted) ;;
    elsewhere) settle review "the pull request does not target $home"; return 0 ;;
    *) settle withdrawn "the pull request is $state"; return 0 ;;
  esac
  if [ "${2:-}" != asked ] && ! trusted; then
    settle review "nothing was run: the author has no write access here, so someone who has starts admission with the number of this pull request"
    return 0
  fi
  sdk="$(cd "${EVOLVE_SDK_DIR:?}" && pwd -P)"
  scratch="$(mktemp -d "${RUNNER_TEMP:-/tmp}/evolve-admission.XXXXXX")"
  trap 'rm -rf "$scratch" || true' EXIT
  mkdir -p "$scratch/tmp"
  read -r -a prover_settings <<< "$("$gate/evolve" host settings)"
  sandbox true || stop "bubblewrap is missing or cannot start a namespace here, so nothing can be verified in isolation"
  base="$(tip)"
  [[ "$base" =~ ^[0-9a-f]{40}$ ]] || stop "no branch $branch"
  origin fetch -q --no-tags origin "$base" "$head"
  git checkout -q --force --detach "$base"
  [ "$gate" = "$(pwd -P)" ] || [ "$(git rev-parse "HEAD:$(realpath --relative-to "$PWD" "$gate")")" = "$(git -C "$gate" rev-parse HEAD)" ] \
    || stop "$branch moved to another EVOLVE meanwhile"
  shelf="$("$gate/evolve" host library)"
  lane="$("$gate/evolve" lane "$base" "$head")"
  if [[ "$lane" == review\ * ]]; then
    settle review "${lane#review }"
    return 0
  elif [[ "$lane" == config\ * ]]; then
    packages=("${lane#config }")
    [[ "${packages[0]}" =~ ^[A-Za-z0-9_][A-Za-z0-9._/-]*$ ]] || stop "malformed path"
    cp "${packages[0]}" "$scratch/old.config"
    git checkout -q "$head" -- "${packages[0]}"
  else
    read -r -a packages <<< "${lane#machine }"
    for package in "${packages[@]}"; do
      [[ "$package" =~ ^[a-z][a-z0-9_]*$ ]] || stop "malformed package name"
      git checkout -q "$head" -- "$shelf/$package"
    done
  fi
  tree="$(git write-tree)"
  if [ -f "${EVOLVE_KEPT:-}" ]; then
    cp "$EVOLVE_KEPT" "$scratch/proofs"
    sandbox "$gate/evolve" kept "$scratch/proofs"
    rm "$scratch/proofs"
  fi
  sandbox "$gate/evolve" build > /dev/null || stop "EVOLVE itself could not be built here, so nothing was judged and this says nothing about the pull request"
  if ! reply="$(sandbox "$gate/evolve" lint 2>&1)"; then
    settle refused "$reply"
    return 0
  fi
  if [[ "$lane" == config\ * ]]; then
    reply="$(sandbox "$gate/evolve" race "$scratch/old.config" "$PWD/${packages[0]}" 2>&1)" || status=$?
  else
    reply="$(sandbox "$gate/evolve" admit --eligible "${packages[@]}" 2>&1)" || status=$?
  fi
  if [ "$status" -eq 3 ]; then
    settle review "$reply"
    return 0
  fi
  if [ "$status" -ne 0 ]; then
    settle refused "$reply"
    return 0
  fi
  for package in "${packages[@]}"; do
    if [[ "$lane" == config\ * ]]; then package=better; else package="verified $package"; fi
    if ! grep -qx "($package)" <<< "$reply"; then
      settle refused "the verification did not say: $package"
      return 0
    fi
  done
  settle verified "$reply"
}

again() {
  local workflow="${GITHUB_WORKFLOW_REF%%@*}"
  if [ "$round" -ge 6 ]; then
    report "verified, and the pull request or $branch kept moving; push again to start over"
    return 1
  fi
  gh api -X POST "repos/$GITHUB_REPOSITORY/actions/workflows/${workflow##*/}/dispatches" -f ref="$home" -f "inputs[pull]=$pull" -f "inputs[round]=$((round + 1))"
  printf 'the pull request or its base moved, so it is decided again\n'
}

withheld() {
  local state
  state="$(standing)" || stop "cannot tell whether the pull request is still wanted"
  case "$state" in
    wanted) return 1 ;;
    closed) printf 'the pull request is closed, so nothing is merged\n' ;;
    draft) report "the pull request is a draft, so nothing is merged. Mark it ready and it is decided again" "" ;;
    elsewhere) report "refused, since the pull request no longer targets $branch" ;;
  esac
}

tree_of() {
  origin fetch -q --no-tags origin "$1"
  git rev-parse "$1^{tree}"
}

certified() {
  local reply
  [ -n "${EVOLVE_CERTIFIER:-}" ] || return 0
  reply="$(curl -fsS --max-time 30 "$EVOLVE_CERTIFIER/$GITHUB_REPOSITORY/$1")" || return 1
  jq -e --arg head "$1" '.pass == true and .commit == $head' <<< "$reply" > /dev/null
}

beside() {
  local onto="$1" name shelf index made
  local -a added=()
  if [ "$onto" != "$base" ]; then
    git merge-base --is-ancestor "$base" "$onto" || return 1
    read -r -a added <<< "$(field packages)"
    "$gate/evolve" stands "$base" "$onto" "$head" "${added[@]}" >&2 || return 1
  fi
  shelf="$("$gate/evolve" host library)" || return 1
  index="$(mktemp -u)"
  GIT_INDEX_FILE="$index" git read-tree "$onto" || return 1
  for name in $(field packages); do
    if [ "$(git cat-file -t "$head:$shelf/$name" 2> /dev/null)" = tree ]; then
      GIT_INDEX_FILE="$index" git read-tree --prefix="$shelf/$name/" "$head:$shelf/$name"
    else
      [ "$onto" = "$base" ] && git ls-tree "$head" -- "$name" | GIT_INDEX_FILE="$index" git update-index --index-info
    fi || { rm -f "$index"; return 1; }
  done
  made="$(GIT_INDEX_FILE="$index" git write-tree)" || return 1
  rm -f "$index"
  [ "$onto" != "$base" ] || [ "$made" = "$tree" ] || return 1
  printf '%s\n' "$made"
}

message() {
  printf 'Admit %s (#%s)\n\nVerified against %s by the admission workflow.\n\n%s\n' \
    "$(field packages)" "$pull" "$base" "$(sed -n 's/^| \((heat .*\)$/\1/p' "$decision")"
}

land() {
  local commit="$1" onto made attempt
  for attempt in $(seq 1 20); do
    onto="$(tip)"
    [[ "$onto" =~ ^[0-9a-f]{40}$ ]] || return 1
    [ "$onto" = "$base" ] || [ -z "${EVOLVE_CERTIFIER:-}" ] || return 1
    origin fetch -q --no-tags origin "$onto" || return 1
    made="$(beside "$onto")" || return 1
    merged="$(message | GIT_AUTHOR_NAME="$publisher" GIT_AUTHOR_EMAIL="$publisher_mail" GIT_COMMITTER_NAME="$publisher" GIT_COMMITTER_EMAIL="$publisher_mail" \
      git commit-tree "$made" -p "$onto" -p "$commit")" || return 1
    [ "$(standing)" = wanted ] || return 1
    if origin push -q origin "$merged:refs/heads/$branch"; then
      report "admitted as $merged" "$(settled "$(field head)")$(cleared "$commit")"
      return 0
    fi
    [ "$(tip)" != "$onto" ] || return 1
  done
  return 1
}

cleared() {
  local head="$1" from="" name="" attempt here others id
  for attempt in $(seq 1 12); do
    [ "$(gh api "repos/$GITHUB_REPOSITORY/pulls/$pull" --jq .merged || true)" != true ] || break
    [ "$attempt" -lt 12 ] || { printf '\nIts branch stays, since GitHub does not show the pull request as merged yet.\n'; return 0; }
    sleep "$pace"
  done
  read -r from name < <(gh api "repos/$GITHUB_REPOSITORY/pulls/$pull" --jq '(.head.repo.full_name // "-") + " " + .head.ref') || true
  [ "$from" = "$GITHUB_REPOSITORY" ] && [ -n "$name" ] && [ "$name" != "$branch" ] && [ "$name" != "$home" ] || return 0
  here="$(origin ls-remote origin "refs/heads/$name" | cut -f1)" || here=unknown
  [ -n "$here" ] || return 0
  if [ "$here" != "$head" ]; then
    printf '\nThe branch `%s` stays, since it is no longer at the commit that was merged.\n' "$name"
    return 0
  fi
  others="$(gh api -X GET "repos/$GITHUB_REPOSITORY/pulls" -f state=open -f base="$name" --jq length &&
    gh api -X GET "repos/$GITHUB_REPOSITORY/pulls" -f state=open -f head="${GITHUB_REPOSITORY%%/*}:$name" --jq length)" || others=unknown
  if [ "$others" != $'0\n0' ]; then
    printf '\nThe branch `%s` stays, since another open pull request may need it.\n' "$name"
    return 0
  fi
  if ! id="$(gh api "repos/$GITHUB_REPOSITORY" --jq .node_id)" || ! gh api graphql -f id="$id" -f name="refs/heads/$name" -f head="$head" -f query='
    mutation($id: ID!, $name: GitRefname!, $head: GitObjectID!) {
      updateRefs(input: {repositoryId: $id, refUpdates: [{name: $name, beforeOid: $head, afterOid: "0000000000000000000000000000000000000000"}]}) { clientMutationId }
    }' > /dev/null; then
    printf '\nThe branch `%s` stays, since GitHub did not delete it.\n' "$name"
  fi
}

publish() {
  local head base tree now merged attempt name caught_up=""
  pull="$(field pull)" head="$(field head)" base="$(field base)" tree="$(field tree)" branch="$(field branch)"
  case "$(field verdict)" in
    review) report "left for review"; return 0 ;;
    refused) report "refused"; return 0 ;;
    withdrawn) withheld || true; return 0 ;;
    verified) ;;
    *) stop "no decision to publish" ;;
  esac
  if [ "${EVOLVE_ADMISSION_PAUSED:-}" = true ]; then
    report "verified, and publication is paused" ""
    return 0
  fi
  [ "$branch" = "$home" ] || stop "the decision is about another branch"
  if withheld; then return 0; fi
  now="$(gh api "repos/$GITHUB_REPOSITORY/pulls/$pull" --jq .head.sha)"
  if [ "$now" != "$head" ]; then
    again
    return 0
  fi
  origin fetch -q --no-tags origin "$base" "$head"
  if [ -z "${EVOLVE_CERTIFIER:-}" ] && land "$head"; then return 0; fi
  if withheld; then return 0; fi
  if [ "$(tip)" != "$base" ]; then
    again
    return 0
  fi
  if ! git merge-base --is-ancestor "$base" "$head"; then
    if ! gh api -X PUT "repos/$GITHUB_REPOSITORY/pulls/$pull/update-branch" -f expected_head_sha="$head" > /dev/null; then
      report "verified, and only you can bring the branch up to date with $branch. Press Update branch, or merge $branch and push. It is decided again and merged after that"
      return 0
    fi
    for attempt in $(seq 1 30); do
      now="$(gh api "repos/$GITHUB_REPOSITORY/pulls/$pull" --jq .head.sha)"
      [ "$now" = "$head" ] || break
      sleep "$pace"
    done
    [[ "$now" =~ ^[0-9a-f]{40}$ ]] || stop "malformed head"
    caught_up="
GitHub may show runs of ${now:0:8} as failed. That commit brought $branch in, and GitHub starts nothing for a commit that a job made, so they never ran. What was merged is what was verified here."
  fi
  if [ "$(tree_of "$now")" != "$tree" ]; then
    again
    return 0
  fi
  if withheld; then return 0; fi
  if ! certified "$now"; then
    printf 'verified, and %s has no certificate yet, so a later round decides it again\n' "$now"
    return 0
  fi
  if [ -n "${EVOLVE_CERTIFIER:-}" ] && land "$now"; then return 0; fi
  if withheld; then return 0; fi
  for name in report framework; do
    gh api -X POST "repos/$GITHUB_REPOSITORY/check-runs" -f name="$name" -f head_sha="$now" -f status=completed \
      -f conclusion=success -f "output[title]=Verified by admission" \
      -f "output[summary]=The tree $tree was verified against $base." > /dev/null
  done
  for attempt in $(seq 1 60); do
    if withheld; then return 0; fi
    if merged="$(gh api -X PUT "repos/$GITHUB_REPOSITORY/pulls/$pull/merge" -f sha="$now" \
      -f merge_method=squash -f commit_title="$(message | head -n 1)" \
      -f commit_message="$(message | tail -n +3)" --jq .sha)"; then
      break
    fi
    merged=""
    if [ "$(tip)" != "$base" ]; then
      again
      return 0
    fi
    sleep "$pace"
  done
  if [ -z "$merged" ]; then
    report "verified, and GitHub declined the merge: a check that failed or an open review thread holds it back"
    return 1
  fi
  if [ "$(tree_of "$merged")" != "$tree" ] || [ "$(git rev-parse "$merged^")" != "$base" ]; then
    report "MERGED A TREE THAT WAS NOT VERIFIED: merge $merged, verified base $base and tree $tree"
    return 1
  fi
  report "admitted as $merged" "$(settled "$head")$caught_up$(cleared "$now")"
}

[ "${GITHUB_ACTIONS:-}" = true ] || stop "this decides a pull request inside GitHub Actions and rewrites its checkout"
[ "$#" -ge 3 ] || stop "usage: admit.sh decide DECISION HOME PULL [asked] | admit.sh publish DECISION HOME ROUND | admit.sh pick LIST HOME MOST"
decision="$2"
home="$3"
pace="${EVOLVE_ADMISSION_PACE:-10}"
publisher="github-actions[bot]"
publisher_mail="41898282+github-actions[bot]@users.noreply.github.com"
case "$1" in
  decide) decide "$4" "${5:-}" ;;
  pick) pick "$4" ;;
  publish)
    round="$4"
    [[ "$round" =~ ^[1-9][0-9]?$ ]] || stop "malformed round"
    publish
    ;;
  *) stop "no such step $1" ;;
esac
