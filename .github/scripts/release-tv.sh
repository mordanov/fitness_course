#!/usr/bin/env bash
set -euo pipefail

verify_signers() {
    local previous=$1 current=$2 candidate=$3
    [[ "$current" =~ ^[0-9a-f]{64}$ && "$candidate" =~ ^[0-9a-f]{64}$ ]] || return 1
    if [[ "$previous" == 3 && "$current" == 5bb827f1960945901be809d2985ef0b6e83b8644f214b3c0cb53c661a3651f1f ]]; then
        # Version 3's private key was lost. Only the pinned replacement may succeed it.
        [[ "$candidate" == 8ddbe809253f65f6f6b37602581b114c7810c6e315941f81144ee83d01b02bbf ]]
    else
        [[ "$candidate" == "$current" ]]
    fi
}

if [[ "${1:-}" == verify-signers ]]; then
    verify_signers "${@:2}"
    exit
fi

source=$(git ls-tree -r HEAD -- android-tv/app/src/main android-tv/app/src/release \
    android-tv/app/build.gradle.kts android-tv/build.gradle.kts android-tv/settings.gradle.kts \
    android-tv/gradle.properties android-tv/gradle android-tv/gradlew | sha256sum | cut -d' ' -f1)
if [[ "${1:-}" == fingerprint ]]; then
    echo "$source"
    exit 0
fi

: "${VPS_HOST:?}" "${VPS_USER:?}" "${VPS_SSH_KEY:?}" "${VPS_KNOWN_HOSTS:?}"
: "${ANDROID_HOME:?}" "${GITHUB_REPOSITORY:?}" "${GITHUB_SHA:?}"
[[ "$GITHUB_SHA" =~ ^[0-9a-f]{40}$ && "$(git rev-parse HEAD)" == "$GITHUB_SHA" ]]

main_sha=$(gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/main" --jq .object.sha)
if [[ "$main_sha" != "$GITHUB_SHA" ]]; then
    echo "Skipping a superseded main revision"
    exit 0
fi

umask 077
tmp=$(mktemp -d)
remote_tmp=
target=$VPS_USER@$VPS_HOST
ssh_options=(-i "$tmp/identity" -o "UserKnownHostsFile=$tmp/known_hosts"
    -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=10)
cleanup() {
    if [[ -n "$remote_tmp" ]]; then
        ssh "${ssh_options[@]}" -- "$target" "rm -f -- '$remote_tmp/candidate.apk'; rmdir -- '$remote_tmp'" || true
    fi
    rm -f -- "$tmp/identity" "$tmp/known_hosts" "$tmp/current.apk" "$tmp/signing.jks"
    rmdir -- "$tmp"
}
trap cleanup EXIT
printf '%s\n' "$VPS_SSH_KEY" > "$tmp/identity"
printf '%s\n' "$VPS_KNOWN_HOSTS" > "$tmp/known_hosts"
unset VPS_SSH_KEY VPS_KNOWN_HOSTS

script=.github/scripts/publish-tv.py
updates_dir=$(ssh "${ssh_options[@]}" -- "$target" \
    'cd /home/deploy/web-folders && container=$(docker compose ps -q fitstars-course) &&
    docker inspect --format "{{range .Mounts}}{{if eq .Destination \"/app/updates\"}}{{println .Source}}{{end}}{{end}}" "$container"')
[[ "$updates_dir" =~ ^/[a-zA-Z0-9_./-]+$ ]] || { echo "Could not resolve the TV updates mount" >&2; exit 1; }
plan=$(ssh "${ssh_options[@]}" -- "$target" "python3 - '$updates_dir' plan '$source'" < "$script")
if [[ "$plan" == skip ]]; then
    echo "Android release inputs have not changed"
    exit 0
fi
read -r previous version previous_sha <<< "$plan"
[[ "$previous" =~ ^[0-9]+$ && "$version" =~ ^[0-9]+$ && "$previous_sha" =~ ^[0-9a-f]{64}$ ]]

origin=https://fitness.miveralta.ru
curl --fail --silent --show-error --max-time 120 "$origin/updates/tv/fitstars-tv-$previous.apk" -o "$tmp/current.apk"
printf '%s  %s\n' "$previous_sha" "$tmp/current.apk" | sha256sum --check --status
signer=$ANDROID_HOME/build-tools/34.0.0/apksigner
certificate() {
    "$signer" verify --print-certs "$1" | awk '/^Signer #[0-9]+ certificate SHA-256 digest: / {print $NF}'
}
current_cert=$(certificate "$tmp/current.apk")
[[ "$current_cert" =~ ^[0-9a-f]{64}$ ]]

: "${FITSTARS_TV_KEYSTORE_BASE64:?Configure the production TV keystore in GitHub Actions}"
: "${FITSTARS_TV_STORE_PASSWORD:?}" "${FITSTARS_TV_KEY_ALIAS:?}" "${FITSTARS_TV_KEY_PASSWORD:?}"
printf '%s' "$FITSTARS_TV_KEYSTORE_BASE64" | base64 --decode > "$tmp/signing.jks"
unset FITSTARS_TV_KEYSTORE_BASE64
export FITSTARS_TV_KEYSTORE="$tmp/signing.jks" FITSTARS_TV_VERSION_CODE="$version"
(cd android-tv && env -u GH_TOKEN ./gradlew --no-daemon :app:assembleRelease)

apk=android-tv/app/build/outputs/apk/release/app-release.apk
new_cert=$(certificate "$apk")
verify_signers "$previous" "$current_cert" "$new_cert" ||
    { echo "The APK signing certificate does not match the expected production certificate" >&2; exit 1; }
badging=$("$ANDROID_HOME/build-tools/34.0.0/aapt" dump badging "$apk")
[[ "$badging" == "package: name='ru.miveralta.fitnesstv' versionCode='$version' "* ]]
sha=$(sha256sum "$apk" | cut -d' ' -f1)

stage=$(ssh "${ssh_options[@]}" -- "$target" 'mktemp -d /tmp/fitstars-tv.XXXXXXXXXX')
[[ "$stage" =~ ^/tmp/fitstars-tv\.[a-zA-Z0-9]+$ ]]
remote_tmp=$stage
scp "${ssh_options[@]}" -- "$apk" "$target:$remote_tmp/candidate.apk"
main_sha=$(gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/main" --jq .object.sha)
if [[ "$main_sha" != "$GITHUB_SHA" ]]; then
    echo "Skipping publication because main advanced during the build"
    exit 0
fi
ssh "${ssh_options[@]}" -- "$target" \
    "python3 - '$updates_dir' publish '$source' '$previous' '$previous_sha' '$version' '$sha' '$remote_tmp/candidate.apk'" < "$script"
curl --fail --silent --show-error --max-time 20 "$origin/updates/tv/latest.json" |
    jq -e --argjson v "$version" --arg sha "$sha" \
        '.version_code == $v and .sha256 == $sha and .apk_path == "/updates/tv/fitstars-tv-\($v).apk"'
curl --fail --silent --show-error --max-time 120 "$origin/updates/tv/fitstars-tv-$version.apk" |
    sha256sum | grep -Fx "$sha  -"
