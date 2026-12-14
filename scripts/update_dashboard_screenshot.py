#!/usr/bin/env python3
"""
Updates docs/docs/assets/default-dashboard.png with a screenshot of Home Assistant's default dashboard

Starts the `homeassistant-screenshot` service from docker-compose.yml, which runs the local component and library
against myPyllant's anonymized test data (no credentials needed), and takes the screenshot with headless Chromium:

    uv run --no-sync python scripts/update_dashboard_screenshot.py

Requires Docker, Chromium or Chrome, and ../myPyllant (see the contributing docs).
"""

import argparse
import asyncio
import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import aiohttp

ROOT = Path(__file__).parent.parent
OUTPUT = ROOT / "docs" / "docs" / "assets" / "default-dashboard.png"
SERVICE = "homeassistant-screenshot"
BASE_URL = "http://127.0.0.1:8124"
CLIENT_ID = f"{BASE_URL}/"
# User from docker/config.tar.gz
USERNAME = PASSWORD = "test"
CHROME_PORT = 9334
# Since 2026, the default dashboard shows areas instead of entities, so the screenshot uses the auto-generated
# dashboard that lists all entities by device (it was the default before)
DASHBOARD = "mypyllant-screenshot"
MAX_HEIGHT = 4000


def compose(*args: str) -> None:
    subprocess.run(
        ["docker", "compose", "--profile", "screenshot", *args], cwd=ROOT, check=True
    )


def find_chrome() -> str:
    for name in (
        os.environ.get("CHROME"),
        "chromium",
        "chromium-browser",
        "google-chrome",
    ):
        if name and (path := shutil.which(name)):
            return path
    raise SystemExit("Chromium or Chrome not found, set CHROME to its path")


async def wait_for(check, timeout: float, message: str):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if result := await check():
                return result
        except aiohttp.ClientError:
            pass
        await asyncio.sleep(2)
    raise SystemExit(f"Timed out waiting for {message}")


async def login(session: aiohttp.ClientSession) -> dict:
    """Logs in like the frontend does and returns the tokens"""

    async def start_flow():
        async with session.post(
            f"{BASE_URL}/auth/login_flow",
            json={
                "client_id": CLIENT_ID,
                "handler": ["homeassistant", None],
                "redirect_uri": f"{BASE_URL}/?auth_callback=1",
            },
        ) as resp:
            return (await resp.json())["flow_id"] if resp.status == 200 else None

    flow_id = await wait_for(start_flow, 300, "Home Assistant to start")
    async with session.post(
        f"{BASE_URL}/auth/login_flow/{flow_id}",
        json={"client_id": CLIENT_ID, "username": USERNAME, "password": PASSWORD},
    ) as resp:
        code = (await resp.json())["result"]
    async with session.post(
        f"{BASE_URL}/auth/token",
        data={"grant_type": "authorization_code", "code": code, "client_id": CLIENT_ID},
    ) as resp:
        return await resp.json()


async def wait_for_entities(session: aiohttp.ClientSession, token: str) -> None:
    """Waits until the integration created its entities, and no new ones show up"""
    counts: list[int] = []

    async def settled():
        async with session.get(
            f"{BASE_URL}/api/states", headers={"Authorization": f"Bearer {token}"}
        ) as resp:
            states = await resp.json()
        counts.append(
            sum(
                1
                for s in states
                if s["entity_id"].startswith(("climate.", "sensor.home_"))
            )
        )
        return counts[-1] > 0 and counts[-3:] == [counts[-1]] * 3

    await wait_for(settled, 300, "the myVAILLANT entities")
    print(f"{counts[-1]} entities loaded")


async def websocket_commands(
    session: aiohttp.ClientSession, token: str, *commands: dict
) -> list:
    results = []
    async with session.ws_connect(f"{BASE_URL}/api/websocket") as ws:
        await ws.receive_json()  # auth_required
        await ws.send_json({"type": "auth", "access_token": token})
        if (await ws.receive_json())["type"] != "auth_ok":
            raise SystemExit("Websocket authentication failed")
        for message_id, command in enumerate(commands, 1):
            await ws.send_json({"id": message_id, **command})
            results.append(await ws.receive_json())
    return results


