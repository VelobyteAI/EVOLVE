set -euo pipefail
[[ "$NUMBER" =~ ^[1-9][0-9]*$ && "$HEAD_SHA" =~ ^[a-f0-9]{40}$ ]]
auth="$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)"
echo "::add-mask::$auth"
export AUTH_HEADER="AUTHORIZATION: basic $auth"
git --config-env=http.https://github.com/.extraheader=AUTH_HEADER fetch --no-tags --no-recurse-submodules origin "refs/pull/$NUMBER/head:refs/verified/head"
test "$(git rev-parse refs/verified/head)" = "$HEAD_SHA"
