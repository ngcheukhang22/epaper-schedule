#!/usr/bin/env python3
"""
generate.py (no-header) - OneTwo.hk / HKPL & HK National Team e-Paper Schedule Generator
Target: Waveshare ESP32-S3-ePaper-1.54G (200x200, 4-color: Black, White, Yellow, Red)
Outputs:
  - preview.png   (grid preview of all pages for GitHub inspection)
  - schedule.bin  (raw packed 2-bit-per-pixel pages WITHOUT 8-byte EP4C header)
"""

import json
import os
import re
import urllib.request
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

WIDTH = 200
HEIGHT = 200
HK_TZ = ZoneInfo("Asia/Hong_Kong")

API_URL = os.environ.get("FIXTURES_API_URL", "").strip()
FONT_PATH = os.environ.get("EPAPER_FONT_PATH", "font.ttf")
OUTPUT_BIN = os.environ.get("OUTPUT_BIN", "schedule.bin")
OUTPUT_PREVIEW = os.environ.get("OUTPUT_PREVIEW", "preview.png")

IDX_BLACK = 0x0
IDX_WHITE = 0x1
IDX_YELLOW = 0x2
IDX_RED = 0x3

RGB_BLACK = (0, 0, 0)
RGB_WHITE = (255, 255, 255)
RGB_YELLOW = (255, 230, 0)
RGB_RED = (210, 25, 25)

PALETTE_RGB = {
    IDX_BLACK: RGB_BLACK,
    IDX_WHITE: RGB_WHITE,
    IDX_YELLOW: RGB_YELLOW,
    IDX_RED: RGB_RED,
}

VENUE_SHORT_MAP = {
    "香港足球會足球場": "港會場",
    "啟德青年運動場": "啟德青年",
    "香港大球場": "大球場",
    "旺角大球場": "旺角場",
    "啟德主場館": "啟德主場",
}

_RESOLVED_FONT_PATH: Optional[str] = None
_FONT_CACHE: Dict[int, ImageFont.ImageFont] = {}


def _font_has_cjk(path: str) -> bool:
    try:
        test_font = ImageFont.truetype(path, size=16)
        for ch in ("港", "南", "區", "東"):
            if test_font.getmask(ch).getbbox() is None:
                return False
        return True
    except Exception:
        return False


def resolve_cjk_font_path() -> Optional[str]:
    global _RESOLVED_FONT_PATH
    if _RESOLVED_FONT_PATH is not None:
        return _RESOLVED_FONT_PATH or None

    candidates = [
        FONT_PATH,
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "font.ttf"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "font.otf"),
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for path in candidates:
        if path and os.path.exists(path) and _font_has_cjk(path):
            _RESOLVED_FONT_PATH = path
            return path

    fallback_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "NotoSansTC-fallback.ttf")
    if not os.path.exists(fallback_path):
        url = "https://github.com/google/fonts/raw/main/ofl/notosanstc/NotoSansTC%5Bwght%5D.ttf"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "OneTwo-ePaper/1.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                with open(fallback_path, "wb") as f:
                    f.write(resp.read())
        except Exception:
            pass

    if os.path.exists(fallback_path) and _font_has_cjk(fallback_path):
        _RESOLVED_FONT_PATH = fallback_path
        return fallback_path

    _RESOLVED_FONT_PATH = ""
    return None


def load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    path = resolve_cjk_font_path()
    if path:
        try:
            font = ImageFont.truetype(path, size=size)
            _FONT_CACHE[size] = font
            return font
        except Exception:
            pass
    font = ImageFont.load_default()
    _FONT_CACHE[size] = font
    return font


def normalize_team_name(name: str) -> str:
    s = re.sub(r"\s+", " ", str(name or "")).strip()
    if not s:
        return ""
    return re.sub(r"(?<!冠忠)南區", "冠忠南區", s)


