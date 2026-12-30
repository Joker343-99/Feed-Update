#!/usr/bin/env python3
"""
Auto-fetches breaking military, defense & geopolitical news RSS feeds plus open
global hazard telemetry (GDACS, NASA EONET v3, USGS M5.0+ Quakes), merges them
with your pinned manual briefings in my_notes.json, and writes briefings.json.
Zero external dependencies (Python 3 standard library only).
"""

import email.utils
import hashlib
import html
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANUAL_FILE = os.path.join(ROOT, "my_notes.json")
OUTPUT_FILE = os.path.join(ROOT, "briefings.json")
FLEET_OUTPUT_FILE = os.path.join(ROOT, "fleet_tracker.json")
FLEET_OVERRIDES_FILE = os.path.join(ROOT, "fleet_overrides.json")

USNI_FLEET_FEED = "https://news.usni.org/category/fleet-tracker/feed/"
NAVAL_OSINT_FEEDS = [
    ("USNI News", "https://news.usni.org/feed/"),
    ("Naval News", "https://www.navalnews.com/feed/"),
    ("The War Zone", "https://www.twz.com/feed"),
    ("gCaptain", "https://gcaptain.com/feed/"),
    ("Barents Observer", "https://www.thebarentsobserver.com/rss"),
]

NATION_OSINT_RULES = {
    "USA": re.compile(
        r"\b(u\.s\.\s*navy|usn|carrier strike group|amphibious ready group|"
        r"cvn-\d+|lhd-\d+|lha-\d+|uss\s+[a-z]+|southcom|centcom|7th fleet|5th fleet)\b",
        re.IGNORECASE,
    ),
    "China": re.compile(
        r"\b(fujian|cv-18|shandong|cv-17|liaoning|cv-16|type\s*00[34]|"
        r"pla\s*navy|plan\s+(?:carrier|warship|destroyer|fleet|frigate)|"
        r"chinese\s+(?:carrier|navy|warship|destroyer|submarine)|miyako strait|taiwan strait)\b",
        re.IGNORECASE,
    ),
    "Russia": re.compile(
        r"\b(kuznetsov|nakhimov|pyotr velikiy|yasen|borei|gorshkov|"
        r"russian\s+(?:navy|warship|submarine|fleet|corvette|frigate)|"
        r"black sea fleet|northern fleet|pacific fleet|baltic fleet|novorossiysk|severodvinsk)\b",
        re.IGNORECASE,
    ),
    "Iran": re.compile(
        r"\b(strait of hormuz|iranian\s+(?:navy|warship|drone|mine|vessel|forces)|"
        r"irgc\s*navy|irin|ukmto|persian gulf|gulf of oman|red sea|houthi|bandar abbas)\b",
        re.IGNORECASE,
    ),
    "Cuba": re.compile(
        r"\b(cuba|cuban\s+(?:navy|military|coast|airspace)|havana|guantanamo|"
        r"caribbean\s+(?:deployment|strike|patrol|navy))\b",
        re.IGNORECASE,
    ),
}

KNOWN_SEA_REGIONS = [
    "Arabian Sea", "South China Sea", "East China Sea", "Philippine Sea",
    "Western Pacific", "Eastern Pacific", "Pacific Ocean", "Atlantic Ocean",
    "Mediterranean Sea", "Eastern Mediterranean", "Red Sea", "Persian Gulf",
    "Gulf of Oman", "Gulf of Aden", "Caribbean Sea", "Black Sea", "Baltic Sea",
    "Barents Sea", "North Sea", "Indian Ocean", "Andaman Sea", "Strait of Hormuz",
    "Yokosuka, Japan", "Sasebo, Japan", "Norfolk, Va.", "Norfolk, VA",
    "San Diego, Calif.", "San Diego, CA", "Bremerton, Wash.", "Pearl Harbor, Hawaii",
    "Guam", "Bahrain", "Rota, Spain", "Souda Bay", "Guantanamo Bay", "Cuba",
]

USER_AGENT = "ThomasTraderBriefingsBot/2.0 (+https://thomastrader.com)"
TIMEOUT = 15

# Free, keyless world, defense, maritime, aviation & cyber RSS feeds
# Tuple format: (Source Name, RSS URL, Default Category or None, Max Items Per Run)
NEWS_FEEDS = [
    # Specialist off-the-beaten-path feeds (high signal, balanced per category)
    ("gCaptain", "https://gcaptain.com/feed/", "Maritime", 3),
    ("The War Zone", "https://www.twz.com/feed", "Aviation & OSINT", 3),
    ("The Aviationist", "https://theaviationist.com/feed/", "Aviation & OSINT", 2),
    ("The Record", "https://therecord.media/feed/", "Cyber & Privacy", 3),
    ("BleepingComputer", "https://www.bleepingcomputer.com/feed/", "Cyber & Privacy", 3),
    ("Krebs on Security", "https://krebsonsecurity.com/feed/", "Cyber & Privacy", 2),
    ("The Diplomat", "https://thediplomat.com/feed/", "Geopolitics", 2),
    # Core defense & global wires
    ("Defense One", "https://www.defenseone.com/rss/all/", None, 2),
    ("Breaking Defense", "https://breakingdefense.com/feed/", None, 2),
    ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml", None, 2),
    ("The Guardian World", "https://www.theguardian.com/world/rss", None, 2),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", None, 2),
]

