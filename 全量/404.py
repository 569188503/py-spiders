# coding=utf-8
# !/usr/bin/python
# 404XAV v17+fix (2026-12-23 IncompleteRead partial 读取修复) - 只用 urllib 标准库
# 教训：requests 在手机上跟不到这个站的中文域名跳转（Location 头里是 raw 中文），
# 之前 urllib 手写重定向的版本是能出内容的。所以改回 urllib，手写重定向 + punycode。
# 播放：解出 play_data 里的 m3u8 原地址直接给播放器 (parse=0)，不加 @@、不编逗号、不走代理。
import re
import sys
import ssl
import time
import html
import base64
import zlib
import json
import gzip
import urllib.request
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from base.spider import Spider

sys.path.append('..')

class Spider(Spider):

    def __init__(self):
        # 巡查20261223: 壳未调init就调home/homeVideo时不崩(init零网络,壳再调init(extend)覆盖)
        try:
            self.init("")
        except Exception:
            pass
    def getName(self):
        return "404XAVv17"

    def init(self, extend):
        self._domain_cache = None
        self._domain_cache_time = 0
        # _ctx 必须在 get_domain() 之前建好，_http 里要用
        try:
            self._ctx = ssl.create_default_context()
            self._ctx.check_hostname = False
            self._ctx.verify_mode = ssl.CERT_NONE
        except Exception:
            self._ctx = None
        self.ua = "Mozilla/5.0 (Linux; Android 16; 2510DRK44C Build/BP2A.250605.031.A3; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/143.0.7499.192 Mobile Safari/537.36"
        # init 轻量零网络：域名发现推迟到首次内容请求共用其 11 秒总时限
        # (原 init 发布页10s+探活8s，手机打开源就转圈)
        self.xurl = "https://404xav.de"
        self._domain_resolved = False
        self._domain_ok = False
        self._diag = ""
        self.headerx = {
            "User-Agent": self.ua,
            "Origin": self.xurl,
            "Referer": self.xurl + "/",
        }
        self.folder_cates = [
            "xvweb", "xnweb", "91web", "91cnweb", "aiwu", "cangku",
            "jipinvip", "ckbh", "ckll", "hsckzy", "heiliao", "dnzzy",
            "fqzy", "yellowzy", "sex8", "thzy", "xbao", "1mzy",
            "fhzy", "laosebi", "155zy", "yutu", "jkun", "senlin",
            "naixxzy", "dadizy", "lebo", "lajiao", "didizy", "shayu",
            "jingpinx", "xiaojizy", "doudou", "soavzy", "xiangjiao",
            "aosika", "msnzy", "ysjzy", "xnezy", "bpzy", "xsmzy", "havzy", "hhzy"
        ]

    # ---------- 基础请求 ----------
    def _to_ascii_url(self, url):
        """中文域名转 punycode。Location 头里的中文会被读成 latin-1 乱码，先恢复再转。"""
        if not url:
            return url
        try:
            if 'xn--' in url:
                return url
        except Exception:
            pass
        try:
            # latin-1 乱码恢复成 utf-8（例如 é» -> 點）
            try:
                url = url.encode('latin-1').decode('utf-8')
            except Exception:
                pass
            parts = urllib.parse.urlsplit(url)
        except Exception:
            return url
        host = parts.hostname or ''
        try:
            host_ascii = host.encode('idna').decode('ascii')
        except Exception:
            host_ascii = host
        netloc = host_ascii
        if parts.port:
            netloc += ':' + str(parts.port)
        return urllib.parse.urlunsplit((parts.scheme, netloc, urllib.parse.quote(parts.path, safe='/%'), urllib.parse.quote(parts.query, safe='=&%'), parts.fragment))

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    def _http(self, url, timeout=15, max_redir=5, deadline=None):
        """返回 (status, final_url, text)。手动跟随重定向，中文域名转 punycode。失败返回 (None, url, '')。
        timeout 是含全部重定向跳的总上限，不是每跳各一份。"""
        if deadline is None:
            deadline = time.time() + timeout
        if not hasattr(self, '_ctx') or self._ctx is None:
            try:
                self._ctx = ssl.create_default_context()
                self._ctx.check_hostname = False
                self._ctx.verify_mode = ssl.CERT_NONE
            except Exception:
                self._ctx = None
        cur = url
        for _ in range(max_redir + 1):
            if deadline - time.time() <= 0.3:
                return None, cur, '' 
            try:
                req = urllib.request.Request(self._to_ascii_url(cur), headers={
                    "User-Agent": self.ua,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                    "Accept-Encoding": "gzip",
                })
                opener = urllib.request.build_opener(
                    self._NoRedirect,
                    urllib.request.HTTPSHandler(context=self._ctx),
                    urllib.request.HTTPHandler(),
                )
                r = opener.open(req, timeout=max(0.3, deadline - time.time()))
                try:
                    raw = r.read()
                except Exception as _e:
                    # chunked 截断(IncompleteRead): 用已读到的 partial, 别整页丢弃
                    raw = getattr(_e, 'partial', b'') or b''
                    if not raw:
                        raise
                if r.headers.get('Content-Encoding') == 'gzip':
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
                return r.status, r.geturl(), raw.decode('utf-8', 'ignore')
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 303, 307, 308):
                    loc = e.headers.get('Location')
                    if not loc:
                        return e.code, cur, ''
                    try:
                        loc = loc.encode('latin-1').decode('utf-8')
                    except Exception:
                        pass
                    cur = urllib.parse.urljoin(cur, loc)
                    continue
                return e.code, cur, ''
            except Exception:
                return None, cur, ''
        return None, cur, ''

    def _req(self, url, timeout=15, deadline=None):
        """页面抓取：最多 2 次尝试、全程共用 deadline(默认11秒)。
        原先重试5次x10s+sleep，单页最坏52秒，分类页转圈到壳超时。"""
        if deadline is None:
            deadline = time.time() + 11
        for attempt in range(2):
            if deadline - time.time() <= 0.5:
                break
            st, final, text = self._http(url, deadline=deadline)
            if st == 200 and text:
                return text
            self._diag = "%s st=%s" % (url.split("/")[2] if "//" in url else url, st)
            if attempt == 0 and deadline - time.time() > 3:
                time.sleep(0.3)
        return ""

    def _diag_card(self, what):
        return [{"vod_id": "diag", "vod_name": "404 诊断", "vod_pic": "",
                 "vod_remarks": (what + " " + self._diag)[:90]}]

    def _ensure_domain(self, deadline):
        if getattr(self, "_domain_resolved", False):
            return self.xurl
        self.xurl = self.get_domain(deadline)
        self._domain_resolved = True
        self.headerx = {"User-Agent": self.ua, "Origin": self.xurl,
                        "Referer": self.xurl + "/"}
        return self.xurl

    # ---------- 自动挡：域名发现 ----------
    def _parse_publish_page(self, text):
        """从发布页混淆 JS 里解析出真实域名。"""
        domains = []

        def js_str(name):
            m = re.search(r"const\s+" + name + r"\s*=\s*([^;]+);", text)
            if not m:
                return None
            expr = m.group(1).strip()
            parts = re.findall(r"'([^']*)'", expr)
            if parts:
                return ''.join(parts)
            return None

        def js_ref(name):
            m = re.search(r"const\s+" + name + r"\s*=\s*([A-Za-z_][A-Za-z0-9_]*)\s*;", text)
            if not m:
                return None
            return js_str(m.group(1))

        bodies = []
        for i in (1, 2):
            v = js_str("DOMAIN_BODY%d" % i) or js_ref("DOMAIN_BODY%d" % i)
            if v:
                bodies.append(v)
        tlds = []
        for i in (1, 2):
            v = js_str("TLD_%d" % i) or js_ref("TLD_%d" % i)
            if v:
                tlds.append(v)
        for b in bodies:
            for t in tlds:
                d = "https://%s.%s" % (b, t)
                if d not in domains:
                    domains.append(d)
        return domains

    def _probe(self, domain, deadline=None):
        """探活一个候选域名：取真实列表页，含 cell_box 才算通。返回最终 URL，失败返回 None。"""
        if deadline is None:
            deadline = time.time() + 6
        st, final, text = self._http(domain + "/list/cangku/0/1.html", deadline=deadline)
        if st == 200 and text and ("cell_box" in text or "web_api_types" in text):
            # ★ 只取 origin（协议+域名），不要带 /list/... 路径！
            # 原先直接返回 final（带完整路径）会污染 xurl，导致之后所有
            # xurl + "/list/..." 拼出来的地址都错，分类全变成同一页内容，
            # 点影片拿到的也是列表页标题、显示已失效。
            try:
                parts = urllib.parse.urlsplit(final or domain)
                if parts.scheme and parts.netloc:
                    return self._to_ascii_url("%s://%s" % (parts.scheme, parts.netloc))
            except Exception:
                pass
            return (final or domain).rstrip("/")
        return None

    def get_domain(self, deadline=None):
        if deadline is None:
            deadline = time.time() + 11
        if not hasattr(self, '_domain_cache'):
            self._domain_cache = None
            self._domain_cache_time = 0
        now = int(time.time())
        if self._domain_cache and now - self._domain_cache_time < 1800:
            st, _f, text = self._http(self._domain_cache,
                                      deadline=min(deadline, time.time() + 3))
            if st == 200 and text and len(text) > 100:
                self._domain_ok = True
                return self._domain_cache
            self._domain_cache = None
            self._domain_cache_time = 0
        candidates = []
        # 发布页(github.io 移动端可能打不开)限时4秒，挂了还有保底域名竞速，不死等
        try:
            st, _f, text = self._http("https://404xav.github.io/url8/",
                                      deadline=min(deadline, time.time() + 4))
            if st == 200 and text:
                candidates = self._parse_publish_page(text)
            else:
                self._diag = "发布页 st=%s" % st
        except Exception:
            pass
        for fb in ["https://404xav.de", "https://404xav.us", "https://404xav.cc"]:
            if fb not in candidates:
                candidates.append(fb)
        winner = None
        if candidates and deadline - time.time() > 0.5:
            ex = ThreadPoolExecutor(max_workers=min(6, len(candidates)))
            try:
                pending = {ex.submit(self._probe, c, deadline) for c in candidates}
                while pending:
                    left = deadline - time.time()
                    if left <= 0:
                        break
                    done, pending = wait(pending, timeout=left,
                                         return_when=FIRST_COMPLETED)
                    if not done:
                        break
                    for fut in done:
                        try:
                            u = fut.result()
                        except Exception:
                            u = None
                        if u:
                            winner = u
                            break
                    if winner:
                        break
            finally:
                try:
                    ex.shutdown(wait=False, cancel_futures=True)
                except TypeError:
                    ex.shutdown(wait=False)
        if winner:
            self._domain_cache = winner
            self._domain_cache_time = now
            self._domain_ok = True
            return winner
        self._domain_ok = False
        self._diag = (self._diag + " 候选%d个全不通" % len(candidates)).strip()
        if candidates:
            # 不把死域名缓存30分钟：短缓存60秒，下次进源重新发现
            self._domain_cache = candidates[0]
            self._domain_cache_time = now - 1800 + 60
            return candidates[0]
        return "https://4042613.art"

    # ---------- 播放信息 ----------
    def _decrypt_play_data(self, play_data):
        """play_data: base64 -> zlib raw-deflate(-15) -> JSON，取 video 字段。
        解出来是 [] 表示源站已删片；video 是图片地址表示占位图，都按失效处理。"""
        try:
            raw = base64.b64decode(play_data)
            data = json.loads(zlib.decompress(raw, -15).decode('utf-8'))
            if isinstance(data, list):
                return "", None
            if not isinstance(data, dict):
                return "", None
            video = data.get("video", "") or ""
            if not isinstance(video, str):
                return "", None
            if video.startswith("/static/img/") or video.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
                return "", data.get("info")
            return video, data.get("info")
        except Exception:
            return "", None

    def _get_play_info(self, page_html):
        m = re.search(r'var\s+play_data\s*=\s*"([^"]+)"', page_html or "")
        if not m:
            return "", None
        return self._decrypt_play_data(m.group(1))

    def _get_title(self, page_url):
        try:
            page_html = self._req(page_url)
            title_match = re.search(r'<title>(.*?)</title>', page_html)
            if title_match:
                title = re.sub(r'[\s\u200b]+', '', title_match.group(1)).split('|')[0].strip()
                return html.unescape(title)
        except Exception:
            pass
        return ""

    def _parse_master_variants(self, text, base_url):
        """解析 master playlist，返回 [(清晰度, 分集地址, 码率)]，按码率从低到高排。"""
        variants = []
        base = base_url.rsplit('/', 1)[0]
        lines = text.split('\n')
        for i, line in enumerate(lines):
            s = line.strip()
            if s.startswith('#EXT-X-STREAM-INF'):
                bw_m = re.search(r'BANDWIDTH=(\d+)', s)
                bw = int(bw_m.group(1)) if bw_m else 0
                res_m = re.search(r'RESOLUTION=\d+x(\d+)', s)
                name_m = re.search(r'NAME="([^"]+)"', s)
                if i + 1 < len(lines):
                    u = lines[i + 1].strip()
                    if u and not u.startswith('#'):
                        if not u.startswith('http'):
                            u = base + '/' + u
                        label = name_m.group(1) if name_m else ((res_m.group(1) + 'p') if res_m else (str(bw // 1000) + 'k'))
                        variants.append((label, u, bw))
        variants.sort(key=lambda x: x[2])
        return variants

    # ---------- 解析 ----------
    def _div_block(self, html_text, class_name):
        """取 class="X" 的 div 完整块（按 div 深度配对找结束）。"""
        idx = html_text.find('class="%s"' % class_name)
        if idx < 0:
            return ""
        div_start = html_text.rfind('<div', 0, idx)
        if div_start < 0:
            return ""
        depth = 0
        pos = div_start
        while pos < len(html_text):
            m = re.search(r'<(/?)div\b', html_text[pos:])
            if not m:
                return html_text[div_start:]
            if m.group(1) == '/':
                depth -= 1
                if depth == 0:
                    return html_text[div_start:pos + m.end()]
            else:
                depth += 1
            pos = pos + m.end()
        return html_text[div_start:]

    def parse_folders(self, html_text):
        """一级页面：解析 web_api_types 里的 <li>，返回 folder 列表。"""
        videos = []
        try:
            block = self._div_block(html_text, 'web_api_types')
            if not block:
                return videos
            for href, name in re.findall(r'<li[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.DOTALL):
                href = href.strip()
                name = re.sub(r'<[^>]+>', '', name).strip()
                name = html.unescape(name)
                if not href or not name:
                    continue
                if href.startswith('http') and not href.startswith(self.xurl):
                    continue
                videos.append({
                    "vod_id": "dir_%s" % href,
                    "vod_name": name,
                    "vod_pic": "",
                    "vod_remarks": "",
                    "vod_tag": "folder"
                })
        except Exception:
            pass
        return videos

    def parse_movies(self, html_text):
        """二级/影片页面：解析 web_grid_box 里的 cell_box，返回影片列表。"""
        videos = []
        try:
            parts = re.split(r'<div class="cell_box">', html_text)
            for cell in parts[1:]:
                m = re.search(r'<a[^>]*href="([^"]+)"', cell)
                if not m:
                    continue
                href = m.group(1).strip()
                if not href:
                    continue
                if href.startswith('/'):
                    full_href = self.xurl + href
                elif href.startswith('http'):
                    full_href = href
                else:
                    full_href = self.xurl + '/' + href
                tm = re.search(r'<div class="v_title">(.*?)</div>', cell, re.DOTALL)
                name = re.sub(r'<[^>]+>', '', tm.group(1)).strip() if tm else ''
                name = html.unescape(name)
                pic = ''
                im = re.search(r'<img[^>]*(?:data-original|src)="([^"]+)"', cell)
                if im:
                    pic = im.group(1)
                    if pic.startswith('//'):
                        pic = 'https:' + pic
                    elif pic.startswith('/'):
                        pic = self.xurl + pic
                remark = ''
                rm = re.search(r'<div class="v_time">(.*?)</div>', cell, re.DOTALL)
                if rm:
                    remark = re.sub(r'<[^>]+>', '', rm.group(1)).strip()
                videos.append({
                    "vod_id": full_href,
                    "vod_name": name,
                    "vod_pic": pic,
                    "vod_remarks": remark
                })
        except Exception:
            pass
        return videos

    # ---------- TVBox 接口 ----------
    def homeVideoContent(self):
        return {"list": self._diag_card("首页推荐空,进分类看")}

    def homeContent(self, filter):
        deadline = time.time() + 11
        self._ensure_domain(deadline)
        classes = []
        try:
            page_html = self._req(self.xurl + "/", deadline=deadline)
            idx_start = page_html.find('class="index_list"')
            idx_end = page_html.find('</ul>', idx_start)
            block = page_html[idx_start:idx_end + 5] if idx_start > 0 else page_html
            items = re.findall(
                r'href="(/list/([a-zA-Z0-9]+)/0/1\.html)"[^>]*>.*?</i>(.*?)</a>',
                block,
                re.DOTALL
            )
            for href, tid, name in items:
                clean_name = re.sub(r'<[^>]+>', '', name).strip()
                clean_name = html.unescape(clean_name)
                if tid and clean_name:
                    classes.append({"type_id": tid, "type_name": clean_name})
        except Exception:
            pass
        if not classes:
            classes = [
                {"type_id": "xvweb", "type_name": "xvideos"},
                {"type_id": "xnweb", "type_name": "xnxx"},
                {"type_id": "cangku", "type_name": "仓库资源"},
                {"type_id": "91web", "type_name": "91资源"},
                {"type_id": "91cnweb", "type_name": "91资源cn"},
                {"type_id": "aiwu", "type_name": "原创资源"},
                {"type_id": "jipinvip", "type_name": "极品资源"},
                {"type_id": "ckbh", "type_name": "百货仓库"},
                {"type_id": "ckll", "type_name": "伦理资源"},
                {"type_id": "hsckzy", "type_name": "HSCK资源"},
                {"type_id": "heiliao", "type_name": "黑料资源"},
                {"type_id": "dnzzy", "type_name": "大奶子资源"},
                {"type_id": "fqzy", "type_name": "番茄资源"},
                {"type_id": "yellowzy", "type_name": "黄色资源"},
                {"type_id": "sex8", "type_name": "杏吧资源"},
                {"type_id": "thzy", "type_name": "桃花资源"},
                {"type_id": "xbao", "type_name": "细胞资源"},
                {"type_id": "1mzy", "type_name": "百万资源"},
                {"type_id": "fhzy", "type_name": "番号资源"},
                {"type_id": "laosebi", "type_name": "色P资源"},
                {"type_id": "155zy", "type_name": "155资源"},
                {"type_id": "yutu", "type_name": "玉兔资源"},
                {"type_id": "jkun", "type_name": "jkun资源"},
                {"type_id": "senlin", "type_name": "森林资源"},
                {"type_id": "naixxzy", "type_name": "奶香香资源"},
                {"type_id": "dadizy", "type_name": "大地资源"},
                {"type_id": "lebo", "type_name": "乐播资源"},
                {"type_id": "lajiao", "type_name": "辣椒资源"},
                {"type_id": "didizy", "type_name": "滴滴资源"},
                {"type_id": "shayu", "type_name": "鲨鱼资源"},
                {"type_id": "jingpinx", "type_name": "精品X资源"},
                {"type_id": "xiaojizy", "type_name": "小鸡资源"},
                {"type_id": "doudou", "type_name": "豆豆资源"},
                {"type_id": "soavzy", "type_name": "SOAV资源"},
                {"type_id": "xiangjiao", "type_name": "香蕉资源"},
                {"type_id": "aosika", "type_name": "奥斯卡资源"},
                {"type_id": "msnzy", "type_name": "美少女资源"},
                {"type_id": "ysjzy", "type_name": "淫水机资源"},
                {"type_id": "xnezy", "type_name": "香奶儿资源"},
                {"type_id": "bpzy", "type_name": "白嫖资源"},
                {"type_id": "xsmzy", "type_name": "小湿妹资源"},
                {"type_id": "havzy", "type_name": "黄AV资源"},
            ]
        return {"class": classes, "list": [], "filters": {}}

    def categoryContent(self, cid, pg, filter, ext):
        deadline = time.time() + 11
        self._ensure_domain(deadline)
        result = {}
        page = int(pg) if pg else 1
        if str(cid) == "diag":
            return {'list': self._diag_card("诊断"), 'page': 1, 'pagecount': 1,
                    'limit': 1, 'total': 1}
        if cid.startswith("dir_"):
            href = cid[4:]
            if page == 1:
                url = "%s%s" % (self.xurl, href)
            else:
                if href.endswith('.html'):
                    url = "%s%s/%d.html" % (self.xurl, href[:-5], page)
                else:
                    url = "%s%s/%d.html" % (self.xurl, href, page)
            html_text = self._req(url, deadline=deadline)
            videos = self.parse_movies(html_text)
            if not videos and page == 1:
                videos = self._diag_card("列表失败/无内容")
                result.update({'list': videos, 'page': 1, 'pagecount': 1,
                               'limit': 1, 'total': 1})
                return result
            result['list'] = videos
            result['page'] = pg
            result['pagecount'] = 9999 if videos else page
            result['limit'] = 90
            result['total'] = 999999 if videos else (page - 1) * 90
            return result
        if cid in self.folder_cates:
            url = "%s/list/%s/0/1.html" % (self.xurl, cid)
            html_text = self._req(url, deadline=deadline)
            videos = self.parse_folders(html_text)
            if not videos:
                videos = self.parse_movies(html_text)
            if not videos:
                videos = self._diag_card("列表失败/无内容")
            result['list'] = videos
            result['page'] = 1
            result['pagecount'] = 1
            result['limit'] = 90
            result['total'] = len(videos)
        else:
            url = "%s/list/%s/0/%d.html" % (self.xurl, cid, page)
            html_text = self._req(url, deadline=deadline)
            videos = self.parse_movies(html_text)
            if not videos and page == 1:
                return {'list': self._diag_card("列表失败/无内容"), 'page': 1,
                        'pagecount': 1, 'limit': 1, 'total': 1}
            result['list'] = videos
            result['page'] = pg
            result['pagecount'] = 9999 if videos else page
            result['limit'] = 90
            result['total'] = 999999 if videos else (page - 1) * 90
        return result

    def detailContent(self, ids):
        deadline = time.time() + 13
        did = ids[0]
        if str(did) == "diag":
            return {"list": [{"vod_id": "diag", "vod_name": "404 诊断",
                              "vod_pic": "", "vod_remarks": self._diag,
                              "vod_content": "域名/列表请求失败：" + self._diag,
                              "vod_play_from": "说明", "vod_play_url": "诊断$diag"}]}
        self._ensure_domain(deadline)
        # 详情页只抓一次(原先 _get_title 抓一遍、详情再抓一遍,各重试5次)
        page_html = self._req(did, deadline=deadline)
        title = ""
        tm = re.search(r'<title>(.*?)</title>', page_html or "")
        if tm:
            title = html.unescape(re.sub(r'[\s\u200b]+', '', tm.group(1)).split('|')[0].strip())
        if not title:
            title = did.split('/')[-1].replace('.html', '') if '/' in did else did
        play_url = ""
        pic = ""
        info = None
        try:
            play_url, info = self._get_play_info(page_html)
            if isinstance(info, list) and len(info) > 1 and isinstance(info[1], str) and info[1].startswith('http'):
                pic = info[1]
        except Exception:
            pass
        if not play_url:
            return {"list": [{
                "vod_id": did,
                "vod_name": title,
                "vod_pic": pic,
                "type_name": "影片",
                "vod_year": "",
                "vod_area": "",
                "vod_remarks": "已失效 " + self._diag,
                "vod_actor": "",
                "vod_director": "",
                "vod_content": "该视频源站已删除或暂无资源 " + self._diag,
                "vod_play_from": "已失效",
                "vod_play_url": "暂无播放地址$diag"
            }]}
        # 分辨率放线路里（每条线路一个清晰度），选集只留“正片”：
        # 线路 = 360p / 480p / 1080p / 嗅探播放，点哪条线路就是哪个清晰度，
        # 选集里不再出现分辨率。只有一个清晰度时，线路就叫“直连播放”。
        # master 取不到分集时，只给一个直连入口，地址原样直出。
        variants = []
        if '.m3u8' in play_url:
            # 取 master 解析全部清晰度让用户选；与详情共用13秒总时限，
            # 原先 2x20s 叠在两次详情抓取(各52s)之后最坏一百多秒。
            for _try in range(2):
                if deadline - time.time() <= 1:
                    break
                try:
                    st, _f, mtext = self._http(play_url, deadline=deadline)
                    if st == 200 and mtext and '#EXT-X-STREAM-INF' in mtext:
                        variants = self._parse_master_variants(mtext, play_url)
                        break
                except Exception:
                    pass
                if variants:
                    break
        line_names = []
        line_urls = []
        if len(variants) > 1:
            for label, vurl, _bw in variants:
                line_names.append(label)
                line_urls.append("正片$%s" % vurl)
        else:
            line_names.append("直连播放")
            line_urls.append("正片$%s" % play_url)
        line_names.append("嗅探播放")
        line_urls.append("正片$%s" % did)
        return {"list": [{
            "vod_id": did,
            "vod_name": title,
            "vod_pic": pic,
            "type_name": "影片",
            "vod_year": "",
            "vod_area": "",
            "vod_remarks": "",
            "vod_actor": "",
            "vod_director": "",
            "vod_content": title,
            "vod_play_from": "$$$".join(line_names),
            "vod_play_url": "$$$".join(line_urls)
        }]}

    def playerContent(self, flag, id, vipFlags):
        # 嗅探播放：把详情页交给 TVBox 内置嗅探（parse=1），由它自己找视频；
        # 直连播放：m3u8 原样直出（parse=0）。
        result = {}
        result["playUrl"] = ""
        result["header"] = {
            "User-Agent": self.ua,
            "Origin": self.xurl,
            "Referer": self.xurl + "/",
        }
        if str(id) == "diag" or not id:
            result["parse"] = 0
            result["url"] = ""
            result["msg"] = "暂无播放地址 " + getattr(self, "_diag", "")
        elif flag == "嗅探播放":
            result["parse"] = 1
            result["url"] = id
        else:
            result["parse"] = 0
            result["url"] = id
        return result

    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)

    def searchContentPage(self, key, quick, page):
        deadline = time.time() + 11
        self._ensure_domain(deadline)
        page = int(page or 1)
        url = '%s/search/cangku/%s/%s.html' % (self.xurl, urllib.parse.quote(key), page)
        html_text = self._req(url, deadline=deadline)
        videos = self.parse_movies(html_text)
        if not videos:
            if page > 1:
                return {'list': [], 'page': page, 'pagecount': page,
                        'limit': 90, 'total': (page - 1) * 90}
            return {'list': self._diag_card("搜索无结果/失败"), 'page': 1,
                    'pagecount': 1, 'limit': 1, 'total': 1}
        return {
            'list': videos,
            'page': page,
            'pagecount': 9999,
            'limit': 90,
            'total': 999999
        }

    def localProxy(self, params):
        return [404, "text/plain", b""]
