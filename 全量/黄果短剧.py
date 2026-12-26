# -*- coding: utf-8 -*-
"""
@Spider Name : 黄果短剧
@Author      : 宝（按用户给的玩物社区模板 + 黄果需求文档思路）
@Description : 玩物社区骨架 + 黄果站结构
  - 域名：保底 huangguoai.com → 发布页 huangguoai.pages.dev/publish.js 现场解析
    subdomains[0] + urls 后缀组合候选域名，逐个探活；30 分钟缓存；全部失败用保底。
    注意：发布页后缀会轮换（需求文档里的 ediayikma.cc/agdkczeyx.cc 已换成
    uvtpxsjs.cc/qdzsjtzsb.cc），所以后缀必须现场从发布页取，不能写死。
  - 图片：AES-128-CBC 加密（同款 key/IV），localProxy 里解密再返回。
  - 列表：HTML 定界数组取 hg-drama-card / hg-rank-item / hg-topic-card；
    吃瓜走 /api/posts（HTML 里是 JS 渲染，无卡片）。
  - 详情：/api/videos/{id} 取集数列表；吃瓜帖子走 /api/posts/{id}/playback。
  - 播放：POST /api/videos/{id}/episodes/{ep}/playback（单集用 /api/videos/{id}/playback）
    取 data.streams.main（真 m3u8，带 auth_key，有时效，现取现用）；
    播放须带 x-cdn-auth / x-cdn-app 头（从 data.cdn 取）。
  - 搜索：/api/search?q={kw}。
  只用 urllib 标准库（不用 requests / BeautifulSoup），TVBox 自带 Python 就能跑。
  - 2026-12-23 修移动关VPN没内容：旧版只测 huangguoai.com，发布页 pages.dev
    移动网打不开就回退死域名、从不试 .cc 新域名。现内置当前 .cc 候选 +
    CloudFront 直连域名并行竞速（真实首页 hg-drama-card 才算活，9秒封顶），
    全挂才读发布页（两个 pages.dev）现场发现再竞速。封面图床换 pic.hfdqcn.cn
    （旧 pic.qnlycc.cn 已超时），集名只出第N集（站上集标题是整段简介）。
"""
import json
import re
import time
import gzip
import base64
from urllib.parse import quote, quote_plus, unquote, urljoin
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
import http.client
import threading

_HOST_CACHE = {'url': '', 'ts': 0}
# 当前活域名（2026-12-23 发布页实测）：.cc 轮换域名优先，CloudFront 直连次之
_KNOWN_HOSTS = [
    'https://thu.fsiczmhnrk.cc', 'https://thu.rrnmegwguz.cc',
    'https://pku.fsiczmhnrk.cc', 'https://pku.rrnmegwguz.cc',
    'https://fdu.fsiczmhnrk.cc', 'https://fdu.rrnmegwguz.cc',
    'https://sjtu.fsiczmhnrk.cc', 'https://sjtu.rrnmegwguz.cc',
    'https://d2f1636icqru0f.cloudfront.net',
    'https://d2prlw64zv3q3a.cloudfront.net',
    'https://huangguoai.com',
]

try:
    from base.spider import Spider as BaseSpider
except Exception:
    BaseSpider = object


