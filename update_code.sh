#!/usr/bin/env bash
# Called by deploy.sh with the service checkout as the current directory.
set -euo pipefail
mode=${1:?Use deploy.sh on the workstation}
sha=${2:?Missing revision}
repo=$PWD
stage=$(cd "$(dirname "$0")" && pwd)
[[ $stage == "$repo"/.git/check.* && -x venv/bin/python && -f .env ]]
exec 9>.git/pishow-deploy.lock
flock -n 9
[[ $(git branch --show-current) == main && -z $(git status --porcelain) ]]
[[ $(systemctl show pishow.service -p WorkingDirectory --value) == "$repo" ]]
for tool in ffmpeg ffprobe uv curl; do command -v "$tool"; done
(
    cd "$stage"
    export MEDIA_DIR="$stage/.test-gallery" PISHOW_STORAGE_DIR="$stage/.test-storage"
    mkdir "$MEDIA_DIR"
    uv sync --locked --no-dev --no-build --python "$repo/venv/bin/python"
    .venv/bin/python -c 'import main, src.utils.converter, uvloop, httptools, pillow_heif, pymediainfo'
    uv sync --locked --no-build --python "$repo/venv/bin/python"
    uv export --locked --no-dev --no-hashes --no-emit-project --no-header | diff -u <(grep -v '^#' requirements.txt | tr -d '\r') -
    .venv/bin/python -m pytest -q
)
if [[ $mode == --check ]]; then
    echo "Preflight passed. Service unchanged."
    exit 0
fi
[[ $mode == --apply && $(git rev-parse refs/pishow/candidate) == "$sha" ]]
git merge-base --is-ancestor HEAD "$sha"
[[ ! -e storage/converter.lock ]]
chmod 600 .env
git merge --ff-only "$sha"
uv pip install --no-build --python venv/bin/python -r requirements.txt
sudo -n systemctl restart pishow.service
curl --retry 8 --retry-delay 2 --retry-connrefused --max-time 5 -fsS "http://127.0.0.1:${PISHOW_PORT:-7777}/health"
systemctl is-active pishow.service