# High-signal keywords for military actions, strikes, maritime/aviation & cyber events
MILITARY_KEYWORDS = re.compile(
    r"\b("
    r"strike|strikes|airstrike|airstrikes|missile|missiles|drone|drones|"
    r"military|navy|naval|warship|warships|carrier|submarine|destroyer|"
    r"fighter jet|f-35|f-15|bomber|bombing|shelling|artillery|rocket|rockets|stealth|"
    r"blockade|troops|soldiers|pentagon|southcom|centcom|eucom|indopacom|nato|"
    r"attack|attacks|attacked|retaliat\w*|escalation|explosion|explosions|"
    r"shipyard|airbase|air base|air defense|airspace|faa|notam|intercept\w*|"
    r"incursion|ceasefire|invasion|offensive|combat|deployment|sanctions|"
    r"tanker|shipping|vessel|maritime|seized|piracy|fleet|patrol|"
    r"cyberattack|cyber-attack|ransomware|espionage|sabotage|nuclear|warhead|"
    r"breach|hacked|malware|spyware|zero-day|surveillance|fisa|"
    r"strait of hormuz|red sea|houthi|hezbollah|hamas|wagner|coup"
    r")\b",
    re.IGNORECASE,
)

# Skip sports/entertainment false positives (e.g. "labor strike", "striker")
NOISE_KEYWORDS = re.compile(
    r"\b(football|soccer|premier league|nfl|nba|mlb|nhl|cricket|tennis|box office|"
    r"movie|film festival|album|grammy|oscar|actors strike|writers strike|rail strike|"
    r"teachers strike|nurses strike|union strike|weather forecast)\b",
    re.IGNORECASE,
)

