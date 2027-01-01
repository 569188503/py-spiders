from PIL import Image, ImageDraw, ImageFont, ImageFilter
import os
import sys

FONT = 'C:/Windows/Fonts/msyh.ttc'
FONTB = 'C:/Windows/Fonts/msyhbd.ttc'
INK = (26, 34, 51)
SUB = (102, 116, 140)
LINE = (216, 224, 236)
CARD = (255, 255, 255)
BG = (238, 242, 247)
RED = (211, 57, 57)
REDBG = (255, 231, 230)
GREEN = (30, 138, 80)
GREENBG = (227, 245, 233)
GRID = (242, 244, 248)
GRIDINK = (86, 98, 118)


def font(size, bold=False):
    return ImageFont.truetype(FONTB if bold else FONT, size)


def rr(d, box, radius, fill, outline=None, width=1):
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def pill(d, cx, cy, w, h, label, fill, ink, bold=False, outline=None, fsize=16):
    rr(d, (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), h / 2, fill, outline, 1)
    d.text((cx, cy), label, font=font(fsize, bold), fill=ink, anchor='mm')


def vgrad(size, c1, c2):
    w, h = size
    im = Image.new('RGB', (1, h))
    px = im.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
    return im.resize((w, h))


def episode_strip(d, x, y, labels, accent, mark_at=None):
    d.text((x, y - 42), '播放器选集条', font=font(15, True), fill=SUB, anchor='lm')
    w, h, gap = 84, 42, 8
    for i, t in enumerate(labels):
        cx = x + w / 2 + i * (w + gap)
        pill(d, cx, y, w, h, t, GRID, GRIDINK, outline=accent if t.startswith('第01') else LINE, fsize=15)
    if mark_at is not None:
        mx = x + mark_at * (w + gap)
        d.line((mx, y - 26, mx, y + 30), fill=RED, width=2)
        d.polygon([(mx - 6, y - 26), (mx + 6, y - 26), (mx, y - 18)], fill=RED)


def line_block(d, x, y, width, name, eps, expanded, hint=''):
    cy = y + 18
    d.text((x + width / 2, cy), name, font=font(18, True), fill=INK, anchor='mm')
    d.line((x + 40, cy + 20, x + width - 40, cy + 20), fill=GREEN if expanded else LINE, width=2 if expanded else 1)
    if not expanded:
        d.text((x + width / 2, cy + 42), hint or '无集数', font=font(14), fill=SUB, anchor='mm')
        return cy + 62
    cw, ch, gx, gy = (width - 24) / 3 - 8, 34, 8, 8
    for i in range(len(eps)):
        r, c = i // 3, i % 3
        bx = x + 12 + c * (cw + gx)
        by = cy + 46 + r * (ch + gy)
        rr(d, (bx, by, bx + cw, by + ch), 8, GREENBG, GREEN, 1)
        d.text((bx + cw / 2, by + ch / 2), eps[i], font=font(14), fill=GREEN, anchor='mm')
    return cy + 46 + ((len(eps) + 2) // 3) * (ch + gy) + 12


def panel(im, d, x, y, w, h, before):
    shadow = Image.new('RGBA', (w + 24, h + 24), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((10, 12, w + 10, h + 12), radius=22, fill=(20, 34, 60, 34))
    im.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(12)), (x - 10, y - 12))
    rr(d, (x, y, x + w, y + h), 22, CARD, LINE, 1)
    tag = '修复前' if before else '修复后'
    pill(d, x + 66, y + 30, 96, 32, tag, REDBG if before else GREENBG, RED if before else GREEN, True, fsize=17)
    d.text((x + w / 2 + 34, y + 30), '只展开一条线路' if before else '全部线路集数展开', font=font(19, True), fill=INK, anchor='mm')
    vx1, vy1, vx2, vy2 = x + 20, y + 62, x + w - 20, y + 188
    im.paste(vgrad((vx2 - vx1, vy2 - vy1), (18, 30, 52), (46, 66, 98)), (vx1, vy1))
    d.text((vx1 + 16, vy1 + 22), '当前播放：方糖之声 - 第01集', font=font(16, True), fill=(235, 241, 250), anchor='lm')
    d.text((x + w / 2, vy2 - 30), '我们就捧他进LKS董事局', font=font(17), fill=(220, 230, 245), anchor='mm')
    labels = ['第01集', '第02集', '第03集', '…', '第19集'] if before else ['第18集', '第19集', '第01集', '第02集', '第03…']
    episode_strip(d, x + 18, y + 254, labels, GREEN if before else RED, None if before else 2)
    if before:
        d.text((x + w / 2, y + 300), '播放器不串线，但详情页其余线路没有集数', font=font(14), fill=SUB, anchor='mm')
    else:
        d.text((x + w / 2, y + 300), '详情页 4 条线路集数全部可见；播放器会串线（已知取舍）', font=font(13), fill=(150, 92, 92), anchor='mm')
    d.line((x + 20, y + 330, x + w - 20, y + 330), fill=LINE, width=1)
    d.text((x + 20, y + 350), '详情页 · 线路：共4条', font=font(15, True), fill=SUB, anchor='lm')
    six = ['第01集', '第02集', '第03集', '第04集', '第05集', '第06集']
    three = ['第01集', '第02集', '第03集']
    yy = y + 374
    if before:
        yy = line_block(d, x + 16, yy, w - 32, '蓝光专线4 · 当前线路', six, True)
        yy = line_block(d, x + 16, yy + 10, w - 32, '蓝光专线3', [], False, '点击切换线路')
        yy = line_block(d, x + 16, yy + 10, w - 32, '蓝光专线1', [], False, '点击切换线路')
        yy = line_block(d, x + 16, yy + 10, w - 32, '蓝光专线2', [], False, '点击切换线路')
        d.text((x + w / 2, y + h - 56), '只有 1 条线路有集数', font=font(16, True), fill=RED, anchor='mm')
        d.text((x + w / 2, y + h - 30), '其余 3 条线路只剩居中空标题', font=font(14), fill=SUB, anchor='mm')
    else:
        yy = line_block(d, x + 16, yy, w - 32, '蓝光专线4', six, True)
        yy = line_block(d, x + 16, yy + 10, w - 32, '蓝光专线3', six, True)
        yy = line_block(d, x + 16, yy + 10, w - 32, '蓝光专线1', three, True)
        yy = line_block(d, x + 16, yy + 10, w - 32, '蓝光专线2', three, True)
        d.text((x + w / 2, y + h - 56), '4 条线路集数全部展开', font=font(16, True), fill=GREEN, anchor='mm')
        d.text((x + w / 2, y + h - 30), '已知取舍：播放器列表按页面顺序跨线路串集', font=font(13), fill=SUB, anchor='mm')


