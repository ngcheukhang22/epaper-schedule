#!/usr/bin/env python3
"""
generate.py (v2) - OneTwo.hk / HKPL & HK National Team e-Paper Schedule Generator
Target: Waveshare ESP32-S3-ePaper-1.54G (200x200, 4-color: Black, White, Yellow, Red)
Outputs:
  - preview.png   (grid preview of all pages for GitHub inspection)
  - schedule.bin  (packed 2-bit-per-pixel 4-color pages for ESP32-S3 e-Paper)
"""

import json
import os
import re
import struct
import urllib.request
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
WIDTH = 200
HEIGHT = 200
HK_TZ = ZoneInfo("Asia/Hong_Kong")

API_URL = os.environ.get("FIXTURES_API_URL", "").strip()
FONT_PATH = os.environ.get("EPAPER_FONT_PATH", "font.ttf")
OUTPUT_BIN = os.environ.get("OUTPUT_BIN", "schedule.bin")
OUTPUT_PREVIEW = os.environ.get("OUTPUT_PREVIEW", "preview.png")

# 4-color palette indices (0x0: Black, 0x1: White, 0x2: Yellow, 0x3: Red)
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

# Cache verified CJK font path so we only probe once per run
_RESOLVED_FONT_PATH: Optional[str] = None
_FONT_CACHE: Dict[int, ImageFont.ImageFont] = {}


