#!/usr/bin/env python3
"""
Auto-fetches active, embeddable 11-character YouTube Live Video IDs for
thomastrader.com Live Desk (Zero API keys required).

Writes streams.json to the repository root so the Watchfloor Stream Wall
loads exact live Video IDs instead of flaky channel-level live_stream embeds.
"""

import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

CHANNELS = [
    # Global & Europe
    {
        "key": "france24",
        "group": "Global & Europe",
        "label": "FRANCE 24 English",
        "hint": "Official 24/7 international breaking news broadcast (Paris)",
        "searchUrl": "https://www.youtube.com/@France24_en/streams",
        "channelId": "UCQfwfsi5VrQ8yKZ-UWmAEFg",
    },
    {
        "key": "aljazeera",
        "group": "Global & Europe",
        "label": "Al Jazeera English",
        "hint": "Official 24/7 Middle East & global breaking news broadcast",
        "searchUrl": "https://www.youtube.com/@aljazeeraenglish/streams",
        "channelId": "UCNye-wNBqNL5ZzHSJj3l8Bg",
    },
    {
        "key": "dwnews",
        "group": "Global & Europe",
        "label": "DW News",
        "hint": "Official 24/7 Deutsche Welle European & world news broadcast",
        "searchUrl": "https://www.youtube.com/@dwnews/streams",
        "channelId": "UCknLrEdhRCp1aegoMqRaCZg",
    },
    {
        "key": "skynews",
        "group": "Global & Europe",
        "label": "Sky News",
        "hint": "Official 24/7 UK & international breaking news live stream",
        "searchUrl": "https://www.youtube.com/@SkyNews/streams",
        "channelId": "UCoMdktPbSTixAyNGwb-UYkQ",
    },
    {
        "key": "trtworld",
        "group": "Global & Europe",
        "label": "TRT World",
        "hint": "Official 24/7 Eurasia, Middle East & world news broadcast",
        "searchUrl": "https://www.youtube.com/@TRTWorld/streams",
        "channelId": "UC7fWeaHhqgM4Ry-RMpM2YYw",
    },
    # United States
    {
        "key": "abcnews",
        "group": "United States",
        "label": "ABC News Live",
        "hint": "Official 24/7 U.S. & world breaking news stream",
        "searchUrl": "https://www.youtube.com/@ABCNews/streams",
        "channelId": "UCBi2mrWuNuyYy4gbM6fU18Q",
    },
    {
        "key": "nbcnews",
        "group": "United States",
        "label": "NBC News NOW",
        "hint": "Official 24/7 U.S. breaking news & live coverage",
        "searchUrl": "https://www.youtube.com/@NBCNews/streams",
        "channelId": "UCeY0bbntWzzVIaj2z3QigXg",
    },
    {
        "key": "cbsnews",
        "group": "United States",
        "label": "CBS News 24/7",
        "hint": "Official 24/7 U.S. & global breaking news broadcast",
        "searchUrl": "https://www.youtube.com/@CBSNews/streams",
        "channelId": "UC8p1vwvWtl6T73JiExfWs1g",
    },
    # Asia-Pacific & Markets
    {
        "key": "bloomberg",
        "group": "Asia-Pacific & Markets",
        "label": "Bloomberg Television",
        "hint": "Official 24/7 global business, markets & macroeconomics live",
        "searchUrl": "https://www.youtube.com/@markets/streams",
        "channelId": "UCUMZ7gohGI9HcU9VNsr2FJQ",
    },
    {
        "key": "nhkworld",
        "group": "Asia-Pacific & Markets",
        "label": "NHK WORLD-JAPAN",
        "hint": "Official 24/7 Japan & Indo-Pacific news broadcast in English",
        "searchUrl": "https://www.youtube.com/@NHKWORLDJAPAN/streams",
        "channelId": "UCSPEjw8F2nQDtmUKPFNF7_A",
    },
    {
        "key": "cna",
        "group": "Asia-Pacific & Markets",
        "label": "CNA (Channel NewsAsia)",
        "hint": "Official 24/7 Singapore & Asia-Pacific breaking news",
        "searchUrl": "https://www.youtube.com/@channelnewsasia/streams",
        "channelId": "UC83jt4dlz1Gjl58fzQrrKZg",
    },
    {
        "key": "wion",
        "group": "Asia-Pacific & Markets",
        "label": "WION (World Is One)",
        "hint": "Official 24/7 South Asia & global geopolitics news broadcast",
        "searchUrl": "https://www.youtube.com/@WION/streams",
        "channelId": "UC_gUM8rL-Lrg6O3adPW9K1g",
    },
    # Specialist & Orbital
    {
        "key": "taiwanplus",
        "group": "Specialist & Orbital",
        "label": "TaiwanPlus News",
        "hint": "English-language 24/7 news & Indo-Pacific coverage from Taipei",
        "searchUrl": "https://www.youtube.com/@TaiwanPlusNews/streams",
        "channelId": "UCCJBSLNtozkO-NqjpPZujiQ",
    },
    {
        "key": "arirang",
        "group": "Specialist & Orbital",
        "label": "Arirang News",
        "hint": "English-language 24/7 Korean Peninsula & Asian defense broadcast (Seoul)",
        "searchUrl": "https://www.youtube.com/@ArirangCoKrArirangNEWS/streams",
        "channelId": "UCzznO4xSV8BKnUBPyswtCUw",
    },
    {
        "key": "euronews",
        "group": "Specialist & Orbital",
        "label": "Euronews English",
        "hint": "Official 24/7 pan-European breaking news & diplomacy broadcast",
        "searchUrl": "https://www.youtube.com/@euronews/streams",
        "channelId": "UCSrZ3UV4jOidv8ppoVuvW9Q",
    },
    {
        "key": "nasalive",
        "group": "Specialist & Orbital",
        "label": "NASA Live / ISS HD",
        "hint": "Official NASA 24/7 orbital Earth views, launches & mission coverage",
        "searchUrl": "https://www.youtube.com/@NASA/streams",
        "channelId": "UCLA_DiR1FfKNvjuUpBHmylQ",
    },
    # 24/7 Live Cams
    {
        "key": "kilauea",
        "group": "24/7 Live Cams",
        "label": "Kilauea Volcano Live (USGS Cams)",
        "hint": "24/7 live USGS Kilauea volcano cams and Hawaii seismic telemetry",
        "searchUrl": "https://www.youtube.com/channel/UC-I69toJP1JJGUSID_xwmLw/live",
        "channelId": "UC-I69toJP1JJGUSID_xwmLw",
    },
    {
        "key": "explore",
        "group": "24/7 Live Cams",
        "label": "Explore.org Live Nature Cams",
        "hint": "24/7 live unscripted wildlife and nature webcams worldwide",
        "searchUrl": "https://www.youtube.com/channel/UC-2KSeUU5SMCX6XLRD-AEvw/live",
        "channelId": "UC-2KSeUU5SMCX6XLRD-AEvw",
    },
    {
        "key": "railfan",
        "group": "24/7 Live Cams",
        "label": "Virtual Railfan Live Cams",
        "hint": "24/7 live freight & passenger rail junction cameras across the U.S.",
        "searchUrl": "https://www.youtube.com/channel/UCOIkT9bq-1N2BvrsBjhNlag/live",
        "channelId": "UCOIkT9bq-1N2BvrsBjhNlag",
    },
]


