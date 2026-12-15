#!/usr/bin/env bash
set -euo pipefail

revision=${1:?Git revision is required}
[[ "$revision" =~ ^[0-9a-f]{40}$ ]]

umask 077
exec 9>.fitstars-deploy.lock
flock -x 9

service=fitstars-course
image_for() {
    local container
    container=$(docker compose ps -q "$service") && [[ -n "$container" ]] &&
        docker inspect --format '{{.Config.Image}}' "$container"
}

image_repo=ghcr.io/mordanov/fitstars-course

previous_image=$(image_for)
if [[ "$previous_image" =~ ^ghcr\.io/mordanov/fitstars-course:([0-9a-f]{7,40})$ ]]; then
    previous_tag=${BASH_REMATCH[1]}
else
    previous_tag=""
    echo "No previous ghcr.io image found; deploying without rollback" >&2
fi

start_version() {
    FITSTARS_IMAGE_REPOSITORY=$image_repo FITSTARS_IMAGE_TAG=$1 \
        docker compose up -d --no-deps --no-build --pull never "$service"
}

check_version() {
    local response
    response=$(curl --fail --silent --show-error --max-time 10 --retry 6 \
        --retry-all-errors --retry-delay 2 https://fitness.miveralta.ru/health) &&
        [[ "$response" == '{"ok":true}' && "$(image_for)" == "$image_repo:$1" ]]
}

env_tmp=$(mktemp .fitstars-env.XXXXXX)
rollback=0
cleanup() {
    local status=$?
    rm -f -- "$env_tmp"
    if (( rollback )); then
        if [[ -n "$previous_tag" ]]; then
            echo "Deployment failed; restoring $previous_image" >&2
            if ! start_version "$previous_tag" || ! check_version "$previous_tag"; then
                echo "Rollback failed; check the FitStars service on the VPS" >&2
            fi
        else
            echo "Deployment failed; no previous version to roll back to" >&2
        fi
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

docker pull "$image_repo:$revision"
rollback=1
start_version "$revision"
check_version "$revision"

cp -p .env "$env_tmp"
awk -v tag="$revision" '
    /^[[:space:]]*(export[[:space:]]+)?FITSTARS_IMAGE_TAG[[:space:]]*=/ {
        print "FITSTARS_IMAGE_TAG=" tag
        count++
        next
    }
    { print }
    END { if (count != 1) exit 1 }
' .env > "$env_tmp" || { echo "Expected one FITSTARS_IMAGE_TAG entry in .env" >&2; exit 1; }
mv -f -- "$env_tmp" .env
rollback=0
