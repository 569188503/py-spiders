#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
黄果AI (huangguoai.com) TVBox py源 v20261224
来源: 用户给的 HGhubX 插件 hghg-src hg.json v1.0.13 (作者 zxsos),
照其协议移植: 分类 AI短剧/AI漫剧/原创/吃瓜视频 + 最近上新/热门推荐,
接口 /api/videos、/api/videos/category/{cate}、/api/search、
/api/videos/{id}、POST /api/videos/{id}/episodes/{ep}/playback、
/api/posts、POST /api/posts/{id}/playback。2026-12-24 VM实测直连
API 全通 (列表/搜索/详情/播放200, m3u8真列表); 插件的 dx150-edge
加密通道为兜底: 直连失败时走 POST /api/public/request 明文信封
(X-HG-Public-JSON:1, 插件 public scope 快捷路径)。
镜像: 主站 + 插件发布页镜像 (cloudfront x2, thu/pku/fdu...yvpasnlo.cc/
yixwiihcd.cc, huangguodrama.io) 竞速, 全挂读 huang-guo.pages.dev
publish.js 自动发现。封面 pic.*.cn AES-128-CBC 加密字节 (图床域名会轮换, 通配 pic.*),
localProxy 纯Python解密懒加载, 不内嵌。
播放: streams.main m3u8 + cdn authKey/authValue 头, header dict,
线路名黄果AI专线, 集名一律第N集。搜索服务端 /api/search。
约束: init零网络, 构造预初始化, 13秒总时限, 未成年词过滤,
空结果诊断卡。移动关VPN直连待手机验 (真果鉴内黄果AI曾报只能挂梯)。
"""
import sys, re, json, ssl, gzip, time, html
from urllib.parse import quote, quote_plus, unquote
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
BASES = ['https://huangguoai.com',
         'https://d2f1636icqru0f.cloudfront.net',
         'https://d2prlw64zv3q3a.cloudfront.net',
         'https://thu.yvpasnlo.cc', 'https://pku.yixwiihcd.cc',
         'https://fdu.yvpasnlo.cc', 'https://sjtu.yixwiihcd.cc',
         'https://huangguodrama.io']
CATS = [('hot', '热门推荐'), ('new', '最近上新'), ('ai-duanju', 'AI短剧'),
        ('ai-manju', 'AI漫剧'), ('original', '原创'), ('posts', '吃瓜视频')]
BAN = ['萝莉', '未成年', '学生', '校园', '校服', 'jk', '少女', 'loli', 'underage']
SIZE = 30

# ---------------- AES（纯 Python，支持 128/192/256，CBC/ECB，加解密） ----------------
# 小 JSON 解密走纯 Python 足够快；pycryptodome / javax.crypto 存在时自动用快的。

def _aes_build_sbox():
    sbox = [0] * 256
    isbox = [0] * 256
    # GF(2^8) 求逆
    def _xt(a):
        return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else (a << 1) & 0xFF
    inv = [0] * 256
    a = 1
    for _ in range(255):
        inv[a] = 1
        a = _xt(a)
    # 构造 exp/log 求完整逆元
    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x = _xt(x) ^ x
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    full_inv = [0] * 256
    for i in range(1, 256):
        full_inv[i] = exp[255 - log[i]]
    for i in range(256):
        v = full_inv[i]
        s = v
        for r in (1, 2, 3, 4):
            s ^= ((v << r) | (v >> (8 - r))) & 0xFF
        s = (s ^ 0x63) & 0xFF
        sbox[i] = s
        isbox[s] = i
    return sbox, isbox


_AES_SBOX, _AES_ISBOX = _aes_build_sbox()
_AES_RK = {}


def _aes_xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else (a << 1) & 0xFF


def _aes_gmul(a, b):
    p = 0
    while b:
        if b & 1:
            p ^= a
        a = _aes_xtime(a)
        b >>= 1
    return p & 0xFF


def _aes_expand_key(key):
    key = bytes(key)
    ck = _AES_RK.get(key)
    if ck:
        return ck
    nk = len(key) // 4
    nr = {4: 10, 6: 12, 8: 14}[nk]
    rcon = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)
    w = [list(key[i:i + 4]) for i in range(0, len(key), 4)]
    for i in range(nk, 4 * (nr + 1)):
        t = w[i - 1][:]
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_AES_SBOX[b] for b in t]
            t[0] ^= rcon[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_AES_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    rk = [b for word in w for b in word]
    _AES_RK[key] = (rk, nr)
    return rk, nr


def _aes_add_rk(s, rk, off):
    return [s[i] ^ rk[off + i] for i in range(16)]


def _aes_shift_rows(s, inv=False):
    o = [0] * 16
    for r in range(4):
        for c in range(4):
            o[r + 4 * c] = s[r + 4 * ((c - r) % 4 if inv else (c + r) % 4)]
    return o


def _aes_mix_col(s, inv=False):
    o = [0] * 16
    for c in range(4):
        a0, a1, a2, a3 = s[4 * c], s[4 * c + 1], s[4 * c + 2], s[4 * c + 3]
        if inv:
            o[4 * c] = (_aes_gmul(a0, 14) ^ _aes_gmul(a1, 11) ^
                        _aes_gmul(a2, 13) ^ _aes_gmul(a3, 9))
            o[4 * c + 1] = (_aes_gmul(a0, 9) ^ _aes_gmul(a1, 14) ^
                            _aes_gmul(a2, 11) ^ _aes_gmul(a3, 13))
            o[4 * c + 2] = (_aes_gmul(a0, 13) ^ _aes_gmul(a1, 9) ^
                            _aes_gmul(a2, 14) ^ _aes_gmul(a3, 11))
            o[4 * c + 3] = (_aes_gmul(a0, 11) ^ _aes_gmul(a1, 13) ^
                            _aes_gmul(a2, 9) ^ _aes_gmul(a3, 14))
        else:
            o[4 * c] = (_aes_gmul(a0, 2) ^ _aes_gmul(a1, 3) ^ a2 ^ a3)
            o[4 * c + 1] = (a0 ^ _aes_gmul(a1, 2) ^ _aes_gmul(a2, 3) ^ a3)
            o[4 * c + 2] = (a0 ^ a1 ^ _aes_gmul(a2, 2) ^ _aes_gmul(a3, 3))
            o[4 * c + 3] = (_aes_gmul(a0, 3) ^ a1 ^ a2 ^ _aes_gmul(a3, 2))
    return o


def _aes_enc_block_py(blk, rk, nr):
    s = _aes_add_rk(list(blk), rk, 0)
    for rnd in range(1, nr):
        s = [_AES_SBOX[b] for b in s]
        s = _aes_shift_rows(s)
        s = _aes_mix_col(s)
        s = _aes_add_rk(s, rk, 16 * rnd)
    s = [_AES_SBOX[b] for b in s]
    s = _aes_shift_rows(s)
    s = _aes_add_rk(s, rk, 16 * nr)
    return bytes(s)


def _aes_dec_block_py(blk, rk, nr):
    s = _aes_add_rk(list(blk), rk, 16 * nr)
    for rnd in range(nr - 1, 0, -1):
        s = _aes_shift_rows(s, inv=True)
        s = [_AES_ISBOX[b] for b in s]
        s = _aes_add_rk(s, rk, 16 * rnd)
        s = _aes_mix_col(s, inv=True)
    s = _aes_shift_rows(s, inv=True)
    s = [_AES_ISBOX[b] for b in s]
    s = _aes_add_rk(s, rk, 0)
    return bytes(s)


def _pkcs7_pad(data):
    n = 16 - (len(data) % 16)
    return bytes(data) + bytes([n] * n)


def _pkcs7_unpad(data):
    data = bytes(data)
    if not data or len(data) % 16:
        raise ValueError("bad pkcs7 length")
    n = data[-1]
    if n < 1 or n > 16 or data[-n:] != bytes([n] * n):
        raise ValueError("bad pkcs7 padding")
    return data[:-n]


def _aes_crypt_fast(data, key, iv, encrypt, mode_cbc):
    """pycryptodome 优先，其次 javax.crypto（真机），最后纯 Python。"""
    data, key = bytes(data), bytes(key)
    try:
        from Crypto.Cipher import AES
        if mode_cbc:
            c = AES.new(key, AES.MODE_CBC, bytes(iv))
        else:
            c = AES.new(key, AES.MODE_ECB)
        return c.encrypt(data) if encrypt else c.decrypt(data)
    except Exception:
        pass
    try:
        from java import jclass
        Cipher = jclass("javax.crypto.Cipher")
        SecretKeySpec = jclass("javax.crypto.spec.SecretKeySpec")
        IvParameterSpec = jclass("javax.crypto.spec.IvParameterSpec")
        trans = "AES/%s/NoPadding" % ("CBC" if mode_cbc else "ECB")
        c = Cipher.getInstance(trans)
        ks = SecretKeySpec(key, "AES")
        if mode_cbc:
            c.init(1 if encrypt else 2, ks, IvParameterSpec(bytes(iv)))
        else:
            c.init(1 if encrypt else 2, ks)
        return bytes(c.doFinal(data))
    except Exception:
        pass
    rk, nr = _aes_expand_key(key)
    enc = _aes_enc_block_py if encrypt else _aes_dec_block_py
    out = bytearray()
    prev = bytes(iv) if (mode_cbc and not encrypt) else None
    prev_enc = bytes(iv) if (mode_cbc and encrypt) else None
    for off in range(0, len(data), 16):
        blk = data[off:off + 16]
        if mode_cbc and encrypt:
            blk = bytes(blk[i] ^ prev_enc[i] for i in range(16))
            e = enc(blk, rk, nr)
            out.extend(e)
            prev_enc = e
        elif mode_cbc:
            d = enc(blk, rk, nr)
            out.extend(bytes(d[i] ^ prev[i] for i in range(16)))
            prev = blk
        else:
            out.extend(enc(blk, rk, nr))
    return bytes(out)


def _aes_cbc_encrypt(data, key, iv):
    return _aes_crypt_fast(_pkcs7_pad(data), key, iv, True, True)


def _aes_cbc_decrypt(data, key, iv):
    return _pkcs7_unpad(_aes_crypt_fast(data, key, iv, False, True))


def _aes_ecb_decrypt(data, key):
    return _pkcs7_unpad(_aes_crypt_fast(data, key, b"\x00" * 16, False, False))


def _aes_cbc_decrypt_nopad(data, key, iv):
    return _aes_crypt_fast(data, key, iv, False, True)


# ---------------- HTTP 层 ----------------

class Spider(_Base):
    def __init__(self):
        self._cache = {}; self._base = ''; self._err = ''
    def getName(self): return '黄果AI'
    def init(self, extend=''):
        self._cache = getattr(self, '_cache', {}); self._base = getattr(self, '_base', ''); self._err = ''
        try:
            if extend:
                e = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(e, dict) and e.get('host'):
                    self._base = e['host'].rstrip('/')
        except Exception: pass
        return {}
    def destroy(self): return {}
    # ---- net ----
    def _raw(self, method, url, body, deadline, extra=None):
        left = deadline - time.time()
        if left <= 0.5: raise TimeoutError('timeout')
        hdr = {'User-Agent': UA, 'Referer': 'https://huangguoai.com/',
               'Accept': 'application/json', 'Accept-Language': 'zh-CN,zh;q=0.9'}
        data = None
        if body is not None:
            data = json.dumps(body).encode(); hdr['Content-Type'] = 'application/json'
        if extra: hdr.update(extra)
        req = urllib.request.Request(url, data=data, headers=hdr, method=method)
        with urllib.request.urlopen(req, timeout=min(6, left), context=_SSL) as r:
            raw = r.read()
            if r.headers.get('Content-Encoding') == 'gzip':
                try: raw = gzip.decompress(raw)
                except Exception: pass
            return raw.decode('utf-8', 'ignore')
    def _discover(self, deadline):
        out = []
        for pub in ('https://huang-guo.pages.dev', 'https://huangguoai.pages.dev'):
            try:
                page = self._raw('GET', pub + '/', None, deadline)
                m = re.search(r'src="\.?/?(publish\.js[^"]*)"', page)
                if not m: continue
                js = self._raw('GET', pub + '/' + m.group(1), None, deadline)
                def lst(name):
                    mm = re.search(r'\b(?:var|let|const)\s+' + name + r'\s*=\s*\[([^\]]*)\]', js)
                    return [x.strip(' \'"').lower() for x in re.findall(r'["\'][^"\']+["\']', mm.group(1))] if mm else []
                pres = [p for p in lst('subdomains') if re.match(r'^[a-z0-9]{1,32}$', p)]
                doms = [d for d in lst('urls') if d in ('yvpasnlo.cc', 'yixwiihcd.cc')]
                for i, p in enumerate(pres[:8]):
                    if doms: out.append('https://%s.%s' % (p, doms[i % len(doms)]))
                if out: break
            except Exception:
                continue
        return out
    def _api(self, method, path, body=None, deadline=None):
        deadline = deadline or (time.time() + 13)
        bases = ([self._base] if self._base else []) + [b for b in BASES if b != self._base]
        last = None
        for base in bases:
            if time.time() > deadline - 0.5: break
            try:
                txt = self._raw(method, base + path, body, deadline)
                j = json.loads(txt)
                if isinstance(j, dict) and j.get('status') == 1:
                    self._base = base
                    return j.get('data')
                last = (j or {}).get('msg') or 'status!=1'
            except Exception as e:
                last = e
        # 插件 public 明文信封兜底 (仅 GET)
        if method == 'GET':
            q = path
            if '?' in q:
                p, qs = q.split('?', 1)
                q = p + '?' + '&'.join(sorted(qs.split('&')))
            for base in bases[:3]:
                if time.time() > deadline - 0.5: break
                try:
                    txt = self._raw('POST', base + '/api/public/request',
                                    {'method': 'GET', 'path': q, 'body': '', 'content_type': ''},
                                    deadline, {'X-HG-Public-JSON': '1'})
                    j = json.loads(txt)
                    if isinstance(j, dict) and j.get('status') == 1:
                        self._base = base
                        return j.get('data')
                except Exception as e:
                    last = e
        # 全挂: 发布页发现新镜像再试一轮
        for base in self._discover(deadline):
            if base in bases or time.time() > deadline - 0.5: continue
            try:
                txt = self._raw(method, base + path, body, deadline)
                j = json.loads(txt)
                if isinstance(j, dict) and j.get('status') == 1:
                    self._base = base
                    return j.get('data')
            except Exception as e:
                last = e
        raise RuntimeError('黄果AI线路暂不可用: %s' % last)
    # ---- helpers ----
    def _banned(self, s):
        s = (s or '').lower()
        return any(b in s for b in BAN)
    def _pic(self, pic):
        p = html.unescape(str(pic or '')).strip()
        if not p or p.startswith('data:'): return ''
        if re.search(r'https?://pic\.[^/]+/', p):
            p = p.replace('pic.qnlycc.cn', 'pic.hfdqcn.cn')
            try:
                base = self.getProxyUrl()
            except Exception:
                base = ''
            if base:
                return base + '&action=pic&url=' + quote_plus(p) + '&f=cover.jpg'
        return p
    def _item(self, n, kind='v'):
        title = str(n.get('title') or '').strip()
        if not title or self._banned(title) or not n.get('id'): return None
        total = n.get('episode_count') or 0
        remark = ''
        if kind == 'v' and total:
            remark = ('全%s集' % total) if n.get('is_finished') else ('更新至%s集' % total)
        elif n.get('score'):
            remark = '%s分' % n['score']
        return {'vod_id': '%s:%s' % (kind, n['id']), 'vod_name': title,
                'vod_pic': self._pic(n.get('cover')), 'vod_remarks': remark,
                'vod_content': str(n.get('description') or n.get('desc') or '')}
    def _diag(self, msg):
        return [{'vod_id': 'diag', 'vod_name': '⚠ ' + msg, 'vod_pic': '',
                 'vod_remarks': '诊断', 'vod_content': msg}]
    def _list(self, path, kind='v'):
        deadline = time.time() + 13
        try:
            data = self._api('GET', path, deadline=deadline) or {}
        except Exception as e:
            self._err = str(e)
            return self._diag(str(e)), 1
        items, seen = [], set()
        for n in data.get('items') or []:
            v = self._item(n, kind)
            if v and v['vod_id'] not in seen:
                seen.add(v['vod_id']); items.append(v)
        if not items:
            return self._diag('黄果AI本页无内容'), 1
        pg = data.get('pagination') or {}
        pages = pg.get('pages') or pg.get('total_pages') or pg.get('last_page') or 0
        return items, int(pages) if pages else (999 if len(items) >= SIZE else 1)
    def _cat_path(self, tid, pg):
        if tid == 'hot': return '/api/videos?page=%d&size=%d&sort=hot' % (pg, SIZE)
        if tid == 'new': return '/api/videos?page=%d&size=%d&sort=new' % (pg, SIZE)
        if tid == 'original': return '/api/videos?is_original=1&page=%d&size=%d' % (pg, SIZE)
        if tid == 'posts': return '/api/posts?page=%d&size=%d' % (pg, SIZE)
        return '/api/videos/category/%s?page=%d&size=%d&sort=latest' % (quote(tid), pg, SIZE)
    # ---- TVBox ----
    def homeContent(self, filter=False):
        classes = [{'type_id': k, 'type_name': n} for k, n in CATS]
        lst, _ = self._list(self._cat_path('hot', 1))
        return {'class': classes, 'list': lst}
    def homeVideoContent(self):
        lst, _ = self._list(self._cat_path('hot', 1))
        return {'list': lst}
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        lst, pages = self._list(self._cat_path(tid or 'hot', pg),
                                'p' if tid == 'posts' else 'v')
        return {'list': lst, 'page': pg, 'pagecount': max(pages, pg),
                'limit': SIZE, 'total': max(pages, pg) * SIZE}
    def searchContent(self, key, quick, pg='1'):
        pg = int(pg or 1)
        if self._banned(key):
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': SIZE, 'total': 0}
        lst, pages = self._list('/api/search?q=%s&page=%d&size=%d&type=video'
                                % (quote(key), pg, SIZE))
        if lst and lst[0]['vod_id'] == 'diag':
            lst = []
        return {'list': lst, 'page': pg, 'pagecount': max(pages, pg),
                'limit': SIZE, 'total': max(pages, pg) * SIZE}
    def detailContent(self, ids):
        vid = str(ids[0] if ids else '')
        kind, _, sid = vid.partition(':')
        if not sid: kind, sid = 'v', vid
        deadline = time.time() + 13
        try:
            if kind == 'p':
                data = self._api('GET', '/api/posts/%s' % sid, deadline=deadline) or {}
                title = str(data.get('title') or sid)
                return {'list': [{'vod_id': vid, 'vod_name': title,
                        'vod_pic': self._pic(data.get('cover')),
                        'vod_remarks': '吃瓜视频',
                        'vod_content': str(data.get('desc') or ''),
                        'vod_play_from': '黄果AI专线',
                        'vod_play_url': '正片$p:%s:0' % sid}]}
            data = self._api('GET', '/api/videos/%s' % sid, deadline=deadline) or {}
        except Exception as e:
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ %s' % e, 'vod_pic': '',
                    'vod_remarks': '诊断', 'vod_content': str(e),
                    'vod_play_from': '黄果AI专线', 'vod_play_url': '暂无播放地址$diag'}]}
        eps = data.get('episodes') or []
        chapters = []
        for i, ep in enumerate(eps):
            no = i + 1
            if isinstance(ep, dict):
                try: no = int(ep.get('ep_num') or ep.get('ep') or no)
                except Exception: pass
            chapters.append('第%d集$v:%s:%d' % (no, sid, no))
        if not chapters:
            total = int(data.get('episode_count') or 1)
            chapters = ['第%d集$v:%s:%d' % (i, sid, i) for i in range(1, total + 1)]
        author = (data.get('author') or {}).get('name') or ''
        return {'list': [{'vod_id': vid,
                'vod_name': str(data.get('title') or sid),
                'vod_pic': self._pic(data.get('cover')),
                'vod_remarks': '全%d集' % len(chapters),
                'vod_content': str(data.get('description') or ''),
                'vod_actor': author,
                'vod_play_from': '黄果AI专线',
                'vod_play_url': '#'.join(chapters)}]}
    def playerContent(self, flag, id, vipFlags):
        m = re.match(r'^([vp]):(\d+):(\d+)$', str(id or ''))
        if not m:
            return {'parse': 0, 'url': '', 'header': {}}
        kind, sid, no = m.group(1), m.group(2), m.group(3)
        path = ('/api/posts/%s/playback' % sid if kind == 'p'
                else '/api/videos/%s/episodes/%s/playback' % (sid, no))
        try:
            data = self._api('POST', path, {}, deadline=time.time() + 13) or {}
        except Exception:
            return {'parse': 0, 'url': '', 'header': {}}
        media = ''
        streams = data.get('streams') or {}
        media = str(streams.get('main') or '')
        if not media:
            vids = data.get('videos') or []
            if vids and isinstance(vids[0], dict):
                media = str(vids[0].get('url') or '')
        media = html.unescape(media).replace('\\u0026', '&').replace('\\/', '/')
        header = {'Referer': 'https://huangguoai.com/', 'User-Agent': UA}
        cdn = data.get('cdn') or {}
        if cdn.get('authKey') and cdn.get('authValue'):
            header[str(cdn['authKey'])] = str(cdn['authValue'])
            header['x-cdn-app'] = str(cdn.get('app') or '150')
        return {'parse': 0, 'url': media, 'header': header}
    # ---- cover proxy ----
    def localProxy(self, param):
        param = param or {}
        url = unquote(str(param.get('url') or ''))
        if not re.search(r'https?://pic\.[^/]+/', url):
            return [404, 'text/plain; charset=utf-8', b'bad pic url']
        url = url.replace('pic.qnlycc.cn', 'pic.hfdqcn.cn')
        content = b''; last = None
        for _ in range(3):
            try:
                req = urllib.request.Request(url, headers={
                    'User-Agent': UA, 'Referer': 'https://huangguoai.com/'})
                with urllib.request.urlopen(req, timeout=8, context=_SSL) as r:
                    content = r.read()
                break
            except Exception as e:
                last = e
                partial = getattr(e, 'partial', b'') or b''
                if len(partial) > len(content):
                    content = partial
        if not content:
            return [502, 'text/plain; charset=utf-8', ('pic fetch error: %s' % last).encode()]
        if content[:2] == b'\xff\xd8' or content[:4] == b'\x89PNG':
            return [200, 'image/jpeg', content]
        try:
            data = content[:len(content) // 16 * 16]
            out = _aes_cbc_decrypt_nopad(data, b'f5d965df75336270', b'97b60394abc2fbe1')
            if out:
                pad = out[-1]
                if 1 <= pad <= 16 and out[-pad:] == bytes([pad]) * pad:
                    out = out[:-pad]
            if out[:2] == b'\xff\xd8' or out[:4] == b'\x89PNG':
                return [200, 'image/jpeg', out]
        except Exception:
            pass
        return [502, 'text/plain; charset=utf-8', b'pic decrypt failed']
    def proxy(self, param):
        return self.localProxy(param)
    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u
    def manualVideoCheck(self):
        return False
