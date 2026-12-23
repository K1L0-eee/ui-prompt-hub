#!/usr/bin/env python3
"""Capture real 1280x960 (4:3) homepage screenshots via local headless Chrome."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data" / "styles.json"
OUT_DIR = ROOT / "web" / "screenshots"
CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]
TARGET_IDS = [
    "retro-summer-os",
    "geek-notebook-saas",
    "nordic-hardware-spec",
    "creator-pop-brutal",
    "handheld-yellow-pop",
    "traditional-color-scroll",
    "mythic-bestiary-archive",
    "silkroad-mural-museum",
    "zen-beverage-minimal",
    "youth-culture-zine",
]


def _find_browser() -> str:
    for candidate in CHROME_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    raise RuntimeError("No local Chrome/Edge executable found.")


def _kill_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )


def capture_one(browser: str, url: str, out_path: Path, timeout: int = 25) -> tuple[bool, int, str]:
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        "--window-size=1280,960",
        "--virtual-time-budget=6000",
        f"--screenshot={out_path}",
        url,
    ]
    start = time.monotonic()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc.pid)
        return False, 0, f"timeout after {timeout}s"

    elapsed = round(time.monotonic() - start, 1)
    if out_path.is_file() and out_path.stat().st_size > 15_000:
        return True, out_path.stat().st_size, f"ok ({elapsed}s)"
    size = out_path.stat().st_size if out_path.is_file() else 0
    if out_path.is_file():
        out_path.unlink(missing_ok=True)
    return False, size, f"too small ({size} bytes, {elapsed}s)"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    browser = _find_browser()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    by_id = {s["id"]: s for s in data["styles"]}

    captured_ids: set[str] = set()
    for sid in TARGET_IDS:
        style = by_id.get(sid)
        if not style or not style.get("references"):
            continue
        url = style["references"][0]["url"]
        out_path = OUT_DIR / f"{sid}.png"
        ok, size, msg = capture_one(browser, url, out_path)
        print(f"{sid:<26} {'OK' if ok else 'SKIP':<4} {size:>8} B  {msg}  {url}", flush=True)
        if ok:
            style["screenshot"] = f"/screenshots/{sid}.png"
            captured_ids.add(sid)

    # Move styles with real screenshots to the top so the first screen shows real website photos.
    with_shot = [s for s in data["styles"] if s.get("screenshot")]
    without_shot = [s for s in data["styles"] if not s.get("screenshot")]
    data["styles"] = with_shot + without_shot
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Captured {len(captured_ids)}/{len(TARGET_IDS)} screenshots.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
