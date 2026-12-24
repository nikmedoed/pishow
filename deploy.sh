#!/usr/bin/env bash
# Run from Git Bash on the workstation. The srv remote is local Git configuration.
set -euo pipefail
cd "$(dirname "$0")"
mode=${1:---check}
[[ $mode == --check || $mode == --apply ]] || exit 2
url=$(git remote get-url srv)
[[ $url =~ ^ssh://([a-zA-Z0-9_.-]+@[a-zA-Z0-9_.-]+)(/[a-zA-Z0-9_./-]+)$ ]] || { echo "Expected srv = ssh://user@host/absolute/path"; exit 1; }
target=${BASH_REMATCH[1]}
repo=${BASH_REMATCH[2]}
export GIT_SSH_COMMAND='ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10'
remote() { $GIT_SSH_COMMAND "$target" "$@"; }
sha=$(git rev-parse HEAD)
if [[ $mode == --apply ]]; then
    [[ $(git branch --show-current) == main && -z $(git status --porcelain) ]] || { echo "Commit changes on main first"; exit 1; }
    [[ $(git remote get-url --push srv) == "$url" ]] || exit 1
    git push srv "$sha:refs/pishow/candidate"
fi
stage=$(remote "cd '$repo' && mktemp -d .git/check.XXXXXXXX")
[[ $stage =~ ^\.git/check\.[a-zA-Z0-9]+$ ]] || exit 1
trap 'remote "cd \"$repo\" && rm -rf -- \"$stage\""' EXIT
if [[ $mode == --check ]]; then
    git ls-files -co --exclude-standard -z -- main.py run.py pyproject.toml requirements.txt uv.lock update_code.sh 'src/*.py' 'src/static/*' 'src/templates/*' 'tests/*.py' |
        tar -cf - --null -T - | remote "cd '$repo/$stage' && tar -xf -"
else
    remote "cd '$repo' && git archive '$sha' | tar -xf - -C '$stage'"
fi
remote "cd '$repo' && bash '$stage/update_code.sh' '$mode' '$sha'"