# Ordered longest/most-specific first so city/region matches beat generic country names
GEO_LOOKUP = [
    # Americas & Caribbean
    ("havana", "Havana, Cuba", 23.1136, -82.3666),
    ("guantanamo", "Guantanamo, Cuba", 20.1444, -75.2092),
    ("cuba", "Cuba", 21.5218, -77.7812),
    ("cuban", "Havana, Cuba", 23.1136, -82.3666),
    ("caracas", "Caracas, Venezuela", 10.4806, -66.9036),
    ("venezuela", "Venezuela", 6.4238, -66.5897),
    ("panama canal", "Panama Canal", 9.0800, -79.6800),
    ("caribbean", "Caribbean Sea", 17.5000, -75.0000),
    ("haiti", "Port-au-Prince, Haiti", 18.5944, -72.3074),
    ("mexico", "Mexico City, Mexico", 19.4326, -99.1332),
    ("colombia", "Bogota, Colombia", 4.7110, -74.0721),
    ("greenland", "Nuuk, Greenland", 64.1835, -51.7216),
    ("pentagon", "Washington, D.C.", 38.8719, -77.0563),
    ("washington", "Washington, D.C.", 38.9072, -77.0369),
    ("mar-a-lago", "Palm Beach, FL", 26.6771, -80.0369),
    ("florida", "Florida, USA", 25.7617, -80.1918),
    ("cisa", "Washington, D.C.", 38.9072, -77.0369),
    ("fbi", "Washington, D.C.", 38.9072, -77.0369),
    ("senate", "Washington, D.C.", 38.8899, -77.0091),
    ("congress", "Washington, D.C.", 38.8899, -77.0091),
    ("united states", "United States", 39.8283, -98.5795),
    ("u.s.", "United States", 39.8283, -98.5795),
    ("canada", "Ottawa, Canada", 45.4215, -75.6972),
    ("canadian", "Ottawa, Canada", 45.4215, -75.6972),
    ("britain", "London, UK", 51.5074, -0.1278),
    ("british", "London, UK", 51.5074, -0.1278),
    ("uk", "London, UK", 51.5074, -0.1278),
    ("france", "Paris, France", 48.8566, 2.3522),
    ("germany", "Berlin, Germany", 52.5200, 13.4050),
    ("italy", "Rome, Italy", 41.9028, 12.4964),
    ("european union", "Brussels, EU", 50.8503, 4.3517),
    ("australia", "Canberra, Australia", -35.2809, 149.1300),
    # Europe & Russia/Ukraine
    ("kyiv", "Kyiv, Ukraine", 50.4501, 30.5234),
    ("kharkiv", "Kharkiv, Ukraine", 49.9935, 36.2304),
    ("odesa", "Odesa, Ukraine", 46.4825, 30.7233),
    ("crimea", "Crimea", 45.3453, 34.4997),
    ("black sea", "Black Sea", 43.4130, 34.2993),
    ("ukraine", "Ukraine", 48.3794, 31.1656),
    ("ukrainian", "Ukraine", 48.3794, 31.1656),
    ("moscow", "Moscow, Russia", 55.7558, 37.6173),
    ("kaliningrad", "Kaliningrad, Russia", 54.7104, 20.4522),
    ("russia", "Russia", 55.7558, 37.6173),
    ("russian", "Russia", 55.7558, 37.6173),
    ("belarus", "Minsk, Belarus", 53.9006, 27.5590),
    ("baltic sea", "Baltic Sea", 57.5000, 19.5000),
    ("poland", "Warsaw, Poland", 52.2297, 21.0122),
    ("nato", "Brussels, NATO HQ", 50.8764, 4.4258),
    ("london", "London, UK", 51.5074, -0.1278),
    ("paris", "Paris, France", 48.8566, 2.3522),
    ("berlin", "Berlin, Germany", 52.5200, 13.4050),
    ("barents sea", "Barents Sea / Arctic", 72.5000, 32.0000),
    ("murmansk", "Murmansk, Russia", 68.9585, 33.0827),
    ("norway", "Norway / Norwegian Sea", 65.5000, 10.5000),
    ("norwegian", "Norway / Norwegian Sea", 65.5000, 10.5000),
    ("oslo", "Oslo, Norway", 59.9139, 10.7522),
    ("finland", "Helsinki, Finland", 60.1699, 24.9384),
    ("sweden", "Stockholm, Sweden", 59.3293, 18.0686),
    ("denmark", "Copenhagen, Denmark", 55.6761, 12.5683),
    ("estonia", "Tallinn, Estonia", 59.4370, 24.7536),
    ("latvia", "Riga, Latvia", 56.9496, 24.1052),
    ("lithuania", "Vilnius, Lithuania", 54.6872, 25.2797),
    ("arctic", "Arctic Circle", 71.0000, 15.0000),
    # Middle East & Red Sea
    ("gaza", "Gaza Strip", 31.3547, 34.3088),
    ("tel aviv", "Tel Aviv, Israel", 32.0853, 34.7818),
    ("jerusalem", "Jerusalem", 31.7683, 35.2137),
    ("israel", "Israel", 31.0461, 34.8516),
    ("israeli", "Israel", 31.0461, 34.8516),
    ("beirut", "Beirut, Lebanon", 33.8938, 35.5018),
    ("lebanon", "Lebanon", 33.8547, 35.8623),
    ("hezbollah", "Southern Lebanon", 33.2705, 35.2038),
    ("damascus", "Damascus, Syria", 33.5138, 36.2765),
    ("syria", "Syria", 34.8021, 38.9968),
    ("tehran", "Tehran, Iran", 35.6892, 51.3890),
    ("strait of hormuz", "Strait of Hormuz", 26.5667, 56.2500),
    ("hormuz", "Strait of Hormuz", 26.5667, 56.2500),
    ("iran", "Iran", 32.4279, 53.6880),
    ("iranian", "Iran", 32.4279, 53.6880),
    ("baghdad", "Baghdad, Iraq", 33.3152, 44.3661),
    ("iraq", "Iraq", 33.2232, 43.6793),
    ("red sea", "Red Sea", 20.0000, 38.5000),
    ("bab el-mandeb", "Bab el-Mandeb Strait", 12.5833, 43.3333),
    ("sanaa", "Sanaa, Yemen", 15.3694, 44.1910),
    ("houthi", "Red Sea / Yemen", 15.5527, 43.5000),
    ("yemen", "Yemen", 15.5527, 48.5164),
    ("suez canal", "Suez Canal, Egypt", 30.5852, 32.2654),
    ("saudi", "Riyadh, Saudi Arabia", 24.7136, 46.6753),
    ("turkey", "Ankara, Turkey", 39.9334, 32.8597),
    # Indo-Pacific
    ("taiwan strait", "Taiwan Strait", 24.5000, 119.5000),
    ("taipei", "Taipei, Taiwan", 25.0330, 121.5654),
    ("taiwan", "Taiwan", 23.6978, 120.9605),
    ("south china sea", "South China Sea", 12.0000, 114.0000),
    ("strait of malacca", "Strait of Malacca", 2.5000, 101.2000),
    ("beijing", "Beijing, China", 39.9042, 116.4074),
    ("china", "China", 35.8617, 104.1954),
    ("chinese", "China", 35.8617, 104.1954),
    ("pyongyang", "Pyongyang, North Korea", 39.0392, 125.7625),
    ("north korea", "North Korea", 40.3399, 127.5101),
    ("seoul", "Seoul, South Korea", 37.5665, 126.9780),
    ("south korea", "South Korea", 35.9078, 127.7669),
    ("japan", "Tokyo, Japan", 35.6762, 139.6503),
    ("okinawa", "Okinawa, Japan", 26.2124, 127.6809),
    ("philippines", "Manila, Philippines", 14.5995, 120.9842),
    ("india", "New Delhi, India", 28.6139, 77.2090),
    ("pakistan", "Islamabad, Pakistan", 33.6844, 73.0479),
    ("myanmar", "Myanmar", 21.9162, 95.9560),
    ("afghanistan", "Kabul, Afghanistan", 34.5553, 69.2075),
    # Africa
    ("khartoum", "Khartoum, Sudan", 15.5007, 32.5599),
    ("sudan", "Sudan", 12.8628, 30.2176),
    ("somalia", "Mogadishu, Somalia", 2.0469, 45.3182),
    ("ethiopia", "Addis Ababa, Ethiopia", 9.0300, 38.7400),
    ("libya", "Tripoli, Libya", 32.8872, 13.1913),
    ("niger", "Niamey, Niger", 13.5116, 2.1254),
    ("mali", "Bamako, Mali", 12.6392, -8.0029),
    ("congo", "Kinshasa, DRC", -4.4419, 15.2663),
    ("nigeria", "Abuja, Nigeria", 9.0765, 7.3986),
]