def build(out):
    W, H = 1080, 1780
    im = Image.new('RGB', (W, H), BG).convert('RGBA')
    d = ImageDraw.Draw(im)
    d.text((W / 2, 44), '线路集数全部展开 · 修复效果示意', font=font(34, True), fill=INK, anchor='mm')
    d.text((W / 2, 90), '按 2026-11-06 09:04 真机截图绘制 · 非真机截图 · 手机界面为中性示意', font=font(17), fill=SUB, anchor='mm')
    d.text((W / 2, 122), '依据：截图「线路：共4条」下仅「蓝光专线4」有 6 集，其余 3 条只剩居中空标题', font=font(15), fill=(120, 132, 152), anchor='mm')
    panel(im, d, 36, 158, 492, 1160, True)
    panel(im, d, 552, 158, 492, 1160, False)
    ry1, ry2 = 1344, 1740
    rr(d, (36, ry1, W - 36, ry2), 20, CARD, LINE, 1)
    d.text((66, ry1 + 36), '改动要点', font=font(22, True), fill=INK, anchor='lm')
    notes = [
        '1  引擎 gz：cloudSets 全量收录 → lines: lines，播放线路一条不丢（铁律 5 不变）',
        '2  UI uir：删除 cur / sd_line 读取与 if (li2 !== cur) continue，遍历全部 lines[] 展开每条线路全部 episodes',
        '3  线路名称行仍全部居中 text_center_1，纯文本零 url；不再挂切换 lazyRule，无选中态',
        '4  不新增 scroll_button 按钮行、不新增第 4 个 pages 子页、不改 28 键框架；单集居中 / 多集网格不变'
    ]
    for i, t in enumerate(notes):
        d.text((66, ry1 + 84 + i * 48), t, font=font(17), fill=(48, 60, 82), anchor='lm')
    d.line((66, ry2 - 74, W - 66, ry2 - 74), fill=LINE, width=1)
    d.text((66, ry2 - 48), '裁决：08:12 单线路展开让其余 3 条线路看不到集数，09:04 用户要求全部展开，旧结论作废、不得回退。', font=font(15), fill=SUB, anchor='lm')
    d.text((66, ry2 - 24), '已知取舍：壳把全部带可播放 url 的选集项串成一个播放列表，全展开时播放器会跨线路串集；两全须先取得壳分组字段依据。', font=font(15), fill=(150, 92, 92), anchor='lm')
    im.convert('RGB').save(out, 'PNG')
    print('saved', out, os.path.getsize(out))


if __name__ == '__main__':
    build(sys.argv[1])
