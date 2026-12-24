#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
禁果短剧 (jgdj.app) TVBox py源 v20261224
来源: 蝴蝶插件 禁果短剧.js, 照其协议移植。明文 JSON API:
POST /api/v1/auth/device 设备鉴权 {deviceId:"h5:<uuid>"} -> token,
之后 Bearer 头; GET /api/v1/top-navigation、/filter-config、
/dramas (sort/displayArea=HOME_FEED/navigationId/tags/q, 一次返回
全量列表, 本地缓存10分钟切片分页)、/dramas/{id} (drama+episodes)、
/episodes/{id}/play (videoUrl m3u8 + allowance)。
域名池 jgdj.app / jinguoduanju.app / play.jinguoduanju.app 挨个试,
ext 可传 {"host":"https://新域名"}。
2026-12-24 VM实测: 鉴权/导航/筛选/列表/搜索/详情/播放全通。
注意: 列表全量 JSON 较大 (热度1687条约600KB), 必须带
Accept-Encoding: gzip (identity 在代理下会被截断), 截断自动重试换域名。
封面 /media/covers 相对路径拼绝对后走 weserv 缩略图, 不内嵌 base64。
播放直连 m3u8 (主播放列表, 全分辨率由播放器选), header dict,
线路名禁果专线, 集名一律第N集。付费/锁定集如实标注, allowance
不允许时不拼假地址。
约束: init零网络, 构造预初始化不调init不崩, 13秒总时限,
未成年分类/词排除 (校园标签已剔除), 空结果诊断卡。
移动关VPN直连待手机验。
"""
import sys, re, json, ssl, gzip, zlib, time, html, uuid, http.client
from urllib.parse import quote, quote_plus, urlencode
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

UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'
BASES = ['https://jgdj.app', 'https://jinguoduanju.app',
         'https://play.jinguoduanju.app']
# 静态分类: 推荐/热度 + top-navigation (找剧为SYSTEM筛选入口, 不单列)
# + filter-config 标签 (题材/场景/设定/关系; 校园已排除)
CATS = [('home', '推荐'), ('heat', '热度'),
        ('nav:7', '原创'), ('nav:5', '精选'), ('nav:3', '单集'),
        ('nav:6', '短剧'), ('nav:10', '漫剧'),
        ('tag:22', '古装'), ('tag:24', '灵异'), ('tag:19', '奇幻'),
        ('tag:20', '丧尸'), ('tag:1145', '情感'), ('tag:1148', '悬疑'),
        ('tag:1153', '武侠'), ('tag:1154', '科幻'), ('tag:1163', '家庭'),
        ('tag:1', '都市'), ('tag:12', '职场'), ('tag:1151', '乡村'),
        ('tag:1032', '异能'), ('tag:1059', '重生'), ('tag:21', '穿越'),
        ('tag:1155', '复仇'), ('tag:1156', '修仙'),
        ('tag:13', '同事'), ('tag:23', '后宫'), ('tag:15', 'NTR'),
        ('tag:16', '绿帽')]
BAN = ['萝莉', '未成年', '学生', '校园', '校服', 'jk', '少女', '幼女',
       'loli', 'underage']
SIZE = 30
CACHE_TTL = 600


class Spider(_Base):
    def __init__(self):
        self._cache = {}; self._base = ''; self._err = ''
        self._token = ''; self._device = str(uuid.uuid4())
    def _ensure(self):
        if not hasattr(self, '_cache'): self._cache = {}
        if not hasattr(self, '_base'): self._base = ''
        if not hasattr(self, '_err'): self._err = ''
        if not hasattr(self, '_token'): self._token = ''
        if not hasattr(self, '_device') or not self._device:
            self._device = str(uuid.uuid4())
    def getName(self): return '禁果短剧'
    def init(self, extend=''):
        self._ensure(); self._err = ''
        try:
            if extend:
                e = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(e, dict) and e.get('host'):
                    self._base = str(e['host']).rstrip('/')
                    self._token = ''
        except Exception: pass
        return {}
    def destroy(self): return {}
    # ---- net ----
    def _raw(self, method, url, body, deadline, token=''):
        left = deadline - time.time()
        if left <= 0.5: raise TimeoutError('timeout')
        origin = re.match(r'^(https?://[^/]+)', url).group(1)
        hdr = {'User-Agent': UA, 'Accept': 'application/json, text/plain, */*',
               'Accept-Language': 'zh-CN,zh;q=0.9',
               'Accept-Encoding': 'gzip',
               'Referer': origin + '/', 'Origin': origin}
        data = None
        if body is not None:
            data = json.dumps(body).encode(); hdr['Content-Type'] = 'application/json'
        if token:
            hdr['Authorization'] = 'Bearer ' + token
        req = urllib.request.Request(url, data=data, headers=hdr, method=method)
        try:
            with urllib.request.urlopen(req, timeout=min(8, left), context=_SSL) as r:
                try:
                    raw = r.read()
                except http.client.IncompleteRead as e:
                    raw = e.partial or b''
                enc = (r.headers.get('Content-Encoding') or '').lower()
        except urllib.error.HTTPError as e:
            try:
                raw = e.read() or b''
            except Exception:
                raw = b''
            if raw[:2] == b'\x1f\x8b':
                try: raw = gzip.decompress(raw)
                except Exception: pass
            msg = ''
            try:
                j = json.loads(raw.decode('utf-8', 'ignore'))
                if isinstance(j, dict):
                    msg = str(j.get('message') or j.get('msg') or '')
            except Exception:
                pass
            err = RuntimeError('禁果短剧接口 %s%s' % (e.code, (': ' + msg) if msg else ''))
            err.code = e.code
            raise err
        if enc == 'gzip' or raw[:2] == b'\x1f\x8b':
            try:
                raw = gzip.decompress(raw)
            except Exception:
                d = zlib.decompressobj(31)
                raw = d.decompress(raw) + d.flush()
        return raw.decode('utf-8', 'ignore')
    def _bases(self):
        self._ensure()
        return ([self._base] if self._base else []) + \
               [b for b in BASES if b != self._base]
    def _auth(self, deadline):
        body = {'attributionToken': '', 'channelCode': '',
                'deviceId': 'h5:' + self._device}
        last = None
        for base in self._bases():
            if time.time() > deadline - 0.5: break
            try:
                j = json.loads(self._raw('POST', base + '/api/v1/auth/device',
                                         body, deadline))
                tok = str((j or {}).get('token') or '')
                if tok and len(tok) <= 8192 and not re.search(r'\s', tok):
                    self._token = tok; self._base = base
                    return tok
                last = '未返回有效授权'
            except Exception as e:
                last = e
                if getattr(e, 'code', 0) in (400, 403, 404):
                    continue
        raise RuntimeError('禁果短剧设备鉴权失败: %s' % last)
    def _salvage(self, txt):
        """全量列表 JSON 被截断时, 抢救已完整的行对象 (尾部丢弃)。"""
        txt = (txt or '').lstrip()
        if not txt.startswith('['):
            return None
        rows, i, n = [], 0, len(txt)
        while i < n:
            if txt[i] != '{':
                i += 1; continue
            depth, in_str, esc, j = 0, False, False, i
            while j < n:
                c = txt[j]
                if in_str:
                    if esc: esc = False
                    elif c == '\\': esc = True
                    elif c == '"': in_str = False
                elif c == '"': in_str = True
                elif c == '{': depth += 1
                elif c == '}':
                    depth -= 1
                    if depth == 0: break
                j += 1
            if j >= n or depth != 0:
                break
            try:
                rows.append(json.loads(txt[i:j + 1]))
            except Exception:
                pass
            i = j + 1
        return rows if len(rows) >= 10 else None
    def _api(self, method, path, body=None, deadline=None):
        self._ensure()
        deadline = deadline or (time.time() + 13)
        reauthed = False
        while True:
            if not self._token:
                self._auth(deadline)
            last = None; best = None
            for base in self._bases():
                if time.time() > deadline - 0.5: break
                try:
                    txt = self._raw(method, base + '/api/v1' + path,
                                    body, deadline, self._token)
                    try:
                        j = json.loads(txt)
                    except Exception:
                        j = self._salvage(txt)
                        if j is None:
                            raise
                        # 截断抢救版: 时间够先换域名争取完整版
                        if best is None or len(j) > len(best[1]):
                            best = (base, j)
                        if time.time() < deadline - 5:
                            continue
                        self._base = best[0]
                        return best[1]
                    self._base = base
                    return j
                except Exception as e:
                    last = e
                    code = getattr(e, 'code', 0)
                    if code == 401 and not reauthed:
                        self._token = ''; reauthed = True
                        break
                    if code in (400, 403, 404):
                        raise
                    # 网络错误/截断 JSON: 换下一个域名继续试
            else:
                if best is not None:
                    self._base = best[0]
                    return best[1]
                raise RuntimeError('禁果短剧线路暂不可用: %s' % last)
            if best is not None and self._token:
                self._base = best[0]
                return best[1]
            if self._token:
                raise RuntimeError('禁果短剧线路暂不可用: %s' % last)
            # token 已清, 循环顶部重新鉴权再试一轮
    # ---- helpers ----
    def _banned(self, s):
        s = (s or '').lower()
        return any(b in s for b in BAN)
    def _pic(self, pic):
        p = html.unescape(str(pic or '')).strip().replace('\\/', '/')
        if not p or p.startswith('data:'): return ''
        if p.startswith('//'):
            p = 'https:' + p
        elif p.startswith('/'):
            p = (self._base or BASES[0]) + p
        elif not re.match(r'^https?://', p):
            p = (self._base or BASES[0]) + '/' + p
        # 原图约260KB, 走 weserv 缩略图 (w400), 不内嵌 base64
        return 'https://images.weserv.nl/?url=' + \
            quote_plus(re.sub(r'^https?://', 'ssl:', p)) + '&w=400'
    def _item(self, n):
        if not isinstance(n, dict): return None
        title = str(n.get('title') or '').strip()
        sid = str(n.get('id') or '').strip()
        if not title or not re.match(r'^[1-9][0-9]{0,17}$', sid): return None
        tags = [str(t).strip() for t in (n.get('tags') or [])
                if str(t).strip()]
        if self._banned(title) or any(self._banned(t) for t in tags):
            return None
        total = n.get('episodeCount') or 0
        try: total = int(total)
        except Exception: total = 0
        ftype = str(n.get('filmType') or '').upper()
        kind = {'FREE': '免费', 'VIP': 'VIP', 'COIN': '金币'}.get(ftype, ftype)
        remark = ' · '.join(x for x in
                             [('全%d集' % total) if total else '', kind] if x)
        return {'vod_id': sid, 'vod_name': title,
                'vod_pic': self._pic(n.get('coverUrl') or n.get('cover')),
                'vod_remarks': remark,
                'vod_content': str(n.get('description') or
                                   n.get('subtitle') or ''),
                'type_name': '/'.join(tags[:4])}
    def _diag(self, msg):
        return [{'vod_id': 'diag', 'vod_name': '⚠ ' + msg, 'vod_pic': '',
                 'vod_remarks': '诊断', 'vod_content': msg}]
    def _rows(self, query, deadline):
        """全量列表 (缓存10分钟) -> vod items"""
        key = json.dumps(query, sort_keys=True, ensure_ascii=False)
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < CACHE_TTL:
            return hit[1]
        path = '/dramas?' + urlencode(query)
        data = self._api('GET', path, deadline=deadline)
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            rows = []
            for k in ('dramas', 'list', 'items', 'records'):
                if isinstance(data.get(k), list):
                    rows = data[k]; break
        else:
            rows = []
        items, seen = [], set()
        for n in rows:
            v = self._item(n)
            if v and v['vod_id'] not in seen:
                seen.add(v['vod_id']); items.append(v)
        self._cache[key] = (time.time(), items)
        return items
    def _page(self, query, pg):
        deadline = time.time() + 13
        try:
            items = self._rows(query, deadline)
        except Exception as e:
            self._err = str(e)
            return self._diag(str(e)), 1, 0
        total = len(items)
        pages = max(1, (total + SIZE - 1) // SIZE)
        if not items:
            return self._diag('禁果短剧本页无内容'), 1, 0
        if pg > pages:
            return [], pages, total
        return items[(pg - 1) * SIZE: pg * SIZE], pages, total
    def _cat_query(self, tid):
        tid = str(tid or 'home')
        if tid == 'heat':
            return {'sort': 'heat'}
        if tid.startswith('nav:') and tid[4:].isdigit():
            return {'sort': 'latest', 'navigationId': tid[4:]}
        if tid.startswith('tag:') and tid[4:].isdigit():
            return {'sort': 'latest', 'tags': tid[4:]}
        return {'sort': 'latest', 'displayArea': 'HOME_FEED'}
    # ---- TVBox ----
    def homeContent(self, filter=False):
        self._ensure()
        classes = [{'type_id': k, 'type_name': n} for k, n in CATS]
        lst, _, _ = self._page(self._cat_query('home'), 1)
        return {'class': classes, 'list': lst}
    def homeVideoContent(self):
        self._ensure()
        lst, _, _ = self._page(self._cat_query('home'), 1)
        return {'list': lst}
    def categoryContent(self, tid, pg, filter, extend):
        self._ensure()
        pg = int(pg or 1)
        lst, pages, total = self._page(self._cat_query(tid), pg)
        return {'list': lst, 'page': pg, 'pagecount': max(pages, pg) if lst else pages,
                'limit': SIZE, 'total': total}
    def searchContent(self, key, quick, pg='1'):
        self._ensure()
        pg = int(pg or 1)
        key = str(key or '').strip()
        if not key or self._banned(key):
            return {'list': [], 'page': pg, 'pagecount': 1,
                    'limit': SIZE, 'total': 0}
        lst, pages, total = self._page({'sort': 'latest', 'q': key}, pg)
        if lst and lst[0]['vod_id'] == 'diag':
            lst = []
        return {'list': lst, 'page': pg, 'pagecount': pages,
                'limit': SIZE, 'total': total}
    def detailContent(self, ids):
        self._ensure()
        vid = str(ids[0] if ids else '').strip()
        if not re.match(r'^[1-9][0-9]{0,17}$', vid):
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ 禁果短剧剧集ID无效',
                    'vod_pic': '', 'vod_remarks': '诊断',
                    'vod_content': '剧集ID无效: %s' % vid,
                    'vod_play_from': '禁果专线',
                    'vod_play_url': '暂无播放地址$diag'}]}
        try:
            data = self._api('GET', '/dramas/' + vid,
                             deadline=time.time() + 13) or {}
        except Exception as e:
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ %s' % e,
                    'vod_pic': '', 'vod_remarks': '诊断',
                    'vod_content': str(e), 'vod_play_from': '禁果专线',
                    'vod_play_url': '暂无播放地址$diag'}]}
        drama = data.get('drama') if isinstance(data, dict) else None
        if not isinstance(drama, dict):
            drama = data if isinstance(data, dict) else {}
        eps = data.get('episodes') if isinstance(data, dict) else None
        eps = eps if isinstance(eps, list) else []
        chapters, locked = [], 0
        seen = set()
        for ep in sorted([e for e in eps if isinstance(e, dict)],
                         key=lambda e: int(e.get('number') or 0)):
            eid = str(ep.get('id') or '').strip()
            try: no = int(ep.get('number') or 0)
            except Exception: no = 0
            if not re.match(r'^[1-9][0-9]{0,17}$', eid) or no < 1 or eid in seen:
                continue
            seen.add(eid)
            if ep.get('locked'): locked += 1
            chapters.append('第%d集$%s' % (no, eid))
        title = str(drama.get('title') or vid)
        tags = [str(t).strip() for t in (drama.get('tags') or [])
                if str(t).strip()]
        ftype = str(drama.get('filmType') or '').upper()
        kind = {'FREE': '免费', 'VIP': 'VIP', 'COIN': '金币'}.get(ftype, ftype)
        remark = '全%d集' % len(chapters) if chapters else '暂无分集'
        if kind: remark += ' · ' + kind
        if locked: remark += ' · %d集锁定' % locked
        return {'list': [{'vod_id': vid, 'vod_name': title,
                'vod_pic': self._pic(drama.get('coverUrl') or drama.get('cover')),
                'vod_remarks': remark,
                'vod_content': str((data.get('description') if isinstance(data, dict) else '')
                                   or drama.get('description')
                                   or drama.get('subtitle') or ''),
                'type_name': '/'.join(tags[:4]),
                'vod_play_from': '禁果专线',
                'vod_play_url': '#'.join(chapters) if chapters
                                else '暂无播放地址$diag'}]}
    def playerContent(self, flag, id, vipFlags):
        self._ensure()
        eid = str(id or '').strip()
        header = {'Referer': (self._base or BASES[0]) + '/',
                  'User-Agent': UA}
        if not re.match(r'^[1-9][0-9]{0,17}$', eid):
            return {'parse': 0, 'url': '', 'header': header}
        try:
            data = self._api('GET', '/episodes/%s/play' % eid,
                             deadline=time.time() + 13) or {}
        except Exception:
            return {'parse': 0, 'url': '', 'header': header}
        if not isinstance(data, dict):
            return {'parse': 0, 'url': '', 'header': header}
        allow = data.get('allowance')
        if isinstance(allow, dict) and allow.get('allowed') is False:
            return {'parse': 0, 'url': '', 'header': header}
        media = html.unescape(str(data.get('videoUrl') or '')).strip()
        media = media.replace('\\u0026', '&').replace('\\/', '/')
        if media.startswith('//'):
            media = 'https:' + media
        if not re.match(r'^https?://', media) or \
                not re.search(r'\.(m3u8|mp4)(\?|$)', media, re.I):
            # 伪装后缀的 m3u8 也放行 (含 m3u8 字样即可)
            if not re.match(r'^https?://', media) or 'm3u8' not in media.lower():
                return {'parse': 0, 'url': '', 'header': header}
        header['Referer'] = (self._base or BASES[0]) + '/'
        return {'parse': 0, 'url': media, 'header': header}
    # ---- misc ----
    def localProxy(self, param):
        return [404, 'text/plain; charset=utf-8', b'not used']
    def proxy(self, param):
        return self.localProxy(param)
    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u
    def manualVideoCheck(self):
        return False