def http_get_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", errors="replace")


def clean_text(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    txt = html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


BOILERPLATE_RE = re.compile(
    r"(cookie|subscribe|newsletter|sign up|privacy policy|terms of service|all rights reserved|"
    r"advertisement|read more|follow us|copyright ©|javascript is required|enable javascript|"
    r"support independent journalism|already a subscriber|getty images|reuters/|ap photo)",
    re.IGNORECASE,
)


def fetch_article_excerpt(url: str, fallback: str = "", max_paragraphs: int = 3, max_chars: int = 900) -> list:
    """Fetches a short, fair-use 2-3 paragraph lead excerpt from a public free article inside GitHub Actions."""
    if not url or not url.startswith(("http://", "https://")):
        return [fallback] if fallback else []
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; ThomasTraderBriefingsBot/2.1; +https://thomastrader.com)",
                "Accept": "text/html,application/xhtml+xml",
            },
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "html" not in ctype:
                return [fallback] if fallback else []
            raw = resp.read(250_000).decode("utf-8", errors="replace")
    except Exception:
        return [fallback] if fallback else []

    # Strip non-content blocks first
    cleaned = re.sub(r"<(script|style|noscript|svg|header|footer|nav|aside|form)[^>]*>[\s\S]*?</\1>", " ", raw, flags=re.IGNORECASE)
    # Prefer <article> or <main> if present
    m_main = re.search(r"<article[^>]*>([\s\S]*?)</article>", cleaned, flags=re.IGNORECASE)
    if not m_main:
        m_main = re.search(r"<main[^>]*>([\s\S]*?)</main>", cleaned, flags=re.IGNORECASE)
    scope = m_main.group(1) if m_main else cleaned

    paras = []
    seen = set()
    total_len = 0
    for m in re.finditer(r"<p[^>]*>([\s\S]*?)</p>", scope, flags=re.IGNORECASE):
        txt = clean_text(m.group(1))
        if len(txt) < 65 or len(txt) > 600:
            continue
        if BOILERPLATE_RE.search(txt):
            continue
        key = txt[:60].lower()
        if key in seen:
            continue
        seen.add(key)
        paras.append(txt)
        total_len += len(txt)
        if len(paras) >= max_paragraphs or total_len >= max_chars:
            break

    if not paras:
        return [fallback] if fallback else []
    return paras


def category_watchpoints(cat: str, source_name: str, date_str: str, region: str, lat: float, lon: float) -> list:
    pts = [
        f"Source: {source_name} ({date_str})",
        f"Location: {region} ({lat}, {lon})",
    ]
    if cat == "Maritime":
        pts.append("Cross-check AIS vessel density, holding patterns, and maritime security advisories (MARAD / UKMTO) on Live Desk.")
    elif cat == "Aviation & OSINT":
        pts.append("Cross-check unfiltered ADS-B tracks, aerial refueling orbits, and regional NOTAM advisories on Live Desk.")
    elif cat == "Cyber & Privacy":
        pts.append("Verify affected products/CVEs against CISA KEV, vendor security advisories, and patch timelines.")
    else:
        pts.append("Compare official statements, diplomatic readouts, and primary wire reporting before treating claims as settled.")
    return pts


def parse_pub_date(raw_date: str) -> str:
    if not raw_date:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        dt = email.utils.parsedate_to_datetime(raw_date)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        m = re.search(r"(\d{4}-\d{2}-\d{2})", raw_date)
        return m.group(1) if m else datetime.now(timezone.utc).strftime("%Y-%m-%d")


def geocode_text(text: str):
    low = text.lower()
    for needle, label, lat, lon in GEO_LOOKUP:
        if re.search(r"\b" + re.escape(needle) + r"\b", low):
            return label, lat, lon
    return None


def classify_news(text: str, default_cat=None) -> str:
    low = text.lower()
    if re.search(r"\b(cyberattack|cyber-attack|ransomware|hack|hacked|breach|malware|spyware|zero-day|surveillance|fisa|espionage)\b", low):
        return "Cyber & Privacy"
    if re.search(r"\b(airspace|faa|notam|f-35|f-15|fighter jet|bomber|drone|stealth|airbase|air force|airport|flight|aviation)\b", low):
        return "Aviation & OSINT"
    if re.search(r"\b(navy|naval|warship|shipyard|tanker|shipping|vessel|maritime|strait|red sea|hormuz|blockade|port of|harbor|submarine|carrier)\b", low):
        return "Maritime"
    return default_cat or "Geopolitics"


