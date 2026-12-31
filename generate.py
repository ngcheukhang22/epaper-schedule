import os
import re
import requests
from PIL import Image, ImageDraw, ImageFont
from datetime import datetime, timezone, timedelta

API_URL = "https://script.google.com/macros/s/AKfycbxG8pxVsDi0o8h2UAEhb6wH9Bj08CaZvH4sfA0cgzKAMCBH1IfSHYFI6fRqbouqdro14w/exec"
WIDTH, HEIGHT = 200, 200
HK_TZ = timezone(timedelta(hours=8))
MAX_PAGES = 3

BLACK  = (0, 0, 0)
WHITE  = (255, 255, 255)
YELLOW = (255, 255, 0)
RED    = (255, 0, 0)

COLOR_MAP = {BLACK: 0x0, WHITE: 0x1, YELLOW: 0x2, RED: 0x3}
WEEKDAYS = ["一", "二", "三", "四", "五", "六", "日"]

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
        cat = str(item.get("category") or item.get("calendar") or item.get("cal") or item.get("type") or "").lower()
        if cat and not any(k in cat for k in ("hkpl", "港超", "港隊", "hk")):
            continue

        dt = parse_datetime(item.get("start") or item.get("startTime") or item.get("date") or item.get("time"))
        if not dt or dt < cutoff:
            continue

        title = str(item.get("title") or item.get("summary") or item.get("name") or "").strip()
        if not title:
            continue

       is_hk_team = any(k in title for k in ("香港", "港隊", "Hong Kong"))
        tag = "香港隊" if is_hk_team else "港超聯"

        # 檢查有冇直播資訊，有就喺標題加上去（例如：港超聯 · 東網）
        if "東網" in title:
            tag += "·東網"
        elif "港台" in title or "RTHK" in title:
            tag += "·港台"

        # 清走開頭同結尾所有括號內容（例如 (東網直播)、(東網收費直播)）
        clean_title = re.sub(r"\s*[\[【(（][^\]】)）]*[\]】)）]\s*", " ", title).strip()
        location = str(item.get("location") or item.get("venue") or "").strip()

        upcoming.append({
            "dt": dt,
            "date_str": f"{dt.strftime('%m/%d')} ({WEEKDAYS[dt.weekday()]}) {dt.strftime('%H:%M')}",
            "title": clean_title,
            "tag": tag,
            "location": location,
            "is_hk_team": is_hk_team,
        })

    upcoming.sort(key=lambda x: x["dt"])
    return upcoming[:MAX_PAGES]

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

def draw_single_match(m, page_idx, total_pages):
    img = Image.new("RGB", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)

    font_header = load_font(16)
    font_date   = load_font(16)
    font_team   = load_font(24)
    font_vs     = load_font(14)
    font_small  = load_font(13)

    # 1. 頂部標題欄 (港隊用紅底白字，港超用黃底黑字)
    header_bg = RED if m["is_hk_team"] else YELLOW
    header_fg = WHITE if m["is_hk_team"] else BLACK
    draw.rectangle([(0, 0), (WIDTH, 32)], fill=header_bg)
    draw.text((10, 7), m["tag"], fill=header_fg, font=font_header)
    page_str = f"{page_idx}/{total_pages}"
    pw = draw.textlength(page_str, font=font_header)
    draw.text((WIDTH - pw - 10, 7), page_str, fill=header_fg, font=font_header)

    # 2. 日期時間
    draw_centered(draw, m["date_str"], 42, font_date, RED)
    draw.line([(16, 66), (WIDTH - 16, 66)], fill=BLACK, width=1)

    # 3. 拆開主客隊大字置中顯示
    parts = re.split(r"\s+(?:vs|VS|v\.s\.|對)\s+|(?:vs|VS|對)", m["title"], maxsplit=1)
    if len(parts) == 2:
        home, away = parts[0].strip(), parts[1].strip()
        draw_centered(draw, home, 76, font_team, BLACK)
        # 中間紅底 VS 徽章
        draw.rectangle([(82, 108), (118, 126)], fill=RED)
        draw_centered(draw, "VS", 109, font_vs, WHITE)
        draw_centered(draw, away, 132, font_team, BLACK)
    else:
        draw_centered(draw, m["title"], 100, load_font(20), BLACK)

    # 4. 底部場地或更新時間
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
        draw.rectangle([(0, 0), (WIDTH, 32)], fill=RED)
        draw.text((10, 7), "港隊／港超", fill=WHITE, font=load_font(16))
        draw_centered(draw, "近期暫無賽程", 90, load_font(20), BLACK)
        images.append(img)
    else:
        for i, m in enumerate(matches, 1):
            images.append(draw_single_match(m, i, len(matches)))

    # 合併所有頁面成一張 preview.png 方便喺 GitHub 預覽
    preview = Image.new("RGB", (WIDTH * len(images), HEIGHT), WHITE)
    all_bin = bytearray()
    for idx, im in enumerate(images):
        preview.paste(im, (idx * WIDTH, 0))
        all_bin.extend(convert_to_1in54g_bin(im))

    preview.save("preview.png")
    with open("schedule.bin", "wb") as f:
        f.write(all_bin)
    print(f"成功生成 {len(images)} 頁賽程 ({len(all_bin)} bytes)")

