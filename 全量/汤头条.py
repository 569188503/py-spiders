#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
汤头条 (tangttiao.cc) TVBox py源 v20261224z
来源: 插件JS 汤头条.js (m.tangttiao.cc, 混淆) 逆向协议移植,
另参考海阔流苏模板 csdown.js (旧 api host dpi4.tbrapi.org /pwa.php,
与现站 HTML 结构不同, 本源按插件现行协议走 HTML 抠取)。
2026-12-24 VM实测: m/www 子域 301 跳主域 tangttiao.cc, 首页 200
90KB, 分类 cate4..cate156 共144个 (已排除未成年相关分类后静态硬编码),
列表 li.stui-vodlist__item 每页20条 (含广告卡, 无 /video/ 链接跳过),
/page/{pg}/ 最新翻页, /category/{cate}/{pg}/ 分类翻页 (wr-page 总页数),
/search/{kw}/{pg}/ 搜索, /video/{19位id}/ 详情 (span.title/og:image/
span.people 观看数//tag/ 标签), 播放 data-url 相对路径 +
data-cdnline 域名拼 https m3u8 (Range探活 #EXTM3U 真列表, AES-128
切片走 cloudfront), 封面 data-original 无扩展名且 Content-Type 异常, 走 localProxy 出 cover.jpg; 播放直连优先 (清单/密钥/切片无头直连通、切片支持Range, ExoPlayer 自行解析相对密钥);
2026-12-24 手机仍播不了换思路: 清单里切片是 CloudFront 域名 (移动可能拦/慢),
实测同路径切片在站方两条 CDN 线路 (cdn_lines: 5fgvd/hn45r4e.oshaeo.com)
都能取且 AES 解密 TS 同步字节正常。故专线/线路02: playerContent 先双线
竞速取清单+密钥缓存, localProxy 秒出清单/密钥, 切片改写到站方 CDN 直连
流式 (Range); 另留纯直连线与嗅探线 (parse:1 详情页, 壳 WebView 走站方
cdnPickBest 自选线路)。整段代理缓冲 10-12MB 切片手机播不了, 不用。
约束: init零网络, 构造预初始化不调init不崩, home静态分类+list,
13秒总时限多域名挨个试, 播放 header dict 带 Referer+UA,
线路名汤头条专线, 未成年词过滤分类/标题/搜索, 空结果诊断卡。
域名轮换 ext 传 {"host":"https://新域名"}; 无发布页可自动发现。
2026-12-24晚手机没内容: https chunked 经 urllib 高频 IncompleteRead
(实测约2/3次截断/0字节, curl正常), http://tangttiao.cc 直连
实测4/4完整0.4秒 (m/www http 跳 https 反而坏)。故 http 主域排第一、
https 兜底; 截断 partial 抢救 (IncompleteRead.partial 不丢), 卡片够数
即用不等 </html>; 页缓存120秒 home/category 不重复拉。
移动关VPN直连待手机验 (VM走代理, 验不出移动拦不拦)。
2026-12-24晚追到底: 镜像无参tvbox仍缓存旧版(key未换/api旧版),
壳按旧key+旧api缓存旧py, 刷新也拿不到修复版, 手机一直没内容。
故换key+换api镜像域名+版本号w破三层缓存, 并单独发带版本号订阅。
同时取页改 identity 不压缩 (gzip截断解不出卡片), https/http 交替
轮试 (防壳拦明文http或移动拦https其一), 截断页有4张卡就用,
诊断卡带版本号+每条线路失败原因, 截图即可定位。
2026-12-24晚x版: 手机VPN开仍w版诊断卡、点诊断详情只显示信息不完整。
旧发布页abc90/ttt5已停放导航页无同站备用域名。根因方向: 本源只用urllib,
壳宿主fetch(requests/OkHttp通道)未用, urllib在手机TLS/明文http可能全挂。
x版取页双通道: 宿主fetch优先、requests次之、urllib兜底, 每域名轮试;
诊断卡vod_id编码失败原因, 点详情直接显示哪条线路哪通道什么错。
"""
import sys, re, json, ssl, gzip, time, html
from urllib.parse import quote, quote_plus, unquote, urljoin, urlparse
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

UA = 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36'
# 蝴蝶插件 v1.0.17 实扒: BASE=https://m.tangttiao.cc 单域名, host.http.request
# 原生通道, timeout 20000, 头 UA+Accept+Accept-Language, 无 identity。
# 手机插件有内容咱们没内容: 旧版主域优先+每通道5秒+13秒总时限, 首个域名
# 三通道就吃满时限轮不到 m 子域; identity 不压缩截断更重。y版照插件:
# m子域优先, 宿主fetch先行20秒, 头照插件, 列表总时限25秒。
BASES = ['https://m.tangttiao.cc', 'https://tangttiao.cc',
         'https://www.tangttiao.cc', 'http://tangttiao.cc']
HDR = {'User-Agent': UA,
       'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
       'Accept-Language': 'zh-CN,zh;q=0.9'}
# 手机诊断 m子域 req 通道 HTTP466 空响应: 站在 Cloudflare 后, 按客户端
# 指纹拦 python 栈 (蝴蝶原生 OkHttp 不拦, TVBox壳 fetch 也是 python)。
# req/url 通道补浏览器头; 明文 http 主域无 TLS 指纹, 排第二优先。
HDR2 = dict(HDR, **{'Accept-Encoding': 'gzip, deflate',
       'Upgrade-Insecure-Requests': '1',
       'Sec-Ch-Ua': '"Not_A Brand";v="8", "Chromium";v="120"',
       'Sec-Ch-Ua-Mobile': '?1', 'Sec-Ch-Ua-Platform': '"Android"',
       'Sec-Fetch-Dest': 'document', 'Sec-Fetch-Mode': 'navigate',
       'Sec-Fetch-Site': 'none', 'Sec-Fetch-User': '?1'})
CDN_FALLBACK = 'https://fgds54gg.sxtmo.com'
CDN_HOSTS = ['https://5fgvd.oshaeo.com', 'https://hn45r4e.oshaeo.com']
BAN = ['萝莉', '未成年', '学生', '校园', '校服', '校花', '少女', '嫩妹',
       '幼女', '儿童', '小学生', '初中', '高中', 'jk', 'loli', 'underage', 'teen']
SIZE = 20
CATS = [('latest', '最新'),
        ('cate4', 'Yui的纯欲日记'),
        ('cate5', '台湾甜妹-爹咪'),
        ('cate6', '饼干姐姐'),
        ('cate7', 'Elise兔兔'),
        ('cate8', 'Ruthlee'),
        ('cate9', '粉色情人'),
        ('cate10', 'Nicolove'),
        ('cate11', '玩偶姐姐'),
        ('cate13', '柚子猫'),
        ('cate14', '辛尤里'),
        ('cate15', 'YourPorn国外网黄'),
        ('cate16', '台湾Kitty'),
        ('cate18', '妲己精选'),
        ('cate19', '绿帽淫妻'),
        ('cate20', '纯爱乱伦'),
        ('cate21', '母狗调教'),
        ('cate22', '探花大神'),
        ('cate23', '极品主播'),
        ('cate25', '强奸/迷奸'),
        ('cate26', '明星淫梦'),
        ('cate27', 'ASMR'),
        ('cate28', '美腿丝足'),
        ('cate29', '经典三级'),
        ('cate34', '粉红鲍鱼'),
        ('cate37', '母狗调教2'),
        ('cate39', '福利姬'),
        ('cate41', 'Xfree影视'),
        ('cate42', '麻豆传媒'),
        ('cate43', '糖心vlog'),
        ('cate44', '爆款收藏-JVID'),
        ('cate45', '果冻传媒'),
        ('cate46', '蜜桃传媒'),
        ('cate47', '91制片厂'),
        ('cate48', '星空无限'),
        ('cate49', '皇家华人'),
        ('cate50', '快播'),
        ('cate51', '天美传媒'),
        ('cate52', '爱豆传媒'),
        ('cate53', '扣扣传媒'),
        ('cate55', '三上悠亞'),
        ('cate56', '河北彩花'),
        ('cate57', '渚光希'),
        ('cate58', '三尾芽久'),
        ('cate59', '三喜本希'),
        ('cate60', '三咲恭子'),
        ('cate61', '三原穂香'),
        ('cate62', '松下光'),
        ('cate63', '松雪佳苗'),
        ('cate64', '松雪乃'),
        ('cate65', '松永佐奈'),
        ('cate66', '柊木奈奈'),
        ('cate67', '竹內夏希'),
        ('cate68', '竹内真琴'),
        ('cate69', '素人'),
        ('cate70', '天使萌'),
        ('cate71', '中条花音'),
        ('cate72', '竹內有紀'),
        ('cate73', '真田美樹'),
        ('cate74', '槇原愛菜'),
        ('cate75', '凪沙雪乃'),
        ('cate76', '中森玲子'),
        ('cate77', '櫻木郁'),
        ('cate78', '中山香苗'),
        ('cate79', '希島愛里'),
        ('cate80', '深田咏美'),
        ('cate81', '明里紬'),
        ('cate82', '小宵虎南'),
        ('cate83', '神宮寺奈緒'),
        ('cate84', '桃乃木香奈'),
        ('cate85', '篠田優'),
        ('cate86', '櫻空桃'),
        ('cate87', '桥本有菜'),
        ('cate88', '小倉由菜'),
        ('cate89', '相澤南'),
        ('cate90', '楓可憐'),
        ('cate91', '安齋拉拉'),
        ('cate92', '吉高寧寧'),
        ('cate93', '水卜櫻'),
        ('cate94', '松本一香'),
        ('cate95', '波多野结衣'),
        ('cate96', '美谷朱里'),
        ('cate97', '高橋聖子'),
        ('cate98', 'JULIA'),
        ('cate99', '楪可憐'),
        ('cate100', '小早川怜子'),
        ('cate101', '小花暖'),
        ('cate102', '松下紗榮子'),
        ('cate103', '水野朝陽'),
        ('cate104', '石川澪'),
        ('cate105', '山手梨愛'),
        ('cate106', '東條夏'),
        ('cate107', '大槻響'),
        ('cate108', '濱崎真緒'),
        ('cate109', '北條麻妃'),
        ('cate110', '白桃花'),
        ('cate111', '大桥未久'),
        ('cate112', '北野未奈'),
        ('cate113', '天海翼'),
        ('cate114', '君島美緒'),
        ('cate115', '明日花綺羅'),
        ('cate116', '佐佐木明希'),
        ('cate117', 'AV精选'),
        ('cate118', '三浦步美'),
        ('cate119', 'AIKA'),
        ('cate120', '白石茉莉奈'),
        ('cate121', '小川阿佐美'),
        ('cate122', '澤村麗子'),
        ('cate123', '本田岬'),
        ('cate124', '鈴村愛里'),
        ('cate126', 'Team Skeet'),
        ('cate127', '欧美精选'),
        ('cate128', 'VIXEN'),
        ('cate129', 'Fake Taxi'),
        ('cate130', 'Public Agent'),
        ('cate131', '妈妈的爱'),
        ('cate132', '禁忌乐园'),
        ('cate133', '姐姐爱我'),
        ('cate134', 'Reality Kings'),
        ('cate135', '熟女淫窟'),
        ('cate136', '性福家庭'),
        ('cate137', '邪恶天使'),
        ('cate138', '顽皮姐姐'),
        ('cate139', '黑人巨屌'),
        ('cate141', '近亲乱伦'),
        ('cate144', '淫女'),
        ('cate145', '3D'),
        ('cate147', '人妻斩'),
        ('cate148', 'PONDO'),
        ('cate149', 'HEYZO'),
        ('cate150', 'FC2'),
        ('cate151', '一本道'),
        ('cate153', '刺激偷拍'),
        ('cate154', '纯爱百合'),
        ('cate155', '捷克木屋'),
        ('cate156', '伪娘人妖')]
_CAT_IDS = set(k for k, _ in CATS)


class Spider(_Base):
    def __init__(self):
        self._base = ''; self._err = ''
        self._pl_cache = {}; self._key_cache = b''; self._page_cache = {}
    def getName(self): return '汤头条'
    def init(self, extend=''):
        self._base = getattr(self, '_base', ''); self._err = ''
        if not hasattr(self, '_page_cache'): self._page_cache = {}
        try:
            if extend:
                e = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(e, dict) and e.get('host'):
                    self._base = str(e['host']).rstrip('/')
        except Exception: pass
        return {}
    def destroy(self): return {}
    # ---- net ----
    def _host_raw(self, url, deadline, referer=''):
        """宿主 fetch 通道 (壳的网络栈, 同蝴蝶 host.http.request)。"""
        fetch = getattr(self, 'fetch', None)
        if not callable(fetch):
            try: fetch = getattr(super(), 'fetch', None)
            except Exception: fetch = None
        if not callable(fetch):
            raise AttributeError('no host fetch')
        left = deadline - time.time()
        if left <= 0.5: raise TimeoutError('timeout')
        hdr = dict(HDR)
        if referer: hdr['Referer'] = referer
        try:
            r = fetch(url, headers=hdr, timeout=max(1, min(20, left)))
        except TypeError:
            r = fetch(url, headers=hdr)
        sc = getattr(r, 'status_code', None) or getattr(r, 'status', None)
        if isinstance(sc, int) and sc >= 400:
            raise RuntimeError('http %d' % sc)
        txt = getattr(r, 'text', None)
        if callable(txt): txt = txt()
        if txt is None:
            content = getattr(r, 'content', None)
            if callable(content): content = content()
            txt = content.decode('utf-8', 'ignore') if isinstance(content, (bytes, bytearray)) else str(r)
        if not txt: raise RuntimeError('empty response')
        return txt, getattr(r, 'url', None) or url
    def _requests_raw(self, url, deadline, referer=''):
        import requests
        left = deadline - time.time()
        if left <= 0.5: raise TimeoutError('timeout')
        hdr = dict(HDR2)
        if referer: hdr['Referer'] = referer
        r = requests.get(url, headers=hdr, timeout=max(1, min(20, left)), verify=False)
        txt = r.text or ''
        if r.status_code >= 400:
            raise RuntimeError('http %d len %d' % (r.status_code, len(txt)))
        if not txt: raise RuntimeError('empty response')
        return txt, r.url
    def _raw(self, url, deadline, referer=''):
        left = deadline - time.time()
        if left <= 0.5: raise TimeoutError('timeout')
        hdr = dict(HDR2)
        if referer: hdr['Referer'] = referer
        req = urllib.request.Request(url, headers=hdr, method='GET')
        with urllib.request.urlopen(req, timeout=min(20, left), context=_SSL) as r:
            # 分块读: 整读遇 IncompleteRead 会丢已到数据, 分块能保住截断前缀
            chunks = []
            while True:
                try:
                    c = r.read(8192)
                except Exception as e:
                    part = getattr(e, 'partial', b'') or b''
                    if part: chunks.append(part)
                    break
                if not c: break
                chunks.append(c)
            raw = b''.join(chunks)
            if not raw: raise RuntimeError('empty response')
            if r.headers.get('Content-Encoding') == 'gzip':
                try: raw = gzip.decompress(raw)
                except Exception:
                    # gzip 截断时尽量解出已到部分
                    try:
                        import zlib
                        raw = zlib.decompressobj(31).decompress(raw)
                    except Exception: pass
            return raw.decode('utf-8', 'ignore'), r.geturl()
    def _usable(self, txt):
        """截断页够用判据: 列表卡片够数或详情播放信息已到。"""
        if not txt: return False
        if 'data-url=' in txt and len(txt) >= 30000: return True
        return txt.count('stui-vodlist__item') >= 4
    def _fetch(self, path, deadline=None):
        """多域名轮试, 共享总时限; 返回 (html, 实际base)。
        z版修真bug: y版成功分支写死 txt=None 丢弃可用页, 13条线路全跑完
        才靠 partial 返回, 沙箱首页12.6秒, 手机上超时/诊断卡。蝴蝶插件是
        单请求 m子域 host通道20秒出内容; 本版第一条就是它, 成功立刻返回,
        其余域名/通道只作失败兜底, 每条限时防一条挂死吃满总时限。"""
        deadline = deadline or (time.time() + 25)
        cache = getattr(self, '_page_cache', None)
        if cache is None:
            cache = self._page_cache = {}
        hit = cache.get(path)
        if hit and time.time() - hit[0] < 120:
            return hit[1], hit[2]
        extra = [self._base] if self._base and self._base not in BASES else []
        # 尝试序: 1蝴蝶同款 host+m子域; 2明文http主域(无TLS指纹,完整页);
        # 其余域名/通道兜底。每条限时, 成功立刻返回。
        seq = [('https://m.tangttiao.cc', 'host', self._host_raw, 10),
               ('http://tangttiao.cc', 'url', self._raw, 8),
               ('http://tangttiao.cc', 'req', self._requests_raw, 8),
               ('https://tangttiao.cc', 'host', self._host_raw, 8),
               ('https://m.tangttiao.cc', 'req', self._requests_raw, 8),
               ('http://tangttiao.cc', 'host', self._host_raw, 8),
               ('https://tangttiao.cc', 'req', self._requests_raw, 8),
               ('https://www.tangttiao.cc', 'host', self._host_raw, 6),
               ('https://m.tangttiao.cc', 'url', self._raw, 6),
               ('https://tangttiao.cc', 'url', self._raw, 6)]
        plan = [(b, 'host', self._host_raw, 8) for b in extra] + seq
        partial = None; errs = []
        for base, chan, fn, cap in plan:
            left = deadline - time.time()
            if left <= 0.5: break
            try:
                txt, final = fn(base + path, min(deadline, time.time() + cap), base + '/')
            except Exception as e:
                if not ((chan == 'host' and isinstance(e, AttributeError)) or
                        (chan == 'req' and isinstance(e, ImportError))):
                    errs.append('%s/%s:%s:%s' % (base.replace('://', ':'), chan,
                                 type(e).__name__, str(e)[:50]))
                part = getattr(e, 'partial', b'') or b''
                if part:
                    ptxt = part.decode('utf-8', 'ignore')
                    if partial is None or len(ptxt) > len(partial[0]):
                        partial = (ptxt, base)
                continue
            if not txt or len(txt) < 500:
                errs.append('%s/%s:short%d' % (base.replace('://', ':'), chan, len(txt or '')))
                continue
            if len(txt) <= 8000 and re.search(
                    r'just a moment|cf_chl_opt|challenge-platform|attention required',
                    txt[:6000], re.I):
                errs.append('%s/%s:cf' % (base.replace('://', ':'), chan))
                continue
            m = re.match(r'(https?://[^/]+)', final or '')
            real = m.group(1) if m else base
            if self._usable(txt) or '</html>' in txt[-3000:]:
                self._base = real
                cache[path] = (time.time(), txt, real)
                return txt, real
            errs.append('%s/%s:trunc%d' % (base.replace('://', ':'), chan, len(txt)))
            if partial is None or len(txt) > len(partial[0]):
                partial = (txt, real)
        if partial and (self._usable(partial[0]) or
                        partial[0].count('stui-vodlist__item') >= 2):
            self._base = partial[1]
            cache[path] = (time.time(), partial[0], partial[1])
            return partial
        raise RuntimeError('汤头条线路暂不可用 (%s)' % '; '.join(errs[:10]))
    # ---- helpers ----
    def _banned(self, s):
        s = (s or '').lower()
        return any(b in s for b in BAN)
    def _diag(self, msg):
        self._err = msg
        return [{'vod_id': 'diag:' + quote(msg, safe=''),
                 'vod_name': '⚠[z版] ' + msg, 'vod_pic': '',
                 'vod_remarks': '点开看失败原因', 'vod_content': msg}]
    def _pic(self, pic):
        if not pic: return ''
        try: proxy = self.getProxyUrl()
        except Exception: proxy = ''
        if proxy:
            return proxy + '&action=pic&url=' + quote_plus(pic) + '&f=cover.jpg'
        return pic
    def _cards(self, page, base):
        items, seen, raw = [], set(), 0
        starts = [m.start() for m in re.finditer(r'<li class="stui-vodlist__item', page)]
        for idx, st in enumerate(starts):
            end = starts[idx + 1] if idx + 1 < len(starts) else st + 8000
            seg = page[st:end]
            m = re.search(r'href="/video/(\d+)/"', seg)
            if not m: continue  # 广告卡
            vid = m.group(1); raw += 1
            if vid in seen: continue
            seen.add(vid)
            title = ''
            mt = re.search(r'title="([^"]+)"', seg)
            if mt: title = html.unescape(mt.group(1))
            if not title:
                mt = re.search(r'stui-vodlist__title[^>]*>\s*<a[^>]*>([^<]+)<', seg)
                if mt: title = html.unescape(mt.group(1))
            title = re.sub(r'\s+', ' ', title).strip()
            if not title or self._banned(title): continue
            pic = ''
            mp = re.search(r'data-original="([^"]+)"', seg)
            if mp and 'loading.jpg' not in mp.group(1): pic = mp.group(1).strip()
            if not pic:
                mp = re.search(r'<img[^>]*src="(https?://[^"]+)"', seg)
                if mp and 'loading.jpg' not in mp.group(1): pic = mp.group(1).strip()
            if pic: pic = urljoin(base + '/', html.unescape(pic))
            remark = ''
            mv = re.search(r'<strong>([^<]*观看[^<]*)</strong>', seg)
            if mv: remark = re.sub(r'\s+', ' ', mv.group(1)).strip()
            items.append({'vod_id': vid, 'vod_name': title, 'vod_pic': self._pic(pic),
                          'vod_remarks': remark, 'vod_content': ''})
        return items, raw
    def _max_page(self, page):
        m = re.search(r'id="wr-page"[^>]*>([\s\S]*?)</div>', page)
        if not m: return 0
        mx = 0
        for a, b in re.findall(r'/(\d+)/"[^>]*>(?:\.\.\.)?(\d+)<', m.group(1)):
            mx = max(mx, int(b))
        return mx
    def _list(self, path, pg):
        try:
            page, base = self._fetch(path, time.time() + 25)
        except Exception as e:
            self._err = str(e)
            return self._diag(str(e)), 1
        items, raw = self._cards(page, base)
        if not items:
            if pg > 1: return [], pg
            return self._diag('汤头条本页无内容'), 1
        mx = self._max_page(page)
        pages = mx if mx else (999 if raw >= SIZE else pg)
        return items, max(pages, pg)
    def _cat_path(self, tid, pg):
        if tid == 'latest' or not tid:
            return '/' if pg <= 1 else '/page/%d/' % pg
        return '/category/%s/' % tid if pg <= 1 else '/category/%s/%d/' % (tid, pg)
    # ---- TVBox ----
    def homeContent(self, filter=False):
        classes = [{'type_id': k, 'type_name': n} for k, n in CATS]
        lst, _ = self._list('/', 1)
        return {'class': classes, 'list': lst}
    def homeVideoContent(self):
        lst, _ = self._list('/', 1)
        return {'list': lst}
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        tid = str(tid or 'latest')
        if tid != 'latest' and tid not in _CAT_IDS:
            lst = self._diag('汤头条无此分类: %s' % tid) if pg <= 1 else []
            return {'list': lst, 'page': pg, 'pagecount': pg, 'limit': SIZE, 'total': 0}
        lst, pages = self._list(self._cat_path(tid, pg), pg)
        return {'list': lst, 'page': pg, 'pagecount': pages,
                'limit': SIZE, 'total': pages * SIZE}
    def searchContent(self, key, quick, pg='1'):
        pg = int(pg or 1)
        key = re.sub(r'\s+', ' ', str(key or '')).strip()
        if not key or self._banned(key):
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': SIZE, 'total': 0}
        path = '/search/%s/' % quote(key, safe='')
        if pg > 1: path += '%d/' % pg
        lst, pages = self._list(path, pg)
        return {'list': lst, 'page': pg, 'pagecount': pages,
                'limit': SIZE, 'total': pages * SIZE}
    def _detail_page(self, vid, deadline):
        page, base = self._fetch('/video/%s/' % vid, deadline)
        if '404 页面不存在' in page or 'article-videos' not in page:
            raise RuntimeError('站点上找不到这部片了')
        return page, base
    def detailContent(self, ids):
        vid = str(ids[0] if ids else '')
        if vid.startswith('diag:') or vid == 'diag':
            msg = unquote(vid[5:]) if vid.startswith('diag:') else (getattr(self, '_err', '') or '列表取不到')
            return {'list': [{'vod_id': 'diag', 'vod_name': '⚠[z版] 汤头条列表取不到',
                    'vod_pic': '', 'vod_remarks': '诊断详情', 'vod_content': msg,
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        m = re.search(r'/video/(\d+)/', vid) or re.match(r'^(\d+)$', vid.strip())
        vid = m.group(1) if m else ''
        if not vid:
            return {'list': [{'vod_id': 'diag', 'vod_name': '⚠ 汤头条信息不完整',
                    'vod_pic': '', 'vod_remarks': '诊断',
                    'vod_content': '返回列表重新点一次',
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        try:
            page, base = self._detail_page(vid, time.time() + 25)
        except Exception as e:
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ %s' % e, 'vod_pic': '',
                    'vod_remarks': '诊断', 'vod_content': str(e),
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        title = ''
        for pat in (r'<span class="title">([^<]+)</span>',
                    r'<meta[^>]*property=["\']og:title["\'][^>]*content=["\']([^"\']+)["\']',
                    r'<meta[^>]*content=["\']([^"\']+)["\'][^>]*property=["\']og:title["\']',
                    r'<title>([^<]*)</title>'):
            mt = re.search(pat, page, re.I)
            if mt and mt.group(1).strip():
                title = html.unescape(mt.group(1)); break
        title = re.sub(r'\s+', ' ', title).strip()
        if ' - 汤头条' in title:
            title = title.split(' - 汤头条')[0].strip()
        if not title or self._banned(title):
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ 汤头条本片已过滤',
                    'vod_pic': '', 'vod_remarks': '诊断', 'vod_content': '',
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        pic = ''
        mp = (re.search(r'<meta[^>]*property=["\']og:image["\'][^>]*content=["\']([^"\']+)["\']', page, re.I)
              or re.search(r'<meta[^>]*content=["\']([^"\']+)["\'][^>]*property=["\']og:image["\']', page, re.I))
        if mp: pic = urljoin(base + '/', html.unescape(mp.group(1).strip()))
        views = ''
        mv = re.search(r'<span class="people">([\s\S]*?)</span>', page)
        if mv:
            views = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', mv.group(1)))).strip()
        tags, seen = [], set()
        for t in re.findall(r'href="/tag/([^"/]+)/"', page):
            t = html.unescape(unquote(t)).strip()
            if t and t not in seen and not self._banned(t) and len(tags) < 12:
                seen.add(t); tags.append(t)
        content = ' '.join(x for x in [views, '标签: ' + ' '.join(tags) if tags else ''] if x)
        mpath, hosts = self._media_info(page)
        if mpath:
            play = '$$$'.join(['正片$p1:%s:%s' % (vid, mpath),
                               '正片$p2:%s:%s' % (vid, mpath),
                               '正片$direct:%s:%s' % (vid, mpath),
                               '正片$sniff:%s' % vid])
            # 后台预热清单+密钥, 点播时 localProxy 秒出 (线程起不来也不影响)
            try:
                import threading
                threading.Thread(target=self._warm, args=(mpath, hosts), daemon=True).start()
            except Exception: pass
        else:
            play = '正片$sniff:%s' % vid
        return {'list': [{'vod_id': vid, 'vod_name': title, 'vod_pic': self._pic(pic),
                'vod_remarks': views, 'vod_content': content,
                'vod_play_from': '汤头条专线$$$汤头条线路02$$$汤头条直连线$$$汤头条嗅探线',
                'vod_play_url': play}]}
    def _media(self, page):
        media = ''
        mu = re.search(r'data-url="([^"]+)"', page)
        if mu:
            media = html.unescape(mu.group(1)).strip()
            if media and not re.match(r'https?://', media, re.I):
                mc = re.search(r'data-cdnline="([^"]+)"', page)
                cdn = html.unescape(mc.group(1)).strip().rstrip('/') if mc else CDN_FALLBACK
                media = cdn + '/' + media.lstrip('/')
        if not media or '.m3u8' not in media:
            mm = re.search(r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', page)
            media = html.unescape(mm.group(0)) if mm else ''
        return media if re.match(r'https://', media or '', re.I) and '.m3u8' in media else ''
    def _media_info(self, page):
        """返回 (m3u8相对路径, CDN线路列表)。cdn_lines 是站方两条播放线路。"""
        hosts = []
        m = re.search(r"cdn_lines\s*=\s*'(\[.*?\])'", page, re.S)
        if m:
            try:
                for it in json.loads(m.group(1).replace('\\/', '/')):
                    h = str(it.get('cdnLine') or '').rstrip('/')
                    if h.startswith('https://') and h not in hosts: hosts.append(h)
            except Exception: pass
        mc = re.search(r'data-cdnline="([^"]+)"', page)
        if mc:
            h = html.unescape(mc.group(1)).strip().rstrip('/')
            if h.startswith('https://') and h not in hosts: hosts.insert(0, h)
        for h in CDN_HOSTS:
            if h not in hosts: hosts.append(h)
        path = ''
        mu = re.search(r'data-url="([^"]+)"', page)
        if mu:
            u = html.unescape(mu.group(1)).strip()
            if '.m3u8' in u:
                path = re.sub(r'^https?://[^/]+', '', u)
                if not path.startswith('/'): path = '/' + path
        if not path:
            mm = re.search(r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', page)
            if mm: path = re.sub(r'^https?://[^/]+', '', html.unescape(mm.group(0)))
        return (path if '.m3u8' in path else ''), hosts
    def _fetch_playlist(self, path, hosts, deadline):
        """双线挨个试取清单+密钥并缓存; 返回 (清单文本, 成功线路) 或 ('','')。"""
        cached = self._pl_cache.get((path, hosts[0]))
        if cached: return cached
        for host in hosts:
            if time.time() > deadline - 0.5: break
            try:
                content = self._fetch_bytes(host + path, timeout=max(2, min(5, deadline - time.time())), tries=1)
            except Exception:
                continue
            if b'#EXTM3U' not in content[:100]: continue
            txt = content.decode('utf-8', 'ignore')
            self._pl_cache[(path, host)] = (txt, host)
            if not self._key_cache:
                try:
                    key = self._fetch_bytes(host + '/keyhome/video.key', timeout=4, tries=1)
                    if len(key) == 16: self._key_cache = key
                except Exception: pass
            return txt, host
        return '', ''
    def _warm(self, path, hosts):
        try: self._fetch_playlist(path, hosts, time.time() + 12)
        except Exception: pass
    def playerContent(self, flag, id, vipFlags):
        raw = str(id or '').strip(); flag = str(flag or '')
        base = self._base or BASES[0]
        # 嗅探线: 壳 WebView 打开详情页, 站方播放器自选 CDN 线路
        if raw.startswith('sniff:') or '嗅探' in flag:
            vid = re.sub(r'\D', '', raw.split(':', 1)[-1])
            if vid:
                return {'parse': 1, 'url': base + '/video/%s/' % vid,
                        'header': {'User-Agent': UA, 'Referer': base + '/'}}
            return {'parse': 0, 'url': '', 'header': {}}
        mode, vid, path = 'p1', '', ''
        m = re.match(r'^(p1|p2|direct):(\d+):(/.*\.m3u8.*)$', raw)
        if m:
            mode, vid, path = m.group(1), m.group(2), m.group(3)
        elif re.match(r'https://', raw, re.I) and '.m3u8' in raw:
            path = re.sub(r'^https?://[^/]+', '', raw)  # 旧收藏完整地址
            mode = 'direct' if '直连' in flag else 'p1'
        else:
            mm = re.search(r'/video/(\d+)/', raw) or re.match(r'^(\d+)$', raw)
            if not mm:
                return {'parse': 0, 'url': '', 'header': {}}
            vid = mm.group(1)
            try:
                page, base = self._detail_page(vid, time.time() + 25)
            except Exception:
                return {'parse': 1, 'url': base + '/video/%s/' % vid,
                        'header': {'User-Agent': UA, 'Referer': base + '/'}}
            path, _hosts = self._media_info(page)
            if not path:
                return {'parse': 1, 'url': base + '/video/%s/' % vid,
                        'header': {'User-Agent': UA, 'Referer': base + '/'}}
        hosts = list(CDN_HOSTS)
        if mode == 'p2': hosts.reverse()
        header = {'User-Agent': UA}
        if mode == 'direct':
            # 直连优先: 不走代理, 清单直出 (切片为清单内 CloudFront)
            return {'parse': 0, 'url': hosts[0] + path, 'header': header}
        # 专线/线路02: 先取清单+密钥缓存, 代理秒出; 切片改写站方 CDN
        txt, host = self._fetch_playlist(path, hosts, time.time() + 11)
        if not txt:
            # 两条 CDN 都取不到清单时退嗅探, 不给死地址
            if vid:
                return {'parse': 1, 'url': base + '/video/%s/' % vid,
                        'header': {'User-Agent': UA, 'Referer': base + '/'}}
            return {'parse': 0, 'url': hosts[0] + path, 'header': header}
        try: proxy = self.getProxyUrl()
        except Exception: proxy = ''
        if proxy:
            return {'parse': 0,
                    'url': proxy + '&action=m3u8&path=' + quote_plus(path) +
                           '&host=' + quote_plus(host) + '&f=index.m3u8',
                    'header': header}
        return {'parse': 0, 'url': host + path, 'header': header}
    # ---- misc ----
    def _fetch_bytes(self, url, timeout=10, tries=3):
        last=None; content=b''
        for _ in range(max(1, tries)):
            try:
                req=urllib.request.Request(url,headers={'User-Agent':UA,'Referer':'https://tangttiao.cc/'})
                with urllib.request.urlopen(req,timeout=timeout,context=_SSL) as r:
                    chunks=[]
                    while True:
                        try: c=r.read(65536)
                        except Exception: break
                        if not c: break
                        chunks.append(c)
                    content=b''.join(chunks)
                if content: return content
            except Exception as e:
                last=e; partial=getattr(e,'partial',b'') or b''
                if len(partial)>len(content): content=partial
                if content: return content
        if content: return content
        raise RuntimeError(str(last))
    def _rewrite_playlist(self, txt, host, proxy):
        out=[]
        for line in txt.splitlines():
            if 'URI="' in line:
                line=re.sub(r'URI="([^"]+)"',
                    lambda m:'URI="'+proxy+'&action=key&url='+
                        quote_plus(urljoin(host+'/',m.group(1)))+'&f=key.bin"',line)
            elif line and not line.startswith('#'):
                u=line.strip()
                # 切片域名 CloudFront -> 站方 CDN 同路径 (实测可取且解密正常)
                u=re.sub(r'^https?://[^/]+\.cloudfront\.net',host,u)
                if not re.match(r'https?://',u): u=urljoin(host+'/',u)
                line=u
            out.append(line)
        return ('\n'.join(out)+'\n').encode()
    def localProxy(self, param):
        param=param or {}; action=str(param.get('action') or '')
        if action=='key' and getattr(self,'_key_cache',b''):
            return [200,'application/octet-stream',self._key_cache]
        if action=='m3u8':
            path=unquote(str(param.get('path') or ''))
            host=unquote(str(param.get('host') or '')) or CDN_HOSTS[0]
            url=unquote(str(param.get('url') or ''))
            if url and not path:
                path=re.sub(r'^https?://[^/]+','',url)
                host=re.match(r'https?://[^/]+',url).group(0)
            if not path.startswith('/') or '.m3u8' not in path:
                return [404,'text/plain; charset=utf-8',b'bad path']
            hosts=[host]+[h for h in CDN_HOSTS if h!=host]
            txt,real=self._fetch_playlist(path,hosts,time.time()+9)
            if not txt:
                return [502,'text/plain; charset=utf-8',b'playlist fetch error']
            try: proxy=self.getProxyUrl()
            except Exception: proxy=''
            if not proxy:
                return [200,'application/vnd.apple.mpegurl',txt.encode()]
            return [200,'application/vnd.apple.mpegurl',
                    self._rewrite_playlist(txt,real,proxy)]
        url=unquote(str(param.get('url') or ''))
        if not re.match(r'^https?://',url):
            return [404,'text/plain; charset=utf-8',b'bad url']
        if action=='key':
            # 双线取密钥
            for h in CDN_HOSTS:
                try:
                    content=self._fetch_bytes(h+'/keyhome/video.key',timeout=4,tries=1)
                    if len(content)==16:
                        self._key_cache=content
                        return [200,'application/octet-stream',content]
                except Exception: pass
            return [502,'text/plain; charset=utf-8',b'key fetch error']
        try: content=self._fetch_bytes(url, timeout=7 if action=='pic' else 15)
        except Exception as e:
            return [502,'text/plain; charset=utf-8',('fetch error: %s'%e).encode()]
        if action=='pic':
            if content[:2]==b'\xff\xd8' or content[:4]==b'\x89PNG':
                return [200,'image/jpeg',content]
            return [502,'text/plain; charset=utf-8',b'bad pic']
        if action=='seg': return [200,'video/mp2t',content]
        return [404,'text/plain; charset=utf-8',b'bad action']
    def proxy(self, param):
        return self.localProxy(param)
    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u
    def manualVideoCheck(self):
        return False
