"""Exercise a debug APK on a selected TV using only synthetic catalogue content."""
import argparse
import re
import secrets
import subprocess
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from server.contracts import MediaLink
from server.main import create_app

ORIGIN = "http://127.0.0.1:8765"
PACKAGE = "ru.miveralta.fitnesstv.debug"
ACTIVITY = f"{PACKAGE}/ru.fitstars.tv.MainActivity"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--serial", required=True, help="TV device or emulator from adb devices")
    parser.add_argument("--api", type=int, required=True, help="Required Android API level")
    parser.add_argument("--apk", type=Path, required=True, help="APK built for the local debug origin")
    args = parser.parse_args()

    def adb(*command: str) -> str:
        return subprocess.check_output([args.adb, "-s", args.serial, *command], text=True, timeout=60).strip()

    actual = adb("shell", "getprop", "ro.build.version.sdk")
    if str(args.api) != actual or "android.software.leanback" not in adb("shell", "pm", "list", "features"):
        raise SystemExit(f"Expected a TV on API {args.api}; selected device reports API {actual}")

    display = f"/data/local/tmp/fitstars-{secrets.token_hex(6)}.xml"

    def screen() -> list[ET.Element]:
        adb("shell", "uiautomator", "dump", display)
        return list(ET.fromstring(adb("exec-out", "cat", display)).iter("node"))

    def wait_for(check, reason: str):
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            result = check()
            if result:
                return result
            time.sleep(0.5)
        raise RuntimeError(reason)

    def visible(text: str) -> bool:
        return any(node.get("text") == text for node in screen())

    def key(code: str):
        adb("shell", "input", "keyevent", code)

    with tempfile.TemporaryDirectory(prefix="fitstars-tv-acceptance-") as directory:
        root = Path(directory)
        video = root / "test.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=480x270:rate=24", "-t", "30", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video)], check=True)
        asset_secret = secrets.token_urlsafe(24)
        web_secret = secrets.token_urlsafe(32)
        web_user = "tv@example.test"
        requested = threading.Event()

        class FixtureSigner:
            def sign(self, key: str) -> MediaLink:
                if key != "test.mp4":
                    raise ValueError("Unexpected fixture asset")
                return MediaLink(url=f"{ORIGIN}/fixture-video/{asset_secret}",
                                 expires_at=datetime.now(timezone.utc) + timedelta(minutes=5))

        root_app = FastAPI()

        @root_app.get("/fixture-video/{signature}")
        def fixture_video(signature: str):
            if not secrets.compare_digest(signature, asset_secret):
                raise HTTPException(404)
            requested.set()
            return FileResponse(video, media_type="video/mp4")

        app = create_app(
            secret=web_secret, user=web_user, password=web_secret, state_dir=root / "state",
            release_dir=root / "release", fixture_path=Path(__file__).resolve().parents[1] / "server/tv_contract.json",
            media_keys={"fixture-video": "test.mp4"}, signer=FixtureSigner(), secure_cookies=False,
        )
        root_app.mount("/", app)
        server = uvicorn.Server(uvicorn.Config(root_app, host="127.0.0.1", port=8765, access_log=False))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        reverse = False
        try:
            wait_for(lambda: server.started, "Local fixture server failed to start")
            adb("reverse", "--no-rebind", "tcp:8765", "tcp:8765")
            reverse = True
            adb("install", "-r", str(args.apk.resolve()))
            adb("shell", "am", "start", "-W", "-n", ACTIVITY)

            def pairing_code():
                for node in screen():
                    if match := re.fullmatch(r"Код: (\d{8})", node.get("text", "")):
                        return match[1]
                return None

            code = wait_for(pairing_code, "No pairing code on the TV")
            with httpx.Client(base_url=ORIGIN) as browser:
                if browser.post("/login", data={"email": web_user, "password": web_secret}).status_code != 303:
                    raise RuntimeError("Browser sign-in failed")
                form = browser.get("/tv/pair")
                csrf = re.search(r'name="csrf" value="([^"]+)"', form.text)
                if not csrf or browser.post("/tv/pair", data={"code": code, "csrf": csrf[1]}).status_code != 200:
                    raise RuntimeError("Browser pairing approval failed")
            wait_for(lambda: visible("Sample program"), "TV catalogue did not load")
            key("KEYCODE_DPAD_CENTER")
            wait_for(lambda: visible("Sample training"), "Pack did not open")
            key("KEYCODE_DPAD_CENTER")
            wait_for(lambda: visible("Воспроизвести"), "Training did not open")
            key("KEYCODE_DPAD_CENTER")
            if not requested.wait(20):
                raise RuntimeError("TV did not request the authorized video")
            for _ in range(3):
                key("KEYCODE_BACK")

            def focused_card():
                return any(node.get("focused") == "true" and
                           any(child.get("text") == "Sample program" for child in node.iter("node"))
                           for node in screen())

            wait_for(focused_card, "Back did not restore focus to the original programme")
            print(f"Android TV API {actual}: pairing, playback request, and D-pad focus restoration passed")
        finally:
            if reverse:
                adb("reverse", "--remove", "tcp:8765")
            adb("shell", "rm", "-f", display)
            server.should_exit = True
            server_thread.join(10)


if __name__ == "__main__":
    main()
