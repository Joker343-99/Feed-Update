#!/usr/bin/env python3
"""
update_factchecks.py — Zero-dependency Public Fact-Check feed updater for Joker343-99/Feed-Update.

Pulls published fact-checks from two nonpartisan/multi-publisher sources:
  1. FactCheck.org RSS feed (0 API keys required; always runs).
  2. Google Fact Check Tools API (optional; runs when FACTCHECK_API_KEY is set).

Usage in GitHub Actions (.github/workflows/update-briefings.yml):
  - name: Fetch latest fact-checks
    env:
      FACTCHECK_API_KEY: ${{ secrets.YT_API_KEY }}
    run: python3 update_factchecks.py
  (Enable "Fact Check Tools API" in the same Google Cloud project if using YT_API_KEY,
   or save a separate FACTCHECK_API_KEY secret.)
"""

import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

API_KEY = (
    os.environ.get("FACTCHECK_API_KEY", "").strip()
    or os.environ.get("GOOGLE_FACTCHECK_API_KEY", "").strip()
)
OUT_FILE = "factchecks.json"

# Track multiple public figures / topics using Google's ClaimReview index
API_QUERIES = [
    "Donald Trump",
    "Congress",
    "U.S. economy",
    "Iran",
]

RSS_FEEDS = [
    ("FactCheck.org", "https://www.factcheck.org/feed/"),
]


def http_get(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Feed-Update-FactCheck-Bot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def strip_html(raw: str) -> str:
    cleaned = re.sub(r"<[^>]+>", " ", raw or "")
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def fetch_google_factchecks(query: str, page_size: int = 8) -> list[dict]:
    if not API_KEY:
        return []
    params = urllib.parse.urlencode({
        "query": query,
        "languageCode": "en-US",
        "pageSize": page_size,
        "key": API_KEY,
    })
    url = f"https://factchecktools.googleapis.com/v1alpha1/claims:search?{params}"
    items: list[dict] = []
    try:
        data = json.loads(http_get(url, timeout=15))
        for claim in data.get("claims", []):
            reviews = claim.get("claimReview", [])
            if not reviews:
                continue
            r = reviews[0]
            pub = r.get("publisher", {})
            items.append({
                "id": "fc-" + re.sub(r"[^a-zA-Z0-9]", "", (r.get("url") or claim.get("text", ""))[-24:]),
                "claim": (claim.get("text") or "").strip(),
                "claimant": (claim.get("claimant") or "Unspecified").strip(),
                "rating": (r.get("textualRating") or "Reviewed").strip(),
                "publisher": (pub.get("name") or pub.get("site") or "Fact-Checker").strip(),
                "date": (r.get("reviewDate") or claim.get("claimDate") or "")[:10],
                "title": (r.get("title") or claim.get("text") or "").strip(),
                "url": (r.get("url") or "").strip(),
                "sourceType": "Google Fact Check API",
            })
    except urllib.error.HTTPError as e:
        print(f"[WARN] FactCheck API HTTP {e.code} for '{query}': {e.read().decode('utf-8', errors='replace')[:180]}", file=sys.stderr)
    except Exception as e:
        print(f"[WARN] FactCheck API failed for '{query}': {e}", file=sys.stderr)
    return items


def fetch_rss_factchecks(publisher: str, feed_url: str, limit: int = 12) -> list[dict]:
    items: list[dict] = []
    try:
        xml_text = http_get(feed_url, timeout=15)
        root = ET.fromstring(xml_text)
        for node in root.findall(".//item")[:limit]:
            title = strip_html(node.findtext("title") or "")
            link = (node.findtext("link") or "").strip()
            pub_date = (node.findtext("pubDate") or "").strip()
            desc = strip_html(node.findtext("description") or "")
            # Parse common RFC-2822 pubDate to YYYY-MM-DD when possible
            iso_date = ""
            for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z"):
                try:
                    iso_date = datetime.strptime(pub_date, fmt).strftime("%Y-%m-%d")
                    break
                except Exception:
                    continue
            if not title or not link:
                continue
            items.append({
                "id": "rss-" + re.sub(r"[^a-zA-Z0-9]", "", link[-24:]),
                "claim": title,
                "claimant": "Multiple / See Article",
                "rating": "Analysis",
                "publisher": publisher,
                "date": iso_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                "title": desc[:200] + ("…" if len(desc) > 200 else ""),
                "url": link,
                "sourceType": "RSS Feed",
            })
    except Exception as e:
        print(f"[WARN] RSS feed failed for {publisher}: {e}", file=sys.stderr)
    return items


def main() -> int:
    combined: list[dict] = []
    seen_urls: set[str] = set()

    # 1. Google Fact Check Tools API (ClaimReview verdicts across publishers)
    api_count = 0
    for q in API_QUERIES:
        for item in fetch_google_factchecks(q):
            key = item["url"] or item["claim"]
            if key and key not in seen_urls:
                seen_urls.add(key)
                combined.append(item)
                api_count += 1

    # 2. FactCheck.org RSS feed (always works, zero API key required)
    rss_count = 0
    for pub_name, feed_url in RSS_FEEDS:
        for item in fetch_rss_factchecks(pub_name, feed_url):
            key = item["url"] or item["claim"]
            if key and key not in seen_urls:
                seen_urls.add(key)
                combined.append(item)
                rss_count += 1

    combined.sort(key=lambda x: x.get("date") or "", reverse=True)
    combined = combined[:40]

    payload = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(combined),
        "apiItems": api_count,
        "rssItems": rss_count,
        "checks": combined,
    }
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"[OK] Updated {OUT_FILE}: {len(combined)} items (API: {api_count}, RSS: {rss_count}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())