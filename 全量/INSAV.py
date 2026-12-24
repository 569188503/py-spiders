#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
INSAV (insav.tv) TVBox py源 v20261224
来源: 用户给的插件 INSAV.js (insav.tv 混淆版), 逆协议移植:
接口 POST https://insav.tv/api/video/lists|info|getVideoUrl,
请求体 {"post-data": AES-256-CBC(base64)}: 明文 JSON
{site:1,device:1,timestamp:毫秒,...业务参数,encode_sign},
encode_sign = md5(参数按key排序 k=v&...&SIGN_KEY) hex,
AES key/SIGN_KEY/SUFFIX 照插件常量, IV = IV_BASE+SUFFIX;
响应 {data:base64密文,suffix} 用 IV_BASE+响应suffix 解密得
{code:1,data:...}; 头带 suffix/lang:en/Origin/Referer。
分类: 免费放送 (type=3) + 标签分类 (type=3+tag_id, 只出免费可播;
全站其余 private=2 需登录/VIP 播不了, 不拿来凑分类; 标签取免费池
实测有内容的: 巨乳/人妻/乱交/熟女/颜射/出轨/痴女/潮吹/美乳,
免费池轮换后某类暂时为空出诊断卡如实说明);
搜索走 lists keyword, 只收 private==0; 详情 /video/info (vid);
播放 /video/getVideoUrl 返回直链 (m3u8/mp4), header dict,
线路名 INSAV专线。封面: 插件的 workers.dev 图床已 404 (error 1042), 实测真图床
yik.yanyunhome.com 拼相对路径返回 data:image/jpeg;base64 文本,
故 vod_pic 走 localProxy 懒解码成 JPEG, 不内嵌。未成年过滤: 标题/标签/演员命中词表或标签 id=11
直接剔除 (插件只挡 id=11 与 loli, 本版扩词表)。
约束: init零网络, 构造预初始化不调init不崩, 13秒总时限,
接口失败重试3次 (站方偶发断流), 空结果诊断卡, 不拼假线路。
移动关VPN直连待手机验 (API/播放CDN/图床均为海外域名)。
"""
import sys, re, json, ssl, gzip, time, html, hashlib, base64
from urllib.parse import quote, quote_plus, unquote, urlparse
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

UA = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36'
API = 'https://insav.tv/api'
WEB = 'https://insav.tv'
IMG = 'https://yik.yanyunhome.com'
AES_KEY = b'0XxdjmI55ZjjqQLO3nI7gGqrBP0Vz9jS'
AES_IV_BASE = 'RWf23muavY'
SIGN_KEY = 'NRkw0g3iJLDvw5tJ5PuVt5276z0SOuyL'
SUFFIX = 'NWSdef'
CATS = [('free', '免费放送'), ('tag44', '巨乳'), ('tag107', '人妻'),
        ('tag100', '乱交'), ('tag108', '熟女'), ('tag121', '颜射'),
        ('tag75', '出轨'), ('tag119', '痴女'), ('tag125', '潮吹'),
        ('tag89', '美乳')]
BAN = ['萝莉', '未成年', '学生', '校园', '校服', '少女', '女学生',
       '女子高生', '女子校生', '女子○生', '女子〇生', 'jk', 'loli',
       'underage', 'school student', 'schoolgirl', 'teen']
BLOCKED_TAG_IDS = {11}
SIZE = 20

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
        self._cache = {}; self._api = API; self._err = ''
    def getName(self): return 'INSAV'
    def init(self, extend=''):
        self._cache = getattr(self, '_cache', {})
        self._api = getattr(self, '_api', API) or API
        self._err = ''
        try:
            if extend:
                e = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(e, dict) and e.get('host'):
                    h = str(e['host']).rstrip('/')
                    self._api = h if h.endswith('/api') else h + '/api'
        except Exception: pass
        return {}
    def destroy(self): return {}
    # ---- net ----
    def _post(self, path, params, deadline):
        """插件 api(): 签名 + AES 信封 POST, 响应 AES 解密。失败重试3次。"""
        last = None
        for _try in range(6):
            if _try:
                time.sleep(0.4)
            left = deadline - time.time()
            if left <= 0.5:
                break
            try:
                p = {'site': 1, 'device': 1, 'timestamp': int(time.time() * 1000)}
                if params:
                    p.update(params)
                sign_src = '&'.join('%s=%s' % (k, p[k]) for k in sorted(p)) + '&' + SIGN_KEY
                p['encode_sign'] = hashlib.md5(sign_src.encode('utf-8')).hexdigest()
                enc = base64.b64encode(_aes_cbc_encrypt(
                    json.dumps(p, separators=(',', ':')).encode('utf-8'),
                    AES_KEY, (AES_IV_BASE + SUFFIX).encode('utf-8'))).decode()
                body = json.dumps({'post-data': enc}).encode('utf-8')
                hdr = {'Content-Type': 'application/json', 'Accept': 'application/json',
                       'User-Agent': UA, 'Origin': WEB, 'Referer': WEB + '/',
                       'suffix': SUFFIX, 'lang': 'en'}
                req = urllib.request.Request(self._api + path, data=body,
                                             headers=hdr, method='POST')
                with urllib.request.urlopen(req, timeout=min(6, left), context=_SSL) as r:
                    if r.status != 200:
                        raise RuntimeError('HTTP %s' % r.status)
                    try:
                        raw = r.read()
                    except Exception as e:
                        raw = getattr(e, 'partial', b'') or b''
                        if not raw:
                            raise
                    if r.headers.get('Content-Encoding') == 'gzip':
                        try: raw = gzip.decompress(raw)
                        except Exception: pass
                if not raw:
                    raise RuntimeError('响应为空')
                j = json.loads(raw.decode('utf-8', 'ignore'))
                if isinstance(j, dict) and isinstance(j.get('data'), str) \
                        and isinstance(j.get('suffix'), str):
                    dec = _aes_cbc_decrypt(base64.b64decode(j['data']), AES_KEY,
                                           (AES_IV_BASE + j['suffix']).encode('utf-8'))
                    return json.loads(dec.decode('utf-8', 'ignore'))
                return j
            except Exception as e:
                last = e
        raise RuntimeError('INSAV接口不可用: %s' % (last or '超时'))
    # ---- helpers ----
    def _banned(self, s):
        s = str(s or '').lower()
        return any(b in s for b in BAN)
    def _pic(self, pic):
        p = html.unescape(str(pic or '')).strip()
        if not p or p.startswith('data:'):
            return ''
        if p.startswith('http://') or p.startswith('https://'):
            try:
                p = urlparse(p).path
            except Exception:
                pass
        p = p.lstrip('/')
        if not p:
            return ''
        url = IMG + '/' + p
        try:
            base = self.getProxyUrl()
        except Exception:
            base = ''
        if base:
            return base + '&action=pic&url=' + quote_plus(url) + '&f=cover.jpg'
        return url
    def _actor(self, n):
        a = (n or {}).get('actor')
        if isinstance(a, dict):
            return str(a.get('name') or '')
        if isinstance(a, list):
            return ', '.join(str(x.get('name')) for x in a
                             if isinstance(x, dict) and x.get('name'))
        return str(a or '')
    def _tags(self, n):
        out = []
        for t in (n or {}).get('tags') or []:
            if not isinstance(t, dict):
                continue
            name = str(t.get('name') or '').strip()
            if not name:
                continue
            try:
                if int(t.get('id')) in BLOCKED_TAG_IDS:
                    return None
            except Exception:
                pass
            if self._banned(name):
                return None
            out.append(name)
        return out
    def _item(self, n):
        if not isinstance(n, dict) or not n.get('id'):
            return None
        title = str(n.get('title') or '').strip()
        actor = self._actor(n)
        if not title or self._banned(title) or self._banned(actor):
            return None
        try:
            if int(n.get('private') or 0) != 0:
                return None
        except Exception:
            pass
        remark = str(n.get('play') or '').strip()
        if actor:
            remark = (remark + ' ' + actor).strip()
        return {'vod_id': str(n['id']), 'vod_name': title,
                'vod_pic': self._pic(n.get('thumb') or n.get('preview')),
                'vod_remarks': remark, 'vod_content': ''}
    def _diag(self, msg):
        return [{'vod_id': 'diag', 'vod_name': '⚠ ' + msg, 'vod_pic': '',
                 'vod_remarks': '诊断', 'vod_content': msg}]
    def _list(self, params, deadline):
        r = self._post('/video/lists', params, deadline) or {}
        d = r.get('data') if isinstance(r.get('data'), dict) else {}
        rows = d.get('data') if isinstance(d.get('data'), list) else []
        items, seen = [], set()
        for n in rows:
            v = self._item(n)
            if v and v['vod_id'] not in seen:
                seen.add(v['vod_id']); items.append(v)
        try:
            last = int(d.get('last_page') or 1)
        except Exception:
            last = 1
        return items, max(last, 1)
    # ---- TVBox ----
    def homeContent(self, filter=False):
        classes = [{'type_id': k, 'type_name': n} for k, n in CATS]
        try:
            lst, _ = self._list({'type': '3', 'page': 1, 'limit': SIZE},
                                time.time() + 13)
            if not lst:
                lst = self._diag('INSAV本页无内容')
        except Exception as e:
            self._err = str(e); lst = self._diag(str(e))
        return {'class': classes, 'list': lst}
    def homeVideoContent(self):
        try:
            lst, _ = self._list({'type': '3', 'page': 1, 'limit': SIZE},
                                time.time() + 13)
            return {'list': lst or self._diag('INSAV本页无内容')}
        except Exception as e:
            return {'list': self._diag(str(e))}
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        tid = str(tid or 'free')
        params = {'type': '3', 'page': pg, 'limit': SIZE}
        if tid.startswith('tag') and tid[3:].isdigit():
            params['tag_id'] = int(tid[3:])
        elif tid != 'free':
            return {'list': [], 'page': pg, 'pagecount': pg,
                    'limit': SIZE, 'total': 0}
        try:
            lst, pages = self._list(params, time.time() + 13)
        except Exception as e:
            self._err = str(e)
            return {'list': self._diag(str(e)) if pg == 1 else [],
                    'page': pg, 'pagecount': pg, 'limit': SIZE, 'total': 0}
        if not lst and pg == 1:
            lst = self._diag('该分类暂无免费视频(免费池轮换中)')
        return {'list': lst, 'page': pg, 'pagecount': pages,
                'limit': SIZE, 'total': pages * SIZE}
    def searchContent(self, key, quick, pg='1'):
        pg = int(pg or 1)
        key = str(key or '').strip()
        if not key or self._banned(key):
            return {'list': [], 'page': pg, 'pagecount': 1,
                    'limit': SIZE, 'total': 0}
        try:
            lst, pages = self._list({'keyword': key, 'page': pg, 'limit': SIZE},
                                    time.time() + 13)
        except Exception:
            return {'list': [], 'page': pg, 'pagecount': 1,
                    'limit': SIZE, 'total': 0}
        return {'list': lst, 'page': pg, 'pagecount': max(pages, pg),
                'limit': SIZE, 'total': max(pages, pg) * SIZE}
    def detailContent(self, ids):
        vid = str(ids[0] if ids else '').split('$')[-1].strip()
        if not re.match(r'^\d+$', vid):
            return {'list': [{'vod_id': vid or 'diag', 'vod_name': '⚠ 无效的影片 ID',
                    'vod_pic': '', 'vod_remarks': '诊断', 'vod_content': '无效的影片 ID',
                    'vod_play_from': 'INSAV专线', 'vod_play_url': '暂无播放地址$diag'}]}
        try:
            r = self._post('/video/info', {'vid': int(vid)}, time.time() + 13) or {}
        except Exception as e:
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ %s' % e, 'vod_pic': '',
                    'vod_remarks': '诊断', 'vod_content': str(e),
                    'vod_play_from': 'INSAV专线', 'vod_play_url': '暂无播放地址$diag'}]}
        if r.get('code') != 1 or not isinstance(r.get('data'), dict):
            return {'list': [{'vod_id': vid, 'vod_name': vid, 'vod_pic': '',
                    'vod_remarks': '诊断',
                    'vod_content': str(r.get('msg') or '详情接口无数据'),
                    'vod_play_from': 'INSAV专线', 'vod_play_url': '暂无播放地址$diag'}]}
        d = r['data']
        title = str(d.get('title') or '').strip()
        mash = str(d.get('mash') or '').strip()
        if mash and not title.lower().startswith(mash.lower()):
            title = (mash + ' ' + title).strip()
        tags = self._tags(d)
        actor = self._actor(d)
        if self._banned(title) or self._banned(actor) or tags is None:
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ 该内容已过滤',
                    'vod_pic': '', 'vod_remarks': '诊断', 'vod_content': '该内容已过滤',
                    'vod_play_from': 'INSAV专线', 'vod_play_url': '暂无播放地址$diag'}]}
        pub = d.get('publisher')
        pub = str(pub.get('name') or '') if isinstance(pub, dict) else str(pub or '')
        desc = []
        if d.get('description'):
            desc.append(str(d['description']).strip())
        if tags:
            desc.append('分类: ' + ', '.join(tags))
        if pub:
            desc.append('出品: ' + pub)
        if d.get('publish_date'):
            desc.append('发布: ' + str(d['publish_date']))
        remark = str(d.get('duration') or d.get('play') or '')
        return {'list': [{'vod_id': str(d.get('id') or vid),
                'vod_name': title or vid,
                'vod_pic': self._pic(d.get('thumb') or d.get('preview')),
                'vod_remarks': remark,
                'vod_content': '\n'.join(x for x in desc if x),
                'vod_actor': actor,
                'vod_play_from': 'INSAV专线',
                'vod_play_url': '正片$%s' % (d.get('id') or vid)}]}
    def playerContent(self, flag, id, vipFlags):
        vid = str(id or '').split('$')[-1].strip()
        if not re.match(r'^\d+$', vid):
            return {'parse': 0, 'url': '', 'header': {}}
        try:
            r = self._post('/video/getVideoUrl', {'vid': int(vid)},
                           time.time() + 13) or {}
        except Exception:
            return {'parse': 0, 'url': '', 'header': {}}
        if r.get('code') != 1:
            return {'parse': 0, 'url': '', 'header': {}}
        media = html.unescape(str(r.get('data') or '')).strip()
        media = media.replace('\\u0026', '&').replace('\\/', '/')
        if not media.startswith('http'):
            return {'parse': 0, 'url': '', 'header': {}}
        return {'parse': 0, 'url': media,
                'header': {'User-Agent': UA, 'Referer': WEB + '/',
                           'Origin': WEB}}
    def localProxy(self, param):
        param = param or {}
        url = unquote(str(param.get('url') or ''))
        if not url.startswith(IMG + '/'):
            return [404, 'text/plain; charset=utf-8', b'bad pic url']
        content = b''; last = None
        # 壳内 fetch 优先 (沙箱 urllib 对图床 TLS 握手超时, curl/壳栈可通)
        try:
            fetch = getattr(self, 'fetch', None)
            if fetch:
                r = fetch(url, headers={'User-Agent': UA, 'Referer': WEB + '/'},
                          timeout=8)
                content = getattr(r, 'content', b'') or b''
                if isinstance(content, str):
                    content = content.encode()
        except Exception as e:
            last = e; content = b''
        for _ in range(2):
            if content:
                break
            try:
                req = urllib.request.Request(url, headers={
                    'User-Agent': UA, 'Referer': WEB + '/'})
                with urllib.request.urlopen(req, timeout=6, context=_SSL) as r:
                    try:
                        content = r.read()
                    except Exception as e:
                        content = getattr(e, 'partial', b'') or b''
                        if not content:
                            raise
                break
            except Exception as e:
                last = e
        if not content:
            return [502, 'text/plain; charset=utf-8',
                    ('pic fetch error: %s' % last).encode()]
        if content[:2] == b'\xff\xd8' or content[:4] == b'\x89PNG':
            return [200, 'image/jpeg', content]
        try:
            txt = content.decode('utf-8', 'ignore').strip()
            if txt.startswith('data:') and ',' in txt:
                out = base64.b64decode(txt.split(',', 1)[1])
                if out[:2] == b'\xff\xd8' or out[:4] == b'\x89PNG':
                    return [200, 'image/jpeg', out]
        except Exception:
            pass
        return [502, 'text/plain; charset=utf-8', b'pic decode failed']
    def proxy(self, param):
        return self.localProxy(param)
    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u
    def manualVideoCheck(self):
        return False
