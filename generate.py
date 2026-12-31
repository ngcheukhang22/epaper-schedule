from PIL import Image, ImageDraw, ImageFont
from datetime import datetime, timezone, timedelta
import os

# 1. 屏幕解像度設定
WIDTH, HEIGHT = 200, 200

# Waveshare 1.54G 四色定義 (RGB)
BLACK  = (0, 0, 0)
WHITE  = (255, 255, 255)
YELLOW = (255, 255, 0)
RED    = (255, 0, 0)

# 對應 Waveshare 1.54G 嘅 2-bit 色碼
COLOR_MAP = {
    BLACK:  0x0,  # 00
    WHITE:  0x1,  # 01
    YELLOW: 0x2,  # 10
    RED:    0x3,  # 11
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

def get_matches():
    # 呢度係測試用賽程，跑通流程後可以改做自動讀取你嘅 Google 日曆 / API
    return [
        {"date": "01/03 15:00", "home": "傑志", "away": "理文", "tag": "港超"},
        {"date": "01/04 18:30", "home": "深水埗", "away": "公民", "tag": "女丙"},
        {"date": "01/05 20:00", "home": "花花", "away": "愉園", "tag": "五人"},
    ]

def draw_schedule():
    img = Image.new("RGB", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)

    font_title = load_font(18)
    font_text  = load_font(16)
    font_small = load_font(12)

    # 頂部紅色標題欄
    draw.rectangle([(0, 0), (WIDTH, 32)], fill=RED)
    draw.text((10, 6), "近期足球賽程", fill=WHITE, font=font_title)

    # 畫出賽程列表（最多顯示 3 場最清晰）
    matches = get_matches()
    y = 40
    for m in matches[:3]:
        # 黃色賽事標籤底色
        draw.rectangle([(8, y), (48, y + 18)], fill=YELLOW)
        draw.text((12, y + 2), m["tag"], fill=BLACK, font=font_small)

        # 日期時間
        draw.text((54, y + 2), m["date"], fill=BLACK, font=font_small)

        # 對賽球隊
        match_str = f"{m['home']} vs {m['away']}"
        draw.text((10, y + 22), match_str, fill=BLACK, font=font_text)

        # 分隔線
        y += 46
        draw.line([(8, y - 4), (WIDTH - 8, y - 4)], fill=BLACK, width=1)

    # 底部香港時間更新戳記（方便確認 ESP32 有冇自動更新）
    hk_time = datetime.now(timezone(timedelta(hours=8))).strftime("%m/%d %H:%M 更新")
    draw.text((10, HEIGHT - 18), hk_time, fill=RED, font=font_small)

    return img

def convert_to_1in54g_bin(img):
    """將 200x200 RGB 圖片轉成 Waveshare 1.54G 專用 2-bit bin 檔 (共 10,000 bytes)"""
    pixels = img.load()
    buffer = bytearray()

    for y in range(HEIGHT):
        for x in range(0, WIDTH, 4):
            byte_val = 0
            for i in range(4):
                r, g, b = pixels[x + i, y]
                # 判斷最接近嘅四色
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
