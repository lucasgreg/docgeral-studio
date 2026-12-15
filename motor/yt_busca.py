# -*- coding: utf-8 -*-
"""yt_busca.py - YouTube search and download through yt-dlp (free, no key). Search reads metadata only; nothing is
downloaded until the director picks a video.

Footage from YouTube belongs to its channel: a Content ID claim is possible on any of it. The studio says so on screen.
"""
import json
import random
import threading
import time
import subprocess
import sys

FMT720 = "22/bestvideo[height<=720][ext=mp4]+bestaudio/18"
VETO_TITLE = ("vlog", "reaction", "reacts", "challenge", "podcast", "interview", "i spent", "asmr", "gameplay", "#shorts",
              "unboxing", "prank", "tier list")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def sh(args, timeout=600):
    """Runs yt-dlp as `python -m yt_dlp` (installed with the studio's requirements; no PATH needed)."""
    if args and args[0] == "yt-dlp":
        args = [sys.executable, "-m", "yt_dlp"] + list(args[1:])
        if "--print-json" in args:                             # 14/dez: download depois de "nao sou robo" confirmado
            import youtube_conta
            args[3:3] = youtube_conta.cookies_args()
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          creationflags=NOWIN)


_BUSCAS = threading.Semaphore(4)                  # 15/dez: buscas em ritmo de gente, não em rajada


def search(query, n=12):
    """Metadata only: id, title, channel, length, views."""
    try:
        with _BUSCAS:
            time.sleep(random.uniform(0.3, 1.2))
        r = sh(["yt-dlp", "--dump-json", "--flat-playlist", "--no-warnings", "ytsearch%d:%s" % (n, query)], timeout=120)
    except Exception:                                          # noqa: BLE001 - a stuck search: no results, next subject
        return []
    out = []
    for line in (r.stdout or "").splitlines():
        try:
            j = json.loads(line)
        except ValueError:
            continue
        out.append({"id": j.get("id"), "title": j.get("title") or "", "channel": j.get("channel") or j.get("uploader") or "",
                    "dur": float(j.get("duration") or 0), "views": j.get("view_count") or 0,
                    "url": j.get("url") or "https://www.youtube.com/watch?v=%s" % j.get("id")})
    return out
