#!/usr/bin/env python3
"""
Auto-fetches open-source global feeds across all 5 categories:
- Geopolitics (BBC World News RSS)
- Maritime (gCaptain RSS)
- Aviation & OSINT (Bellingcat RSS)
- Cyber & Privacy (CISA Cybersecurity Advisories RSS)
- Natural Hazards (GDACS RSS, NASA EONET v3, USGS M5.0+ Quakes)
Merges with pinned manual notes in my_notes.json and writes briefings.json.
Zero external dependencies (Python 3 standard library only).
"""

import email.utils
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

USER_AGENT = "ThomasTraderBriefingsBot/1.1 (+https://thomastrader.com)"
TIMEOUT = 15

GEO_LOOKUP = [
    ("ukraine", ("Ukraine", 50.45, 30.52)),
    ("kyiv", ("Kyiv, Ukraine", 50.45, 30.52)),
    ("russia", ("Russia", 55.75, 37.62)),
    ("moscow", ("Moscow, Russia", 55.75, 37.62)),
    ("china", ("China", 39.90, 116.40)),
    ("beijing", ("Beijing, China", 39.90, 116.40)),
    ("taiwan", ("Taiwan Strait", 25.03, 121.56)),
    ("south china sea", ("South China Sea", 14.50, 114.50)),
    ("red sea", ("Red Sea / Bab el-Mandeb", 13.00, 43.20)),
    ("houthi", ("Red Sea / Yemen", 15.35, 44.20)),
    ("yemen", ("Yemen", 15.35, 44.20)),
    ("suez", ("Suez Canal", 30.57, 32.49)),
    ("hormuz", ("Strait of Hormuz", 26.60, 56.50)),
    ("iran", ("Iran", 35.69, 51.39)),
    ("israel", ("Israel / Levant", 31.77, 35.21)),
    ("gaza", ("Gaza / Eastern Med", 31.50, 34.47)),
    ("syria", ("Syria", 33.51, 36.29)),
    ("lebanon", ("Lebanon", 33.89, 35.50)),
    ("panama", ("Panama Canal", 9.10, -79.86)),
    ("malacca", ("Strait of Malacca", 4.99, 99.19)),
    ("singapore", ("Singapore", 1.35, 103.82)),
    ("japan", ("Japan", 35.68, 139.69)),
    ("korea", ("Korean Peninsula", 37.57, 126.98)),
    ("india", ("India", 28.61, 77.21)),
    ("pakistan", ("Pakistan", 33.68, 73.05)),
    ("australia", ("Australia", -33.87, 151.21)),
    ("uk ", ("United Kingdom", 51.51, -0.13)),
    ("britain", ("United Kingdom", 51.51, -0.13)),
    ("london", ("London, UK", 51.51, -0.13)),
    ("france", ("France", 48.86, 2.35)),
    ("germany", ("Germany", 52.52, 13.40)),
    ("europe", ("Europe", 50.85, 4.35)),
    ("nato", ("NATO / Brussels", 50.85, 4.35)),
    ("arctic", ("Arctic Corridor", 70.00, 20.00)),
    ("sudan", ("Sudan", 15.50, 32.56)),
    ("africa", ("Africa", 9.03, 38.74)),
    ("brazil", ("Brazil", -15.79, -47.88)),
    ("mexico", ("Mexico", 19.43, -99.13)),
    ("canada", ("Canada", 45.42, -75.70)),
    ("u.s.", ("United States", 38.91, -77.04)),
    ("us ", ("United States", 38.91, -77.04)),
    ("washington", ("Washington, D.C.", 38.91, -77.04)),
]


def http_get_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", errors="replace")