# ---------------------------------------------------------------------------
# Font Resolution (Auto-detect & Fallback if font.ttf lacks CJK)
# ---------------------------------------------------------------------------
def _font_has_cjk(path: str) -> bool:
    try:
        test_font = ImageFont.truetype(path, size=16)
        for ch in ("港", "南", "區", "東"):
            mask = test_font.getmask(ch)
            if mask.getbbox() is None:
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
            print(f"[INFO] Using CJK font: {path}")
            return path

    # Auto-download Noto Sans TC to local cache if running in GitHub Actions without a valid CJK font
    fallback_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "NotoSansTC-fallback.ttf")
    if not os.path.exists(fallback_path):
        url = "https://github.com/google/fonts/raw/main/ofl/notosanstc/NotoSansTC%5Bwght%5D.ttf"
        try:
            print(f"[WARN] {FONT_PATH} missing CJK glyphs; downloading Noto Sans TC fallback...")
            req = urllib.request.Request(url, headers={"User-Agent": "OneTwo-ePaper/1.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                with open(fallback_path, "wb") as f:
                    f.write(resp.read())
        except Exception as exc:
            print(f"[ERROR] Failed to download fallback font: {exc}")

    if os.path.exists(fallback_path) and _font_has_cjk(fallback_path):
        _RESOLVED_FONT_PATH = fallback_path
        print(f"[INFO] Using downloaded fallback CJK font: {fallback_path}")
        return fallback_path

    _RESOLVED_FONT_PATH = ""
    print("[ERROR] No valid Traditional Chinese font found! Chinese text may render as boxes.")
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


# ---------------------------------------------------------------------------
# Text Normalization & Filtering
# ---------------------------------------------------------------------------
def normalize_team_name(name: str) -> str:
    s = re.sub(r"\s+", " ", str(name or "")).strip()
    if not s:
        return ""
    # Replace 南區 with 冠忠南區 without turning 冠忠南區 into 冠忠冠忠南區
    return re.sub(r"(?<!冠忠)南區", "冠忠南區", s)


def shorten_venue_for_overview(venue: str) -> str:
    s = re.sub(r"\s+", " ", str(venue or "")).strip()
    if not s:
        return ""
    if s in VENUE_SHORT_MAP:
        return VENUE_SHORT_MAP[s]
    for full, short in VENUE_SHORT_MAP.items():
        if full in s:
            return s.replace(full, short)
    # Strip trailing 運動場 for overview/summary pages (e.g. 小西灣運動場 -> 小西灣)
    return re.sub(r"運動場$", "", s).strip()


def clean_broadcast(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    s = re.sub(r"^[（\(\[]+|[）\)\]]+$", "", s).strip()
    s = re.sub(
        r"^(?:直播|轉播|LIVE\s*[:：]?|TV\s*[:：]?)",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    lower = s.lower()
    if "東網" in s or "on.cc" in lower:
        return "東網"
    if "港台" in s or "rthk" in lower:
        return "港台"
    if "hoy" in lower:
        return "HOY"
    return s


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
        "港隊",
        "香港隊",
        "港超",
        "premier",
        "高級組銀牌",
        "足總盃",
        "菁英盃",
        "亞冠",
        "acl",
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
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=HK_TZ)
                else:
                    parsed = parsed.astimezone(HK_TZ)
                dt = parsed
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
        raw_list = (
            payload.get("fixtures")
            or payload.get("matches")
            or payload.get("data")
            or []
        )
    elif isinstance(payload, list):
        raw_list = payload
    else:
        raw_list = []

    fixtures: List[Dict[str, Any]] = []
    for row in raw_list:
        if not isinstance(row, dict) or not is_allowed_fixture(row):
            continue

        title = normalize_team_name(row.get("title") or "")
        home = normalize_team_name(row.get("home") or "")
        away = normalize_team_name(row.get("away") or "")

        if (not home or not away) and title:
            parts = re.split(r"\s+(?:vs|v|對)\s+", title, maxsplit=1, flags=re.IGNORECASE)
            if len(parts) == 2:
                home = normalize_team_name(parts[0])
                away = normalize_team_name(parts[1])

        if not home and not away:
            continue

        broadcast_raw = row.get("broadcast") or row.get("live") or ""
        if not broadcast_raw and title:
            m = re.search(
                r"[（\(]([^）\)]*(?:東網|港台|HOY|RTHK|on\.cc|直播|LIVE)[^）\)]*)[）\)]",
                title,
                re.IGNORECASE,
            )
            if m:
                broadcast_raw = m.group(1)
                title = re.sub(
                    r"\s*[（\(][^）\)]*(?:東網|港台|HOY|RTHK|on\.cc|直播|LIVE)[^）\)]*[）\)]",
                    "",
                    title,
                    flags=re.IGNORECASE,
                ).strip()

        competition = normalize_competition(row.get("competition") or row.get("league") or "", title)
        broadcast = clean_broadcast(broadcast_raw)
        date_lbl, time_lbl = parse_match_date(row)
        venue = re.sub(r"\s+", " ", str(row.get("venue") or row.get("location") or "")).strip()

        fixtures.append({
            "competition": competition,
            "broadcast": broadcast,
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
            with urllib.request.urlopen(req, timeout=15) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                parsed = extract_fixtures(payload)
                if parsed:
                    return parsed
        except Exception as exc:
            print(f"[WARN] Failed to fetch API feed: {exc}")

    sample = [
        {
            "competition": "港超聯",
            "broadcast": "東網",
            "datetime": "2027-01-02 15:00",
            "home": "東區",
            "away": "理文",
            "venue": "小西灣運動場",
        },
        {
            "competition": "港超聯",
            "broadcast": "東網",
            "datetime": "2027-01-02 15:00",
            "home": "和富九龍城",
            "away": "至尊沙田",
            "venue": "啟德青年運動場",
        },
        {
            "competition": "港超聯",
            "broadcast": "東網",
            "datetime": "2027-01-03 16:30",
            "home": "港會",
            "away": "南區",
            "venue": "香港足球會足球場",
        },
    ]
    return extract_fixtures(sample)


# ---------------------------------------------------------------------------
# Drawing Helpers (with Header Collision Prevention)
# ---------------------------------------------------------------------------
def _fit_text_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_px: int,
    start_size: int,
    min_size: int = 8,
    bold: bool = True,
) -> Tuple[ImageFont.ImageFont, int]:
    size = start_size
    font = load_font(size, bold=bold)
    while size > min_size:
        bbox = draw.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        if w <= max_px:
            return font, w
        size -= 1
        font = load_font(size, bold=bold)
    bbox = draw.textbbox((0, 0), text, font=font)
    return font, bbox[2] - bbox[0]


def draw_centered_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    y: int,
    font: ImageFont.ImageFont,
    fill: Tuple[int, int, int],
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    x = max(4, (WIDTH - w) // 2)
    draw.text((x, y), text, font=font, fill=fill)


def draw_header_bar(
    draw: ImageDraw.ImageDraw,
    left_label: str,
    broadcast: str,
    page_tag: str,
) -> bool:
    bar_h = 26
    gap = 4
    pad_x = 6
    draw.rectangle([0, 0, WIDTH, bar_h], fill=RGB_YELLOW)

    f_pg = load_font(10, bold=True)
    pg_bbox = draw.textbbox((0, 0), page_tag, font=f_pg)
    pg_w = pg_bbox[2] - pg_bbox[0]
    pg_x = WIDTH - pg_w - pad_x
    draw.text((pg_x, 7), page_tag, font=f_pg, fill=RGB_BLACK)

    usable_w = pg_x - pad_x - gap

    if broadcast:
        live_txt = f"LIVE:{broadcast}"
        f_live, live_w = _fit_text_width(
            draw, live_txt, max_px=int(usable_w * 0.52), start_size=10, min_size=8, bold=True
        )
        comp_max_w = max(24, usable_w - live_w - gap)
        f_hdr, comp_w = _fit_text_width(
            draw, left_label, max_px=comp_max_w, start_size=11, min_size=8, bold=True
        )

        if comp_w + gap + live_w > usable_w:
            f_hdr, _ = _fit_text_width(
                draw, left_label, max_px=usable_w, start_size=11, min_size=9, bold=True
            )
            draw.text((pad_x, 7), left_label, font=f_hdr, fill=RGB_BLACK)
            draw.text((WIDTH - live_w - pad_x, bar_h + 3), live_txt, font=f_live, fill=RGB_RED)
            return True

        draw.text((pad_x, 7), left_label, font=f_hdr, fill=RGB_BLACK)
        draw.text((pad_x + comp_w + gap, 7), live_txt, font=f_live, fill=RGB_RED)
        return False

    f_hdr, _ = _fit_text_width(
        draw, left_label, max_px=usable_w, start_size=11, min_size=9, bold=True
    )
    draw.text((pad_x, 7), left_label, font=f_hdr, fill=RGB_BLACK)
    return False


# ---------------------------------------------------------------------------
# Page Builders
# ---------------------------------------------------------------------------
def build_overview_page(fixtures: List[Dict[str, Any]], page_tag: str) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), RGB_WHITE)
    draw = ImageDraw.Draw(img)
    draw_header_bar(draw, "港隊/港超總覽", "", page_tag)

    f_meta = load_font(11, bold=False)
    f_match = load_font(13, bold=True)

    y = 34
    for fx in fixtures[:3]:
        short_venue = shorten_venue_for_overview(fx["venue"])
        meta = f"{fx['date']} {fx['time']} {short_venue}".strip()
        draw.text((6, y), meta[:36], font=f_meta, fill=RGB_RED)
        y += 15
        match_line = f"{fx['home']} vs {fx['away']}"
        draw.text((6, y), match_line[:26], font=f_match, fill=RGB_BLACK)
        y += 22
        draw.line([(6, y - 4), (WIDTH - 6, y - 4)], fill=(210, 210, 210), width=1)
        y += 6

    return img


def build_single_match_page(fx: Dict[str, Any], page_tag: str) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), RGB_WHITE)
    draw = ImageDraw.Draw(img)
    live_wrapped = draw_header_bar(draw, fx["competition"], fx["broadcast"], page_tag)

    f_dt = load_font(14, bold=True)
    f_team = load_font(22, bold=True)
    f_vs = load_font(12, bold=True)
    f_venue = load_font(12, bold=False)

    dt_y = 44 if live_wrapped else 38
    draw_centered_text(draw, f"{fx['date']}  {fx['time']}", dt_y, f_dt, RGB_BLACK)

    home_font = f_team if len(fx["home"]) <= 4 else load_font(17, bold=True)
    draw_centered_text(draw, fx["home"], 68, home_font, RGB_BLACK)

    vs_bbox = draw.textbbox((0, 0), "VS", font=f_vs)
    vs_w = vs_bbox[2] - vs_bbox[0]
    vx = (WIDTH - vs_w) // 2
    draw.rectangle([vx - 6, 102, vx + vs_w + 6, 120], fill=RGB_RED)
    draw.text((vx, 104), "VS", font=f_vs, fill=RGB_WHITE)

    away_font = f_team if len(fx["away"]) <= 4 else load_font(17, bold=True)
    draw_centered_text(draw, fx["away"], 128, away_font, RGB_BLACK)

    # Single-match page preserves the full venue name
    if fx["venue"]:
        draw_centered_text(draw, fx["venue"][:24], 172, f_venue, (90, 90, 90))

    return img


def build_three_per_page(fixtures: List[Dict[str, Any]], start_idx: int, page_tag: str) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), RGB_WHITE)
    draw = ImageDraw.Draw(img)
    draw_header_bar(draw, "三場速覽", "", page_tag)

    f_sub = load_font(10, bold=True)
    f_row = load_font(13, bold=True)
    f_live = load_font(10, bold=True)

    y = 33
    for fx in fixtures[start_idx : start_idx + 3]:
        short_venue = shorten_venue_for_overview(fx["venue"])
        sub_txt = f"{fx['date']} {fx['time']} {short_venue}".strip()
        draw.text((6, y), sub_txt[:28], font=f_sub, fill=RGB_BLACK)
        if fx["broadcast"]:
            lbl = f"LIVE:{fx['broadcast']}"
            bbox = draw.textbbox((0, 0), lbl, font=f_live)
            draw.text((WIDTH - (bbox[2] - bbox[0]) - 6, y), lbl, font=f_live, fill=RGB_RED)
        y += 14
        draw.text((6, y), f"{fx['home']} vs {fx['away']}"[:26], font=f_row, fill=RGB_BLACK)
        y += 20
        draw.line([(6, y - 3), (WIDTH - 6, y - 3)], fill=(200, 200, 200), width=1)
        y += 6

    return img


