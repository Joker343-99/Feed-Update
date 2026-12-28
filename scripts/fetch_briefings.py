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

USER_AGENT = "ThomasTraderBriefingsBot/2.0 (+https://thomastrader.com)"
TIMEOUT = 15

# Free, keyless world & defense RSS feeds
NEWS_FEEDS = [
    ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("The Guardian World", "https://www.theguardian.com/world/rss"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("Defense One", "https://www.defenseone.com/rss/all/"),
    ("Breaking Defense", "https://breakingdefense.com/feed/"),
]

# High-signal keywords for military actions, strikes, maritime/aviation & cyber events
MILITARY_KEYWORDS = re.compile(
    r"\b("
    r"strike|strikes|airstrike|airstrikes|missile|missiles|drone|drones|"
    r"military|navy|naval|warship|warships|carrier|submarine|destroyer|"
    r"fighter jet|f-35|bomber|bombing|shelling|artillery|rocket|rockets|"
    r"blockade|troops|soldiers|pentagon|southcom|centcom|eucom|indopacom|nato|"
    r"attack|attacks|attacked|retaliat\w*|escalation|explosion|explosions|"
    r"shipyard|airbase|air base|air defense|airspace|faa|notam|intercept\w*|"
    r"incursion|ceasefire|invasion|offensive|combat|deployment|sanctions|"
    r"cyberattack|cyber-attack|ransomware|espionage|sabotage|nuclear|warhead|"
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
    ("
