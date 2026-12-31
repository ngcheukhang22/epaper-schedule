import os
import re
import requests
from PIL import Image, ImageDraw, ImageFont
from datetime import datetime, timezone, timedelta

# 1. API 與屏幕設定
API_URL = "https://script.google.com/macros/s/AKfycbxG8pxVsDi0o8h2UAEhb6wH9Bj08CaZvH4sfA0cgzKAMCBH1IfSHYFI6fRqbouqdro14w/exec"
WIDTH, HEIGHT = 200, 200
HK_TZ = timezone(timedelta(hours=8))

# Waveshare 1.54G 四色定義
BLACK  = (0, 0, 0)
WHITE  = (255, 255, 255)
YELLOW = (255, 255, 0)
RED    = (255, 0, 0)

COLOR_MAP = {
    BLACK:  0x0,
    WHITE:  0x1,
    YELLOW: 0x2,
    RED:    0x3,
}

def load_font(size):
    font_paths = [
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "font.ttf"
    ]
    for path in font_paths:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()

def parse_datetime(dt_str):
    if not dt_str:
        return None
    s = str(dt_str).strip()
    try:
        # 處理標準 ISO 格式 (例如 2027-01-03T15:00:00.000Z 或 +08:00)
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=HK_TZ)
        return dt.astimezone(HK_TZ)
    except Exception:
        pass
    for fmt in ("%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:16], fmt).replace(tzinfo=HK_TZ)
        except Exception:
            continue
    return None

def get_hkpl_matches():
    try:
        resp = requests.get(API_URL, timeout=30)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"讀取 API 失敗: {e}")
        return []

    # 兼容唔同嘅 JSON 結構 (dict 分類或 list 陣列)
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
                # 若為其他 key 結構，嘗試合併
                for v in data.values():
                    if isinstance(v, list):
                        raw_list.extend(v)
    elif isinstance(data, list):
        raw_list = data

    print(f"API 總共回傳 {len(raw_list)} 筆資料")
    if raw_list:
        print("首筆資料樣本:", raw_list[0])

    now_hk = datetime.now(HK_TZ)
    cutoff = now_hk - timedelta(hours=2)  # 保留開波 2 小時內（進行中）嘅賽事
    upcoming = []

    for item in raw_list:
        if not isinstance(item, dict):
            continue

        # 篩選「港隊／港超」(如果資料有分類欄位)
        cat = str(item.get("category") or item.get("calendar") or item.get("cal") or item.get("type") or "").lower()
        if cat and not any(k in cat for k in ("hkpl", "港超", "港隊", "hk")):
            continue

        # 讀取時間
        dt_val = item.get("start") or item.get("startTime") or item.get("date") or item.get("time")
        dt = parse_datetime(dt_val)
        if not dt or dt < cutoff:
            continue

        # 讀取標題 / 對賽隊伍
        title = str(item.get("title") or item.get("summary") or item.get("name") or "").strip()
        if not title:
            continue

        # 決定黃色標籤文字 (港隊用紅底白字強調，其餘用黃底黑字)
        is_hk_team = any(k in title for k in ("香港", "港隊", "Hong Kong"))
        tag = "港隊" if is_hk_team else "港超"
        bracket = re.search(r"[\[【(（]([^\]】)）]{2,4})[\]】)）]", title)
        if bracket and not is_hk_team:
            tag = bracket.group(1)

        # 清理多餘括號前綴，等隊名顯示得更闊
        clean_title = re.sub(r"^[\[【(（][^\]】)）]+[\]】)）]\s*", "", title)

        upcoming.append({
            "dt": dt,
            "date_str": dt.strftime("%m/%d %H:%M"),
            "title": clean_title,
            "tag": tag[:3],
            "is_hk_team": is_hk_team,
        })

    upcoming.sort(key=lambda x: x["dt"])
    return upcoming[:3]

def fit_text(draw, text, font, max_width):
    """防止字數太長超出 200px 邊界"""
    if draw.textlength(text, font=font) <= max_width:
        return text
    while len(text) > 1 and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…"

def draw_schedule():
    img = Image.new("RGB", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)

    font_title = load_font(17)
    font_text  = load_font(15)
    font_small = load_font(12)

    # 頂部紅色標題欄
    draw.rectangle([(0, 0), (WIDTH, 30)], fill=RED)
    draw.text((10, 6), "港隊／港超 賽程", fill=WHITE, font=font_title)

    matches = get_hkpl_matches()
    if not matches:
        draw.text((20, 85), "近期暫無相關賽程", fill=BLACK, font=font_text)
    else:
        y = 38
        for m in matches:
            # 港隊賽事用紅底白字，港超用黃底黑字
            tag_bg = RED if m["is_hk_team"] else YELLOW
            tag_fg = WHITE if m["is_hk_team"] else BLACK
            draw.rectangle([(8, y), (48, y + 18)], fill=tag_bg)
            draw.text((12, y + 2), m["tag"], fill=tag_fg, font=font_small)

            # 日期時間
            draw.text((54, y + 2), m["date_str"], fill=BLACK, font=font_small)

            # 對賽球隊 (自動防超界)
            display_title = fit_text(draw, m["title"], font_text, WIDTH - 16)
            draw.text((8, y + 22), display_title, fill=BLACK, font=font_text)

            y += 46
            draw.line([(8, y - 4), (WIDTH - 8, y - 4)], fill=BLACK, width=1)

    # 底部香港時間更新戳記
    hk_time = datetime.now(HK_TZ).strftime("%m/%d %H:%M 更新")
    draw.text((8, HEIGHT - 18), hk_time, fill=RED, font=font_small)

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
    image = draw_schedule()
    image.save("preview.png")
    bin_data = convert_to_1in54g_bin(image)
    with open("schedule.bin", "wb") as f:
        f.write(bin_data)
    print(f"成功生成 preview.png 與 schedule.bin ({len(bin_data)} bytes)")

