#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
TwiXive (twixive.net) TVBox py源 v20261224
站点形态: X(Twitter)视频保存/排行站, Next.js SSR。2026-12-24 VM实测:
  /ranking/24h 200, 页内 initialData 50条; 数据接口 data.twixive.net
  ranking/other/{day-1,day-3,day-7,trend,new}.json 各约538-1000条,
  ranking/other/user-trend.json 热门用户277个。接口须带UA, 无UA 403。
播放链路: items[].video.url 即 video.twimg.com mp4直链, Range探活206
  video/mp4, parse:0直连, header dict带UA+Referer。单档分辨率(站上就一档)。
列表: 数据JSON本地切片50条/页翻页; 封面 pbs.twimg.com 直链不内嵌。
详情: vod_id编码视频字段; 热门用户卡点进详情抓 /user/{username}
  页内 initialData.videos 出该用户视频选集。
搜索: 站上无关键词搜索页(/search 404, 首页只有贴X链接解析);
  搜索在24h+新着+趋势缓存里按作者名/用户名/视频id匹配, 词像用户名时
  再抓 /user/{词} 补该用户视频。
分类: 照站上导航 24小时/3日/7日排行、趋势、新着、热门用户。
故障定位: 空列表出诊断卡(接口状态/条数); 移动直连未验, twimg CDN海外。
约束: init零网络, 11秒总时限, 5分钟缓存, 未成年词过滤作者名/搜索词。
"""
import sys, re, json, ssl, gzip, time
from html import unescape
from urllib.parse import quote, unquote
import urllib.request, urllib.error
sys.path.append('..')
try:
    _SSL = ssl.create_default_context(); _SSL.check_hostname = False; _SSL.verify_mode = ssl.CERT_NONE
except Exception:
    _SSL = None
try:
    from base.spider import Spider as _Base
except Exception:
    class _Base: pass

HOST = 'https://twixive.net'
DATA = 'https://data.twixive.net'
UA = 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36'
CATS = [
    ('day-1', '24小时排行'), ('day-3', '3日排行'), ('day-7', '7日排行'),
    ('trend', '趋势'), ('new', '新着'), ('users', '热门用户'),
]
BAN = ['萝莉', '未成年', '学生', '校园', '校服', 'jk', 'ロリ', '女子校生', '制服', '少女', 'loli', 'underage', 'schoolgirl']
PAGE = 50

class Spider(_Base):
    def __init__(self):
        self._cache = {}
        self._err = ''
    def getName(self): return 'TwiXive'
    def init(self, extend=''):
        self._cache = getattr(self, '_cache', {})
        self._err = ''
        try:
            if extend:
                e = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(e, dict) and e.get('host'):
                    global HOST; HOST = e['host'].rstrip('/')
        except Exception: pass
    # ---- net ----
    def _get(self, url, deadline):
        left = deadline - time.time()
        if left <= 0.5: raise TimeoutError('timeout')
        req = urllib.request.Request(url, headers={
            'User-Agent': UA, 'Referer': HOST + '/ranking/24h',
            'Accept-Language': 'zh-CN,ja;q=0.8,en;q=0.6'})
        last = None
        for _ in range(3):
            left = deadline - time.time()
            if left <= 0.5: break
            try:
                with urllib.request.urlopen(req, timeout=min(8, left), context=_SSL) as r:
                    raw = r.read()
                    if r.headers.get('Content-Encoding') == 'gzip':
                        try: raw = gzip.decompress(raw)
                        except Exception: pass
                    return raw.decode('utf-8', 'ignore')
            except urllib.error.HTTPError as e:
                raise RuntimeError('HTTP %s %s' % (e.code, url.split('/')[-1]))
            except Exception as e:
                part = getattr(e, 'partial', None)
                if part and len(part) > 20000:
                    return part.decode('utf-8', 'ignore')
                last = e
        raise RuntimeError(str(last) if last else 'timeout')
    def _data(self, key, deadline):
        now = time.time()
        hit = self._cache.get(key)
        if hit and now - hit[0] < 300:
            return hit[1]
        name = 'user-trend' if key == 'users' else key
        txt = self._get('%s/ranking/other/%s.json' % (DATA, name), deadline)
        try:
            items = json.loads(txt).get('items') or []
        except Exception:
            items = self._salvage(txt)
        self._cache[key] = (now, items)
        return items
    def _salvage(self, txt):
        # 截断的JSON: 逐条抠完整video/user对象字段
        items = []
        pat = re.compile(r'"video":\{"id":"(\d+)","postId":"\d+","url":"([^"]+)","thumbnail":"([^"]*)","width":(\d+),"height":(\d+),"createdAt":"([^"]*)","author":\{"id":"\d+","username":"([^"]*)","name":"((?:[^"\\]|\\.)*)"')
        for m in pat.finditer(txt):
            try: nm = json.loads('"%s"' % m.group(8))
            except Exception: nm = m.group(8)
            items.append({'video': {'id': m.group(1), 'url': m.group(2), 'thumbnail': m.group(3),
                                    'width': int(m.group(4)), 'height': int(m.group(5)),
                                    'createdAt': m.group(6),
                                    'author': {'username': m.group(7), 'name': nm}}})
        if items:
            return items
        upat = re.compile(r'"user":\{"id":"\d+","username":"([^"]+)","name":"((?:[^"\\]|\\.)*)","avatar":"([^"]*)"[^}]*"videoCount":(\d+)')
        for m in upat.finditer(txt):
            try: nm = json.loads('"%s"' % m.group(2))
            except Exception: nm = m.group(2)
            items.append({'user': {'username': m.group(1), 'name': nm, 'avatar': m.group(3),
                                   'videoCount': int(m.group(4))}})
        return items
    # ---- helpers ----
    def _banned(self, s):
        s = (s or '').lower()
        return any(b in s for b in BAN)
    def _diag(self, what):
        return {'vod_id': 'diag', 'vod_name': '⚠ ' + what,
                'vod_pic': '', 'vod_remarks': 'TwiXive诊断'}
    def _vcard(self, v):
        a = v.get('author') or {}
        name = unescape(a.get('name') or a.get('username') or 'X视频')
        user = a.get('username') or ''
        if self._banned(name) or self._banned(user):
            return None
        url = unescape(v.get('url') or '')
        if not url:
            return None
        w, h = v.get('width'), v.get('height')
        res = ('%sx%s' % (w, h)) if w and h else ''
        m = re.search(r'/(\d+x\d+)/', url)
        if not res and m: res = m.group(1)
        vid = '|||'.join(quote(str(x), safe='') for x in
                          [v.get('id', ''), url, v.get('thumbnail', ''), name, user, res, v.get('createdAt', '')])
        return {'vod_id': vid,
                'vod_name': '%s @%s' % (name, user) if user else name,
                'vod_pic': unescape(v.get('thumbnail') or ''),
                'vod_remarks': res}
    def _cards(self, items):
        out, seen = [], set()
        for it in items:
            v = it.get('video') or it
            c = self._vcard(v)
            if c and c['vod_id'] not in seen:
                seen.add(c['vod_id']); out.append(c)
        return out
    def _page(self, cards, pg):
        total = len(cards)
        start = (pg - 1) * PAGE
        part = cards[start:start + PAGE]
        return {'page': pg, 'pagecount': max(1, (total + PAGE - 1) // PAGE),
                'limit': PAGE, 'total': total, 'list': part}
    # ---- API ----
    def homeContent(self, filter):
        cats = [{'type_id': k, 'type_name': n} for k, n in CATS]
        lst = []
        try:
            lst = self.categoryContent('day-1', 1, False, {}).get('list', [])
        except Exception:
            pass
        if not lst:
            lst = [self._diag('首页列表没拉到' + (': ' + self._err if self._err else ''))]
        return {'class': cats, 'list': lst}
    def homeVideoContent(self):
        try:
            return {'list': self.categoryContent('day-1', 1, False, {}).get('list', [])}
        except Exception as e:
            return {'list': [self._diag(str(e))]}
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        deadline = time.time() + 11
        try:
            items = self._data(tid, deadline)
        except Exception as e:
            self._err = str(e)
            if pg > 1:
                return {'page': pg, 'pagecount': pg, 'limit': PAGE, 'total': 0, 'list': []}
            return {'page': 1, 'pagecount': 1, 'limit': PAGE, 'total': 1,
                    'list': [self._diag('列表拉取失败: %s' % e)]}
        if tid == 'users':
            cards = []
            for it in items:
                u = it.get('user') or {}
                name, user = u.get('name') or '', u.get('username') or ''
                if not user or self._banned(name) or self._banned(user):
                    continue
                cards.append({'vod_id': 'user:' + user,
                              'vod_name': '%s @%s' % (unescape(name), user),
                              'vod_pic': unescape(u.get('avatar') or ''),
                              'vod_remarks': '%s个视频' % u.get('videoCount', '')})
            return self._page(cards, pg)
        return self._page(self._cards(items), pg)
    def detailContent(self, ids):
        vid = ids[0] if ids else ''
        if vid == 'diag':
            return {'list': [{'vod_id': 'diag', 'vod_name': '诊断', 'vod_pic': '',
                              'vod_play_from': 'TwiXive专线', 'vod_play_url': '暂无播放地址$'}]}
        if vid.startswith('user:'):
            return self._user_detail(vid[5:])
        parts = [unquote(p) for p in vid.split('|||')]
        while len(parts) < 7: parts.append('')
        _id, url, pic, name, user, res, created = parts[:7]
        label = '第1集' + (' %s' % res if res else '')
        return {'list': [{
            'vod_id': vid, 'vod_name': '%s @%s' % (name, user) if user else name,
            'vod_pic': pic, 'vod_remarks': res,
            'vod_content': '作者: %s @%s  日期: %s  分辨率: %s' % (name, user, created, res),
            'vod_actor': name, 'vod_year': (created or '')[:4],
            'vod_play_from': 'TwiXive专线',
            'vod_play_url': '%s$%s' % (label, url)}]}
    def _user_detail(self, user):
        deadline = time.time() + 11
        name, pic, eps = user, '', []
        try:
            html = self._get('%s/user/%s' % (HOST, quote(user)), deadline)
            m = re.search(r'\\"username\\":\\"%s\\",\\"name\\":\\"((?:[^"\\]|\\.)*)\\",\\"avatar\\":\\"([^"]+)\\"' % re.escape(user), html)
            if m:
                name = json.loads('"%s"' % m.group(1)); pic = m.group(2)
            seen = set()
            for vm in re.finditer(r'\\"id\\":\\"(\d+)\\",\\"postId\\":\\"\d+\\"(?:,\\"authorId\\":\\"\d+\\")?,\\"url\\":\\"(https://video\.twimg\.com/[^"]+\.mp4[^"]*)\\",\\"thumbnail\\":\\"([^"]+)\\"', html):
                if vm.group(1) in seen: continue
                seen.add(vm.group(1))
                if not pic: pic = vm.group(3)
                eps.append('第%d集$%s' % (len(eps) + 1, unescape(vm.group(2))))
        except Exception as e:
            self._err = str(e)
        if not eps:
            eps = ['暂无播放地址$']
        return {'list': [{
            'vod_id': 'user:' + user, 'vod_name': '%s @%s' % (name, user),
            'vod_pic': pic, 'vod_content': 'X用户 @%s 的视频' % user,
            'vod_actor': name, 'vod_play_from': 'TwiXive专线',
            'vod_play_url': '#'.join(eps)}]}
    def searchContent(self, key, quick, pg='1'):
        pg = int(pg or 1)
        key = (key or '').strip()
        if not key or self._banned(key):
            return {'page': 1, 'pagecount': 1, 'limit': PAGE, 'total': 0, 'list': []}
        deadline = time.time() + 11
        cards, seen = [], set()
        kw = key.lower().lstrip('@')
        for tid in ('day-1', 'new', 'trend'):
            if time.time() > deadline - 1: break
            try:
                items = self._data(tid, deadline)
            except Exception:
                continue
            for it in items:
                v = it.get('video') or {}
                a = v.get('author') or {}
                hay = '%s %s %s' % (a.get('name', ''), a.get('username', ''), v.get('id', ''))
                if kw in hay.lower():
                    c = self._vcard(v)
                    if c and c['vod_id'] not in seen:
                        seen.add(c['vod_id']); cards.append(c)
        if not cards and re.fullmatch(r'[A-Za-z0-9_]{1,15}', kw):
            d = self._user_detail(kw)
            lst = d.get('list') or []
            if lst and '暂无' not in lst[0].get('vod_play_url', ''):
                cards = [{'vod_id': 'user:' + kw, 'vod_name': lst[0]['vod_name'],
                          'vod_pic': lst[0].get('vod_pic', ''), 'vod_remarks': '用户'}]
        if not cards and pg == 1:
            cards = [self._diag('没找到「%s」: 站上无关键词搜索, 只按作者名/用户名搜' % key)]
        return self._page(cards, pg)
    def playerContent(self, flag, id, vipFlags):
        url = unescape(id or '')
        if not url.startswith('http'):
            return {'parse': 0, 'playUrl': '', 'url': '', 'header': {},
                    'msg': '没有播放地址'}
        return {'parse': 0, 'playUrl': '', 'url': url,
                'header': {'User-Agent': UA, 'Referer': 'https://x.com/'}}
    def localProxy(self, param):
        return [404, 'text/plain', b'']
    def proxy(self, param):
        return self.localProxy(param)
    def isVideoFormat(self, url):
        return '.mp4' in (url or '')
    def manualVideoCheck(self):
        return False
    def destroy(self):
        pass
