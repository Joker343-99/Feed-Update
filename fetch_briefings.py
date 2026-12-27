#!/usr/bin/env python3
"""
Auto-fetches open-source global event feeds (GDACS, NASA EONET v3, USGS M5.0+ Quakes),
merges them with your pinned manual briefings in my_notes.json, and writes briefings.json.
Zero external dependencies (Python 3 standard library only).
"""

import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANUAL_FILE = os.path.join(ROOT, "my_notes.json")
OUTPUT_FILE = os.path.join(ROOT, "briefings.json")

USER_AGENT = "ThomasTraderBriefingsBot/1.0 (+https://thomastrader.com)"
TIMEOUT = 15


def http_get_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", errors="replace")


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


def fetch_gdacs(limit: int = 8) -> list:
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
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "https://www.gdacs.org/").strip()
            desc = (item.findtext("description") or "").strip()
            desc = re.sub(r"<[^>]+>", "", desc).strip()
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
                    "Cross-check local emergency notices and satellite imagery for evolving impact."
                ],
                "sourceUrl": link,
            })
            if len(items) >= limit:
                break
        print(f"[ok] GDACS: fetched {len(items)} items")
    except Exception as exc:
        print(f"[warn] GDACS fetch skipped: {exc}")
    return items


def fetch_nasa_eonet(limit: int = 6) -> list:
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
                    "Verify active thermal or storm-track updates on NASA FIRMS / World Monitor."
                ],
                "sourceUrl": src_url,
            })
        print(f"[ok] NASA EONET: fetched {len(items)} items")
    except Exception as exc:
        print(f"[warn] NASA EONET fetch skipped: {exc}")
    return items


def fetch_usgs_quakes(min_mag: float = 5.0, limit: int = 5) -> list:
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
                    "Monitor tsunami advisories if epicenter is shallow and offshore."
                ],
                "sourceUrl": props.get("url") or "https://earthquake.usgs.gov/earthquakes/map/",
            })
        print(f"[ok] USGS M{min_mag}+: fetched {len(items)} items")
    except Exception as exc:
        print(f"[warn] USGS fetch skipped: {exc}")
    return items


def main():
    manual = load_manual_notes()
    auto_items = []
    auto_items.extend(fetch_gdacs(limit=8))
    auto_items.extend(fetch_nasa_eonet(limit=6))
    auto_items.extend(fetch_usgs_quakes(min_mag=5.0, limit=5))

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
