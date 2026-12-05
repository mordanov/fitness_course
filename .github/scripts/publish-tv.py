"""Plan and publish Android TV updates in the VPS updates directory."""

import fcntl
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory


APK = re.compile(r"fitstars-tv-(\d+)\.apk")
HASH = re.compile(r"[0-9a-f]{64}")
MAX_VERSION = 2_100_000_000


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main(directory, action, source, *args):
    if not HASH.fullmatch(source):
        raise ValueError("Invalid Android source fingerprint")
    directory = Path(directory)
    feed = directory / "latest.json"
    with (directory / ".fitstars-tv-release.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = json.loads(feed.read_bytes())
        version, sha = current["version_code"], current["sha256"]
        name = f"fitstars-tv-{version}.apk"
        if (
            type(version) is not int or not 1 <= version < MAX_VERSION
            or not HASH.fullmatch(sha)
            or current["apk_path"] != f"/updates/tv/{name}"
            or checksum(directory / name) != sha
        ):
            raise ValueError("Current TV feed or APK is invalid")

        marker = directory / f".{name}.source"
        if action == "plan" and marker.is_file() and marker.read_text().split() == [source, sha]:
            print("skip")
            return

        used = [int(match[1]) for path in directory.iterdir() if (match := APK.fullmatch(path.name))]
        candidate = max([version, *used]) + 1
        if candidate > MAX_VERSION:
            raise ValueError("Android version code exhausted")
        if action == "plan" and not args:
            print(version, candidate, sha)
            return

        if action != "publish":
            raise ValueError("Expected plan or publish")
        old_version, old_sha, new_version, new_sha, apk = args
        if (old_version, old_sha, new_version) != (str(version), sha, str(candidate)):
            raise ValueError("The TV release changed since planning; rerun the workflow")

        new_name = f"fitstars-tv-{candidate}.apk"
        release = {"version_code": candidate, "apk_path": f"/updates/tv/{new_name}", "sha256": new_sha}
        with TemporaryDirectory(prefix=".tv-release-", dir=directory) as tmp:
            staging = Path(tmp)
            staged_apk = staging / new_name
            shutil.copyfile(apk, staged_apk)
            if checksum(staged_apk) != new_sha:
                raise ValueError("Uploaded APK checksum mismatch")
            staged_feed = staging / feed.name
            staged_feed.write_text(json.dumps(release) + "\n")
            staged_marker = staging / f".{new_name}.source"
            staged_marker.write_text(f"{source} {new_sha}\n")
            staged_apk.chmod(0o644)
            staged_feed.chmod(0o644)
            (directory / new_name).hardlink_to(staged_apk)
            staged_marker.replace(directory / staged_marker.name)
            staged_feed.replace(feed)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(str(error)) from None
