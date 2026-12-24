#!/usr/bin/env bash
# Install a local copy. Updating the checkout cannot change an installed hook.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
remote=${1:-origin}
case "$remote" in origin|github) ;; *) echo "Choose origin or github" >&2; exit 1;; esac
case "$(git remote get-url --push --all "$remote")" in
  https://github.com/Mujyambere70/LearnFlow.git|git@github.com:Mujyambere70/LearnFlow.git) ;;
  *) echo "Expected a single Mujyambere70/LearnFlow push destination" >&2; exit 1;;
esac
if git config --get core.hooksPath >/dev/null; then
  echo "Existing hooksPath preserved. Install manually." >&2; exit 1
fi
hook=$(git rev-parse --git-path hooks/post-commit)
mkdir -p "$(dirname "$hook")"
if [[ -e "$hook" || -L "$hook" ]]; then echo "Existing hook preserved" >&2; exit 1; fi
git push --dry-run "$remote" refs/heads/main:refs/heads/main
set -C
cat >"$hook" <<'HOOK'
#!/usr/bin/env bash
set -eu
[[ "$(git symbolic-ref -q HEAD)" == refs/heads/main ]] || exit 0
[[ "${LEARNFLOW_NO_PUSH:-0}" != 1 ]] || exit 0
remote=$(git config --local --get learnflow.pushremote) || exit 0
case "$remote" in origin|github) ;; *) exit 1;; esac
case "$(git remote get-url --push --all "$remote")" in
  https://github.com/Mujyambere70/LearnFlow.git|git@github.com:Mujyambere70/LearnFlow.git) ;;
  *) echo "Unexpected remote. Auto-push stopped." >&2; exit 1;;
esac
GIT_TERMINAL_PROMPT=0 git push --no-follow-tags "$remote" HEAD:refs/heads/main ||
  { echo "Commit kept locally. Check credentials and remote changes before retrying." >&2; exit 1; }
HOOK
git config --local learnflow.pushremote "$remote"
chmod +x "$hook"
echo "Automatic main pushes enabled in this clone."
