from PIL import Image, ImageDraw, ImageFont, ImageFilter
import base64
import os

_BRAND_B64 = "VEct54G16aOO"
BRAND = base64.b64decode(_BRAND_B64).decode("utf-8")

W, H = 900, 1480
FONT = "C:/Windows/Fonts/msyh.ttc"
FONTB = "C:/Windows/Fonts/msyhbd.ttc"
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "brand_watermark_preview.png"))


def font(size, bold=False):
    return ImageFont.truetype(FONTB if bold else FONT, size)


def vgrad(size, c1, c2):
    w, h = size
    img = Image.new("RGB", (1, h))
    px = img.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
    return img.resize((w, h))


def mark_text(im, mark):
    w, h = im.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    f = font(27, True)
    cy = h - 30
    ld.text((w / 2 + 2, cy + 2), mark, font=f, fill=(0, 0, 0, 170), anchor="mm")
    ld.text((w / 2, cy), mark, font=f, fill=(255, 255, 255, 245),
            anchor="mm", stroke_width=1, stroke_fill=(0, 0, 0, 150))
    return Image.alpha_composite(im, layer)


def cover(title, c1, c2, mark):
    w, h = 250, 334
    im = vgrad((w, h), c1, c2).convert("RGBA")
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse((w * 0.42, -h * 0.22, w * 1.28, h * 0.58), fill=(255, 255, 255, 30))
    od.polygon([(0, h * 0.56), (w * 0.62, h * 0.18), (w, h * 0.64), (0, h)], fill=(0, 0, 0, 58))
    od.ellipse((-w * 0.32, h * 0.60, w * 0.52, h * 1.22), fill=(255, 255, 255, 20))
    im = Image.alpha_composite(im, ov)

    shade = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for y in range(h):
        sd.line((0, y, w, y), fill=(0, 0, 0, int(112 * (y / h) ** 2)))
    im = Image.alpha_composite(im, shade)

    pd = ImageDraw.Draw(im)
    poster = title
    pd.text((w / 2, h * 0.38), poster, font=font(30 if len(title) > 4 else 40, True),
            fill=(255, 255, 255, 225), anchor="mm", stroke_width=1, stroke_fill=(0, 0, 0, 130))
    pd.text((w / 2, h * 0.52), "2026", font=font(16), fill=(255, 255, 255, 150), anchor="mm")

    im = mark_text(im, mark)

    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=14, fill=255)
    im.putalpha(mask)
    return im


cards = [
    ("尚公主", (196, 140, 120), (88, 42, 60), BRAND + " · 3"),
    ("走马上任", (240, 152, 42), (120, 30, 30), BRAND + " · 4"),
    ("伟大的长征", (44, 54, 86), (12, 18, 36), BRAND + " · …"),
    ("爱·回家之三", (250, 190, 80), (58, 120, 170), BRAND + " · …"),
    ("璀璨之城粤语", (92, 98, 112), (20, 24, 34), BRAND + " · …"),
    ("璀璨之城国语", (102, 108, 122), (22, 26, 36), BRAND + " · …"),
    ("玉簟秋", (230, 140, 40), (90, 35, 20), BRAND),
    ("嫁金钗", (150, 110, 60), (40, 30, 25), BRAND + " · …"),
    ("小城良方", (120, 176, 202), (40, 80, 120), BRAND + " · 12"),
]

bg = vgrad((W, H), (7, 10, 22), (16, 28, 58)).convert("RGBA")
glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
gd = ImageDraw.Draw(glow)
gd.ellipse((-220, 460, 520, 1220), fill=(22, 92, 200, 70))
gd.ellipse((580, -140, 1220, 520), fill=(30, 128, 226, 52))
gd.ellipse((240, 980, 900, 1620), fill=(18, 70, 180, 48))
bg = Image.alpha_composite(bg, glow.filter(ImageFilter.GaussianBlur(150)))

d = ImageDraw.Draw(bg)
navs = ["推荐", "电影", "剧集", "综艺", "动漫"]
nav_x = [130, 280, 450, 620, 770]
for i, t in enumerate(navs):
    d.text((nav_x[i], 62), t, font=font(30, i == 0),
           fill=(255, 255, 255, 255) if i == 0 else (150, 166, 192, 255), anchor="mm")
d.rounded_rectangle((nav_x[0] - 26, 96, nav_x[0] + 26, 100), radius=2, fill=(92, 226, 138, 255))
d.rounded_rectangle((W - 226, 10, W - 30, 38), radius=13, fill=(30, 46, 78, 225))
d.text((W - 128, 24), "效果示意 · 非截图", font=font(14),
       fill=(176, 196, 226, 255), anchor="mm")

xs = [53, 325, 597]
ys = [150, 556, 962]
shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
sd = ImageDraw.Draw(shadow)
for i, (title, c1, c2, mark) in enumerate(cards):
    x, y = xs[i % 3], ys[i // 3]
    sd.rounded_rectangle((x + 5, y + 10, x + 255, y + 344), radius=16, fill=(0, 0, 0, 115))
bg = Image.alpha_composite(bg, shadow.filter(ImageFilter.GaussianBlur(14)))
d = ImageDraw.Draw(bg)

for i, (title, c1, c2, mark) in enumerate(cards):
    x, y = xs[i % 3], ys[i // 3]
    im = cover(title, c1, c2, mark)
    bg.paste(im, (x, y), im)
    shown = title[:6] + "…" if len(title) > 6 else title
    d.text((x + 125, y + 334 + 28), shown, font=font(22),
           fill=(236, 241, 250, 255), anchor="mm")

note_y = H - 84
d.line((60, note_y - 26, W - 60, note_y - 26), fill=(58, 78, 110, 255), width=1)
d.text((W / 2, note_y), "vod_remarks = " + BRAND + " · <原备注>   |   单行 / 无前后空白 / 品牌在首",
       font=font(18), fill=(156, 180, 210, 255), anchor="mm")
d.text((W / 2, note_y + 32), "白字叠在封面图片内部底部、水平居中、无背景条与独立图标；位置由壳主题渲染，爬虫只提供文本",
       font=font(16), fill=(112, 138, 168, 255), anchor="mm")

bg.convert("RGB").save(OUT, "PNG")
print("saved", OUT, os.path.getsize(OUT))
