#!/usr/bin/env python3
"""
Zero-dependency public Telegram OSINT feed updater for Joker343-99/Feed-Update.
Fetches https://t.me/s/<handle> (public web preview, no API key or login required),
extracts recent posts with timestamps and direct links, tags each item with
theater and analytical source tier, and writes telegram_osint.json.
"""
import html as html_lib
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CHANNELS = [
    # Cuba / Caribbean
    {"handle": "eltoquecom", "name": "elTOQUE", "theater": "Cuba / Caribbean", "tier": "Ground Press", "lang": "es"},
    {"handle": "diario14ymedio", "name": "14ymedio", "theater": "Cuba / Caribbean", "tier": "Ground Press", "lang": "es"},
    {"handle": "martinoticiasoficial", "name": "Martí Noticias", "theater": "Cuba / Caribbean", "tier": "State-Funded", "lang": "es"},
    {"handle": "osintlive", "name": "OSINT Live", "theater": "Cuba / Caribbean", "tier": "Aggregator", "lang": "en"},
    # Global / Multi-Theater
    {"handle": "OSINTdefender", "name": "OSINTdefender", "theater": "Global", "tier": "Aggregator", "lang": "en"},
    {"handle": "informnapalm", "name": "InformNapalm", "theater": "Ukraine / Europe", "tier": "OSINT Telemetry", "lang": "uk"},
    # Middle East
    {"handle": "idfofficial", "name": "IDF Official", "theater": "Middle East", "tier": "Official", "lang": "en"},
    {"handle": "englishabuali", "name": "Abu Ali Express (EN)", "theater": "Middle East", "tier": "Aggregator", "lang": "en"},
    # Ukraine / Eastern Europe
    {"handle": "kpszsu", "name": "Ukrainian Air Force", "theater": "Ukraine / Europe", "tier": "Official", "lang": "uk"},
    {"handle": "GeneralStaffZSU", "name": "General Staff ZSU", "theater": "Ukraine / Europe", "tier": "Official", "lang": "uk"},
    {"handle": "DeepStateUA", "name": "DeepState UA", "theater": "Ukraine / Europe", "tier": "OSINT Telemetry", "lang": "uk"},
    {"handle": "war_monitor", "name": "War Monitor", "theater": "Ukraine / Europe", "tier": "OSINT Telemetry", "lang": "uk"},
    {"handle": "ukraine_context", "name": "Ukraine Context", "theater": "Ukraine / Europe", "tier": "OSINT Telemetry", "lang": "uk"},
    {"handle": "mod_russia_en", "name": "Russian MoD (EN)", "theater": "Ukraine / Europe", "tier": "Counter-Narrative", "lang": "en"},
    {"handle": "rybar_in_english", "name": "Rybar (EN)", "theater": "Global", "tier": "Counter-Narrative", "lang": "en"},
]

MAX_POSTS_PER_CHANNEL = 6
MAX_TOTAL_ITEMS = 85
REQUEST_DELAY_SEC = 1.4
TIMEOUT_SEC = 15

CUBA_RE = re.compile(r"\b(cuba|cuban|havana|guantanamo|caribbean|diaz-canel|díaz-canel|southcom|straits of florida)\b", re.I)
ME_RE = re.compile(r"\b(iran|israel|gaza|hormuz|houthi|yemen|lebanon|hezbollah|syria|iraq|idf|irgc|riyadh|centcom)\b", re.I)
UA_RE = re.compile(r"\b(ukraine|ukrainian|kyiv|donetsk|kharkiv|crimea|zsu|iskander|kinzhal|shahed|geran|russia|russian)\b", re.I)


def strip_html(raw: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_lib.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def infer_theater(default_theater: str, text: str) -> str:
    if default_theater in ("Global", "Cuba / Caribbean"):
        if CUBA_RE.search(text):
            return "Cuba / Caribbean"
        if ME_RE.search(text):
            return "Middle East"
        if UA_RE.search(text):
            return "Ukraine / Europe"
    return default_theater


def parse_channel_html(page_html: str, meta: dict) -> list:
    posts = []
    chunks = re.split(r'<div class="tgme_widget_message_wrap\b', page_html)[1:]
    for chunk in chunks:
        id_m = re.search(r'data-post="([^"]+)"', chunk)
        if not id_m:
            continue
        post_ref = id_m.group(1)
        time_m = re.search(r'<time[^>]+datetime="([^"]+)"', chunk)
        published = time_m.group(1) if time_m else ""
        text_m = re.search(
            r'<div class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>',
            chunk,
        )
        if not text_m:
            continue
        clean = strip_html(text_m.group(1))
        if len(clean) < 25:
            continue
        snippet = clean[:420].rstrip() + ("…" if len(clean) > 420 else "")
        theater = infer_theater(meta["theater"], clean)
        posts.append(
            {
                "id": post_ref,
                "channel": meta["handle"],
                "channelName": meta["name"],
                "theater": theater,
                "tier": meta["tier"],
                "lang": meta["lang"],
                "publishedAt": published,
                "text": snippet,
                "url": f"https://t.me/{post_ref}",
            }
        )
    return posts[-MAX_POSTS_PER_CHANNEL:]


def fetch_channel(meta: dict) -> tuple:
    url = f"https://t.me/s/{meta['handle']}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        return parse_channel_html(body, meta), None
    except (urllib.error.URLError, TimeoutError, Exception) as exc:
        return [], str(exc)


def main():
    all_items = []
    channel_status = []
    for idx, meta in enumerate(CHANNELS):
        items, err = fetch_channel(meta)
        all_items.extend(items)
        channel_status.append(
            {
                "handle": meta["handle"],
                "name": meta["name"],
                "theater": meta["theater"],
                "tier": meta["tier"],
                "lang": meta["lang"],
                "count": len(items),
                "ok": err is None,
            }
        )
        print(f"[{idx+1}/{len(CHANNELS)}] @{meta['handle']}: {len(items)} posts" + (f" (err: {err})" if err else ""))
        if idx < len(CHANNELS) - 1:
            time.sleep(REQUEST_DELAY_SEC)

    seen = set()
    deduped = []
    for it in sorted(all_items, key=lambda x: x.get("publishedAt") or "", reverse=True):
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        deduped.append(it)
        if len(deduped) >= MAX_TOTAL_ITEMS:
            break

    payload = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "channelCount": len(CHANNELS),
        "channels": channel_status,
        "items": deduped,
    }

    with open("telegram_osint.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Wrote telegram_osint.json with {len(deduped)} items from {len(CHANNELS)} channels.")


if __name__ == "__main__":
    main()