class Spider(BaseSpider):

    def __init__(self):
        # 巡查20261223: 壳未调init就调home/homeVideo时不崩(init零网络,壳再调init(extend)覆盖)
        try:
            self.init("")
        except Exception:
            pass
    def getName(self):
        return "黄果短剧"

    def init(self, extend=""):
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36"
                " (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        # AES key/IV：同款（玩物社区 / 91JAV / 51吃瓜），ASCII 字节直接当 key/IV
        self._aes_key = b"f5d965df75336270"
        self._aes_iv = b"97b60394abc2fbe1"
        self._host_cache = None
        self._host_ts = 0
        self.site_url = _HOST_CACHE['url'] or _KNOWN_HOSTS[0]
        self._host_resolved = bool(_HOST_CACHE['url'])
        self.headers["Referer"] = self.site_url + "/"
        # 播放 CDN 头（每次取址后更新，authValue 会变）
        self._cdn_auth = ""
        self._cdn_app = "150"

    # ================= 域名：保底优先 + 发布页自动发现 =================
    def _race_hosts(self, candidates, deadline):
        """并行竞速：真实首页含 hg-drama-card 才算活，第一个活的胜出。"""
        result = []
        lock = threading.Lock()
        def probe(dom):
            remain = deadline - time.time()
            if remain <= 0.5:
                return
            if self._test_domain(dom, timeout=min(6, remain)):
                with lock:
                    if not result:
                        result.append(dom)
        threads = []
        for dom in candidates:
            t = threading.Thread(target=probe, args=(dom,), daemon=True)
            try:
                t.start()
                if t.ident is not None:
                    threads.append(t)
            except Exception:
                pass
        for t in threads:
            remain = deadline - time.time()
            if remain <= 0:
                break
            t.join(timeout=remain)
            if result:
                break
        return result[0] if result else ""

    def _get_working_domain(self):
        now = time.time()
        if _HOST_CACHE['url'] and now - _HOST_CACHE['ts'] < 1800:
            return _HOST_CACHE['url']
        deadline = now + 9
        # 1) 内置候选并行竞速（.cc 优先，不依赖发布页）
        winner = self._race_hosts(_KNOWN_HOSTS, deadline)
        if winner:
            _HOST_CACHE['url'] = winner
            _HOST_CACHE['ts'] = now
            return winner
        # 2) 全挂才读发布页现场发现（两个 pages.dev 镜像）
        candidates = []
        for pub in ("https://huangguoai.pages.dev/publish.js",
                    "https://huang-guo.pages.dev/publish.js"):
            try:
                text = self._raw_get(pub, timeout=4)
                if not text:
                    continue
                m = re.search(r"var subdomains = \[(.*?)\]", text, re.S)
                subs = re.findall(r"'([a-z0-9]+)'", m.group(1)) if m else []
                m = re.search(r"var urls=\[\s*(.*?)\]", text, re.S)
                suffixes = re.findall(r"'([^']+)'", m.group(1)) if m else []
                for sub in subs[:6]:
                    for suf in suffixes:
                        cand = "https://" + sub + "." + suf.strip().rstrip("/")
                        if cand not in candidates and cand not in _KNOWN_HOSTS:
                            candidates.append(cand)
                for key in ("highSpeedUrls", "foreverUrls"):
                    m = re.search(r"var " + key + r" = \[(.*?)\]", text, re.S)
                    if m:
                        for u in re.findall(r"'(https://[^']+)'", m.group(1)):
                            u = u.strip().rstrip("/")
                            if u and u not in candidates:
                                candidates.append(u)
                if candidates:
                    break
            except Exception:
                continue
        if candidates:
            winner = self._race_hosts(candidates[:16], time.time() + 9)
            if winner:
                _HOST_CACHE['url'] = winner
                _HOST_CACHE['ts'] = time.time()
                return winner
        return _KNOWN_HOSTS[0]

    def _ensure_host(self):
        if not getattr(self, '_host_resolved', False):
            self.site_url = self._get_working_domain()
            self.headers["Referer"] = self.site_url + "/"
            self._host_resolved = True
        return self.site_url

    def _test_domain(self, domain, timeout=5):
        try:
            html = self._raw_get(domain.rstrip("/") + "/", timeout=timeout)
            return bool(html) and ("hg-drama-card" in html or "data-track-id" in html)
        except Exception:
            return False

    # ================= HTTP（urllib） =================
    def _raw_get(self, url, timeout=10, headers=None):
        h = dict(self.headers)
        h["Accept-Encoding"] = "gzip"
        if headers:
            h.update(headers)
        req = Request(url, headers=h, method="GET")
        try:
            with urlopen(req, timeout=timeout) as r:
                try:
                    raw = r.read()
                except http.client.IncompleteRead as e:
                    raw = e.partial or b""
                if r.headers.get("Content-Encoding") == "gzip" and raw:
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
                return raw.decode("utf-8", "ignore")
        except HTTPError as e:
            try:
                raw = e.read()
                if e.headers.get("Content-Encoding") == "gzip" and raw:
                    raw = gzip.decompress(raw)
                return raw.decode("utf-8", "ignore")
            except Exception:
                return ""
        except Exception:
            return ""

    def _http_get(self, url, timeout=10, headers=None):
        self._ensure_host()
        # site_url 可能已竞速换域名，旧拼接地址跟着换
        for known in _KNOWN_HOSTS:
            if url.startswith(known):
                url = self.site_url + url[len(known):]
                break
        return self._raw_get(url, timeout=timeout, headers=headers)

    def _http_get_old(self, url, timeout=10, headers=None):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        req = Request(url, headers=h, method="GET")
        try:
            with urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return raw.decode("utf-8", "ignore")
        except HTTPError as e:
            try:
                raw = e.read()
                if e.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return raw.decode("utf-8", "ignore")
            except Exception:
                return ""
        except Exception:
            return ""

    def _http_post_json(self, url, data=None, timeout=10):
        self._ensure_host()
        for known in _KNOWN_HOSTS:
            if url.startswith(known):
                url = self.site_url + url[len(known):]
                break
        for attempt in range(2):
            out = self._post_json_once(url, data, timeout)
            if out:
                return out
        return {}

    def _post_json_once(self, url, data=None, timeout=10):
        body = json.dumps(data or {}).encode("utf-8")
        h = dict(self.headers)
        h["Content-Type"] = "application/json"
        req = Request(url, data=body, headers=h, method="POST")
        try:
            with urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode("utf-8", "ignore"))
        except HTTPError as e:
            try:
                raw = e.read()
                return json.loads(raw.decode("utf-8", "ignore"))
            except Exception:
                return {}
        except Exception:
            return {}

    def _api_get(self, path, timeout=10):
        url = self.site_url.rstrip("/") + path
        txt = self._http_get(url, timeout=timeout, headers={"Accept": "application/json"})
        try:
            return json.loads(txt)
        except Exception:
            return {}

    # ================= 首页分类 =================
    def homeContent(self, filter):
        classes = [
            {"type_id": "recommend", "type_name": "精选推荐"},
            {"type_id": "newest", "type_name": "最近上新"},
            {"type_id": "ai-duanju", "type_name": "AI成人短剧"},
            {"type_id": "ai-manju", "type_name": "AI成人漫剧"},
            {"type_id": "ai-huanlian", "type_name": "AI换脸"},
            {"type_id": "ai-mogai", "type_name": "AI魔改"},
            {"type_id": "topic", "type_name": "📌专题"},
            {"type_id": "ranks_hot", "type_name": "排行榜"},
            {"type_id": "chigua_all", "type_name": "黄果吃瓜"},
            {"type_id": "author_156291", "type_name": "黄果官方"},
            {"type_id": "author_156305", "type_name": "黄果ai大师"},
        ]
        filters = {
            "ranks_hot": [{"key": "榜单", "name": "榜单", "value": [
                {"n": "热播榜", "v": "hot"},
                {"n": "推荐榜", "v": "recommend"},
                {"n": "潜力榜", "v": "potential"},
            ]}],
            "chigua_all": [{"key": "类型", "name": "类型", "value": [
                {"n": "全部", "v": "all"},
                {"n": "热门吃瓜", "v": "remen-chigua"},
                {"n": "AI原创", "v": "ai-yuanchuang"},
            ]}],
        }
        return {"class": classes, "filters": filters, "list": []}

    # ================= 列表 =================
    def _abs(self, href):
        if not href:
            return ""
        if href.startswith("http"):
            return href
        return urljoin(self.site_url + "/", href.lstrip("/"))

    def _pic(self, raw):
        """封面：相对路径补图床域名；走 localProxy 解密（getProxyUrl）。"""
        if not raw:
            return ""
        raw = raw.strip()
        if raw.startswith("//"):
            raw = "https:" + raw
        elif raw.startswith("/"):
            raw = "https://pic.hfdqcn.cn" + raw
        # 去掉占位图
        if "cover-placeholder" in raw:
            return ""
        try:
            proxy_base = self.getProxyUrl()
        except Exception:
            proxy_base = ""
        if proxy_base:
            raw = raw.replace("pic.qnlycc.cn", "pic.hfdqcn.cn")
            return proxy_base + "&action=pic&url=" + quote_plus(raw) + "&f=cover.jpg"
        return raw + "@Referer=" + self.site_url + "/"

    def _parse_drama_cards(self, html):
        """定界数组：从 data-track-id 截到 hg-drama-card__tags 尾部，防污染。"""
        out = []
        if not html:
            return out
        pat = re.compile(r'data-track-id="(\d+)"(.*?)<div class="hg-drama-card__tags">', re.S)
        for m in pat.finditer(html):
            vid = m.group(1)
            seg = m.group(2)
            title = ""
            tm = re.search(r'data-track-title="([^"]+)"', seg)
            if tm:
                title = tm.group(1)
            if not title:
                tm = re.search(r'hg-drama-card__title">\s*<a[^>]*>([^<]+)</a>', seg)
                title = tm.group(1).strip() if tm else ""
            if not title:
                continue
            img = ""
            im = re.search(r'data-src="([^"]+)"', seg)
            if im:
                img = im.group(1)
            ep = ""
            em = re.search(r'hg-drama-card__episode">([^<]+)<', seg)
            if em:
                ep = em.group(1).strip()
            score = ""
            sm = re.search(r'hg-drama-card__score">([^<]+)<', seg)
            if sm:
                score = sm.group(1).strip()
            desc = ""
            dm = re.search(r'hg-drama-card__desc">([^<]+)</p>', seg, re.S)
            if dm:
                desc = re.sub(r"\s+", " ", dm.group(1)).strip()
            remark = " / ".join([x for x in [score, ep] if x])
            out.append({
                "vod_id": "video_" + vid,
                "vod_name": title,
                "vod_pic": self._pic(img),
                "vod_remarks": remark,
                "vod_content": desc,
            })
        return out

    def _parse_rank_items(self, html):
        """定界数组：从 data-track-id 截到 hg-rank-item__side 尾部。"""
        out = []
        if not html:
            return out
        pat = re.compile(r'data-track-id="(\d+)"(.*?)<div class="hg-rank-item__side">', re.S)
        for m in pat.finditer(html):
            vid = m.group(1)
            seg = m.group(2)
            title = ""
            tm = re.search(r'data-track-title="([^"]+)"', seg)
            if tm:
                title = tm.group(1)
            if not title:
                continue
            img = ""
            im = re.search(r'data-src="([^"]+)"', seg)
            if im:
                img = im.group(1)
            heat = ""
            hm = re.search(r'hg-rank-item__heat-value">([^<]+)<', seg)
            if hm:
                heat = hm.group(1).strip()
            rank = ""
            rm = re.search(r'hg-rank-num[^"]*">([^<]+)<', seg)
            if rm:
                rank = rm.group(1).strip()
            desc = ""
            dm = re.search(r'hg-rank-item__desc">([^<]+)</p>', seg, re.S)
            if dm:
                desc = re.sub(r"\s+", " ", dm.group(1)).strip()
            remark = " / ".join([x for x in [("第" + rank + "名") if rank else "", ("热度 " + heat) if heat else ""] if x])
            out.append({
                "vod_id": "video_" + vid,
                "vod_name": title,
                "vod_pic": self._pic(img),
                "vod_remarks": remark,
                "vod_content": desc,
            })
        return out

    def _parse_topic_cards(self, html):
        """专题一级：<a class="hg-topic-card" ... <h2 class="hg-topic-card__title">。"""
        out = []
        if not html:
            return out
        pat = re.compile(r'<a class="hg-topic-card" href="([^"]+)"(.*?)<h2 class="hg-topic-card__title">([^<]+)</h2>', re.S)
        for m in pat.finditer(html):
            href, seg, name = m.group(1), m.group(2), m.group(3).strip()
            img = ""
            im = re.search(r'data-src="([^"]+)"', seg)
            if im:
                img = im.group(1)
            cnt = ""
            cm = re.search(r'hg-topic-card__meta">\s*<span>([^<]+)</span>', seg)
            if cm:
                cnt = cm.group(1).strip()
            out.append({
                "vod_id": "dir_topic_" + href.strip("/"),
                "vod_name": name,
                "vod_pic": self._pic(img),
                "vod_remarks": cnt,
                "vod_tag": "folder",
            })
        return out

    def _api_video_items(self, items):
        """把 /api/home/latest、/api/home/recommends、/api/search 的 items 转成 vod 列表。"""
        out = []
        for it in items or []:
            vid = str(it.get("id", ""))
            title = it.get("title", "")
            if not vid or not title:
                continue
            cover = it.get("cover", "") or ""
            score = it.get("score", "")
            ep = ""
            if it.get("total_episodes"):
                ep = "共%s集" % it.get("total_episodes")
            remark = (" / ".join([x for x in [(str(score) + "分") if score else "", ep] if x]))
            out.append({
                "vod_id": "video_" + vid,
                "vod_name": title,
                "vod_pic": self._pic(cover),
                "vod_remarks": remark,
                "vod_content": (it.get("desc") or ""),
            })
        return out

    def _api_post_items(self, items):
        out = []
        for it in items or []:
            pid = str(it.get("id", ""))
            title = it.get("title", "")
            if not pid or not title:
                continue
            cover = it.get("cover", "") or ""
            hot = it.get("hot", "")
            remark = ("热度 %s" % hot) if hot else ""
            tags = it.get("tags") or []
            desc = " / ".join(tags) if tags else ""
            out.append({
                "vod_id": "post_" + pid,
                "vod_name": title,
                "vod_pic": self._pic(cover),
                "vod_remarks": remark,
                "vod_content": desc,
            })
        return out

    def homeVideoContent(self):
        try:
            r = self.categoryContent("recommend", "1", False, {})
            lst = (r.get("list") or [])[:24] if isinstance(r, dict) else []
            return {"list": lst or [{"vod_id": "diag", "vod_name": "黄果短剧 诊断", "vod_pic": "", "vod_remarks": "首页推荐空,进精选推荐分类看诊断"}]}
        except Exception:
            return {"list": [{"vod_id": "diag", "vod_name": "黄果短剧 诊断", "vod_pic": "", "vod_remarks": "首页推荐失败,进精选推荐分类看诊断"}]}

    def categoryContent(self, cid, pg, filter, extend):
        page = int(pg) if pg else 1
        result = {"list": [], "page": pg, "pagecount": 9999, "limit": 90, "total": 999999}
        self._ensure_host()

        # ---- 专题二级：点专题进它的影片列表（dir_topic_ 前缀） ----
        if cid.startswith("dir_topic_"):
            path = cid.replace("dir_topic_", "").strip("/")
            url = self.site_url.rstrip("/") + "/" + path + ("/%d/" % page if page > 1 else "/")
            html = self._http_get(url)
            result["list"] = self._parse_drama_cards(html)
            return self._finish_category(result, page)

        # ---- 排行榜（热播/推荐/潜力） ----
        if cid.startswith("ranks"):
            rank = "hot"
            if extend and isinstance(extend, dict) and extend.get("榜单"):
                rank = extend["榜单"]
            elif cid == "ranks_recommend":
                rank = "recommend"
            elif cid == "ranks_potential":
                rank = "potential"
            url = self.site_url.rstrip("/") + "/ranks/" + rank + ("/%d/" % page if page > 1 else "/")
            html = self._http_get(url)
            result["list"] = self._parse_rank_items(html)
            return self._finish_category(result, page)

        # ---- 黄果吃瓜（API，HTML 里是 JS 渲染） ----
        if cid.startswith("chigua"):
            route = "all"
            if extend and isinstance(extend, dict) and extend.get("类型"):
                route = extend["类型"]
            if route in ("remen-chigua", "ai-yuanchuang"):
                j = self._api_get("/api/posts/category/%s?page=%d" % (route, page))
            else:
                j = self._api_get("/api/posts?page=%d" % page)
            data = j.get("data", {}) if isinstance(j, dict) else {}
            if not isinstance(data, dict):
                data = {}
            result["list"] = self._api_post_items(data.get("items", []))
            return self._finish_category(result, page)

        # ---- 精选推荐 / 最近上新（API） ----
        if cid == "recommend":
            j = self._api_get("/api/home/recommends?page=%d" % page)
            data = j.get("data", {}) if isinstance(j, dict) else {}
            if not isinstance(data, dict):
                data = {}
            result["list"] = self._api_video_items(data.get("items", []))
            return self._finish_category(result, page)
        if cid == "newest":
            j = self._api_get("/api/home/latest?page=%d" % page)
            data = j.get("data", {}) if isinstance(j, dict) else {}
            if not isinstance(data, dict):
                data = {}
            result["list"] = self._api_video_items(data.get("items", []))
            return self._finish_category(result, page)

        # ---- 黄果官方（author/{id}/video/{page}/） ----
        if cid.startswith("author_"):
            aid = cid.replace("author_", "")
            url = self.site_url.rstrip("/") + "/author/%s/video/%d/" % (aid, page)
            html = self._http_get(url)
            result["list"] = self._parse_drama_cards(html)
            return self._finish_category(result, page)

        # ---- 专题一级 ----
        if cid == "topic":
            url = self.site_url.rstrip("/") + "/topics/"
            html = self._http_get(url)
            result["list"] = self._parse_topic_cards(html)
            return self._finish_category(result, page)

        # ---- 影片分类（AI短剧/漫剧/换脸/魔改）：HTML 列表，翻页 /{n}/ ----
        if cid in ("ai-duanju", "ai-manju", "ai-huanlian", "ai-mogai"):
            url = self.site_url.rstrip("/") + "/" + cid + ("/%d/" % page if page > 1 else "/")
            html = self._http_get(url)
            result["list"] = self._parse_drama_cards(html)
            return self._finish_category(result, page)

        return self._finish_category(result, page)

    def _finish_category(self, result, page):
        if not result.get("list"):
            if page > 1:
                result["pagecount"] = page
            else:
                result["pagecount"] = 1
                result["list"] = [{
                    "vod_id": "video_0",
                    "vod_name": "⚠️ 黄果域名连不上（移动网拦截），挂VPN或稍后重试",
                    "vod_pic": "", "vod_remarks": "诊断", "vod_content": "",
                }]
        return result

    # ================= 详情 =================
    def detailContent(self, array):
        if not array:
            return {"list": []}
        vod_id = array[0]
        # ---- 专题文件夹：直接返回它的影片列表当详情（TVBox 文件夹走 categoryContent，这里兜底） ----
        if vod_id.startswith("dir_topic_"):
            return {"list": []}
        # ---- 吃瓜帖子 ----
        if vod_id.startswith("post_"):
            pid = vod_id.replace("post_", "")
            j = self._api_get("/api/posts/%s" % pid)
            data = j.get("data", {}) if isinstance(j, dict) else {}
            if not isinstance(data, dict):
                data = {}
            title = data.get("title", "") or ("帖子 %s" % pid)
            cover = data.get("cover", "") or ""
            desc = data.get("desc", "") or ""
            # 帖子有几个视频：先调 playback 取 videos 数量
            play = self._post_playback(pid)
            vids = play.get("videos", []) if isinstance(play, dict) else []
            if vids:
                play_from = "黄果专线"
                play_url = "#".join(["第%d集$%s" % (i + 1, "postplay_%s_%d" % (pid, i)) for i in range(len(vids))])
            else:
                play_from = "黄果专线"
                play_url = "正片$postplay_%s_0" % pid
            vod = {
                "vod_id": vod_id,
                "vod_name": title,
                "vod_pic": self._pic(cover),
                "vod_remarks": "",
                "vod_content": desc,
                "vod_play_from": play_from,
                "vod_play_url": play_url,
            }
            return {"list": [vod]}
        # ---- 影片 ----
        if vod_id.startswith("video_"):
            vid = vod_id.replace("video_", "")
            j = self._api_get("/api/videos/%s" % vid)
            data = j.get("data", {}) if isinstance(j, dict) else {}
            if not isinstance(data, dict):
                data = {}
            title = data.get("title", "") or ("影片 %s" % vid)
            cover = data.get("cover", "") or ""
            desc = data.get("description", "") or ""
            score = data.get("score", "")
            episodes = data.get("episodes", []) or []
            if episodes:
                # 多集：每集一个选集项，playerContent 再取址
                # 集名一律第N集：站上集标题是「剧名+N/epN/整段简介」等，
                # 短标题也不能留（2026-12-23 用户要求，实测 2833 等全是剧名+N）
                def _ep_name(ep, idx):
                    try:
                        n = int(ep.get("ep_num"))
                    except Exception:
                        n = 0
                    return "第%d集" % (n if n > 0 else idx + 1)
                play_url = "#".join([
                    "%s$videoplay_%s_%s" % (_ep_name(ep, i), vid, ep.get("ep_num"))
                    for i, ep in enumerate(episodes)
                ])
            else:
                play_url = "正片$videoplay_%s_1" % vid
            vod = {
                "vod_id": vod_id,
                "vod_name": title,
                "vod_pic": self._pic(cover),
                "vod_remarks": (str(score) + "分") if score else "",
                "vod_content": desc,
                "vod_play_from": "黄果专线",
                "vod_play_url": play_url,
            }
            return {"list": [vod]}
        return {"list": []}

    # ================= 播放取址 =================
    def _video_playback(self, vid, ep):
        """POST /api/videos/{id}/episodes/{ep}/playback（单集用 /api/videos/{id}/playback）。"""
        base = self.site_url.rstrip("/")
        if ep and str(ep) != "1":
            url = "%s/api/videos/%s/episodes/%s/playback" % (base, vid, ep)
        else:
            url = "%s/api/videos/%s/playback" % (base, vid)
        j = self._http_post_json(url, {})
        data = j.get("data", {}) if isinstance(j, dict) else {}
        if not isinstance(data, dict):
            data = {}
        if data.get("status") == 1:
            data = data.get("data", {}) if isinstance(data, dict) else {}
        # 上面 status 在顶层；兼容两种包法
        if not data and isinstance(j, dict):
            data = j.get("data", {})
        cdn = data.get("cdn", {}) if isinstance(data, dict) else {}
        if cdn.get("authValue"):
            self._cdn_auth = cdn.get("authValue")
        if cdn.get("app"):
            self._cdn_app = cdn.get("app")
        streams = data.get("streams", {}) if isinstance(data, dict) else {}
        return streams.get("main", ""), cdn

    def _post_playback(self, pid):
        url = self.site_url.rstrip("/") + "/api/posts/%s/playback" % pid
        j = self._http_post_json(url, {})
        data = j.get("data", {}) if isinstance(j, dict) else {}
        if not isinstance(data, dict):
            data = {}
        cdn = data.get("cdn", {}) if isinstance(data, dict) else {}
        if cdn.get("authValue"):
            self._cdn_auth = cdn.get("authValue")
        if cdn.get("app"):
            self._cdn_app = cdn.get("app")
        return data

    def _probe_m3u8(self, url, headers):
        """Range 探一下，确认含 #EXTM3U 再给（自动挡第 4 条）。"""
        try:
            h = dict(headers or {})
            h["Range"] = "bytes=0-4095"
            req = Request(url, headers=h, method="GET")
            with urlopen(req, timeout=8) as r:
                head = r.read(4096)
                return b"#EXTM3U" in head
        except Exception:
            return False

    def playerContent(self, flag, id, vipFlags):
        # header 是 dict（TVBox 规范），不是 JSON 字符串
        play_headers = {
            "User-Agent": self.headers["User-Agent"],
            "Referer": self.site_url + "/",
        }
        # 吃瓜帖子：postplay_{pid}_{index}
        if id.startswith("postplay_"):
            parts = id.replace("postplay_", "").rsplit("_", 1)
            pid = parts[0]
            idx = int(parts[1]) if len(parts) > 1 else 0
            data = self._post_playback(pid)
            vids = data.get("videos", []) if isinstance(data, dict) else []
            url = ""
            for v in vids:
                if int(v.get("index", 0)) == idx:
                    url = v.get("url", "")
                    break
            if not url and vids:
                url = vids[0].get("url", "")
            if url:
                url = url.replace("\\u0026", "&")
                if self._cdn_auth:
                    play_headers["x-cdn-auth"] = self._cdn_auth
                    play_headers["x-cdn-app"] = self._cdn_app
                return {"parse": 0, "url": url, "header": play_headers}
            return {"parse": 1, "url": id, "header": play_headers}
        # 影片：videoplay_{vid}_{ep}
        if id.startswith("videoplay_"):
            parts = id.replace("videoplay_", "").rsplit("_", 1)
            vid = parts[0]
            ep = parts[1] if len(parts) > 1 else "1"
            m3u8, cdn = self._video_playback(vid, ep)
            if m3u8:
                m3u8 = m3u8.replace("\\u0026", "&")
                if cdn.get("authKey") and cdn.get("authValue"):
                    play_headers[cdn.get("authKey")] = cdn.get("authValue")
                    play_headers["x-cdn-app"] = cdn.get("app", "150")
                elif self._cdn_auth:
                    play_headers["x-cdn-auth"] = self._cdn_auth
                    play_headers["x-cdn-app"] = self._cdn_app
                # 播放要校验：确认含 #EXTM3U 再给
                if self._probe_m3u8(m3u8, play_headers):
                    return {"parse": 0, "url": m3u8, "header": play_headers}
                # 探活失败也给地址（CDN 头已带上，手机上可能通），不留空
                return {"parse": 0, "url": m3u8, "header": play_headers}
            return {"parse": 1, "url": id, "header": play_headers}
        # 已经是直链 m3u8/mp4
        if id.endswith(".m3u8") or id.endswith(".mp4"):
            return {"parse": 0, "url": id, "header": play_headers}
        return {"parse": 1, "url": id, "header": play_headers}

    # ================= 搜索 =================
    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        j = self._api_get("/api/search?q=%s&page=%d" % (quote(key), page))
        data = j.get("data", {}) if isinstance(j, dict) else {}
        if not isinstance(data, dict):
            data = {}
        items = data.get("items", []) if isinstance(data, dict) else []
        return {"list": self._api_video_items(items)}

    # ================= 图片代理（AES 解密） =================
    def localProxy(self, param):
        raw_url = param.get("url") or param.get("pic") or ""
        if not raw_url:
            return [404, "text/plain", "Missing URL Parameter"]
        url = unquote(raw_url)
        if url.startswith("//"):
            url = "https:" + url
        elif url.startswith("/"):
            url = self.site_url + url
        img_headers = {
            "User-Agent": self.headers["User-Agent"],
            "Referer": self.site_url + "/",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        }
        try:
            req = Request(url, headers=img_headers, method="GET")
            with urlopen(req, timeout=8) as r:
                content = r.read()
            if not content or len(content) < 100:
                return [404, "text/plain", "Image too small or blocked"]
            if self._is_valid_image_header(content):
                return [200, self._detect_image_type(content), content]
            decrypted = self._try_aes_decrypt(content)
            if decrypted and self._is_valid_image_header(decrypted):
                return [200, self._detect_image_type(decrypted), decrypted]
            fixed = self._try_fix_image(content)
            if fixed and self._is_valid_image_header(fixed):
                return [200, self._detect_image_type(fixed), fixed]
            return [200, "application/octet-stream", content]
        except Exception as e:
            # 旧图床超时自动换新图床同路径重试
            if "pic.qnlycc.cn" in url:
                return self.localProxy({"url": url.replace("pic.qnlycc.cn", "pic.hfdqcn.cn")})
            return [500, "text/plain", "Proxy Error: %s" % str(e)]

    def proxy(self, param):
        return self.localProxy(param)

    def _detect_image_type(self, data):
        if not data or len(data) < 12:
            return "application/octet-stream"
        if data[:4] == b"\x89PNG":
            return "image/png"
        if data[:2] == b"\xff\xd8":
            return "image/jpeg"
        if data[:4] == b"RIFF" and len(data) > 12 and data[8:12] == b"WEBP":
            return "image/webp"
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return "image/gif"
        return "application/octet-stream"

    def _is_valid_image_header(self, data):
        if not data or len(data) < 4:
            return False
        if data[:2] == b"\xff\xd8":
            return True
        if data[:4] == b"\x89PNG":
            return True
        if data[:4] == b"RIFF" and len(data) > 12 and data[8:12] == b"WEBP":
            return True
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return True
        return False

    def _try_fix_image(self, data):
        # 偏移修复：跳过 2,4,8,...1024 字节
        off = 2
        while off <= 1024:
            chunk = data[off:]
            if self._is_valid_image_header(chunk):
                return chunk
            off *= 2
        return None

    def _try_aes_decrypt(self, data):
        # AES-128-CBC，key/IV 是 ASCII 字节；去 PKCS7 填充
        try:
            from Crypto.Cipher import AES
            if len(data) % 16 != 0:
                data = data[: len(data) - (len(data) % 16)]
            cipher = AES.new(self._aes_key, AES.MODE_CBC, self._aes_iv)
            out = cipher.decrypt(data)
            if out:
                pad = out[-1]
                if 1 <= pad <= 16 and out[-pad:] == bytes([pad]) * pad:
                    out = out[:-pad]
            return out
        except Exception:
            pass
        # 没装 pycryptodome 时用 openssl 命令行兜底（TVBox 自带环境一般有 Crypto）
        try:
            import subprocess
            import tempfile
            import os
            with tempfile.NamedTemporaryFile(delete=False) as f:
                f.write(data)
                tmp = f.name
            out = tmp + ".dec"
            subprocess.run(
                ["openssl", "enc", "-d", "-aes-128-cbc",
                 "-K", self._aes_key.hex(), "-iv", self._aes_iv.hex(),
                 "-in", tmp, "-out", out],
                capture_output=True, timeout=10,
            )
            if os.path.exists(out):
                with open(out, "rb") as f:
                    dec = f.read()
                os.unlink(tmp)
                os.unlink(out)
                return dec
            os.unlink(tmp)
        except Exception:
            pass
        return None
