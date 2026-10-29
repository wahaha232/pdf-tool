"""產生程式圖示 pdftool/assets/app.ico（16～256 px）與 app.png。

圖示：紅色圓角方塊上一張白色文件（右上角摺起），文件上有紅色的「PDF」字樣。
產生後的檔案納入版控，執行時不需要字型；修改設計後重新執行本腳本即可。
"""

import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "pdftool", "assets")
RED = (217, 48, 37, 255)
DARK_RED = (165, 30, 22, 255)
SIZE = 1024  # 先畫大圖再縮小，邊緣比較平滑


def draw():
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((40, 40, SIZE - 40, SIZE - 40), radius=200, fill=RED)
    # 文件本體與摺角
    left, top, right, bottom, fold = 250, 170, 774, 854, 170
    d.polygon([(left, top), (right - fold, top), (right, top + fold), (right, bottom), (left, bottom)],
              fill="white")
    d.polygon([(right - fold, top), (right - fold, top + fold), (right, top + fold)], fill=(255, 205, 200, 255))
    font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 210)
    text = "PDF"
    box = d.textbbox((0, 0), text, font=font)
    x = (left + right) / 2 - (box[2] - box[0]) / 2 - box[0]
    d.text((x, 470), text, font=font, fill=DARK_RED)
    for i, y in enumerate((730, 785)):
        d.rounded_rectangle((left + 70, y, right - 70 - i * 120, y + 26), radius=13, fill=(240, 160, 155, 255))
    return image


def main():
    os.makedirs(OUT, exist_ok=True)
    image = draw()
    image.resize((256, 256), Image.LANCZOS).save(os.path.join(OUT, "app.png"))
    image.save(os.path.join(OUT, "app.ico"), sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40),
                                                   (48, 48), (64, 64), (128, 128), (256, 256)])
    print(OUT)


if __name__ == "__main__":
    main()
