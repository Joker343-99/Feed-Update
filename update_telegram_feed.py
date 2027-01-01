#!/usr/bin/env python3
"""
Zero-dependency public Telegram OSINT feed updater for Joker343-99/Feed-Update.
- Fetches https://t.me/s/<handle> (public web preview, no API key or login required).
- Automatically drops posts older than MAX_AGE_HOURS (default: 24 hours).
- Strips raw Twitter/X media URLs (/photo/1, /video/1), t.co links, and "tweet" stubs.
- Automatically translates non-English posts (Ukrainian, Spanish, Russian) to English.
- Writes telegram_osint.json for thomastrader.com Live Desk.
"""
import html as html_lib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CHANNELS = [
    # Cuba / Caribbean
    {"handle": "eltoquecom", "name": "elTOQUE", "theater": "Cuba / Caribbean", "tier": "Ground Press", "lang": "es"},
    {"handle": "diario14ymedio", "name": "14ymedio", "theater": "Cuba / Caribbean", "tier": "Ground Press", "lang": "es"},
    {"handle": "martinoticiasoficial", "name": "Martí Noticias", "theater": "Cuba / Caribbean", "tier": "State-Funded", "lang": "es"},
    # Global / Multi-Theater
    {"handle": "osintlive", "name": "OSINT Live", "theater": "Global", "tier": "Aggregator", "lang": "en"},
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

MAX_AGE_HOURS = 24  # Automatically expire posts older than 24 hours (change to 36 or 48 if desired)
MAX_POSTS_PER_CHANNEL = 6
MAX_TOTAL_ITEMS = 85
REQUEST_DELAY_SEC = 1.2
TIMEOUT_SEC = 15

CUBA_RE = re.compile(r"\b(cuba|cuban|havana|guantanamo|caribbean|diaz-canel|díaz-canel|southcom|straits of florida)\b", re.I)
ME_RE = re.compile(r"\b(iran|israel|gaza|hormuz|houthi|yemen|lebanon|hezbollah|syria|iraq|idf|irgc|riyadh|centcom)\b", re.I)
UA_RE = re.compile(r"\b(ukraine|ukrainian|kyiv|donetsk|kharkiv|crimea|zsu|iskander|kinzhal|shahed|geran|russia|russian)\b", re.I)

NOISE_RE = re.compile(r"\b(texas bowl|nfl|nba|mlb|nhl|ncaa|touchdown|playoffs|baylor bears|missouri tigers|ejected following)\b", re.I)

MEDIA_URL_RE = re.compile(r"https?://(?:www\.)?(?:twitter\.com|x\.com|t\.co|pic\.twitter\.com|instagram\.com|tiktok\.com|youtu\.be|youtube\.com)/\S+", re.I)
ANY_MEDIA_EXT_RE = re.compile(r"https?://\S+\.(?:jpg|jpeg|png|gif|webp|mp4|mov|webm)(?:\?\S*)?", re.I)


def is_recent(iso_ts: str, cutoff_utc: datetime) -> bool:
    if not iso_ts:
        return False
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt >= cutoff_utc
    except ValueError:
        return False


def clean_post_text(raw_html: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_lib.unescape(text)
    text = MEDIA_URL_RE.sub("", text)
    text = ANY_MEDIA_EXT_RE.sub("", text)
    lines = []
    for ln in text.splitlines():
        s = re.sub(r"[ \t]+", " ", ln).strip()
        if not s:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        if s.lower() in ("tweet", "video", "photo", "media", "open source intel", "warmonitor"):
            continue
        lines.append(s)
    cleaned = "\n".join(lines).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned


def translate_to_english(text: str, src_lang: str) -> tuple:
    """Translates non-English text to English via free public Google Translate endpoint (no API key)."""
    if not text or src_lang == "en":
        return text, False
    try:
        q = urllib.parse.quote(text[:900])
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=en&dt=t&q={q}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        translated = "".join(part[0] for part in data[0] if part and part[0]).strip()
        if translated:
            return translated, True
    except Exception:
        pass
    return text, False


def infer_theater(default_theater: str, text: str) -> str:
    if default_theater == "Global":
        if CUBA_RE.search(text):
            return "Cuba / Caribbean"
        if ME_RE.search(text):
            return "Middle East"
        if UA_RE.search(text):
            return "Ukraine / Europe"
    return default_theater


def parse_channel_html(page_html: str, meta: dict, cutoff_utc: datetime) -> list:
    posts = []
    chunks = re.split(r'<div class="tgme_widget_message_wrap\b', page_html)[1:]
    for chunk in chunks:
        id_m = re.search(r'data-post="([^"]+)"', chunk)
        if not id_m:
            continue
        post_ref = id_m.group(1)
        time_m = re.search(r'<time[^>]+datetime="([^"]+)"', chunk)
        published = time_m.group(1) if time_m else ""
        if not is_recent(published, cutoff_utc):
            continue
        text_m = re.search(
            r'<div class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>',
            chunk,
        )
        if not text_m:
            continue
        clean = clean_post_text(text_m.group(1))
        if len(clean) < 30:
            continue
        if meta["handle"] == "osintlive" and NOISE_RE.search(clean):
            continue
        posts.append((post_ref, published, clean))

    selected = posts[-MAX_POSTS_PER_CHANNEL:]
    out = []
    for post_ref, published, clean in selected:
        translated_text, did_translate = translate_to_english(clean, meta["lang"])
        if did_translate:
            time.sleep(0.25)
        snippet = translated_text[:420].rstrip() + ("…" if len(translated_text) > 420 else "")
        if did_translate:
            snippet = f"[{meta['lang'].upper()}→EN] " + snippet
        theater = infer_theater(meta["theater"], translated_text)
        out.append(
            {
                "id": post_ref,
                "channel": meta["handle"],
                "channelName": meta["name"],
                "theater": theater,
                "tier": meta["tier"],
                "lang": "en" if did_translate else meta["lang"],
                "translatedFrom": meta["lang"] if did_translate else None,
                "publishedAt": published,
                "text": snippet,
                "url": f"https://t.me/{post_ref}",
            }
        )
    return out


def fetch_channel(meta: dict, cutoff_utc: datetime) -> tuple:
    url = f"https://t.me/s/{meta['handle']}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        return parse_channel_html(body, meta, cutoff_utc), None
    except (urllib.error.URLError, TimeoutError, Exception) as exc:
        return [], str(exc)


def main():
    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc - timedelta(hours=MAX_AGE_HOURS)
    all_items = []
    channel_status = []
    for idx, meta in enumerate(CHANNELS):
        items, err = fetch_channel(meta, cutoff_utc)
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
        print(f"[{idx+1}/{len(CHANNELS)}] @{meta['handle']}: {len(items)} posts (<{MAX_AGE_HOURS}h)" + (f" (err: {err})" if err else ""))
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
        "updatedAt": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "maxAgeHours": MAX_AGE_HOURS,
        "channelCount": len(CHANNELS),
        "channels": channel_status,
        "items": deduped,
    }

    with open("telegram_osint.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Wrote telegram_osint.json with {len(deduped)} posts from the last {MAX_AGE_HOURS}h.")


if __name__ == "__main__":
    main()
