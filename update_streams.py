#!/usr/bin/env python3
"""
update_streams.py — Zero-dependency YouTube Live stream resolver for Joker343-99/Feed-Update.

Uses free YouTube RSS feeds (0 quota) + YouTube Data API v3 videos.list (1 unit per 50 videos)
with throttled search.list fallback (max once every 3 hours per channel if missing from RSS)
so a 15-minute GitHub Action stays well under YouTube's 10,000 free daily quota units.

Setup:
  1. Create a free YouTube Data API v3 key in Google Cloud Console.
  2. In GitHub repo -> Settings -> Secrets and variables -> Actions -> New repository secret:
       Name:  YOUTUBE_API_KEY
       Value: <your API key>
  3. In your workflow YAML step that runs this script, pass:
       env:
         YOUTUBE_API_KEY: ${{ secrets.YOUTUBE_API_KEY }}
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
OUT_FILE = "streams.json"
SEARCH_COOLDOWN_SECONDS = 3 * 3600  # Max 1 search.list fallback per channel every 3 hours

CHANNELS = [
    {"key": "france24", "label": "FRANCE 24 English", "channelId": "UCQfwfsi5VrQ8yKZ-UWmAEFg", "searchUrl": "https://www.youtube.com/@France24_en/streams", "fallbackVideoId": "HvZt-nh9sGg"},
    {"key": "aljazeera", "label": "Al Jazeera English", "channelId": "UCNye-wNBqNL5ZzHSJj3l8Bg", "searchUrl": "https://www.youtube.com/@aljazeeraenglish/streams"},
    {"key": "dwnews", "label": "DW News", "channelId": "UCknLrEdhRCp1aegoMqRaCZg", "searchUrl": "https://www.youtube.com/@dwnews/streams", "fallbackVideoId": "LuKwFajn37U"},
    {"key": "skynews", "label": "Sky News", "channelId": "UCoMdktPbSTixAyNGwb-UYkQ", "searchUrl": "https://www.youtube.com/@SkyNews/streams"},
    {"key": "trtworld", "label": "TRT World", "channelId": "UC7fWeaHhqgM4Ry-RMpM2YYw", "searchUrl": "https://www.youtube.com/@TRTWorld/streams"},
    {"key": "abcnews", "label": "ABC News Live", "channelId": "UCBi2mrWuNuyYy4gbM6fU18Q", "searchUrl": "https://www.youtube.com/@ABCNews/streams"},
    {"key": "nbcnews", "label": "NBC News NOW", "channelId": "UCeY0bbntWzzVIaj2z3QigXg", "searchUrl": "https://www.youtube.com/@NBCNews/streams"},
    {"key": "cbsnews", "label": "LiveNOW from FOX", "channelId": "UCJg9wBPyKMNA5sRDnvzmkdg", "searchUrl": "https://www.youtube.com/@livenowfox/streams"},
    {"key": "bloomberg", "label": "Bloomberg Television", "channelId": "UCUMZ7gohGI9HcU9VNsr2FJQ", "searchUrl": "https://www.youtube.com/@markets/streams"},
    {"key": "nhkworld", "label": "NHK WORLD-JAPAN", "channelId": "UCSPEjw8F2nQDtmUKPFNF7_A", "searchUrl": "https://www.youtube.com/@NHKWORLDJAPAN/streams"},
    {"key": "cna", "label": "CNA (Channel NewsAsia)", "channelId": "UC83jt4dlz1Gjl58fzQrrKZg", "searchUrl": "https://www.youtube.com/@channelnewsasia/streams"},
    {"key": "wion", "label": "WION (World Is One)", "channelId": "UC_gUM8rL-Lrg6O3adPW9K1g", "searchUrl": "https://www.youtube.com/@WION/streams"},
    {"key": "taiwanplus", "label": "ABC News (Australia)", "channelId": "UCVgO39Bk5sMo66-6o6Spn6Q", "searchUrl": "https://www.youtube.com/@abcnewsaustralia/streams"},
    {"key": "arirang", "label": "Arirang News", "channelId": "UCzznO4xSV8BKnUBPyswtCUw", "searchUrl": "https://www.youtube.com/@ArirangCoKrArirangNEWS/streams"},
    {"key": "euronews", "label": "Euronews English", "channelId": "UCSrZ3UV4jOidv8ppoVuvW9Q", "searchUrl": "https://www.youtube.com/@euronews/streams", "fallbackVideoId": "pykpO5kQJ98"},
    {"key": "nasalive", "label": "Sen 4K ISS Live (Earth from Space)", "channelId": "UCLA_DiR1FfKNvjuUpBHmylQ", "searchUrl": "https://www.youtube.com/@Sen/streams", "fallbackVideoId": "fO9e9jnhYK8"},
    {"key": "kilauea", "label": "Kilauea Volcano Live (USGS Cams)", "channelId": "UC-I69toJP1JJGUSID_xwmLw", "searchUrl": "https://www.youtube.com/channel/UC-I69toJP1JJGUSID_xwmLw/live"},
    {"key": "explore", "label": "Namib Desert Wildlife Cam (24/7 Live)", "channelId": "UC-2KSeUU5SMCX6XLRD-AEvw", "searchUrl": "https://www.youtube.com/@NamibiaCam/streams", "fallbackVideoId": "ydYDqZQpim8"},
    {"key": "railfan", "label": "Virtual Railfan Live Cams", "channelId": "UCOIkT9bq-1N2BvrsBjhNlag", "searchUrl": "https://www.youtube.com/channel/UCOIkT9bq-1N2BvrsBjhNlag/live"},
]

DEFAULT_SLOT_KEYS = ["france24", "cbsnews", "dwnews"]


def http_get(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Feed-Update-Bot/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_rss_video_ids(channel_id: str) -> list[str]:
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        xml = http_get(url, timeout=12)
        return list(dict.fromkeys(re.findall(r"<yt:videoId>([A-Za-z0-9_-]{11})</yt:videoId>", xml)))[:10]
    except Exception:
        return []


def check_videos_live(video_ids: list[str]) -> dict[str, dict]:
    """Batch-check up to 50 video IDs per API call (1 quota unit per 50 videos)."""
    live_map: dict[str, dict] = {}
    unique_ids = list(dict.fromkeys(v for v in video_ids if re.fullmatch(r"[A-Za-z0-9_-]{11}", v or "")))
    for i in range(0, len(unique_ids), 50):
        batch = unique_ids[i : i + 50]
        params = urllib.parse.urlencode({
            "part": "snippet,liveStreamingDetails",
            "id": ",".join(batch),
            "key": API_KEY,
        })
        url = f"https://www.googleapis.com/youtube/v3/videos?{params}"
        try:
            data = json.loads(http_get(url, timeout=15))
            for item in data.get("items", []):
                snip = item.get("snippet", {})
                if snip.get("liveBroadcastContent") == "live":
                    live_map[item["id"]] = {
                        "videoId": item["id"],
                        "channelId": snip.get("channelId", ""),
                        "title": snip.get("title", ""),
                    }
        except urllib.error.HTTPError as e:
            print(f"[WARN] videos.list HTTP {e.code}: {e.read().decode('utf-8', errors='replace')[:200]}", file=sys.stderr)
        except Exception as e:
            print(f"[WARN] videos.list failed: {e}", file=sys.stderr)
    return live_map


def search_channel_live(channel_id: str) -> dict | None:
    """Fallback search.list call (100 units) — only used when RSS + cache miss."""
    params = urllib.parse.urlencode({
        "part": "snippet",
        "channelId": channel_id,
        "eventType": "live",
        "type": "video",
        "maxResults": 1,
        "key": API_KEY,
    })
    url = f"https://www.googleapis.com/youtube/v3/search?{params}"
    try:
        data = json.loads(http_get(url, timeout=15))
        items = data.get("items", [])
        if items:
            vid = items[0].get("id", {}).get("videoId")
            title = items[0].get("snippet", {}).get("title", "")
            if vid:
                return {"videoId": vid, "channelId": channel_id, "title": title}
    except urllib.error.HTTPError as e:
        print(f"[WARN] search.list HTTP {e.code} for {channel_id}", file=sys.stderr)
    except Exception as e:
        print(f"[WARN] search.list failed for {channel_id}: {e}", file=sys.stderr)
    return None


def main() -> int:
    if not API_KEY:
        print("[ERROR] YOUTUBE_API_KEY environment variable is not set.", file=sys.stderr)
        return 1

    now_ts = int(time.time())
    prev_channels: dict[str, dict] = {}
    if os.path.exists(OUT_FILE):
        try:
            with open(OUT_FILE, "r", encoding="utf-8") as f:
                old = json.load(f)
            for ch in old.get("channels", []):
                if ch.get("key"):
                    prev_channels[ch["key"]] = ch
        except Exception:
            pass

    # 1. Gather candidate IDs from previous streams.json + fallback IDs + free RSS feeds (0 API quota)
    candidates_by_key: dict[str, list[str]] = {}
    all_candidates: list[str] = []
    for ch in CHANNELS:
        cands: list[str] = []
        prev = prev_channels.get(ch["key"], {})
        if prev.get("videoId"):
            cands.append(prev["videoId"])
        if ch.get("fallbackVideoId"):
            cands.append(ch["fallbackVideoId"])
        cands.extend(fetch_rss_video_ids(ch["channelId"]))
        cands = list(dict.fromkeys(cands))
        candidates_by_key[ch["key"]] = cands
        all_candidates.extend(cands)

    # 2. Batch-verify all candidate IDs in 1-3 cheap videos.list calls (1 unit per 50 videos)
    live_by_vid = check_videos_live(all_candidates)

    results = []
    live_total = 0
    for ch in CHANNELS:
        key = ch["key"]
        prev = prev_channels.get(key, {})
        found = None
        for vid in candidates_by_key.get(key, []):
            if vid in live_by_vid:
                found = live_by_vid[vid]
                break

        # 3. Throttled search.list fallback if not found in cache/RSS
        last_search = int(prev.get("lastSearchTs") or 0)
        if not found and (now_ts - last_search) >= SEARCH_COOLDOWN_SECONDS:
            found = search_channel_live(ch["channelId"])
            last_search = now_ts

        if found:
            live_total += 1
            results.append({
                "key": key,
                "label": ch["label"],
                "status": "live",
                "isLive": True,
                "videoId": found["videoId"],
                "liveTitle": found.get("title", ""),
                "lastSearchTs": last_search,
            })
        else:
            results.append({
                "key": key,
                "label": ch["label"],
                "status": "offline",
                "isLive": False,
                "videoId": ch.get("fallbackVideoId", ""),
                "liveTitle": "",
                "lastSearchTs": last_search,
            })

    # Build top 3 default watchfloor slots hydrated with live 11-char video IDs
    by_key = {r["key"]: r for r in results}
    ch_meta = {c["key"]: c for c in CHANNELS}
    default_streams = []
    for idx, skey in enumerate(DEFAULT_SLOT_KEYS, start=1):
        r = by_key.get(skey, {})
        m = ch_meta[skey]
        default_streams.append({
            "id": f"slot-{idx}",
            "presetKey": skey,
            "label": m["label"],
            "hint": r.get("liveTitle") or f"Official 24/7 {m['label']} live stream",
            "searchUrl": m["searchUrl"],
            "url": r.get("videoId") or m.get("fallbackVideoId") or m["channelId"],
        })

    payload = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "liveCount": live_total,
        "streams": default_streams,
        "channels": results,
    }
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"[OK] Updated {OUT_FILE}: {live_total}/{len(CHANNELS)} channels live.")
    return 0


if __name__ == "__main__":
    sys.exit(main())