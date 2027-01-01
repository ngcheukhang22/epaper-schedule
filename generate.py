import os
import re
import requests
from PIL import Image, ImageDraw, ImageFont
from datetime import datetime, timezone, timedelta

API_URL = "https://script.google.com/macros/s/AKfycbxG8pxVsDi0o8h2UAEhb6wH9Bj08CaZvH4sfA0cgzKAMCBH1IfSHYFI6fRqbouqdro14w/exec"
WIDTH, HEIGHT = 200, 200
HK_TZ = timezone(timedelta(hours=8))
MAX_MATCHES = 4  # 1 頁總覽 + 4 頁單場 = 總共 5 頁

BLACK  = (0, 0, 0)
WHITE  = (255, 255, 255)
YELLOW = (255, 255, 0)
RED    = (255, 0, 0)

COLOR_MAP = {BLACK: 0x0, WHITE: 0x1, YELLOW: 0x2, RED: 0x3}
WEEKDAYS = ["一", "二", "三", "四", "五", "六", "日"]

# 嚴格排除非港隊／港超賽事
EXCLUDE_KEYWORDS = ("u22", "u-22", "u 22", "女子", "女足", "women", "五人", "futsal")

# 香港主要球場精簡對照表
VENUE_SHORT_MAP = {
    "香港足球會足球場": "港會場",
    "香港足球會": "港會場",
    "香港大球場": "大球場",
    "旺角大球場": "旺角場",
    "啟德主場館": "啟德主場",
    "啟德青年運動場": "啟德青年",
    "小西灣運動場": "小西灣",
    "將軍澳運動場": "將軍澳",
    "大埔運動場": "大埔",
    "北區運動場": "北區",
    "深水埗運動場": "深水埗",
    "青衣運動場": "青衣",
    "斧山道運動場": "斧山道",
    "香港仔運動場": "香港仔",
    "九龍灣公園": "九龍灣",
    "沙田運動場": "沙田",
    "馬鞍山運動場": "馬鞍山",
    "元朗大球場": "元朗",
    "屯門鄧肇堅運動場": "鄧肇堅",
}

def shorten_venue(loc):
    if not loc:
        return ""
    s = loc.strip()
    for full, short in VENUE_SHORT_MAP.items():
        if full in s:
            return short
    # 作客／其他球場：清走國家省市前綴及球場後綴（如：中國廣州市越秀山體育場 -> 越秀山）
    s = re.sub(r"^(?:中國|香港)?(?:[\u4e00-\u9fff]{2,3}[省市區])*", "", s)
    s = re.sub(r"(?:大球場|運動場|足球場|體育場|體育中心|公園)$", "", s)
    return s.strip() or loc.strip()

def load_font(size):
    for path in ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "font.ttf"):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()

def parse_datetime(dt_str):
    if not dt_str:
        return None
    s = str(dt_str).strip()
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=HK_TZ)
        return dt.astimezone(HK_TZ)
    except Exception:
        return None

