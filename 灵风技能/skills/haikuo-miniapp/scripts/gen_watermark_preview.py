from PIL import Image, ImageDraw, ImageFont, ImageFilter
import os
import sys

BRAND = 'TG-灵风'
FONT = 'C:/Windows/Fonts/msyh.ttc'
FONTB = 'C:/Windows/Fonts/msyhbd.ttc'


def font(size, bold=False):
    return ImageFont.truetype(FONTB if bold else FONT, size)


def vgrad(size, c1, c2):
    w, h = size
    img = Image.new('RGB', (1, h))
    px = img.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
    return img.resize((w, h))


def cover(title, c1, c2, mark):
    w, h = 300, 400
    im = vgrad((w, h), c1, c2).convert('RGBA')
    ov = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse((w * 0.40, -h * 0.20, w * 1.30, h * 0.62), fill=(255, 255, 255, 30))
    od.polygon([(0, h * 0.58), (w * 0.60, h * 0.16), (w, h * 0.66), (0, h)], fill=(0, 0, 0, 55))
    im = Image.alpha_composite(im, ov)
    shade = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for y in range(h):
        sd.line((0, y, w, y), fill=(0, 0, 0, int(100 * (y / h) ** 2)))
    im = Image.alpha_composite(im, shade)
    pd = ImageDraw.Draw(im)
    pd.text((w / 2, h * 0.40), title, font=font(34, True), fill=(255, 255, 255, 225), anchor='mm', stroke_width=1, stroke_fill=(0, 0, 0, 120))
    pd.text((w / 2, h * 0.54), '示例封面', font=font(17), fill=(255, 255, 255, 150), anchor='mm')
    bar_h = 52
    bar = vgrad((w, bar_h), (18, 126, 64), (8, 68, 36)).convert('RGBA')
    bd = ImageDraw.Draw(bar)
    bd.line((0, 0, w, 0), fill=(92, 226, 138, 255), width=2)
    bd.text((w / 2, bar_h / 2 + 1), mark, font=font(24, True), fill=(242, 255, 246, 255), anchor='mm')
    im.alpha_composite(bar, (0, h - bar_h))
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=14, fill=255)
    im.putalpha(mask)
    return im


def build(out):
    W, H = 1080, 1720
    cards = [
        ('示例片名一', (74, 104, 152), (20, 32, 62), BRAND + ' · 2026'),
        ('示例片名二', (168, 112, 88), (66, 34, 48), BRAND + ' · 12'),
        ('示例片名三', (72, 138, 116), (18, 58, 52), BRAND),
        ('示例片名四', (176, 132, 70), (84, 48, 28), BRAND + ' · 3'),
        ('示例片名五', (112, 96, 154), (36, 30, 72), BRAND + ' · 2026'),
        ('示例片名六', (154, 88, 96), (62, 26, 40), BRAND + ' · 8'),
        ('示例片名七', (88, 132, 156), (24, 56, 84), BRAND + ' · 2026'),
        ('示例片名八', (140, 148, 96), (52, 62, 32), BRAND),
        ('示例片名九', (128, 104, 140), (44, 34, 66), BRAND + ' · 2026'),
    ]
    bg = vgrad((W, H), (10, 14, 26), (20, 32, 58)).convert('RGBA')
    glow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-220, 480, 540, 1260), fill=(22, 92, 200, 60))
    gd.ellipse((560, -160, 1240, 520), fill=(30, 128, 226, 48))
    bg = Image.alpha_composite(bg, glow.filter(ImageFilter.GaussianBlur(150)))
    d = ImageDraw.Draw(bg)
    d.text((W / 2, 54), 'TG-灵风 封面水印 · 效果示意', font=font(32, True), fill=(240, 246, 255, 255), anchor='mm')
    d.text((W / 2, 96), '按 2026-11-05 23:19 示例图规格绘制 · 非真机截图 · 封面为中性占位图', font=font(17), fill=(160, 182, 212, 255), anchor='mm')
    navs = ['首页', '电影', '电视剧', '动漫', '综艺']
    nav_x = [150, 330, 540, 750, 930]
    for i, t in enumerate(navs):
        d.text((nav_x[i], 148), t, font=font(24, i == 0), fill=(255, 255, 255, 255) if i == 0 else (150, 166, 192, 255), anchor='mm')
    xs = [60, 390, 720]
    ys = [200, 660, 1120]
    shadow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    for i in range(len(cards)):
        x, y = xs[i % 3], ys[i // 3]
        sd.rounded_rectangle((x + 5, y + 10, x + 305, y + 410), radius=16, fill=(0, 0, 0, 110))
    bg = Image.alpha_composite(bg, shadow.filter(ImageFilter.GaussianBlur(14)))
    d = ImageDraw.Draw(bg)
    for i, (title, c1, c2, mark) in enumerate(cards):
        x, y = xs[i % 3], ys[i // 3]
        im = cover(title, c1, c2, mark)
        bg.paste(im, (x, y), im)
        d.text((x + 150, y + 430), title, font=font(22), fill=(236, 241, 250, 255), anchor='mm')
    note_y = H - 76
    d.line((60, note_y - 30, W - 60, note_y - 30), fill=(58, 78, 110, 255), width=1)
    d.text((W / 2, note_y), 'desc = ' + BRAND + ' · <原备注>   |   无备注时只写 ' + BRAND + '   |   单行 / 品牌在首 / 幂等', font=font(19), fill=(156, 180, 210, 255), anchor='mm')
    d.text((W / 2, note_y + 34), '绿色横条、水平居中、超长截断由壳主题渲染；小程序只提供 desc 文本，不改图片像素', font=font(17), fill=(112, 138, 168, 255), anchor='mm')
    bg.convert('RGB').save(out, 'PNG')
    print('saved', out, os.path.getsize(out))


if __name__ == '__main__':
    build(sys.argv[1])