# ---------------------------------------------------------------------------
# Quantization & Binary Packing
# ---------------------------------------------------------------------------
def quantize_to_4color(img: Image.Image) -> List[int]:
    pixels = list(img.convert("RGB").getdata())
    indices: List[int] = []
    for r, g, b in pixels:
        best_idx = IDX_WHITE
        best_dist = 10**9
        for idx, (pr, pg, pb) in PALETTE_RGB.items():
            dist = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
            if dist < best_dist:
                best_dist = dist
                best_idx = idx
        indices.append(best_idx)
    return indices


def pack_pages_bin(pages: List[Image.Image]) -> bytes:
    out = bytearray()
    out.extend(struct.pack("<4sBHHH", b"EP4C", 1, len(pages), WIDTH, HEIGHT))
    out.append(0)

    for page in pages:
        idx_list = quantize_to_4color(page)
        packed = bytearray()
        for i in range(0, len(idx_list), 4):
            b = (
                ((idx_list[i] & 0x3) << 6)
                | ((idx_list[i + 1] & 0x3) << 4)
                | ((idx_list[i + 2] & 0x3) << 2)
                | (idx_list[i + 3] & 0x3)
            )
            packed.append(b)
        out.extend(packed)

    return bytes(out)


def build_preview_grid(pages: List[Image.Image]) -> Image.Image:
    cols = len(pages)
    gap = 6
    grid = Image.new("RGB", (cols * WIDTH + (cols + 1) * gap, HEIGHT + 2 * gap), (30, 35, 42))
    for i, p in enumerate(pages):
        grid.paste(p, (gap + i * (WIDTH + gap), gap))
    return grid


def main() -> None:
    fixtures = load_fixtures()
    pages: List[Image.Image] = []
    total_pages = 1 + len(fixtures)

    pages.append(build_overview_page(fixtures, f"1/{total_pages}"))
    for i, fx in enumerate(fixtures, start=2):
        pages.append(build_single_match_page(fx, f"{i}/{total_pages}"))
    if len(fixtures) >= 3:
        pages.append(build_three_per_page(fixtures, 0, "3/P"))

    bin_data = pack_pages_bin(pages)
    with open(OUTPUT_BIN, "wb") as f:
        f.write(bin_data)

    preview = build_preview_grid(pages)
    preview.save(OUTPUT_PREVIEW, format="PNG")
    print(f"Generated {OUTPUT_BIN} ({len(bin_data)} bytes) and {OUTPUT_PREVIEW} ({len(pages)} pages)")


if __name__ == "__main__":
    main()