def get_hkpl_matches():
    try:
        resp = requests.get(API_URL, timeout=30)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"讀取 API 失敗: {e}")
        return []

    raw_list = []
    if isinstance(data, dict):
        if "hkpl" in data and isinstance(data["hkpl"], list):
            raw_list = data["hkpl"]
        else:
            for k in ("events", "data", "items", "matches"):
                if k in data and isinstance(data[k], list):
                    raw_list = data[k]
                    break
            if not raw_list:
                for v in data.values():
                    if isinstance(v, list):
                        raw_list.extend(v)
    elif isinstance(data, list):
        raw_list = data

    now_hk = datetime.now(HK_TZ)
    cutoff = now_hk - timedelta(hours=2)
    upcoming = []

    for item in raw_list:
        if not isinstance(item, dict):
            continue

        cat = str(item.get("category") or item.get("calendar") or item.get("cal") or item.get("type") or "").strip()
        title = str(item.get("title") or item.get("summary") or item.get("name") or "").strip()
        if not title:
            continue

        # 排除 U-22、女子、五人等賽事
        check_str = f"{cat} {title}".lower()
        if any(k in check_str for k in EXCLUDE_KEYWORDS):
            continue

        # 只保留港超／港隊
        if cat and not any(k in cat.lower() for k in ("hkpl", "港超", "港隊", "hk")):
            continue

        dt = parse_datetime(item.get("start") or item.get("startTime") or item.get("date") or item.get("time"))
        if not dt or dt < cutoff:
            continue

        is_hk_team = any(k in title for k in ("香港", "港隊", "Hong Kong"))
        tag = "香港隊" if is_hk_team else "港超聯"

               is_hk_team = any(k in title for k in ("香港", "港隊", "Hong Kong"))
        tag = "香港隊" if is_hk_team else "港超聯"


        clean_title = re.sub(r"\s*[\[【(（][^\]】)）]*[\]】)）]\s*", " ", title).strip()
        # 南區 -> 冠忠南區
        clean_title = re.sub(r"(?<!冠忠)南區", "冠忠南區", clean_title)

        location = str(item.get("location") or item.get("venue") or "").strip()

        upcoming.append({
            "dt": dt,
            "date_str": f"{dt.strftime('%m/%d')} ({WEEKDAYS[dt.weekday()]}) {dt.strftime('%H:%M')}",
            "short_date": f"{dt.strftime('%m/%d')}({WEEKDAYS[dt.weekday()]}) {dt.strftime('%H:%M')}",
            "title": clean_title,
            "tag": tag,
            "location": location,
            "short_location": shorten_venue(location),
            "is_hk_team": is_hk_team,
        })

    upcoming.sort(key=lambda x: x["dt"])
    return upcoming[:MAX_MATCHES]