def title_tokens(title: str) -> set:
    stop = {"the", "and", "for", "with", "from", "that", "this", "says", "said", "over", "after", "into", "about", "what", "know"}
    return {w for w in re.findall(r"[a-z0-9]{3,}", title.lower()) if w not in stop}


def is_similar(t1: str, existing_titles: list) -> bool:
    s1 = title_tokens(t1)
    if not s1:
        return False
    for t2 in existing_titles:
        s2 = title_tokens(t2)
        if not s2:
            continue
        overlap = len(s1 & s2) / max(1, min(len(s1), len(s2)))
        if overlap >= 0.55:
            return True
    return False


def fetch_breaking_military_news(max_items: int = 22) -> list:
    """Pulls breaking military, strike, maritime, aviation & geopolitical news from open RSS feeds."""
    items = []
    seen_titles = []

    for source_name, feed_url, default_cat, per_feed_cap in NEWS_FEEDS:
        try:
            xml_text = http_get_text(feed_url)
            root = ET.fromstring(xml_text)
            entries = root.findall(".//item")
            if not entries:
                # Atom fallback
                entries = root.findall(".//{http://www.w3.org/2005/Atom}entry")

            fetched_here = 0
            for entry in entries[:30]:
                title = clean_text(
                    entry.findtext("title")
                    or entry.findtext("{http://www.w3.org/2005/Atom}title")
                    or ""
                )
                desc = clean_text(
                    entry.findtext("description")
                    or entry.findtext("{http://www.w3.org/2005/Atom}summary")
                    or ""
                )
                link = (entry.findtext("link") or "").strip()
                if not link:
                    link_el = entry.find("{http://www.w3.org/2005/Atom}link")
                    if link_el is not None:
                        link = (link_el.attrib.get("href") or "").strip()
                pub = (
                    entry.findtext("pubDate")
                    or entry.findtext("{http://www.w3.org/2005/Atom}updated")
                    or ""
                )

                combined = f"{title} {desc}"
                if not title or NOISE_KEYWORDS.search(combined):
                    continue
                if not MILITARY_KEYWORDS.search(combined):
                    continue

                cat = classify_news(combined, default_cat)
                # Prioritize headline geography so a passing mention in the body doesn't mis-pin the event
                geo = geocode_text(title) or geocode_text(desc)
                if not geo:
                    if cat == "Cyber & Privacy":
                        geo = ("Global / Cyber", 34.0, -40.0)
                    else:
                        continue
                if is_similar(title, seen_titles):
                    continue

                region, lat, lon = geo
                date_str = parse_pub_date(pub)
                uid = hashlib.sha1((title + link).encode("utf-8")).hexdigest()[:10]
                now_stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                article_url = link or feed_url

                # Pull 2-3 lead paragraphs (fair-use excerpt) inside GitHub Actions; falls back cleanly to RSS teaser
                excerpt_paras = fetch_article_excerpt(article_url, fallback=desc or title)
                bluf_text = excerpt_paras[0] if excerpt_paras else (desc or title)
                if len(bluf_text) > 320:
                    bluf_text = bluf_text[:317].rsplit(" ", 1)[0] + "..."

                established_items = [
                    f"Reported by {source_name} on {date_str}: {p}" for p in excerpt_paras[:2]
                ] if excerpt_paras else [f"Headline and brief summary published by {source_name} ({date_str})."]

                items.append({
                    "id": f"news-{uid}",
                    "title": title[:115],
                    "category": cat,
                    "region": region,
                    "date": date_str,
                    "lat": lat,
                    "lon": lon,
                    "bluf": bluf_text,
                    "summary": (desc[:240] + ("..." if len(desc) > 240 else "")) or bluf_text,
                    "body": "\n\n".join(excerpt_paras) + f"\n\nSource: {source_name} — Read full article at the source link below.",
                    "established": established_items,
                    "notEstablished": [
                        "Independent multi-source corroboration has not yet been performed automatically on this wire item.",
                        "Details behind paywalls, updates after publication, or full primary documentation require opening the linked article.",
                    ],
                    "confidence": "Single-source report",
                    "confidenceDef": "automated fair-use excerpt from one public feed — verify with primary sources",
                    "sources": [
                        {"publisher": source_name, "date": date_str, "url": article_url}
                    ],
                    "inference": "No analyst judgment added — this is an automated open-source wire excerpt. Pin to my_notes.json for your own assessment.",
                    "lastUpdated": now_stamp,
                    "changeLog": "Auto-ingested with lead excerpt via GitHub Actions.",
                    "watchpoints": category_watchpoints(cat, source_name, date_str, region, lat, lon),
                    "sourceUrl": article_url,
                })
                seen_titles.append(title)
                fetched_here += 1
                if fetched_here >= per_feed_cap or len(items) >= max_items:
                    break
            print(f"[ok] {source_name}: matched {fetched_here} military/geopolitical items")
        except Exception as exc:
            print(f"[warn] {source_name} skipped: {exc}")
        if len(items) >= max_items:
            break

    # Sort newest date first
    items.sort(key=lambda x: x.get("date", ""), reverse=True)
    return items