def clean_text(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_rss_date(raw: str) -> str:
    if raw:
        try:
            dt = email.utils.parsedate_to_datetime(raw)
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
        except Exception:
            pass
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def infer_geo(text: str, default_region: str, default_lat: float, default_lon: float, idx: int):
    hay = f" {text.lower()} "
    for kw, (region, lat, lon) in GEO_LOOKUP:
        if kw in hay:
            offset = (idx % 3 - 1) * 0.45
            return region, round(lat + offset, 4), round(lon + offset, 4)
    offset = (idx % 4 - 1.5) * 0.6
    return default_region, round(default_lat + offset, 4), round(default_lon + offset, 4)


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


def fetch_rss_feed(url: str, prefix: str, category: str, source_name: str, default_geo: tuple, limit: int = 4) -> list:
    items = []
    try:
        root = ET.fromstring(http_get_text(url))
        for idx, item in enumerate(root.findall(".//item")[:limit]):
            title = clean_text(item.findtext("title"))
            link = (item.findtext("link") or url).strip()
            desc = clean_text(item.findtext("description"))
            pub_date = parse_rss_date(item.findtext("pubDate") or "")
            if not title:
                continue
            region, lat, lon = infer_geo(f"{title} {desc}", default_geo[0], default_geo[1], default_geo[2], idx)
            summary = (desc[:220] + ("..." if len(desc) > 220 else "")) if desc else title
            items.append({
                "id": f"{prefix}-{abs(hash(link or title)) % 10000000}",
                "title": title[:115],
                "category": category,
                "region": region,
                "date": pub_date,
                "lat": lat,
                "lon": lon,
                "summary": summary,
                "body": f"{desc or title}\n\nAuto-ingested from {source_name}.",
                "watchpoints": [
                    f"Source: {source_name}",
                    "Open the primary source link below for full reporting and verification."
                ],
                "sourceUrl": link,
            })
        print(f"[ok] {source_name}: fetched {len(items)} items")
    except Exception as exc:
        print(f"[warn] {source_name} fetch skipped: {exc}")
    return items


def fetch_gdacs(limit: int = 5) -> list:
    url = "https://www.gdacs.org/xml/rss.xml"
    items = []
    try:
        root = ET.fromstring(http_get_text(url))
        ns = {"geo": "http://www.w3.org/2003/01/geo/wgs84_pos#", "gdacs": "http://www.gdacs.org"}
        for item in root.findall(".//item"):
            title = clean_text(item.findtext("title"))
            link = (item.findtext("link") or "https://www.gdacs.org/").strip()
            desc = clean_text(item.findtext("description"))
            lat_el = item.find("geo:Point/geo:lat", ns) or item.find("geo:lat", ns)
            lon_el = item.find("geo:Point/geo:long", ns) or item.find("geo:long", ns)
            if lat_el is None or lon_el is None or not lat_el.text or not lon_el.text:
                continue
            lat, lon = round(float(lat_el.text.strip()), 4), round(float(lon_el.text.strip()), 4)
            alert_level = (item.findtext("gdacs:alertlevel", default="", namespaces=ns) or "").strip()
            country = (item.findtext("gdacs:country", default="", namespaces=ns) or "Global").strip()
            event_id = (item.findtext("gdacs:eventid", default="", namespaces=ns) or "").strip()
            items.append({
                "id": f"gdacs-{event_id or abs(hash(title)) % 1000000}",
                "title": title[:115],
                "category": "Natural Hazards",
                "region": country or "Global",
                "date": parse_rss_date(item.findtext("pubDate") or ""),
                "lat": lat,
                "lon": lon,
                "summary": (desc[:220] + ("..." if len(desc) > 220 else "")) or title,
                "body": f"{desc}\n\nAuto-ingested from the UN/EC Global Disaster Alert and Coordination System (GDACS).",
                "watchpoints": [f"GDACS Alert Level: {alert_level or 'Monitored'}"],
                "sourceUrl": link,
            })
            if len(items) >= limit:
                break
        print(f"[ok] GDACS: fetched {len(items)} items")
    except Exception as exc:
        print(f"[warn] GDACS fetch skipped: {exc}")
    return items


def fetch_nasa_eonet(limit: int = 4) -> list:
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
                "title": title[:115],
                "category": "Natural Hazards",
                "region": cat_title,
                "date": date_str,
                "lat": lat,
                "lon": lon,
                "summary": f"Active {cat_title.lower()} tracked via NASA EONET v3.",
                "body": f"Event: {title}\nClassification: {cat_title}\nCoordinates: {lat}, {lon}\n\nAuto-ingested from NASA EONET v3.",
                "watchpoints": [f"Hazard Type: {cat_title}"],
                "sourceUrl": src_url,
            })
        print(f"[ok] NASA EONET: fetched {len(items)} items")
    except Exception as exc:
        print(f"[warn] NASA EONET fetch skipped: {exc}")
    return items


def fetch_usgs_quakes(min_mag: float = 5.0, limit: int = 3) -> list:
    url = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson"
    items = []
    try:
        data = json.loads(http_get_text(url))
        feats = [f for f in data.get("features", []) if (f.get("properties", {}).get("mag") or 0) >= min_mag]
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
            date_str = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d") if ts_ms else datetime.now(timezone.utc).strftime("%Y-%m-%d")
            items.append({
                "id": f"usgs-{feat.get('id', abs(hash(place)) % 1000000)}",
                "title": f"M{mag:.1f} Earthquake — {place}",
                "category": "Natural Hazards",
                "region": place,
                "date": date_str,
                "lat": lat,
                "lon": lon,
                "summary": f"USGS confirmed M{mag:.1f} seismic event near {place} at {depth} km depth.",
                "body": f"Magnitude: M{mag:.1f}\nLocation: {place}\nDepth: {depth} km\n\nAuto-ingested from USGS Real-Time Earthquake Feeds.",
                "watchpoints": ["Check USGS PAGER impact estimate and aftershock forecast."],
                "sourceUrl": props.get("url") or "https://earthquake.usgs.gov/earthquakes/map/",
            })
        print(f"[ok] USGS M{min_mag}+: fetched {len(items)} items")
    except Exception as exc:
        print(f"[warn] USGS fetch skipped: {exc}")
    return items


def main():
    manual = load_manual_notes()
    auto_items = []
    auto_items.extend(fetch_rss_feed("https://feeds.bbci.co.uk/news/world/rss.xml", "bbc", "Geopolitics", "BBC World News", ("Global", 51.51, -0.13), limit=5))
    auto_items.extend(fetch_rss_feed("https://gcaptain.com/feed/", "gcap", "Maritime", "gCaptain Maritime", ("Global Maritime", 26.60, 56.50), limit=4))
    auto_items.extend(fetch_rss_feed("https://www.bellingcat.com/feed/", "bcat", "Aviation & OSINT", "Bellingcat OSINT", ("Europe / OSINT", 52.37, 4.90), limit=4))
    auto_items.extend(fetch_rss_feed("https://www.cisa.gov/cybersecurity-advisories/all.xml", "cisa", "Cyber & Privacy", "CISA Advisories", ("United States", 38.91, -77.04), limit=4))
    auto_items.extend(fetch_gdacs(limit=5))
    auto_items.extend(fetch_nasa_eonet(limit=4))
    auto_items.extend(fetch_usgs_quakes(min_mag=5.0, limit=3))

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


if __name__ == "__main__":
    main()
