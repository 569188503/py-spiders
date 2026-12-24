#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
汤头条 TVBox py源 v20261224ad (接口版, 精简分类只留免费)
2026-12-24 追到底: 网页版 m.tangttiao.cc 在 Cloudflare 后按客户端指纹拦
python 栈, 手机 HTTP 466 空响应 (https/http 都拦, VPN 开也拦), 蝴蝶插件
原生 OkHttp 不拦所以有内容, TVBox 壳 fetch 也是 python 救不了。
改走汤头条 App 接口 (流苏 csdown 模板同款协议): 主机 dpi4/dpi3.tbrapi.org
/pwa.php/api/*, 请求体 AES-256-CFB 加密 hex + md5(sha256) 签名,
响应 data 同法解密。http 主机实测完整 (https 高频 IncompleteRead 截断,
只作兜底)。接口不走 CF 指纹, urllib 直通。
2026-12-24 VM实测: recommend 10条/页, featuredzpc 制片厂30条,
featured tabId 今日头条11/最新10/日韩1/欧美2/动漫CG12/经典三级5/国产4
(旧版tab4/tab5标反已纠正; list_original只回1条不用), 精选推荐list_feature,
精选板块element/list_more, 合集compilation, 每日topic, 小视频smallVideoByTag。
分类精简: 只留顶部板块28个 (推荐/制片厂/精选推荐/合集/每日/今日头条/
最新/国产/日韩/欧美/经典三级/动漫CG/小视频6标签/精选10板块),
getStyle子分类不再平铺 (662个太多, 用户2026-12-24要求精简)。
MvSearch/search真搜索。
付费不要, 只留免费完整 (用户2026-12-24): 列表/搜索/合集选集全过滤
isfree!=1或coins>0的金币片, 详情/播放遇付费片直接拒绝不给试看。
过滤后一页太少时同板块多扫几页凑免费 (壳页码映射原始页块防重复)。
播放: 免费片 source_240 等为正片 m3u8 (bustvg.cn CDN, auth_key 签名,
现取不缓存)。封面 xafakw 图床 AES-128-CBC 加密字节,
localProxy 解密出真 JPEG。纯 Python AES 兜底 (140KB 响应约1.5秒),
Crypto/javax 存在时自动用快的。
约束: init零网络, 不调init不崩, home静态分类+list, 诊断卡带ad版+失败原因,
header dict, 线路名汤头条专线, 未成年词过滤分类/标题/搜索, 封面不内嵌。
域名轮换 ext 传 {"host":"http://新主机"}。旧网页版19位收藏 id 不通用。
移动关VPN直连待手机验 (接口主机境外, VM验不出移动拦不拦)。
"""
import sys, re, json, ssl, time, html, hashlib
import urllib.request, urllib.parse
from urllib.parse import quote, quote_plus, unquote
sys.path.append('..')
try:
    _SSL = ssl.create_default_context(); _SSL.check_hostname = False; _SSL.verify_mode = ssl.CERT_NONE
except Exception:
    _SSL = None
try:
    from base.spider import Spider as _Base
except Exception:
    class _Base: pass

UA = 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36'
HOSTS = ['http://dpi4.tbrapi.org', 'http://dpi3.tbrapi.org',
         'https://dpi4.tbrapi.org', 'https://dpi3.tbrapi.org']
API_KEY = b'7205a6c3883caf95b52db5b534e12ec3'
API_IV = b'81d7beac44a86f43'
PIC_KEY = b'f5d965df75336270'
PIC_IV = b'97b60394abc2fbe1'
BASE_PAYLOAD = {"system_oauth_type": "pwa",
                "system_oauth_id": "DJ1iNBf5HiuIjSs7_1715823105441",
                "system_oauth_new_id": "", "system_version": "3.0.1",
                "system_app_type": "", "system_build": "", "system_build_id": ""}
BAN = ['萝莉', '未成年', '学生', '校园', '校服', '校花', '少女', '嫩妹',
       '幼女', '儿童', '小学生', '初中', '高中', 'jk', 'loli', 'underage', 'teen', '正太']
TOP_CATS = [('rec', '推荐'), ('zpc', '制片厂'), ('feature', '精选推荐'),
        ('heji', '合集'), ('everyday', '每日'), ('tab11', '今日头条'),
        ('tab10', '最新'), ('tab4', '国产'), ('tab1', '日韩'), ('tab2', '欧美'),
        ('tab5', '经典三级'), ('tab12', '动漫CG'),
        ('small_recommend', '小视频·推荐'), ('small_newest', '小视频·最新'),
        ('small_hottest', '小视频·最热'), ('small_原创', '小视频·原创'),
        ('small_自拍', '小视频·自拍'), ('small_诱惑女神', '小视频·诱惑女神'),
        ('elem4', '精选·热门精品好片'), ('elem8', '精选·大神硬核抄底偷拍'),
        ('elem7', '精选·真实家庭乱伦'), ('elem13', '精选·丰臀巨乳'),
        ('elem2', '精选·绝美网黄福利'), ('elem3', '精选·次元女神'),
        ('elem12', '精选·反差女神流出'), ('elem9', '精选·高颜值极品主播秀'),
        ('elem10', '精选·户外激情野战'), ('elem11', '精选·极品母狗调教')]
# 分类只留顶部板块28个 (style子分类handler保留兼容旧收藏)
CATS = TOP_CATS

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



# ---- AES CFB/CBC (Crypto/javax 优先, 纯 Python 兜底) ----
def _aes_cfb(data, key, iv, encrypt):
    data, key, iv = bytes(data), bytes(key), bytes(iv)
    try:
        from Crypto.Cipher import AES
        c = AES.new(key, AES.MODE_CFB, iv=iv, segment_size=128)
        return c.encrypt(data) if encrypt else c.decrypt(data)
    except Exception:
        pass
    try:
        from java import jclass
        Cipher = jclass("javax.crypto.Cipher")
        SecretKeySpec = jclass("javax.crypto.spec.SecretKeySpec")
        IvParameterSpec = jclass("javax.crypto.spec.IvParameterSpec")
        c = Cipher.getInstance("AES/CFB/NoPadding")
        c.init(1 if encrypt else 2, SecretKeySpec(key, "AES"), IvParameterSpec(iv))
        return bytes(c.doFinal(data))
    except Exception:
        pass
    rk, nr = _aes_expand_key(key)
    out = bytearray(); prev = iv
    for off in range(0, len(data), 16):
        ks = _aes_enc_block_py(prev, rk, nr)
        blk = data[off:off + 16]
        res = bytes(blk[i] ^ ks[i] for i in range(len(blk)))
        out.extend(res)
        if len(blk) == 16:
            prev = res if encrypt else blk
    return bytes(out)

def _aes_cbc_dec_nopad(data, key, iv):
    data, key, iv = bytes(data), bytes(key), bytes(iv)
    n = len(data) // 16 * 16
    data = data[:n]
    if not data:
        return b''
    try:
        from Crypto.Cipher import AES
        return AES.new(key, AES.MODE_CBC, iv).decrypt(data)
    except Exception:
        pass
    try:
        from java import jclass
        Cipher = jclass("javax.crypto.Cipher")
        SecretKeySpec = jclass("javax.crypto.spec.SecretKeySpec")
        IvParameterSpec = jclass("javax.crypto.spec.IvParameterSpec")
        c = Cipher.getInstance("AES/CBC/NoPadding")
        c.init(2, SecretKeySpec(key, "AES"), IvParameterSpec(iv))
        return bytes(c.doFinal(data))
    except Exception:
        pass
    rk, nr = _aes_expand_key(key)
    out = bytearray(); prev = iv
    for off in range(0, len(data), 16):
        blk = data[off:off + 16]
        d = _aes_dec_block_py(blk, rk, nr)
        out.extend(bytes(d[i] ^ prev[i] for i in range(16)))
        prev = blk
    return bytes(out)


class Spider(_Base):
    def __init__(self):
        self._host = ''; self._err = ''; self._cache = {}
    def getName(self): return '汤头条'
    def init(self, extend=''):
        if not hasattr(self, '_cache'): self._cache = {}
        self._err = ''
        try:
            if extend:
                e = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(e, dict) and e.get('host'):
                    self._host = str(e['host']).rstrip('/')
        except Exception: pass
        return {}
    def destroy(self): return {}
    # ---- API ----
    def _post_raw(self, url, body, deadline):
        left = deadline - time.time()
        if left <= 1: raise TimeoutError('timeout')
        req = urllib.request.Request(url, data=body, method='POST', headers={
            'User-Agent': UA, 'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json, text/plain, */*'})
        chunks = []
        with urllib.request.urlopen(req, timeout=min(15, left), context=_SSL) as r:
            if r.status >= 400:
                raise RuntimeError('http %d' % r.status)
            while True:
                try: c = r.read(65536)
                except Exception as e:
                    part = getattr(e, 'partial', b'') or b''
                    if part: chunks.append(part)
                    break
                if not c: break
                chunks.append(c)
        raw = b''.join(chunks)
        if not raw: raise RuntimeError('empty response')
        return raw.decode('utf-8', 'ignore')
    def _api(self, path, payload, deadline=None):
        deadline = deadline or (time.time() + 20)
        key = path + json.dumps(payload, sort_keys=True, ensure_ascii=False)
        cache = getattr(self, '_cache', None)
        if cache is None: cache = self._cache = {}
        hit = cache.get(key)
        if hit and time.time() - hit[0] < 90:
            return hit[1]
        data0 = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
        enc = _aes_cfb(data0.encode(), API_KEY, API_IV, True).hex().upper()
        hosts = ([self._host] if getattr(self, '_host', '') else []) + \
                [h for h in HOSTS if h != getattr(self, '_host', '')]
        errs = []
        for host in hosts:
            if time.time() > deadline - 1: break
            t = int(time.time())
            sign_src = 'client=pwa&data=%s&timestamp=%d%s' % (enc, t, API_KEY.decode())
            sign = hashlib.md5(hashlib.sha256(sign_src.encode()).hexdigest().encode()).hexdigest()
            body = urllib.parse.urlencode(
                {'client': 'pwa', 'timestamp': t, 'data': enc, 'sign': sign}).encode()
            try:
                txt = self._post_raw(host + path, body, deadline)
                j = json.loads(txt)
                if j.get('errcode') not in (0, '0', None):
                    raise RuntimeError('errcode %s' % j.get('errcode'))
                plain = _aes_cfb(bytes.fromhex(j['data']), API_KEY, API_IV, False)
                out = json.loads(plain.decode('utf-8', 'ignore'))
            except Exception as e:
                errs.append('%s:%s:%s' % (host.replace('://', ':'), type(e).__name__, str(e)[:60]))
                continue
            self._host = host
            cache[key] = (time.time(), out)
            return out
        raise RuntimeError('汤头条接口暂不可用 (%s)' % '; '.join(errs[:6]))
    def _payload(self, **kw):
        d = dict(BASE_PAYLOAD); d.update(kw); return d
    # ---- helpers ----
    def _banned(self, s):
        s = (s or '').lower()
        return any(b in s for b in BAN)
    def _diag(self, msg):
        self._err = msg
        return [{'vod_id': 'diag:' + quote(msg, safe=''),
                 'vod_name': '⚠[ad版] ' + msg, 'vod_pic': '',
                 'vod_remarks': '点开看失败原因', 'vod_content': msg}]
    def _pic_url(self, it):
        pic = ''
        raw = it.get('thumb_cover_str') or it.get('thumb_cover') or ''
        if isinstance(raw, dict):
            pic = raw.get('360') or raw.get('ori') or raw.get('720') or ''
        elif isinstance(raw, str) and raw:
            try:
                o = json.loads(raw)
                pic = o.get('360') or o.get('ori') or o.get('720') or raw
            except Exception:
                pic = raw
        pic = html.unescape(str(pic or '')).replace('\\/', '/').strip()
        if not pic.startswith('http'):
            return ''
        try: proxy = self.getProxyUrl()
        except Exception: proxy = ''
        if proxy:
            return proxy + '&action=pic&url=' + quote_plus(pic) + '&f=cover.jpg'
        return pic
    def _is_free(self, it):
        # 只留免费完整: isfree=1 且 coins=0, 其余 (含字段缺失) 一律付费过滤
        try: coins = int(it.get('coins') or 0)
        except Exception: coins = 1
        return it.get('isfree') in (1, '1', True) and coins == 0
    def _remark(self, it):
        parts = []
        if it.get('duration_str'): parts.append(str(it['duration_str']))
        parts.append('免费完整')
        return ' '.join(parts)
    def _cards(self, lst):
        items, seen = [], set()
        for it in lst or []:
            if not isinstance(it, dict): continue
            vid = str(it.get('id') or '')
            title = re.sub(r'\s+', ' ', html.unescape(str(it.get('title') or ''))).strip()
            if not vid or not title or vid in seen or self._banned(title):
                continue
            if not self._is_free(it):
                continue  # 付费不要, 只留免费完整
            seen.add(vid)
            items.append({'vod_id': vid, 'vod_name': title,
                          'vod_pic': self._pic_url(it),
                          'vod_remarks': self._remark(it), 'vod_content': ''})
        return items
    def _list_api(self, path, payload, pg, expect, scan=1, target=12):
        # 过滤付费后一页免费太少: 同板块多扫 scan 个原始页凑 target 条。
        # 壳页码 pg 映射原始页块 [(pg-1)*scan+1 .. pg*scan], 翻页不重复。
        items, seen, more, err = [], set(), False, ''
        for i in range(max(1, scan)):
            raw_pg = (pg - 1) * scan + 1 + i
            pl = dict(payload)
            pl['page'] = raw_pg if isinstance(payload.get('page'), int) else str(raw_pg)
            try:
                out = self._api(path, pl)
            except Exception as e:
                err = str(e)
                break
            data = out.get('data')
            lst = data.get('list') if isinstance(data, dict) else data
            lst = lst if isinstance(lst, list) else []
            for card in self._cards(lst):
                if card['vod_id'] not in seen:
                    seen.add(card['vod_id']); items.append(card)
            more = len(lst) >= max(1, expect // 2)
            if not more or len(items) >= target:
                break
        if not items:
            if err and pg <= 1:
                return self._diag(err), 1
            if pg <= 1:
                return self._diag('汤头条本页无免费完整内容'), (999 if more else 1)
            return [], (999 if more else pg)
        return items, (999 if more else pg)
    # ---- TVBox ----
    def homeContent(self, filter=False):
        classes = [{'type_id': k, 'type_name': n} for k, n in CATS]
        lst, _ = self._list_api('/pwa.php/api/MvList/recommend',
                                self._payload(page='1', _t='1'), 1, 10, scan=3)
        return {'class': classes, 'list': lst}
    def homeVideoContent(self):
        lst, _ = self._list_api('/pwa.php/api/MvList/recommend',
                                self._payload(page='1', _t='1'), 1, 10, scan=3)
        return {'list': lst}
    def _compilation_cards(self, pg):
        try:
            out = self._api('/pwa.php/api/compilation/list',
                            self._payload(page=str(pg), sort='new'))
        except Exception as e:
            return (self._diag(str(e)), 1) if pg <= 1 else ([], pg)
        lst = out.get('data') if isinstance(out.get('data'), list) else []
        items = []
        for it in lst:
            if not isinstance(it, dict): continue
            title = re.sub(r'\s+', ' ', html.unescape(str(it.get('title') or ''))).strip()
            if not it.get('id') or not title or self._banned(title): continue
            pic = str(it.get('image_url') or it.get('image') or '')
            card = {'vod_id': 'comp:%s' % it['id'], 'vod_name': title,
                    'vod_pic': self._pic_url({'thumb_cover_str': pic}),
                    'vod_remarks': '合集·只留免费完整',
                    'vod_content': str(it.get('date') or '')}
            items.append(card)
        if not items:
            return (self._diag('汤头条合集本页无内容'), 1) if pg <= 1 else ([], pg)
        return items, (999 if len(lst) >= 10 else pg)
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1); tid = str(tid or 'rec')
        if tid == 'rec':
            lst, pages = self._list_api('/pwa.php/api/MvList/recommend',
                                        self._payload(page=str(pg), _t='1'), pg, 10, scan=3)
        elif tid == 'zpc':
            lst, pages = self._list_api('/pwa.php/api/MvList/featuredzpc',
                                        self._payload(page=str(pg), _t='1'), pg, 30, scan=2)
        elif tid == 'feature':
            lst, pages = self._list_api('/pwa.php/api/MvList/list_feature',
                                        self._payload(page=pg, _t=1, system_token=None), pg, 30, scan=3)
        elif tid == 'heji':
            lst, pages = self._compilation_cards(pg)
        elif tid == 'everyday':
            lst, pages = self._list_api('/pwa.php/api/topic/feature',
                                        self._payload(page=str(pg)), pg, 3, scan=3)
        elif tid.startswith('small_'):
            lst, pages = self._list_api('/pwa.php/api/MvList/smallVideoByTag',
                                        self._payload(page=pg, size=10, limit=10,
                                                      tag=tid[6:], system_token=''), pg, 10)
        elif tid.startswith('elem') and tid[4:].isdigit():
            lst, pages = self._list_api('/pwa.php/api/element/list_more',
                                        self._payload(id=tid[4:], sort='new',
                                                      page=str(pg)), pg, 30, scan=3)
        elif tid.startswith('tab') and tid[3:].isdigit():
            lst, pages = self._list_api('/pwa.php/api/MvList/featured',
                                        self._payload(page=str(pg), tabId=tid[3:]), pg, 10, scan=3)
        elif tid.startswith('style') and tid[5:].isdigit():
            lst, pages = self._list_api('/pwa.php/api/MvList/style',
                                        self._payload(page=str(pg), size='30',
                                                      id=tid[5:], orderBy='id'), pg, 30, scan=2)
        else:
            lst = self._diag('汤头条无此分类: %s' % tid) if pg <= 1 else []
            pages = pg
        return {'list': lst, 'page': pg, 'pagecount': pages,
                'limit': 30, 'total': pages * 30}
    def searchContent(self, key, quick, pg='1'):
        pg = int(pg or 1)
        key = re.sub(r'\s+', ' ', str(key or '')).strip()
        if not key or self._banned(key):
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': 10, 'total': 0}
        payload = self._payload(page=pg, size=30, limit=30, keyword=key,
                                type='long', system_token='')
        lst, pages = self._list_api('/pwa.php/api/MvSearch/search', payload, pg, 30)
        return {'list': lst, 'page': pg, 'pagecount': pages,
                'limit': 30, 'total': pages * 30}
    def _detail(self, vid):
        out = self._api('/pwa.php/api/MvDetail/detail', self._payload(id=str(vid)),
                        time.time() + 20)
        det = (out.get('data') or {}).get('detail') if isinstance(out.get('data'), dict) else None
        if not isinstance(det, dict) or not det.get('title'):
            raise RuntimeError('站点上找不到这部片了')
        return det
    def _compilation_detail(self, cid):
        try:
            out = self._api('/pwa.php/api/compilation/mvlist',
                            self._payload(limit='50', id=str(cid), page='1',
                                          system_token=''), time.time() + 20)
        except Exception as e:
            return {'list': [{'vod_id': 'comp:' + cid, 'vod_name': '⚠ %s' % e,
                    'vod_pic': '', 'vod_remarks': '诊断', 'vod_content': str(e),
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        lst = out.get('data') if isinstance(out.get('data'), list) else []
        rows = []
        for it in lst:
            if not isinstance(it, dict) or not it.get('id'): continue
            title = re.sub(r'[\s$#]+', ' ', html.unescape(str(it.get('title') or ''))).strip()
            if not title or self._banned(title): continue
            if not self._is_free(it):
                continue  # 付费不要
            rows.append('免费完整·%s$%s' % (title[:24], it['id']))
        eps = rows or ['本合集无免费完整$diag']
        pic = self._pic_url(lst[0]) if lst else ''
        return {'list': [{'vod_id': 'comp:' + cid, 'vod_name': '汤头条合集',
                'vod_pic': pic, 'vod_remarks': '免费完整%d条' % len(rows),
                'vod_content': '只留免费完整, 付费已过滤',
                'vod_play_from': '汤头条专线', 'vod_play_url': '#'.join(eps)}]}
    def detailContent(self, ids):
        vid = str(ids[0] if ids else '')
        if vid.startswith('diag'):
            msg = unquote(vid[5:]) if vid.startswith('diag:') else (getattr(self, '_err', '') or '列表取不到')
            return {'list': [{'vod_id': 'diag', 'vod_name': '⚠[ad版] 汤头条列表取不到',
                    'vod_pic': '', 'vod_remarks': '诊断详情', 'vod_content': msg,
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        if vid.startswith('comp:') and vid[5:].isdigit():
            return self._compilation_detail(vid[5:])
        if not vid.isdigit() or len(vid) > 12:
            return {'list': [{'vod_id': 'diag', 'vod_name': '⚠ 汤头条旧收藏已失效',
                    'vod_pic': '', 'vod_remarks': '诊断',
                    'vod_content': '旧版收藏 id 与新接口不通用, 返回列表重新点一次',
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        try:
            det = self._detail(vid)
        except Exception as e:
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ %s' % e, 'vod_pic': '',
                    'vod_remarks': '诊断', 'vod_content': str(e),
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        title = re.sub(r'\s+', ' ', html.unescape(str(det.get('title') or ''))).strip()
        if self._banned(title):
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ 汤头条本片已过滤',
                    'vod_pic': '', 'vod_remarks': '诊断', 'vod_content': '',
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        if not self._is_free(det):
            return {'list': [{'vod_id': vid, 'vod_name': title,
                    'vod_pic': self._pic_url(det), 'vod_remarks': '付费已过滤',
                    'vod_content': '付费不要, 只留免费完整',
                    'vod_play_from': '汤头条专线',
                    'vod_play_url': '付费已过滤$diag'}]}
        eps = []
        for label, field in (('正片240p', 'source_240'), ('正片480p', 'source_480'),
                             ('正片720p', 'source_720'), ('正片1080p', 'source_1080')):
            if det.get(field):
                eps.append('%s$%s:%s' % (label, vid, field))
        if not eps and det.get('preview_video'):
            eps.append('正片$%s:preview_video' % vid)
        if not eps:
            eps.append('暂无播放地址$diag')
        tags = str(det.get('tags') or '')
        content = ' '.join(x for x in [self._remark(det),
                                       ('标签: ' + tags) if tags else '',
                                       str(det.get('desc') or '')[:200]] if x)
        return {'list': [{'vod_id': vid, 'vod_name': title,
                'vod_pic': self._pic_url(det), 'vod_remarks': self._remark(det),
                'vod_content': content, 'vod_play_from': '汤头条专线',
                'vod_play_url': '#'.join(eps)}]}
    def playerContent(self, flag, id, vipFlags):
        raw = str(id or '').strip()
        m = re.match(r'^(\d+):(source_\d+|preview_video)$', raw)
        if m:
            vid, field = m.group(1), m.group(2)
        elif raw.isdigit():
            vid, field = raw, ''
        else:
            return {'parse': 0, 'url': '', 'header': {}}
        try:
            det = self._detail(vid)  # 现取 auth_key 签名, 不缓存旧地址
        except Exception:
            return {'parse': 0, 'url': '', 'header': {}}
        if not self._is_free(det):
            return {'parse': 0, 'url': '', 'header': {}}  # 付费不要, 不给试看
        url = ''
        if field and det.get(field):
            url = str(det[field])
        else:
            for f in ('source_720', 'source_480', 'source_1080', 'source_240', 'preview_video'):
                if det.get(f):
                    url = str(det[f]); break
        url = html.unescape(url).replace('\\/', '/').replace('&seconds=30', '')
        if '.m3u8' not in url:
            return {'parse': 0, 'url': '', 'header': {}}
        return {'parse': 0, 'url': url,
                'header': {'User-Agent': UA, 'Referer': 'https://m.tangttiao.cc/'}}
    # ---- localProxy: 封面 AES-CBC 解密 ----
    def _fetch_bytes(self, url, timeout=10, tries=3):
        last = None; content = b''
        for _ in range(max(1, tries)):
            try:
                req = urllib.request.Request(url, headers={'User-Agent': UA})
                with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
                    chunks = []
                    while True:
                        try: c = r.read(65536)
                        except Exception as e:
                            part = getattr(e, 'partial', b'') or b''
                            if part: chunks.append(part)
                            break
                        if not c: break
                        chunks.append(c)
                    content = b''.join(chunks)
                if content: return content
            except Exception as e:
                last = e
                part = getattr(e, 'partial', b'') or b''
                if len(part) > len(content): content = part
                if content: return content
        if content: return content
        raise RuntimeError(str(last))
    def localProxy(self, param):
        param = param or {}; action = str(param.get('action') or '')
        url = unquote(str(param.get('url') or ''))
        if action != 'pic' or not re.match(r'^https?://', url):
            return [404, 'text/plain; charset=utf-8', b'bad action']
        try:
            content = self._fetch_bytes(url, timeout=7, tries=3)
        except Exception as e:
            return [502, 'text/plain; charset=utf-8', ('fetch error: %s' % e).encode()]
        if content[:2] == b'\xff\xd8' or content[:4] == b'\x89PNG':
            return [200, 'image/jpeg', content]
        try:
            dec = _aes_cbc_dec_nopad(content, PIC_KEY, PIC_IV)
        except Exception:
            dec = b''
        if dec[:2] == b'\xff\xd8' or dec[:4] == b'\x89PNG':
            # 去掉尾部 PKCS7 填充字节 (JPEG 以 FFD9 结尾, 多余字节播放器可容忍, 尽量截)
            end = dec.rfind(b'\xff\xd9')
            if end > 0: dec = dec[:end + 2]
            return [200, 'image/jpeg', dec]
        return [502, 'text/plain; charset=utf-8', b'bad pic']
    def proxy(self, param):
        return self.localProxy(param)
    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u
    def manualVideoCheck(self):
        return False
