import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/publish-tv.py"
SOURCE = "a" * 64


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(directory, *args, check=True):
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(directory), *map(str, args)],
        check=check, capture_output=True, text=True,
    )


def existing_release(directory):
    (directory / "fitstars-tv-3.apk").write_bytes(b"old APK")
    feed = {"version_code": 3, "apk_path": "/updates/tv/fitstars-tv-3.apk", "sha256": digest(b"old APK")}
    (directory / "latest.json").write_text(json.dumps(feed))
    return feed


def test_publishes_once_and_keeps_feed_compatible(tmp_path):
    old = existing_release(tmp_path)
    apk = tmp_path / "candidate.apk"
    apk.write_bytes(b"new APK")
    assert run(tmp_path, "plan", SOURCE).stdout.split() == ["3", "4", old["sha256"]]
    run(tmp_path, "publish", SOURCE, 3, old["sha256"], 4, digest(b"new APK"), apk)
    assert (tmp_path / "fitstars-tv-4.apk").read_bytes() == b"new APK"
    assert json.loads((tmp_path / "latest.json").read_text()) == {
        "version_code": 4, "apk_path": "/updates/tv/fitstars-tv-4.apk", "sha256": digest(b"new APK"),
    }
    assert run(tmp_path, "plan", SOURCE).stdout.strip() == "skip"
    assert run(tmp_path, "plan", "b" * 64).stdout.split() == ["4", "5", digest(b"new APK")]


def test_rejects_stale_or_corrupted_publish_and_skips_reserved_versions(tmp_path):
    old = existing_release(tmp_path)
    (tmp_path / "fitstars-tv-4.apk").write_bytes(b"orphan")
    apk = tmp_path / "candidate.apk"
    apk.write_bytes(b"new APK")
    assert run(tmp_path, "plan", SOURCE).stdout.split() == ["3", "5", old["sha256"]]
    for version, checksum, candidate in ((2, old["sha256"], digest(b"new APK")), (3, old["sha256"], "0" * 64)):
        assert run(tmp_path, "publish", SOURCE, version, checksum, 5, candidate, apk, check=False).returncode
    assert run(tmp_path, "publish", SOURCE, 3, old["sha256"], 4, digest(b"new APK"), apk, check=False).returncode
    assert json.loads((tmp_path / "latest.json").read_text()) == old
    assert not (tmp_path / "fitstars-tv-5.apk").exists()
    assert (tmp_path / "fitstars-tv-4.apk").read_bytes() == b"orphan"


@pytest.mark.skipif(not shutil.which("sha256sum"), reason="Release workflow uses GNU coreutils")
def test_only_release_inputs_change_the_fingerprint(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    def commit(path, contents):
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(contents)
        git("add", path)
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", path)
        return subprocess.check_output(
            ["bash", str(SCRIPT.with_name("release-tv.sh")), "fingerprint"], cwd=tmp_path,
        )

    git("init")
    initial = commit("android-tv/app/src/main/AndroidManifest.xml", "initial")
    assert commit("server/main.py", "web change") == initial
    assert commit("android-tv/app/src/test/Test.kt", "test change") == initial
    assert commit("android-tv/app/src/main/AndroidManifest.xml", "app change") != initial


def test_signing_change_is_only_allowed_for_the_pinned_version_3_migration():
    old = "5bb827f1960945901be809d2985ef0b6e83b8644f214b3c0cb53c661a3651f1f"
    new = "8ddbe809253f65f6f6b37602581b114c7810c6e315941f81144ee83d01b02bbf"
    unknown = "0" * 64
    for version, current, candidate, allowed in [
        (3, old, new, True),
        (3, old, old, False),
        (4, new, new, True),
        (3, old, unknown, False),
        (4, old, new, False),
        (4, new, old, False),
    ]:
        result = subprocess.run(
            ["bash", str(SCRIPT.with_name("release-tv.sh")), "verify-signers", str(version), current, candidate],
            capture_output=True,
        )
        assert (result.returncode == 0) is allowed
