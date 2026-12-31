#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
npm_registry=http://localhost:4873/
pypi_upload=http://localhost:8070/
work="$here/.cache/publish"
rm -rf "$work" && mkdir -p "$work"

say() { printf '\n== %s\n' "$*"; }

curl -sf "${npm_registry}-/ping" >/dev/null || { echo "the registries are not up: docker compose up -d in $here"; exit 1; }

user_url="${npm_registry}-/user/org.couchdb.user:rehearsal"
user_body='{"name":"rehearsal","password":"rehearsal-only-local"}'
answer=$(curl -sf -X PUT "$user_url" -H 'content-type: application/json' -d "$user_body" ||
  curl -sf -X PUT "$user_url" -H 'content-type: application/json' -d "$user_body" \
    -H "Authorization: Basic $(printf 'rehearsal:rehearsal-only-local' | base64)")
token=$(printf '%s' "$answer" | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
npmrc="$work/npmrc"
printf '//localhost:4873/:_authToken=%s\n' "$token" > "$npmrc"
npm_publish() { npm publish --registry "$npm_registry" --userconfig "$npmrc" --access public "$@"; }
unpublish_if_there() { npm unpublish "$1" --force --registry "$npm_registry" --userconfig "$npmrc" >/dev/null 2>&1 || true; }

say "@alexein/sdk from typescript/"
sdk="$repo/typescript"
js_version=$(node -p "require('$sdk/package.json').version")
(cd "$sdk" && npm ci --silent && npm run build --silent)
unpublish_if_there "@alexein/sdk@$js_version"
(cd "$sdk" && npm_publish --ignore-scripts)

say "@alexein/cli from integrations/cli-js/"
cli_js="$repo/integrations/cli-js"
(cd "$cli_js" && npm ci --silent && npm run build --silent)
staged="$work/cli-js"
mkdir -p "$staged" && cp -R "$cli_js/package.json" "$cli_js/README.md" "$cli_js/CHANGELOG.md" "$cli_js/LICENSE" "$cli_js/dist" "$cli_js/templates" "$staged/"
(cd "$staged" && npm pkg set "dependencies.@alexein/sdk=^$js_version")
cli_js_version=$(node -p "require('$staged/package.json').version")
unpublish_if_there "@alexein/cli@$cli_js_version"
(cd "$staged" && npm_publish --ignore-scripts)

py_publish() { uv publish --publish-url "$pypi_upload" --username rehearsal --password rehearsal "$@"; }

for dir in python integrations/cli-python integrations/livekit; do
  say "$(basename "$dir") (Python) from $dir/"
  (cd "$repo/$dir" && rm -rf dist && uv build -q && py_publish dist/*)
done

UV_CACHE_DIR="$here/.cache/uv" uv cache clean alexein alexein-cli alexein-livekit >/dev/null 2>&1 || true
rm -rf "$here/.cache/uv-tools" "$here/.cache/npm/_npx"

say "published"
for name in @alexein/sdk @alexein/cli; do
  printf '  npm   %-16s %s\n' "$name" "$(curl -sf "${npm_registry}${name/\//%2F}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["dist-tags"]["latest"])')"
done
curl -sf http://localhost:8070/simple/ | grep -oE 'alexein[a-z-]*' | sort -u | while read -r name; do
  printf '  pypi  %-16s %s\n' "$name" "$(curl -sf "http://localhost:8070/simple/$name/" | grep -oE "$(echo "$name" | tr - _)-[0-9][^-]*-py3" | sed -E 's/.*-([0-9][^-]*)-py3/\1/' | sort -u | tr '\n' ' ')"
done
