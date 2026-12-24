#!/usr/bin/env bash
# Run once from a trusted checkout after confirming the production plan.
set -euo pipefail
set +x
repo=Mujyambere70/LearnFlow
app=michel-learnflow
[[ "${1:-}" == --confirm-production ]] || {
  echo "Check database backups, region, machine costs, web and reminders before using --confirm-production." >&2
  exit 1
}
gh auth status --hostname github.com
flyctl status --app "$app"
names=$(flyctl secrets list --app "$app" --json | python3 -c '
import json,sys
for row in json.load(sys.stdin):
    print(row.get("Name") or row.get("name"))')
for key in DATABASE_URL SECRET_KEY; do
  grep -Fxq "$key" <<<"$names" || { echo "Missing Fly secret $key" >&2; exit 1; }
done
head=$(gh api "repos/$repo/commits/main" --jq .sha)
result=$(gh run list -R "$repo" --workflow deploy.yml --branch main --commit "$head" --limit 1 --json conclusion --jq '.[0].conclusion')
[[ "$result" == success ]] || { echo "Wait for a passing main workflow." >&2; exit 1; }
existing=$(gh secret list --env production -R "$repo" --json name --jq '.[].name')
if ! grep -Fxq FLY_API_TOKEN <<<"$existing"; then
  token=$(flyctl tokens create deploy --app "$app" --expiry 2160h)
  [[ -n "$token" ]] || exit 1
  printf '%s' "$token" | gh secret set FLY_API_TOKEN -R "$repo" --env production
  unset token
fi
gh variable set FLY_DEPLOY_ENABLED -R "$repo" --body true
gh workflow run deploy.yml --ref main -R "$repo"