def strip_broadcast_parentheticals(text: str) -> str:
    if not text:
        return ""
    return re.sub(
        r"\s*[（\(][^）\)]*(?:東網|港台|HOY|RTHK|on\.cc|直播|LIVE)[^）\)]*[）\)]",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()


def shorten_venue_for_overview(venue: str) -> str:
    s = re.sub(r"\s+", " ", str(venue or "")).strip()
    if not s:
        return ""
    if s in VENUE_SHORT_MAP:
        return VENUE_SHORT_MAP[s]
    for full, short in VENUE_SHORT_MAP.items():
        if full in s:
            return s.replace(full, short)
    return re.sub(r"運動場$", "", s).strip()


def normalize_competition(raw: str, title: str = "") -> str:
    combined = f"{raw or ''} {title or ''}".lower()
    if "u-22" in combined or "u22" in combined:
        return "U-22"
    if any(k in combined for k in ("港隊", "香港隊", "國際友誼賽", "亞洲盃", "世界盃")):
        return "港隊"
    if any(k in combined for k in ("港超", "premier", "高級組銀牌", "足總盃", "菁英盃")):
        return "港超聯"
    return str(raw or "港超聯").strip()


def is_allowed_fixture(item: Dict[str, Any]) -> bool:
    comp = str(item.get("competition", "")).lower()
    title = str(item.get("title", "")).lower()
    home = str(item.get("home", "")).lower()
    away = str(item.get("away", "")).lower()
    blob = f"{comp} {title} {home} {away}"

    if re.search(r"\bu[-\s]?22\b", blob):
        return False

    allowed_tokens = (
        "港隊", "香港隊", "港超", "premier",
        "高級組銀牌", "足總盃", "菁英盃", "亞冠", "acl",
    )
    return any(tok in blob for tok in allowed_tokens)


def parse_match_date(item: Dict[str, Any]) -> Tuple[str, str]:
    raw_dt = str(item.get("datetime") or item.get("date") or "").strip()
    dt: Optional[datetime] = None
    if raw_dt:
        for fmt in (
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d",
            "%m/%d %H:%M",
        ):
            try:
                parsed = datetime.strptime(raw_dt[:25], fmt)
                dt = parsed.replace(tzinfo=HK_TZ) if parsed.tzinfo is None else parsed.astimezone(HK_TZ)
                break
            except ValueError:
                continue

    if dt is None:
        date_lbl = str(item.get("date_label") or "").strip()
        time_lbl = str(item.get("time_label") or "").strip()
        return date_lbl or "--/--", time_lbl

    weekdays = ["一", "二", "三", "四", "五", "六", "日"]
    date_lbl = f"{dt.month:02d}/{dt.day:02d} ({weekdays[dt.weekday()]})"
    time_lbl = str(item.get("time_label") or dt.strftime("%H:%M")).strip()
    return date_lbl, time_lbl


def extract_fixtures(payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, dict):
        raw_list = payload.get("fixtures") or payload.get("matches") or payload.get("data") or []
    elif isinstance(payload, list):
        raw_list = payload
    else:
        raw_list = []

    fixtures: List[Dict[str, Any]] = []
    for row in raw_list:
        if not isinstance(row, dict) or not is_allowed_fixture(row):
            continue

        title = normalize_team_name(strip_broadcast_parentheticals(row.get("title") or ""))
        home = normalize_team_name(strip_broadcast_parentheticals(row.get("home") or ""))
        away = normalize_team_name(strip_broadcast_parentheticals(row.get("away") or ""))

        if (not home or not away) and title:
            parts = re.split(r"\s+(?:vs|v|對)\s+", title, maxsplit=1, flags=re.IGNORECASE)
            if len(parts) == 2:
                home = normalize_team_name(parts[0])
                away = normalize_team_name(parts[1])

        if not home and not away:
            continue

        competition = normalize_competition(row.get("competition") or row.get("league") or "", title)
        date_lbl, time_lbl = parse_match_date(row)
        venue = re.sub(r"\s+", " ", str(row.get("venue") or row.get("location") or "")).strip()

        fixtures.append({
            "competition": competition,
            "date": date_lbl,
            "time": time_lbl,
            "home": home or "待定",
            "away": away or "待定",
            "venue": venue,
        })

    return fixtures


def load_fixtures() -> List[Dict[str, Any]]:
    if API_URL:
        try:
            req = urllib.request.Request(API_URL, headers={"User-Agent": "OneTwo-ePaper/1.0"})
            
