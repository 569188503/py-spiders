from PIL import Image, ImageDraw, ImageFont, ImageFilter
import os

W, H = 1280, 1200
FONT = "C:/Windows/Fonts/msyh.ttc"
FONTB = "C:/Windows/Fonts/msyhbd.ttc"
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "filter_groups_preview.png"))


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


def chip(d, x, y, text, active=False, height=44, size=20):
    f = font(size, active)
    tw = d.textlength(text, font=f)
    w = int(tw) + 44
    if active:
        d.rounded_rectangle((x, y, x + w, y + height), radius=height // 2,
                            fill=(38, 132, 88, 255), outline=(100, 226, 154, 255), width=1)
        fill = (240, 255, 246, 255)
    else:
        d.rounded_rectangle((x, y, x + w, y + height), radius=height // 2,
                            fill=(30, 46, 78, 235), outline=(58, 84, 124, 235), width=1)
        fill = (206, 222, 244, 255)
    d.text((x + w / 2, y + height / 2 + 1), text, font=f, fill=fill, anchor="mm")
    return x + w + 14


GROUPS = [
    ("栏目", "cat", ["全部", "国产剧", "香港剧", "台湾剧"]),
    ("类型", "type", ["全部", "喜剧", "犯罪", "动作"]),
    ("地区", "area", ["全部", "内地", "韩国", "日本"]),
    ("时间", "year", ["全部", "2026", "2025", "2024", "2023"]),
]

bg = vgrad((W, H), (8, 12, 26), (16, 30, 60)).convert("RGBA")
glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
gd = ImageDraw.Draw(glow)
gd.ellipse((-220, -260, 560, 520), fill=(30, 110, 220, 58))
gd.ellipse((820, 460, 1500, 1150), fill=(24, 150, 180, 42))
bg = Image.alpha_composite(bg, glow.filter(ImageFilter.GaussianBlur(150)))
d = ImageDraw.Draw(bg)

d.text((60, 46), "筛选器分组样式 · 目标效果", font=font(33, True),
       fill=(240, 247, 255, 255))
d.text((60, 92), "一级分类只进导航；子分类与其他维度各自独立进筛选器，一组一行",
       font=font(18), fill=(150, 178, 212, 255))
d.rounded_rectangle((W - 232, 34, W - 50, 68), radius=17, fill=(30, 46, 78, 235))
d.text((W - 141, 51), "效果示意 · 非截图", font=font(16),
       fill=(176, 196, 226, 255), anchor="mm")

d.text((60, 138), "① 一级分类 → 顶部导航（homeContent()[\"class\"]）",
       font=font(17, True), fill=(126, 196, 236, 255))
nx = 60
for name in ["电影", "剧集", "综艺", "动漫", "纪录片"]:
    nx = chip(d, nx, 166, name, active=(name == "剧集"), height=42, size=19)
d.text((W - 60, 187), "绿色 = 当前选中 / 每组首项「全部」", font=font(16),
       fill=(150, 178, 212, 255), anchor="rm")
d.line((60, 226, W - 60, 226), fill=(56, 80, 116, 255), width=1)

d.rounded_rectangle((50, 244, W - 50, 640), radius=18,
                    fill=(18, 28, 50, 205), outline=(52, 76, 116, 255), width=1)
d.text((72, 268), "② 子分类 + 其他维度 → filters[type_id]（各自独立，一组一行）",
       font=font(19, True), fill=(236, 244, 255, 255))
d.text((W - 72, 272), "组名 / key / 选项全取官网面板 · 空组不渲染", font=font(16),
       fill=(126, 158, 200, 255), anchor="rm")

for i, (name, key, opts) in enumerate(GROUPS):
    ry = 316 + i * 82
    d.text((76, ry + 12), name, font=font(24, True), fill=(224, 236, 252, 255))
    d.text((76, ry + 44), "key=" + key, font=font(14), fill=(104, 138, 178, 255))
    d.line((196, ry - 2, 196, ry + 58), fill=(52, 76, 116, 255), width=1)
    cx = 222
    for j, opt in enumerate(opts):
        cx = chip(d, cx, ry + 4, opt, active=(j == 0))
    if i < len(GROUPS) - 1:
        d.line((72, ry + 70, W - 72, ry + 70), fill=(40, 60, 94, 255), width=1)

