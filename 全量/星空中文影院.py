#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
星空中文影院 (ffv1.com) TVBox py源 v20261224
来源: 插件JS 星空中文影院.js (idj-ffv1) 照其协议移植:
HOST https://www.ffv1.com, 分类 tv电视剧/movie电影/variety综艺/cartoon动漫,
列表 /type/{tid}/{pg}/ (子分类 /type/{tid}/{sub}/{pg}/),
卡片 li>a[href=/detail/{id}/][title]+img[data-original]+p备注,
详情 /detail/{id}/ (h2/状态/年份/地区/类型/主演/简介,
div.tabs 线路名 + div.row 选集 /play/{id}-{线}-{集}/),
搜索 /search/?wd= (单页, 无翻页), 播放页抠流:
player_aaaa/player_data JSON url、var now、Artplayer url:'...'、
"url":"..."、iframe 查询参 url/u/play/src 的 base64、全文 m3u8/mp4。
2026-12-24 VM实测: ffv1.com 301 跳 www.882nnn.com (路径保留,
故 ffv1 在前自动跟随轮换, 记住最终域名直连), 首页/四分类/子分类/
搜索/详情全通 (36条/页, tv950页/movie1891页等); 播放四线
(高清/ikun/非凡/量子) 均抠到 m3u8, 其中 ikun(bfikuncdn, 须带
Referer) 与非凡(ffzy) 沙箱验到真 #EXTM3U 主列表 (1920宽),
高清(yzzyvip) 沙箱403、量子(lzcdn) 404, 疑 CDN 拦境外/代理IP,
手机移动数据待验, 四线全保留供切换。
网盘: JS 直接丢弃 pan 链; 本源单独成线「星空专线·网盘(外部打开)」,
链接同时写进简介, 播放器内不保证能播, 需外部网盘App打开/转存,
不冒充直连。直连线名 星空专线·{站内线路名}。
约束: init零网络/构造预初始化/不调init不崩, home静态分类+list,
13秒总时限, header dict, 封面直链不内嵌, 未成年词过滤, 空结果诊断卡。
移动关VPN直连待手机验。
"""
import sys, re, json, ssl, gzip, time, html, base64
from urllib.parse import quote, unquote, urlparse, urljoin
import urllib.request, urllib.error
sys.path.append('..')
try:
    from base.spider import Spider as _Base
except Exception:
    class _Base: pass

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36')
BASES = ['https://www.ffv1.com', 'https://www.882nnn.com']
CATS = [
    ('tv', '电视剧'), ('tv/guochan', '电视剧·国产'), ('tv/taiwan', '电视剧·台湾'),
    ('tv/oumei', '电视剧·欧美'), ('tv/hanguo', '电视剧·韩国'),
    ('tv/riben', '电视剧·日本'), ('tv/taiguo', '电视剧·泰国'),
    ('tv/haiwai', '电视剧·海外'),
    ('movie', '电影'), ('movie/dongzuo', '电影·动作'), ('movie/xiju', '电影·喜剧'),
    ('movie/kehuan', '电影·科幻'), ('movie/kongbu', '电影·恐怖'),
    ('movie/aiqing', '电影·爱情'), ('movie/juqing', '电影·剧情'),
    ('movie/zhanzheng', '电影·战争'), ('movie/jilu', '电影·记录片'),
    ('movie/fanzui', '电影·犯罪'), ('movie/maoxian', '电影·冒险'),
    ('movie/xuanyi', '电影·悬疑'),
    ('variety', '综艺'), ('variety/dalu', '综艺·大陆'),
    ('variety/gangtai', '综艺·港台'), ('variety/rihan', '综艺·日韩'),
    ('variety/oumei', '综艺·欧美'),
    ('cartoon', '动漫'), ('cartoon/guochan', '动漫·国产'),
    ('cartoon/riben', '动漫·日本'), ('cartoon/oumei', '动漫·欧美'),
    ('cartoon/dianying', '动漫·电影'),
]
PAN_HOSTS = ('pan.quark.cn', 'pan.baidu.com', 'pan.xunlei.com',
             'aliyundrive.com', 'alipan.com', '115.com', 'cloud.189.cn',
             'pan.189.cn', 'drive.uc.cn', 'caiyun.139.com', 'pan.wo.cn')
BAN = ['萝莉', '未成年', '学生', '校园', '校服', 'jk', '少女', 'loli', 'underage']
SIZE = 36


def _clean(t):
    t = html.unescape(str(t or ''))
    t = re.sub(r'<[^>]+>', '', t)
    return re.sub(r'\s+', ' ', t).strip()


class Spider(_Base):
    def __init__(self):
        self._base = ''; self._err = ''
    def getName(self): return '星空中文影院'
    def init(self, extend=''):
        self._base = getattr(self, '_base', ''); self._err = ''
        try:
            if extend:
                e = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(e, dict) and e.get('host'):
                    self._base = str(e['host']).rstrip('/')
        except Exception:
            pass
        return {}
    def destroy(self): return {}
    # ---- net (13s 总时限, ffv1 跳转自动发现当前域名) ----
    def _fetch(self, path, deadline, referer=''):
        bases = []
        for b in ([self._base] if self._base else []) + BASES:
            if b and b not in bases:
                bases.append(b)
        last = None
        for base in bases:
            left = deadline - time.time()
            if left <= 0.5:
                break
            url = path if path.startswith('http') else base + path
            hdr = {'User-Agent': UA, 'Referer': referer or (base + '/'),
                   'Accept': 'text/html,application/xhtml+xml,*/*',
                   'Accept-Language': 'zh-CN,zh;q=0.9'}
            for ctx in (None, 'unverified'):
                try:
                    req = urllib.request.Request(url, headers=hdr)
                    kw = {'timeout': min(6, left)}
                    if ctx:
                        c = ssl.create_default_context()
                        c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
                        kw['context'] = c
                    with urllib.request.urlopen(req, **kw) as r:
                        raw = r.read()
                        if r.headers.get('Content-Encoding') == 'gzip':
                            try: raw = gzip.decompress(raw)
                            except Exception: pass
                        final = r.geturl()
                    text = raw.decode('utf-8', 'ignore')
                    if len(text) < 500:
                        last = '页面过短(%d字)' % len(text); break
                    m = re.match(r'(https?://[^/]+)', final)
                    if m:
                        self._base = m.group(1)
                    return text, final
                except urllib.error.HTTPError as e:
                    last = 'HTTP %s' % e.code; break
                except Exception as e:
                    last = e
                    # 仅证书校验失败才换 unverified 重试, 其它错误换域名
                    if ctx is None and 'CERTIFICATE' in str(e).upper():
                        continue
                    break
            if path.startswith('http'):
                break
        raise RuntimeError('星空中文影院线路暂不可用: %s' % last)
    # ---- helpers ----
    def _banned(self, s):
        s = (s or '').lower()
        return any(b in s for b in BAN)
    def _abs(self, u):
        u = html.unescape(str(u or '')).strip()
        if not u or u.startswith('data:'):
            return ''
        if u.startswith('//'):
            return 'https:' + u
        if u.startswith('/'):
            return (self._base or BASES[0]) + u
        return u
    def _diag(self, msg):
        return [{'vod_id': 'diag', 'vod_name': '⚠ ' + msg, 'vod_pic': '',
                 'vod_remarks': '诊断', 'vod_content': msg}]
    def _cards(self, text):
        items, seen = [], set()
        pat = re.compile(
            r'<a href="/detail/(\d+)/" title="([^"]+)"[^>]*>\s*'
            r'<img[^>]+data-original="([^"]+)"[^>]*>([\s\S]{0,400}?)<p>([^<]*)</p>')
        for m in pat.finditer(text or ''):
            vid, title, pic, remark = m.group(1), _clean(m.group(2)), \
                self._abs(m.group(3)), _clean(m.group(5))
            if vid in seen or not title or self._banned(title):
                continue
            if 'load.gif' in pic or 'placeholder' in pic:
                pic = ''
            seen.add(vid)
            items.append({'vod_id': vid, 'vod_name': title, 'vod_pic': pic,
                          'vod_remarks': remark, 'vod_content': ''})
        if not items:  # JS 原版 li 抠法兜底
            for block in re.findall(r'<li[^>]*>([\s\S]*?)</li>', text or ''):
                m = re.search(r'href="/detail/(\d+)/"', block)
                tm = re.search(r'title="([^"]+)"', block)
                if not m or not tm or m.group(1) in seen:
                    continue
                pm = re.search(r'data-original="([^"]+)"', block) or \
                    re.search(r'<img[^>]+src="([^"]+)"', block)
                rm = re.search(r'<p>([^<]+)</p>', block)
                title = _clean(tm.group(1))
                pic = self._abs(pm.group(1)) if pm else ''
                if 'load.gif' in pic or 'placeholder' in pic:
                    pic = ''
                if not title or self._banned(title):
                    continue
                seen.add(m.group(1))
                items.append({'vod_id': m.group(1), 'vod_name': title,
                              'vod_pic': pic,
                              'vod_remarks': _clean(rm.group(1)) if rm else '',
                              'vod_content': ''})
        return items
    def _pagecount(self, text, tid, pg, n):
        mx = pg
        for m in re.finditer(r'/type/%s/(\d+)/' % re.escape(tid), text or ''):
            mx = max(mx, int(m.group(1)))
        if mx == pg and n >= SIZE:
            mx = pg + 1
        return mx
    def _list(self, path, tid='tv', pg=1):
        try:
            text, _ = self._fetch(path, time.time() + 13)
        except Exception as e:
            self._err = str(e)
            return self._diag(str(e)), 1
        items = self._cards(text)
        if not items:
            return self._diag('星空中文影院本页无内容'), 1
        return items, self._pagecount(text, tid, pg, len(items))
    # ---- TVBox ----
    def homeContent(self, filter=False):
        classes = [{'type_id': k, 'type_name': n} for k, n in CATS]
        lst, _ = self._list('/', 'tv', 1)
        return {'class': classes, 'list': lst[:SIZE]}
    def homeVideoContent(self):
        lst, _ = self._list('/', 'tv', 1)
        return {'list': lst[:SIZE]}
    def categoryContent(self, tid, pg, filter, extend):
        pg = max(1, int(pg or 1))
        tid = str(tid or 'tv').strip('/')
        if not re.match(r'^[a-z]+(/[a-z]+)?$', tid):
            tid = 'tv'
        lst, pages = self._list('/type/%s/%d/' % (tid, pg), tid, pg)
        return {'list': lst, 'page': pg, 'pagecount': max(pages, pg),
                'limit': SIZE, 'total': max(pages, pg) * SIZE}
    def searchContent(self, key, quick, pg='1'):
        pg = max(1, int(pg or 1))
        if pg > 1 or self._banned(key):  # 站内搜索单页
            return {'list': [], 'page': pg, 'pagecount': 1,
                    'limit': SIZE, 'total': 0}
        lst, _ = self._list('/search/?wd=' + quote(str(key or '')), 'tv', 1)
        if lst and lst[0]['vod_id'] == 'diag':
            lst = []
        return {'list': lst, 'page': 1, 'pagecount': 1,
                'limit': SIZE, 'total': len(lst)}
    def _ep_name(self, name, idx):
        n = _clean(name).replace('$', '').replace('#', '')
        m = re.match(r'^第\s*0*(\d+)\s*集$', n) or re.match(r'^0*(\d+)$', n)
        if m:
            return '第%d集' % int(m.group(1))
        return n or ('第%d集' % idx)
    def _is_pan(self, url):
        host = (urlparse(url).hostname or '').lower()
        return any(host == h or host.endswith('.' + h) for h in PAN_HOSTS)
    def detailContent(self, ids):
        raw = str(ids[0] if ids else '')
        m = re.search(r'(\d+)', raw)
        vid = m.group(1) if m else raw
        try:
            text, final = self._fetch('/detail/%s/' % vid, time.time() + 13)
        except Exception as e:
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ %s' % e,
                    'vod_pic': '', 'vod_remarks': '诊断',
                    'vod_content': str(e), 'vod_play_from': '星空专线',
                    'vod_play_url': '暂无播放地址$diag'}]}
        tm = re.search(r'<h2[^>]*>([\s\S]*?)</h2>', text)
        title = _clean(re.sub(r'<span[^>]*>[\s\S]*?</span>', '',
                              tm.group(1))) if tm else vid
        pm = re.search(r'data-original="([^"]+)"', text)
        pic = self._abs(pm.group(1)) if pm else ''
        if 'load.gif' in pic:
            pic = ''
        def meta(label):
            mm = re.search(r'<span>%s：</span>([\s\S]*?)</li>' % label, text)
            return _clean(mm.group(1)) if mm else ''
        desc = meta('简介')
        if not desc:
            dm = re.search(r'剧情简介</h3>[\s\S]{0,400}?<p[^>]*>([^<]{10,})</p>', text)
            desc = _clean(dm.group(1)) if dm else ''
        tabs = []
        tbm = re.search(r'<div class="tabs">([\s\S]*?)</div>', text)
        if tbm:
            tabs = [_clean(a) for a in
                    re.findall(r'<a[^>]*>(?:<i[^>]*></i>)?([^<]+)</a>', tbm.group(1))]
        # 选集区: tabs 之后到 related 之前, 按 div.row 切线
        zone = text
        zi = text.find('class="tabs"')
        if zi >= 0:
            zone = text[zi:]
            ri = zone.find('related')
            if ri > 0:
                zone = zone[:ri]
        rows = re.split(r'<div class="row"', zone)[1:]
        froms, urls, pan_eps, pan_seen = [], [], [], set()
        for idx, row in enumerate(rows):
            eps, seen = [], set()
            for lm in re.finditer(r'href="([^"]+)"[^>]*>([^<]+)</a>', row):
                href, name = html.unescape(lm.group(1)).strip(), lm.group(2)
                if self._is_pan(href):
                    if href not in pan_seen:
                        pan_seen.add(href)
                        pan_eps.append('%s$%s' % (
                            self._ep_name(name, len(pan_eps) + 1),
                            href.replace('#', '%23').replace('$', '%24')))
                    continue
                pm2 = re.match(r'^/play/([\d-]+)/?$', href)
                if not pm2 or pm2.group(1) in seen or 'heji' in href:
                    continue
                seen.add(pm2.group(1))
                eps.append('%s$%s' % (self._ep_name(name, len(eps) + 1),
                                      pm2.group(1)))
            if eps:
                tab = tabs[idx] if idx < len(tabs) and tabs[idx] else '线路%d' % (idx + 1)
                froms.append('星空专线·' + tab)
                urls.append('#'.join(eps))
        # 网盘链也可能散落在选集区外 (JS 全页过滤 pan, 这里全页补收)
        for href in re.findall(r'href="(https?://[^"]+)"', text):
            href = html.unescape(href)
            if self._is_pan(href) and href not in pan_seen:
                pan_seen.add(href)
                pan_eps.append('网盘%d$%s' % (len(pan_eps) + 1,
                               href.replace('#', '%23').replace('$', '%24')))
        if pan_eps:
            froms.append('星空专线·网盘(外部打开)')
            urls.append('#'.join(pan_eps))
            pan_txt = '网盘链(需外部网盘App打开/转存, 播放器内不保证能播): ' + \
                ' '.join(sorted(pan_seen))
            desc = (desc + '\n' + pan_txt).strip()
        if not froms:
            froms, urls = ['星空专线'], ['正片$%s-1-1' % vid]
        return {'list': [{'vod_id': vid, 'vod_name': title, 'vod_pic': pic,
                'vod_remarks': meta('状态'), 'vod_year': meta('年份'),
                'vod_area': meta('地区'), 'vod_actor': meta('主演'),
                'vod_director': meta('导演'), 'type_name': meta('类型'),
                'vod_content': desc,
                'vod_play_from': '$$$'.join(froms),
                'vod_play_url': '$$$'.join(urls)}]}
    def _extract(self, text):
        if not text:
            return ''
        for pat in (r'var player_aaaa\s*=\s*(\{[\s\S]*?\})',
                    r'player_data\s*=\s*(\{[\s\S]*?\})'):
            m = re.search(pat, text)
            if m:
                try:
                    u = str(json.loads(m.group(1)).get('url') or '')
                    if '.m3u8' in u or '.mp4' in u:
                        return u
                except Exception:
                    pass
        m = re.search(r'var\s+now\s*=\s*"([^"]+)"', text)
        if m and m.group(1).startswith('http'):
            return m.group(1)
        m = re.search(r"url:\s*'([^']+\.(?:m3u8|mp4)[^']*)'", text)
        if m:
            return m.group(1)
        for m in re.finditer(r'"url"\s*:\s*"([^"]+)"', text):
            cand = m.group(1).replace('\\/', '/')
            if '.m3u8' in cand or '.mp4' in cand:
                return cand
        for m in re.finditer(r'<iframe[^>]+src="([^"]+)"', text):
            src = html.unescape(m.group(1))
            if '?' not in src:
                continue
            for pair in src.split('?', 1)[1].split('&'):
                k, _, v = pair.partition('=')
                if k in ('url', 'u', 'play', 'src'):
                    try:
                        dec = base64.b64decode(
                            unquote(v) + '=' * (-len(unquote(v)) % 4)
                        ).decode('utf-8', 'ignore')
                    except Exception:
                        dec = unquote(v)
                    if dec.startswith('http') and ('.m3u8' in dec or '.mp4' in dec):
                        return dec
        flat = text.replace('\\/', '/').replace('&amp;', '&')
        m = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', flat) or \
            re.search(r'(https?://[^\s"\'<>]+\.mp4[^\s"\'<>]*)', flat)
        if m:
            return m.group(1)
        m = re.search(r'<source[^>]+src="([^"]+)"', text)
        return self._abs(m.group(1)) if m else ''
    def playerContent(self, flag, id, vipFlags):
        raw = unquote(str(id or '')).strip()
        header = {'User-Agent': UA,
                  'Referer': (self._base or BASES[1]) + '/'}
        if not raw or raw == 'diag':
            return {'parse': 0, 'url': '', 'header': header}
        if self._is_pan(raw):  # 网盘链: 如实交回, 需外部打开/转存
            return {'parse': 1, 'url': raw, 'header': header}
        if '.m3u8' in raw or '.mp4' in raw:
            return {'parse': 0, 'url': raw, 'header': header}
        if re.match(r'^[\d-]+$', raw):
            path = '/play/%s/' % raw
        elif raw.startswith('http'):
            path = raw
        else:
            path = '/' + raw.strip('/') + '/'
        deadline = time.time() + 13
        try:
            text, final = self._fetch(path, deadline)
            url = self._extract(text)
            if not url:
                im = re.search(r'<iframe[^>]+src="([^"]+)"', text)
                if im:
                    src = urljoin(final, html.unescape(im.group(1)))
                    text2, _ = self._fetch(src, deadline, referer=final)
                    url = self._extract(text2)
        except Exception:
            return {'parse': 0, 'url': '', 'header': header}
        url = html.unescape(url).replace('\\/', '/')
        if url.startswith('http://'):
            url = 'https://' + url[7:]
        if url and not url.startswith('http'):
            url = urljoin(final, url)
        header['Referer'] = final
        return {'parse': 0, 'url': url, 'header': header}
    def localProxy(self, param):
        return [404, 'text/plain; charset=utf-8', b'not supported']
    def proxy(self, param):
        return self.localProxy(param)
    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u
    def manualVideoCheck(self):
        return False