def load_manual_notes() -> list:
    if not os.path.exists(MANUAL_FILE):
        return []
    try:
        with open(MANUAL_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as exc:
        print(f"[warn] Could not read {MANUAL_FILE}: {exc}")
        return []


def fetch_gdacs(limit: int = 6) -> list:
    """Pulls global disaster alerts (cyclones, floods, quakes, volcanoes, wildfires) from GDACS RSS."""
    url = "https://www.gdacs.org/xml/rss.xml"
    items = []
    try:
        xml_text = http_get_text(url)
        root = ET.fromstring(xml_text)
        ns = {
            "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#",
            "gdacs": "http://www.gdacs.org",
        }
        for item in root.findall(".//item"):
            title = clean_text(item.findtext("title") or "")
            link = (item.findtext("link") or "https://www.gdacs.org/").strip()
            desc = clean_text(item.findtext("description") or "")
            lat_el = item.find("geo:Point/geo:lat", ns)
            if lat_el is None:
                lat_el = item.find("geo:lat", ns)
            lon_el = item.find("geo:Point/geo:long", ns)
            if lon_el is None:
                lon_el = item.find("geo:long", ns)
            if lat_el is None or lon_el is None or not lat_el.text or not lon_el.text:
                continue
            lat = round(float(lat_el.text.strip()), 4)
            lon = round(float(lon_el.text.strip()), 4)
            alert_level = (item.findtext("gdacs:alertlevel", default="", namespaces=ns) or "").strip()
            country = (item.findtext("gdacs:country", default="", namespaces=ns) or "Global").strip()
            event_id = (item.findtext("gdacs:eventid", default="", namespaces=ns) or "").strip()
            pub_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

            items.append({
                "id": f"gdacs-{event_id or abs(hash(title)) % 1000000}",
                "title": title[:110],
                "category": "Natural Hazards",
                "region": country or "Global",
                "date": pub_date,
                "lat": lat,
                "lon": lon,
                "summary": (desc[:220] + ("..." if len(desc) > 220 else "")) or title,
                "body": f"{desc}\n\nAuto-ingested from the UN/EC Global Disaster Alert and Coordination System (GDACS).",
                "watchpoints": [
                    f"GDACS Alert Level: {alert_level or 'Monitored'}",
                    "Cross-check local emergency notices and satellite imagery for evolving impact.",
                ],
                "sourceUrl": link,
            })
            if len(items) >= limit:
                break
        print(f"[ok] GDACS: fetched {len(items)} items")
    except Exception as exc:
        print(f"[warn] GDACS fetch skipped: {exc}")
    return items


def fetch_nasa_eonet(limit: int = 4) -> list:
    """Pulls active natural events (wildfires, storms, volcanoes) from NASA EONET v3."""
    url = f"https://eonet.gsfc.nasa.gov/api/v3/events/geojson?status=open&limit={limit}"
    items = []
    try:
        data = json.loads(http_get_text(url))
        for feat in data.get("features", []):
            props = feat.get("properties", {}) or {}
            geom = feat.get("geometry", {}) or {}
            coords = geom.get("coordinates")
            if not coords or geom.get("type") != "Point":
                continue
            lon, lat = round(float(coords[0]), 4), round(float(coords[1]), 4)
            title = (props.get("title") or "NASA EONET Event").strip()
            cats = props.get("categories") or []
            cat_title = cats[0].get("title", "Natural Hazards") if cats else "Natural Hazards"
            sources = props.get("sources") or []
            src_url = sources[0].get("url", "https://eonet.gsfc.nasa.gov/") if sources else "https://eonet.gsfc.nasa.gov/"
            date_str = str(props.get("date") or "")[:10] or datetime.now(timezone.utc).strftime("%Y-%m-%d")

            items.append({
                "id": f"eonet-{props.get('id', abs(hash(title)) % 1000000)}",
                "title": title[:110],
                "category": "Natural Hazards",
                "region": cat_title,
                "date": date_str,
                "lat": lat,
                "lon": lon,
                "summary": f"Active {cat_title.lower()} tracked via NASA Earth Observatory Natural Event Tracker (EONET v3).",
                "body": f"Event: {title}\nClassification: {cat_title}\nCoordinates: {lat}, {lon}\n\nAuto-ingested from NASA EONET v3 open-event telemetry.",
                "watchpoints": [
                    f"Hazard Type: {cat_title}",
                    "Verify active thermal or storm-track updates on NASA FIRMS / World Monitor.",
                ],
                "sourceUrl": src_url,
            })
        print(f"[ok] NASA EONET: fetched {len(items)} items")
    except Exception as exc:
        print(f"[warn] NASA EONET fetch skipped: {exc}")
    return items


def fetch_usgs_quakes(min_mag: float = 5.0, limit: int = 4) -> list:
    """Pulls significant M5.0+ earthquakes from the past 24 hours via USGS GeoJSON."""
    url = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson"
    items = []
    try:
        data = json.loads(http_get_text(url))
        feats = [
            f for f in data.get("features", [])
            if (f.get("properties", {}).get("mag") or 0) >= min_mag
        ]
        feats.sort(key=lambda f: f.get("properties", {}).get("mag") or 0, reverse=True)
        for feat in feats[:limit]:
            props = feat.get("properties", {}) or {}
            coords = (feat.get("geometry") or {}).get("coordinates") or []
            if len(coords) < 2:
                continue
            lon, lat = round(float(coords[0]), 4), round(float(coords[1]), 4)
            depth = round(float(coords[2]), 1) if len(coords) > 2 else 0.0
            mag = props.get("mag")
            place = props.get("place") or "Global"
            ts_ms = props.get("time")
            date_str = (
                datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
                if ts_ms else datetime.now(timezone.utc).strftime("%Y-%m-%d")
            )
            items.append({
                "id": f"usgs-{feat.get('id', abs(hash(place)) % 1000000)}",
                "title": f"M{mag:.1f} Earthquake — {place}",
                "category": "Natural Hazards",
                "region": place,
                "date": date_str,
                "lat": lat,
                "lon": lon,
                "summary": f"USGS confirmed M{mag:.1f} seismic event near {place} at {depth} km depth.",
                "body": f"Magnitude: M{mag:.1f}\nLocation: {place}\nDepth: {depth} km\nCoordinates: {lat}, {lon}\n\nAuto-ingested from USGS Real-Time Earthquake Feeds.",
                "watchpoints": [
                    "Check USGS PAGER impact estimate and aftershock forecast.",
                    "Monitor tsunami advisories if epicenter is shallow and offshore.",
                ],
                "sourceUrl": props.get("url") or "https://earthquake.usgs.gov/earthquakes/map/",
            })
        print(f"[ok] USGS M{min_mag}+: fetched {len(items)} items")
    except Exception as exc:
        print(f"[warn] USGS fetch skipped: {exc}")
    return items




def _clean_xml_text(raw: str) -> str:
    if not raw:
        return ""
    txt = html.unescape(raw)
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _parse_rss_date(raw_date: str) -> str:
    if not raw_date:
        return datetime.now(timezone.utc).strftime("%b %d, %Y")
    try:
        dt = email.utils.parsedate_to_datetime(raw_date)
        return dt.strftime("%b %d, %Y")
    except Exception:
        return raw_date[:16]


def _fetch_url_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read()


def parse_usni_tracker_text(text: str, pub_date: str, article_url: str) -> list:
    """Extract U.S. Navy capital ships (CVN/LHD/LHA/ESB) and reported locations from USNI tracker prose."""
    assets = []
    seen = set()
    ship_pat = re.compile(
        r"\b(USS\s+[A-Z][A-Za-z.\-\s]{2,30}?\s*\((?:CVN|LHD|LHA|LCC|ESB|WAGB)-\d+\))"
    )
    for sent in re.split(r"(?<=[.!?])\s+", text):
        matches = ship_pat.findall(sent)
        if not matches:
            continue
        loc = None
        for region in KNOWN_SEA_REGIONS:
            if re.search(r"\b" + re.escape(region) + r"\b", sent, re.IGNORECASE):
                loc = region
                break
        if not loc:
            m_in = re.search(r"\bin\s+(?:the\s+)?([A-Z][A-Za-z\s,.-]{3,35})", sent)
            if m_in:
                loc = m_in.group(1).strip(" .,;:")
        is_port = bool(re.search(r"\b(in port|homeport|pier|shipyard|dry\s*dock|maintenance)\b", sent, re.IGNORECASE))
        status = "In Port" if is_port else "Active"
        tone = "sky" if is_port else "emerald"
        for ship in matches:
            ship_clean = re.sub(r"\s+", " ", ship).strip()
            key = ship_clean.lower()
            if key in seen:
                continue
            seen.add(key)
            hull_m = re.search(r"\(([A-Z]+-\d+)\)", ship_clean)
            hull = hull_m.group(1) if hull_m else ""
            if hull.startswith("CVN"):
                spec = "U.S. Navy aircraft carrier (USNI Fleet Tracker)"
            elif hull.startswith(("LHD", "LHA")):
                spec = "Amphibious assault ship / ARG capital ship"
            elif hull.startswith("ESB"):
                spec = "Expeditionary Sea Base"
            else:
                spec = "Deployed U.S. naval vessel (USNI)"
            assets.append({
                "c": "USA",
                "name": ship_clean,
                "status": status,
                "tone": tone,
                "loc": loc or "See USNI Tracker",
                "spec": spec,
                "date": pub_date,
                "src": article_url,
                "srcName": "USNI",
            })
            if len(assets) >= 10:
                return assets
    return assets


def fetch_usni_fleet_tracker() -> dict:
    """Fetch latest weekly USNI News Fleet & Marine Tracker post via RSS."""
    result = {"title": "", "date": "", "url": "https://news.usni.org/category/fleet-tracker", "assets": []}
    try:
        raw = _fetch_url_bytes(USNI_FLEET_FEED)
        root = ET.fromstring(raw)
        item = root.find(".//item")
        if item is None:
            return result
        title = _clean_xml_text(item.findtext("title") or "")
        link = (item.findtext("link") or result["url"]).strip()
        pub_date = _parse_rss_date(item.findtext("pubDate") or "")
        content_el = item.find("{http://purl.org/rss/1.0/modules/content/}encoded")
        body = _clean_xml_text((content_el.text if content_el is not None and content_el.text else "") or (item.findtext("description") or ""))
        result["title"] = title
        result["date"] = pub_date
        result["url"] = link
        result["assets"] = parse_usni_tracker_text(body, pub_date, link)
        print(f"[ok] USNI Fleet Tracker ({pub_date}): parsed {len(result['assets'])} U.S. ships")
    except Exception as exc:
        print(f"[warn] USNI Fleet Tracker fetch skipped: {exc}")
    return result


def fetch_naval_osint_sightings(max_per_nation: int = 3) -> dict:
    """Pull latest naval/force-posture sightings per nation from public OSINT RSS feeds."""
    sightings = {k: [] for k in NATION_OSINT_RULES}
    seen_titles = set()
    for src_name, feed_url in NAVAL_OSINT_FEEDS:
        try:
            raw = _fetch_url_bytes(feed_url)
            root = ET.fromstring(raw)
            for item in root.findall(".//item")[:20]:
                title = _clean_xml_text(item.findtext("title") or "")
                link = (item.findtext("link") or "").strip()
                desc = _clean_xml_text(item.findtext("description") or "")
                pub_date = _parse_rss_date(item.findtext("pubDate") or "")
                if not title or not link:
                    continue
                tkey = title.lower()
                if tkey in seen_titles:
                    continue
                blob = f"{title} {desc[:280]}"
                if NOISE_KEYWORDS.search(blob):
                    continue
                matched_any = False
                for nation, rx in NATION_OSINT_RULES.items():
                    if len(sightings[nation]) >= max_per_nation:
                        continue
                    if rx.search(blob):
                        sightings[nation].append({
                            "nation": nation,
                            "title": title[:140],
                            "date": pub_date,
                            "source": src_name,
                            "url": link,
                        })
                        matched_any = True
                if matched_any:
                    seen_titles.add(tkey)
        except Exception as exc:
            print(f"[warn] Naval OSINT feed {src_name} skipped: {exc}")
    total_s = sum(len(v) for v in sightings.values())
    print(f"[ok] Naval OSINT sightings: {total_s} items across {len(sightings)} nations")
    return sightings


def build_fleet_tracker():
    """Write fleet_tracker.json combining USNI weekly tracker, OSINT sightings & optional overrides."""
    prev = {}
    if os.path.exists(FLEET_OUTPUT_FILE):
        try:
            with open(FLEET_OUTPUT_FILE, "r", encoding="utf-8") as f:
                prev = json.load(f)
        except Exception:
            prev = {}

    overrides = []
    if os.path.exists(FLEET_OVERRIDES_FILE):
        try:
            with open(FLEET_OVERRIDES_FILE, "r", encoding="utf-8") as f:
                ov = json.load(f)
                overrides = ov if isinstance(ov, list) else ov.get("assets", [])
        except Exception as exc:
            print(f"[warn] fleet_overrides.json skipped: {exc}")

    usni = fetch_usni_fleet_tracker()
    if not usni["assets"] and prev.get("usniAssets"):
        usni["assets"] = prev["usniAssets"]
        usni["title"] = prev.get("usniTitle", "")
        usni["date"] = prev.get("usniDate", "")
        usni["url"] = prev.get("usniUrl", usni["url"])

    sightings = fetch_naval_osint_sightings(max_per_nation=3)
    if sum(len(v) for v in sightings.values()) == 0 and prev.get("sightings"):
        sightings = prev["sightings"]

    out = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "usniTitle": usni["title"],
        "usniDate": usni["date"],
        "usniUrl": usni["url"],
        "usniAssets": usni["assets"],
        "overrides": overrides,
        "sightings": sightings,
    }
    with open(FLEET_OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(f"[done] Wrote {FLEET_OUTPUT_FILE} ({len(usni['assets'])} USNI assets, {sum(len(v) for v in sightings.values())} OSINT sightings)")


def main():
    manual = load_manual_notes()
    auto_items = []
    # Breaking military & geopolitical news first so strikes/conflicts appear at the top
    auto_items.extend(fetch_breaking_military_news(max_items=22))
    auto_items.extend(fetch_gdacs(limit=6))
    auto_items.extend(fetch_nasa_eonet(limit=4))
    auto_items.extend(fetch_usgs_quakes(min_mag=5.0, limit=4))

    seen = set()
    merged = []
    for item in manual + auto_items:
        item_id = item.get("id")
        if item_id and item_id in seen:
            continue
        if item_id:
            seen.add(item_id)
        merged.append(item)

    payload = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "briefings": merged,
    }
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"[done] Wrote {len(merged)} briefings ({len(manual)} manual + {len(merged) - len(manual)} auto) to {OUTPUT_FILE}")
    try:
        build_fleet_tracker()
    except Exception as exc:
        print(f"[warn] Fleet tracker step skipped: {exc}")


if __name__ == "__main__":
    main()