def fit_text(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    while len(text) > 1 and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…"

def draw_centered(draw, text, y, font, fill):
    text = fit_text(draw, text, font, WIDTH - 12)
    w = draw.textlength(text, font=font)
    draw.text(((WIDTH - w) / 2, y), text, fill=fill, font=font)

def draw_overview_page(matches, total_pages):
    img = Image.new("RGB", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"

    font_header = load_font(15)
    font_meta   = load_font(11)
    font_match  = load_font(14)

    has_hk = any(m["is_hk_team"] for m in matches)
    header_bg = RED if has_hk else YELLOW
    header_fg = WHITE if has_hk else BLACK
    draw.rectangle([(0, 0), (WIDTH, 28)], fill=header_bg)
    draw.text((8, 6), "港隊／港超總覽", fill=header_fg, font=font_header)
    page_str = f"1/{total_pages}"
    pw = draw.textlength(page_str, font=font_header)
    draw.text((WIDTH - pw - 8, 6), page_str, fill=header_fg, font=font_header)

    # 均分 4 場賽事，每場佔 42px，球場名一律使用精簡版
    for i, m in enumerate(matches):
        y = 32 + i * 42
        meta_text = m["short_date"]
        if m["short_location"]:
            meta_text += f" {m['short_location']}"
        meta_text = fit_text(draw, meta_text, font_meta, WIDTH - 10)
        draw.text((5, y), meta_text, fill=RED, font=font_meta)

        match_text = fit_text(draw, m["title"], font_match, WIDTH - 10)
        draw.text((5, y + 15), match_text, fill=BLACK, font=font_match)

        if i < len(matches) - 1:
            draw.line([(5, y + 36), (WIDTH - 5, y + 36)], fill=BLACK, width=1)

    return img

def draw_single_match(m, page_idx, total_pages):
    img = Image.new("RGB", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"

    font_header = load_font(16)
    font_date   = load_font(16)
    font_team   = load_font(24)
    font_vs     = load_font(14)
    font_small  = load_font(13)

    tag_text = m["tag"]
    parts = re.split(r"\s+(?:vs|VS|v\.s\.|對)\s+|(?:vs|VS|對)", m["title"], maxsplit=1)
    home, away = None, None

    if len(parts) == 2:
        home, away = parts[0].strip(), parts[1].strip()
        # 若主隊含賽事名稱前綴（如「省港盃首回合 廣東」），將賽事名移至頂部標題，保留隊名置中顯示
        if " " in home and re.search(r"[\u4e00-\u9fff]", home):
            prefix, actual_home = home.rsplit(" ", 1)
            if actual_home:
                home = actual_home.strip()
                tag_text = prefix.strip()

    header_bg = RED if m["is_hk_team"] else YELLOW
    header_fg = WHITE if m["is_hk_team"] else BLACK
    draw.rectangle([(0, 0), (WIDTH, 32)], fill=header_bg)
    page_str = f"{page_idx}/{total_pages}"
    pw = draw.textlength(page_str, font=font_header)
    tag_text = fit_text(draw, tag_text, font_header, WIDTH - pw - 24)
    draw.text((10, 7), tag_text, fill=header_fg, font=font_header)
    draw.text((WIDTH - pw - 10, 7), page_str, fill=header_fg, font=font_header)

    draw_centered(draw, m["date_str"], 42, font_date, RED)
    draw.line([(16, 66), (WIDTH - 16, 66)], fill=BLACK, width=1)

    if home and away:
        draw_centered(draw, home, 76, font_team, BLACK)
        draw.rectangle([(82, 108), (118, 126)], fill=RED)
        draw_centered(draw, "VS", 109, font_vs, WHITE)
        draw_centered(draw, away, 132, font_team, BLACK)
    else:
        draw_centered(draw, m["title"], 100, load_font(20), BLACK)

    draw.line([(16, 170), (WIDTH - 16, 170)], fill=BLACK, width=1)
    footer = m["location"] if m["location"] else datetime.now(HK_TZ).strftime("%m/%d %H:%M 更新")
    draw_centered(draw, footer, 177, font_small, BLACK)

    return img

def convert_to_1in54g_bin(img):
    pixels = img.load()
    buffer = bytearray()
    for y in range(HEIGHT):
        for x in range(0, WIDTH, 4):
            byte_val = 0
            for i in range(4):
                r, g, b = pixels[x + i, y]
                if r > 180 and g > 180 and b > 180:
                    code = COLOR_MAP[WHITE]
                elif r > 180 and g > 180 and b < 100:
                    code = COLOR_MAP[YELLOW]
                elif r > 180 and g < 100 and b < 100:
                    code = COLOR_MAP[RED]
                else:
                    code = COLOR_MAP[BLACK]
                byte_val |= (code << (6 - i * 2))
            buffer.append(byte_val)
    return buffer

if __name__ == "__main__":
    matches = get_hkpl_matches()
    images = []
    if not matches:
        img = Image.new("RGB", (WIDTH, HEIGHT), WHITE)
        draw = ImageDraw.Draw(img)
        draw.fontmode = "1"
        draw.rectangle([(0, 0), (WIDTH, 32)], fill=RED)
        draw.text((10, 7), "港隊／港超", fill=WHITE, font=load_font(16))
        draw_centered(draw, "近期暫無賽程", 90, load_font(20), BLACK)
        images.append(img)
    else:
        total_pages = len(matches) + 1
        images.append(draw_overview_page(matches, total_pages))
        for i, m in enumerate(matches, 2):
            images.append(draw_single_match(m, i, total_pages))

    preview = Image.new("RGB", (WIDTH * len(images), HEIGHT), WHITE)
    all_bin = bytearray()
    for idx, im in enumerate(images):
        preview.paste(im, (idx * WIDTH, 0))
        all_bin.extend(convert_to_1in54g_bin(im))

    preview.save("preview.png")
    with open("schedule.bin", "wb") as f:
        f.write(all_bin)
    print(f"成功生成 {len(images)} 頁賽程 ({len(all_bin)} bytes)")