def fetch_html(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": "en-US,en;q=0.9",
            "Cookie": "CONSENT=YES+cb.20210328-17-p0.en+FX+667",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def extract_player_response(html: str):
    """Extract ytInitialPlayerResponse JSON object from a YouTube watch/live page."""
    marker = "var ytInitialPlayerResponse = "
    idx = html.find(marker)
    if idx == -1:
        marker = "ytInitialPlayerResponse = "
        idx = html.find(marker)
    if idx == -1:
        return None
    start = html.find("{", idx + len(marker))
    if start == -1:
        return None
    decoder = json.JSONDecoder()
    try:
        obj, _ = decoder.raw_decode(html, start)
        return obj
    except Exception:
        return None


def inspect_watch_video(video_id: str):
    """Check if a specific YouTube video ID is actively live and embeddable."""
    try:
        html = fetch_html(f"https://www.youtube.com/watch?v={video_id}")
    except Exception:
        return None
    pr = extract_player_response(html)
    if not pr:
        return None
    vd = pr.get("videoDetails") or {}
    ps = pr.get("playabilityStatus") or {}
    is_live = bool(vd.get("isLive")) and ps.get("status") == "OK"
    playable_in_embed = ps.get("playableInEmbed", True) is not False
    return {
        "videoId": vd.get("videoId") or video_id,
        "title": vd.get("title") or "",
        "isLive": is_live,
        "playableInEmbed": playable_in_embed,
    }


def extract_live_candidates_from_streams_tab(channel_id: str, limit: int = 5):
    """Fallback: scan channel /streams tab for videoIds tagged as LIVE."""
    try:
        html = fetch_html(f"https://www.youtube.com/channel/{channel_id}/streams")
    except Exception:
        return []
    # Find videoRenderer blocks that contain "style":"LIVE"
    found = []
    for m in re.finditer(r'"videoId":"([a-zA-Z0-9_-]{11})"', html):
        vid = m.group(1)
        if vid in found:
            continue
        window = html[m.start() : m.start() + 3500]
        if '"style":"LIVE"' in window or '"iconType":"LIVE"' in window:
            found.append(vid)
            if len(found) >= limit:
                break
    return found


def resolve_channel(ch: dict) -> dict:
    cid = ch["channelId"]
    result = {
        "key": ch["key"],
        "group": ch["group"],
        "label": ch["label"],
        "hint": ch["hint"],
        "searchUrl": ch["searchUrl"],
        "channelId": cid,
        "videoId": "",
        "isLive": False,
        "playableInEmbed": False,
        "status": "offline",
        "liveTitle": "",
    }

    # 1. Try direct /channel/<UC>/live redirect page
    try:
        html = fetch_html(f"https://www.youtube.com/channel/{cid}/live")
        pr = extract_player_response(html)
        if pr:
            vd = pr.get("videoDetails") or {}
            ps = pr.get("playabilityStatus") or {}
            vid = vd.get("videoId") or ""
            is_live = bool(vd.get("isLive")) and ps.get("status") == "OK"
            playable = ps.get("playableInEmbed", True) is not False
            if vid and is_live and playable:
                result.update(
                    {
                        "videoId": vid,
                        "isLive": True,
                        "playableInEmbed": True,
                        "status": "live",
                        "liveTitle": vd.get("title") or "",
                    }
                )
                return result
            elif vid and is_live and not playable:
                result.update(
                    {
                        "videoId": vid,
                        "isLive": True,
                        "playableInEmbed": False,
                        "status": "embed-blocked",
                        "liveTitle": vd.get("title") or "",
                    }
                )
    except Exception:
        pass

    # 2. Fallback: scan /streams tab for another active embeddable livestream on the same channel
    for cand_vid in extract_live_candidates_from_streams_tab(cid, limit=4):
        if cand_vid == result["videoId"]:
            continue
        info = inspect_watch_video(cand_vid)
        if info and info["isLive"] and info["playableInEmbed"]:
            result.update(
                {
                    "videoId": info["videoId"],
                    "isLive": True,
                    "playableInEmbed": True,
                    "status": "live",
                    "liveTitle": info["title"],
                }
            )
            return result
        elif info and info["isLive"] and not result["isLive"]:
            result.update(
                {
                    "videoId": info["videoId"],
                    "isLive": True,
                    "playableInEmbed": False,
                    "status": "embed-blocked",
                    "liveTitle": info["title"],
                }
            )

    return result


def main():
    resolved = []
    live_ok = 0
    for ch in CHANNELS:
        info = resolve_channel(ch)
        resolved.append(info)
        if info["status"] == "live":
            live_ok += 1
        print(
            f"[{info['status']:13s}] {info['label']:32s} -> {info['videoId'] or info['channelId']}",
            flush=True,
        )

    # Pick default 3-slot lineup preferring France 24, Al Jazeera, DW News, or first 3 live channels
    preferred_keys = ["france24", "aljazeera", "dwnews", "skynews", "euronews", "abcnews"]
    by_key = {c["key"]: c for c in resolved}
    chosen = []
    for k in preferred_keys:
        c = by_key.get(k)
        if c and c["status"] == "live" and c not in chosen:
            chosen.append(c)
        if len(chosen) == 3:
            break
    for c in resolved:
        if len(chosen) == 3:
            break
        if c["status"] == "live" and c not in chosen:
            chosen.append(c)
    for k in ["france24", "aljazeera", "dwnews"]:
        if len(chosen) == 3:
            break
        c = by_key[k]
        if c not in chosen:
            chosen.append(c)

    slots = []
    for i, c in enumerate(chosen[:3], start=1):
        slots.append(
            {
                "id": f"slot-{i}",
                "presetKey": c["key"],
                "label": c["label"],
                "hint": c["hint"],
                "searchUrl": c["searchUrl"],
                "url": c["videoId"] if c["status"] == "live" else c["channelId"],
            }
        )

    payload = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "liveCount": live_ok,
        "totalChannels": len(resolved),
        "channels": resolved,
        "streams": slots,
    }

    with open("streams.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    print(f"\nWrote streams.json ({live_ok}/{len(resolved)} live & embeddable channels).")


if __name__ == "__main__":
    sys.exit(main() or 0)