d.rounded_rectangle((50, 660, W - 50, 792), radius=18,
                    fill=(58, 26, 34, 215), outline=(150, 66, 74, 255), width=1)
d.ellipse((72, 682, 108, 718), fill=(198, 72, 78, 255))
d.line((84, 694, 96, 706), fill=(255, 235, 235, 255), width=3)
d.line((96, 694, 84, 706), fill=(255, 235, 235, 255), width=3)
d.text((124, 700), "旧样式 · 已废弃", font=font(21, True), fill=(246, 172, 172, 255), anchor="lm")
d.text((W - 74, 700), "全部维度压进单个「分类」组，年份与类型 / 地区混排",
       font=font(16), fill=(208, 138, 142, 255), anchor="rm")
old_line = "分类：  全部   按类型:喜剧   按类型:犯罪   按地区:内地   按地区:韩国   2026   2025   2024   2023 …"
f_old = font(19)
d.text((76, 746), old_line, font=f_old, fill=(238, 186, 186, 255))
d.line((76, 746 + 11, 76 + d.textlength(old_line, font=f_old), 746 + 11),
       fill=(220, 96, 100, 170), width=1)

d.text((60, 818), "③ 对应的输出结构", font=font(17, True), fill=(126, 196, 236, 255))
code = [
    "filters[\"tv\"] = [ {\"key\":\"cat\", \"name\":\"栏目\", \"value\":[{\"n\":\"全部\",\"v\":\"\"}, {\"n\":\"国产剧\",\"v\":\"guochan\"}, ...]},",
    "                    {\"key\":\"type\", \"name\":\"类型\", \"value\":[...]},  {\"key\":\"area\", \"name\":\"地区\", \"value\":[...]},",
    "                    {\"key\":\"year\", \"name\":\"时间\", \"value\":[{\"n\":\"2026\",\"v\":\"2026\"}, ...]} ]",
]
for i, line in enumerate(code):
    d.text((60, 848 + i * 27), line, font=font(15), fill=(152, 190, 222, 255))

d.text((60, 990), "④ 子分类与其他筛选组随所属一级分类变化 —— 不套固定模板",
       font=font(17, True), fill=(126, 196, 236, 255))
cards = [
    ("剧集", "4 组", "栏目 / 类型 / 地区 / 时间", "壳内渲染 4 行", (30, 46, 78, 235), (58, 84, 124, 255)),
    ("电影", "2 组", "类型 / 地区", "壳内渲染 2 行", (30, 46, 78, 235), (58, 84, 124, 255)),
    ("动漫", "0 组", "官网该分类无筛选维度", "不渲染任何筛选行", (24, 68, 52, 235), (92, 190, 130, 255)),
]
for i, (title, count, groups, render, card_bg, card_line) in enumerate(cards):
    x = 60 + i * 400
    d.rounded_rectangle((x, 1020, x + 372, 1112), radius=14,
                        fill=card_bg, outline=card_line, width=1)
    d.text((x + 20, 1046), title, font=font(20, True), fill=(236, 244, 255, 255), anchor="lm")
    d.text((x + 352, 1046), count, font=font(18, True), fill=(126, 226, 170, 255), anchor="rm")
    d.text((x + 20, 1074), groups, font=font(15), fill=(160, 186, 218, 255), anchor="lm")
    d.text((x + 20, 1096), render, font=font(15), fill=(126, 196, 236, 255), anchor="lm")
d.text((60, 1132), "某维度官网无选项 → 不生成该组；绝不输出 value 只有「全部」的空组（截图里前 3 个孤零零的「全部」行即违反此规则）",
       font=font(15), fill=(232, 158, 158, 255))

d.line((60, 1154, W - 60, 1154), fill=(56, 80, 116, 255), width=1)
d.text((W / 2, 1176), "每组首项固定「全部」+ 空值；选项名禁止带维度前缀；各组建独立 list；class 只含一级分类，子分类只进筛选器",
       font=font(15), fill=(126, 152, 190, 255), anchor="mm")

bg.convert("RGB").save(OUT, "PNG")
print("saved", OUT, os.path.getsize(OUT))