async def create_dashboard(session: aiohttp.ClientSession, token: str) -> None:
    await websocket_commands(
        session,
        token,
        {
            "type": "lovelace/dashboards/create",
            "url_path": DASHBOARD,
            "title": "Home",
            "mode": "storage",
            "show_in_sidebar": False,
            "require_admin": False,
        },
        {
            "type": "lovelace/config/save",
            "url_path": DASHBOARD,
            "config": {"strategy": {"type": "original-states"}},
        },
    )


async def screenshot(tokens: dict, width: int, height: int, output: Path) -> None:
    hass_tokens = {
        **tokens,
        "hassUrl": BASE_URL,
        "clientId": CLIENT_ID,
        "expires": int(time.time() * 1000) + tokens["expires_in"] * 1000,
    }
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        chrome = await asyncio.create_subprocess_exec(
            find_chrome(),
            "--headless=new",
            f"--remote-debugging-port={CHROME_PORT}",
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--hide-scrollbars",
            "about:blank",
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            async with aiohttp.ClientSession() as session:

                async def targets():
                    async with session.get(
                        f"http://127.0.0.1:{CHROME_PORT}/json"
                    ) as resp:
                        return await resp.json()

                pages = await wait_for(targets, 30, "Chromium")
                ws_url = next(t for t in pages if t["type"] == "page")[
                    "webSocketDebuggerUrl"
                ]
                async with session.ws_connect(ws_url, max_msg_size=0) as ws:
                    message_id = 0

                    async def call(method: str, **params):
                        nonlocal message_id
                        message_id += 1
                        await ws.send_json(
                            {"id": message_id, "method": method, "params": params}
                        )
                        async for msg in ws:
                            data = json.loads(msg.data)
                            if data.get("id") == message_id:
                                return data.get("result")

                    await call(
                        "Emulation.setDeviceMetricsOverride",
                        width=width,
                        height=height,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    # The frontend reads its login, theme and language from local storage
                    await call("Page.navigate", url=f"{BASE_URL}/manifest.json")
                    await asyncio.sleep(1)
                    storage = {
                        "hassTokens": json.dumps(hass_tokens),
                        "selectedTheme": json.dumps({"theme": "default", "dark": True}),
                        "selectedLanguage": json.dumps("en"),
                    }
                    await call(
                        "Runtime.evaluate",
                        expression=";".join(
                            f"localStorage.setItem({json.dumps(k)}, {json.dumps(v)})"
                            for k, v in storage.items()
                        ),
                    )
                    await call("Page.navigate", url=f"{BASE_URL}/{DASHBOARD}/0")
                    # Cards render lazily, give them time to load icons and history
                    await asyncio.sleep(10)
                    # Grow the window to the height of the dashboard, so no card is cut off
                    content = await call(
                        "Runtime.evaluate",
                        expression="document.scrollingElement.scrollHeight",
                        returnByValue=True,
                    )
                    content_height = (content or {}).get("result", {}).get("value") or 0
                    if content_height > height:
                        await call(
                            "Emulation.setDeviceMetricsOverride",
                            width=width,
                            height=min(content_height, MAX_HEIGHT),
                            deviceScaleFactor=1,
                            mobile=False,
                        )
                        await asyncio.sleep(3)
                    shot = await call("Page.captureScreenshot", format="png")
                    if not shot:
                        raise SystemExit("Chromium returned no screenshot")
                    output.write_bytes(base64.b64decode(shot["data"]))
        finally:
            chrome.terminate()
            await chrome.wait()


async def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--width", type=int, default=1940)
    parser.add_argument("--height", type=int, default=1270)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--keep", action="store_true", help=f"Keep {SERVICE} running on {BASE_URL}"
    )
    args = parser.parse_args()

    # Recreated, so it starts from the clean config in docker/config.tar.gz
    compose("up", "-d", "--force-recreate", SERVICE)
    try:
        async with aiohttp.ClientSession() as session:
            tokens = await login(session)
            await wait_for_entities(session, tokens["access_token"])
            await create_dashboard(session, tokens["access_token"])
        await screenshot(tokens, args.width, args.height, args.output)
        print(f"Saved {args.output}")
    finally:
        if not args.keep:
            compose("rm", "--stop", "--force", SERVICE)


if __name__ == "__main__":
    asyncio.run(main())
