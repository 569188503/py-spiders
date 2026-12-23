# -*- coding: utf-8 -*-
"""
GetAV 源 · v2026122301（2026-12-23 移动端修复：五域名并行竞速 getav.me 优先、CF限流重试、缓存最后好列表、13秒封顶）
①站点形态：Next.js SSR，中文 /zh。官方主站 getav.net，发布页 getav.info
  （2026-12-19 实测发布页 200，列主站 getav.net + 备用 me/live/co/ws；
  五个站 VM 侧全 Cloudflare 403 Attention Required，手机 IP 未验）。
  分类 /zh/hot、/zh/new-releases、/zh/subtitle、/zh/censored、/zh/uncensored，
  翻页 ?page=N，列表热门 24 条/页、其余分类与目录子页 40 条/页
  （2026-12-19 实测；题材 433 个全在一页、无第 2 页），详情 /zh/videos/{番号小写}，
  封面 static.worldstatic.com/images/cover/{番号}_{hash}.jpg（VM 实测 200）。
②播放链路：详情接口 /api/movies/{番号} 的 videoSources（2026-12-19 实测
  200，type=raw_1080p/720p/480p/240p 及 uc-u_ 变体，url 是伪装成
  index.txt 的真 m3u8，Range 探活 #EXTM3U 206），全分辨率列出 parse:0；
  接口没源时详情页多层抠 m3u8/mp4，再不行嗅探详情页，不拼假线路。
  curl 被 CF 403，urllib 可过（getav.me 实测列表/详情/搜索全通）。
③列表解析：卡片链接 /zh/videos/{slug} + img 封面 + 标题，RSC 转义先还原，
  按 slug 去重，时长/观看数不当标题。
④分类手法：静态硬编码，homeContent 零网络。
⑤故障定位：列表出诊断卡看每域名状态码；全 403=CF 拦当前 IP，换节点/挂 VPN；
  播放只有嗅探=详情没内嵌直链。
⑥约束：只用标准库 + base.spider；一次请求 13 秒硬总时限共用预算；
  域名池全挂时读发布页 getav.info 自动发现；ext 可传 {"host":"https://新域名"}。
"""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import urllib.error
import urllib.parse
import urllib.request
from html import unescape

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

# getav.me 优先（海阔版 v6 实测：me 过 CF 最稳）；五域名并行竞速，先活先用
HOSTS = ["https://getav.me", "https://getav.net", "https://getav.live",
         "https://getav.co", "https://getav.ws"]
PUBLISH = "https://getav.info/zh/"
UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 6) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36")
UA_ALT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
CLASSES = [("hot", "热门"), ("new-releases", "最新"), ("subtitle", "中文字幕"),
           ("censored", "有码"), ("uncensored", "无码"), ("4k", "4K"),
           ("stars", "演员"), ("genres", "题材"), ("studios", "片商"),
           ("series", "系列"), ("codes", "番号"), ("directors", "导演")]
DIRS = {"stars", "genres", "studios", "series", "codes", "directors"}
BUDGET = 13.0


class Spider(BaseSpider):
    def __init__(self):
        # 巡查20261223: 壳未调init就调home/homeVideo时不崩(init零网络,壳再调init(extend)覆盖)
        try:
            self.init("")
        except Exception:
            pass
    def getName(self):
        return "GetAV"

    def init(self, extend=""):
        self.hosts = list(HOSTS)
        cfg = {}
        if isinstance(extend, dict):
            cfg = extend
        elif isinstance(extend, str) and extend.strip().startswith("{"):
            try:
                cfg = json.loads(extend)
            except Exception:
                cfg = {}
        if cfg.get("host"):
            self.hosts = [str(cfg["host"]).rstrip("/")] + self.hosts
        self.host = self.hosts[0]
        self._diag = ""
        self._cf_limited = False
        # 最后好列表/详情缓存（进程内）：CF 限流/全域名挂时兜底出内容，不黑屏
        self._list_cache = {}    # key -> (ts, items, pagecount, total)
        self._detail_cache = {}  # slug -> (ts, vod dict)

    # ---------- 网络：13 秒硬总时限，五域名并行竞速 ----------
    def _fetch_one(self, host, path, timeout, ua):
        url = host + path
        req = urllib.request.Request(url, headers={
            "User-Agent": ua, "Referer": host + "/zh",
            "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept-Encoding": "identity"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read().decode("utf-8", "ignore")
                code = r.getcode()
        except urllib.error.HTTPError as e:
            return host, "", "%s:%s" % (host.split("//")[1], e.code), e.code in (403, 429)
        except Exception as e:
            return host, "", "%s:%s" % (host.split("//")[1], type(e).__name__), False
        if self._is_wall(body):
            return host, "", "%s:CF盾" % host.split("//")[1], True
        if code == 200 and len(body) > 2000:
            return host, body, "", False
        # 详情接口 JSON 可能 <2000 字：是合法 JSON 就算通
        if code == 200 and body[:1] in "{[" and len(body) > 50:
            return host, body, "", False
        return host, "", "%s:%s/%d字" % (host.split("//")[1], code, len(body)), code in (403, 429)

    def _fetch(self, path, deadline, ua=None, hosts=None):
        """并行竞速全部候选域名，先返回合格页面者胜；全失败 ('','')，诊断写 _diag。"""
        hosts = list(hosts or self.hosts)
        left = deadline - time.time()
        if left <= 0.5 or not hosts:
            self._diag = (self._diag + " 超时").strip()
            return "", ""
        per = min(6.0, left)
        notes, cf = [], False
        ex = ThreadPoolExecutor(max_workers=len(hosts))
        try:
            futs = {ex.submit(self._fetch_one, h, path, per, ua or UA): h
                    for h in hosts}
            pending = set(futs)
            while pending:
                left = deadline - time.time()
                if left <= 0:
                    break
                done, pending = wait(pending, timeout=left,
                                     return_when=FIRST_COMPLETED)
                if not done:
                    break
                for f in done:
                    try:
                        host, body, note, is_cf = f.result()
                    except Exception:
                        continue
                    cf = cf or is_cf
                    if body:
                        self.host = host
                        # 胜者排最前，下次竞速也优先（仍并行，不串行等它）
                        if host in self.hosts:
                            self.hosts.remove(host)
                            self.hosts.insert(0, host)
                        self._cf_limited = False
                        return body, host
                    if note:
                        notes.append(note)
        finally:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                ex.shutdown(wait=False)
        self._cf_limited = cf
        if notes:
            self._diag = " ".join(notes)
        return "", ""

    @staticmethod
    def _is_wall(body):
        if not body or len(body) > 8000:
            return False
        low = body[:6000].lower()
        return any(k in low for k in ("just a moment", "cf_chl_opt",
                                       "attention required",
                                       "cf-browser-verification",
                                       "challenge-platform"))

    def _discover(self, deadline):
        """域名池全挂时读发布页 getav.info 找新域名（/zh/ 不通试根路径）。"""
        for pub in (PUBLISH, "https://getav.info/"):
            left = deadline - time.time()
            if left <= 1:
                return []
            try:
                req = urllib.request.Request(pub, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=min(4.0, left)) as r:
                    body = r.read().decode("utf-8", "ignore")
            except Exception:
                continue
            found = []
            for h in re.findall(r"(?:https://)?(getav\.[a-z]+)", body):
                u = "https://" + h
                if h != "getav.info" and u not in self.hosts and u not in found:
                    found.append(u)
            if found:
                self.hosts = found + self.hosts
                return found
        return []

    def _get_page(self, path, deadline=None):
        """竞速 -> CF限流换UA重试一次 -> 发布页发现新域名再竞速，全程共用 deadline。"""
        if deadline is None:
            deadline = time.time() + BUDGET
        body, host = self._fetch(path, deadline)
        if body:
            return body, host
        # CF 限流（403/429/盾页）：稍等 + 换桌面 UA 再竞速一轮（双通道）
        if self._cf_limited and deadline - time.time() > 4:
            time.sleep(1.2)
            body, host = self._fetch(path, deadline, ua=UA_ALT)
            if body:
                return body, host
        if deadline - time.time() > 3:
            found = self._discover(deadline)
            if found and deadline - time.time() > 1:
                body, host = self._fetch(path, deadline, hosts=found + self.hosts)
                if body:
                    return body, host
        return "", ""

    # ---------- 解析 ----------
    @staticmethod
    def _unescape(s):
        return (s.replace("\\/", "/").replace('\\"', '"')
                 .replace("\\u002F", "/").replace("&amp;", "&"))

    def _parse_list(self, html):
        # 主路：RSC initialData.movies（SSR HTML 只有前 5 张 img，
        # 其余卡片是占位，标题/封面全在 RSC 数据里，2026-12-19 实测
        # 40 条 localImg 全命中；HTML 抠会抠到按钮 title「稍后观看」）
        u = html.replace('\\"', '"')
        items, seen = [], set()
        # 不能要求 800 字内闭合对象：无码条目带 previewM3u8Path，
        # 对象超长会整段匹配失败、降级 HTML 只剩前 5 张封面
        # （2026-12-19 实测无码 35/40 空图）。改窗口截到下一条 id。
        pat = re.compile(r'\{"id":"([^"]+)","title":"((?:[^"\\]|\\.)*)"')
        found = []
        for m in pat.finditer(u):
            rest = u[m.end():m.end() + 3000]
            nxt = rest.find('{"id":"')
            if nxt >= 0:
                rest = rest[:nxt]
            lm = re.search(r'"localImg":"([^"]*)"', rest)
            dm2 = re.search(r'"durationFormatted":"([^"]*)"', rest)
            if lm:
                found.append((m.group(1), m.group(2), lm.group(1),
                              dm2.group(1) if dm2 else ""))
        for mid, title, local, dur in found:
            slug = mid.lower()
            if slug in seen:
                continue
            seen.add(slug)
            try:
                title = json.loads('"' + title + '"')
            except Exception:
                pass
            pic = ("https://static.worldstatic.com" + local
                   if local.startswith("/") else local)
            remark = dur.split(".")[0]
            if remark.startswith("00:"):
                remark = remark[3:]
            items.append({"vod_id": slug, "vod_name": title.strip() or mid,
                          "vod_pic": self._pic(pic), "vod_remarks": remark})
        if items:
            return items
        # 兜底：HTML 卡片，过滤按钮词，封面 data-src/srcset 全兜
        s = self._unescape(html)
        bad = {"稍后观看", "添加到收藏", "收藏", "播放", "字幕"}
        for m in re.finditer(r'href="(/zh/videos/([a-z0-9][a-z0-9\-]*))"', s):
            slug = m.group(2)
            if slug in seen:
                continue
            seen.add(slug)
            seg = s[m.start():m.start() + 2500]
            pic = ""
            pm = (re.search(r'(?:data-src|src)="(https://[^"\s]+\.(?:jpg|jpeg|png|webp|avif)[^"\s]*)"', seg)
                  or re.search(r'srcset="(https://[^\s"]+)', seg)
                  or re.search(r'(https://static\.worldstatic\.com[^"\s]+)', seg))
            if pm:
                pic = pm.group(1)
            title = ""
            for cand in re.findall(r'alt="([^"]{4,})"', seg):
                if cand.strip() not in bad:
                    title = unescape(cand).strip()
                    break
            if not title or title in bad or re.fullmatch(r"[\d:：\s]+", title):
                title = slug.upper()
            dm = re.search(r"(\d+:\d{2}(?::\d{2})?)", seg)
            items.append({"vod_id": slug, "vod_name": title,
                          "vod_pic": self._pic(pic),
                          "vod_remarks": dm.group(1) if dm else ""})
        return items

    def _parse_dir(self, html, tid):
        """目录页（演员/题材/片商/系列/番号/导演）：文件夹列表。"""
        items, seen = [], set()
        for m in re.finditer(r'href="(/zh/' + tid + r'/([^"/]+))"', html):
            sub = m.group(2)
            if sub in seen:
                continue
            seen.add(sub)
            seg = html[m.end():m.end() + 1200].lstrip('"> ')
            name = ""
            am = re.search(r'alt="([^"]+)"', seg)
            if am:
                name = unescape(am.group(1)).strip()
            if not name:
                txt = re.sub(r"<[^>]+>", " ", seg)
                txt = re.sub(r"\s+", " ", unescape(txt)).strip()
                name = txt.split(" ")[0] if txt else sub
            pm = re.search(r'(?:data-src|src)="(https://[^"\s]+)"', seg)
            items.append({"vod_id": tid + "/" + sub, "vod_name": name,
                          "vod_pic": self._pic(pm.group(1)) if pm else "",
                          "vod_remarks": "", "vod_tag": "folder"})
        return items


    @staticmethod
    def _pic(url, w=300):
        """封面走 weserv 缩略图：原图约 180KB/张手机加载慢，
        w300q70 约 20KB（2026-12-19 沙箱实测 3 张 537KB→60KB）。"""
        if not url or not url.startswith("http"):
            return url or ""
        if "images.weserv.nl" in url:
            return url
        return ("https://images.weserv.nl/?url=ssl:"
                + url.split("://", 1)[1] + "&w=%d&q=70" % w)

    def _diag_card(self, what):
        return [{"vod_id": "diag", "vod_name": "GetAV 诊断",
                 "vod_pic": "", "vod_remarks": (what + " " + self._diag)[:90]}]

    # ---------- 接口 ----------
    def homeContent(self, filter=False):
        return {"class": [{"type_id": t, "type_name": n} for t, n in CLASSES],
                "list": []}

    def _cached_list(self, key, pg, what):
        hit = self._list_cache.get(key)
        if hit and time.time() - hit[0] < 86400 and hit[1]:
            items = [dict(x) for x in hit[1]]
            return {"list": self._diag_card(what + "，显示缓存") + items,
                    "page": pg, "pagecount": hit[2], "limit": 40,
                    "total": hit[3]}
        return None

    def homeVideoContent(self):
        try:
            r = self.categoryContent(CLASSES[0][0], 1, False, {})
            return {"list": (r.get("list") or [])[:24]}
        except Exception:
            return {"list": self._diag_card("首页推荐失败")}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        pg = int(pg or 1)
        tid = str(tid)
        key = ("cat", tid, pg)
        body, _ = self._get_page("/zh/%s?page=%d" % (tid, pg))
        if not body:
            return self._cached_list(key, pg, "列表失败") or {
                "list": self._diag_card("列表失败"), "page": pg,
                "pagecount": pg, "limit": 40, "total": 40}
        if tid in DIRS:
            items = self._parse_dir(body, tid)
        else:
            items = self._parse_list(body)
        if not items:
            self._diag = "页面%d字无卡片" % len(body)
            return self._cached_list(key, pg, "解析空") or {
                "list": self._diag_card("解析空"), "page": pg,
                "pagecount": pg, "limit": 40, "total": 40}
        # 题材 433 个全在一页：超一页上限视为全量，不报下一页，
        # 否则翻到第 2 页只有诊断卡（2026-12-19 实测）
        full = 20 <= len(items) <= 60
        pagecount = pg + 1 if full else pg
        total = (pg + 1) * 40 if full else (pg - 1) * 40 + len(items)
        self._list_cache[key] = (time.time(), items, pagecount, total)
        return {"list": items, "page": pg,
                "pagecount": pagecount, "limit": 40, "total": total}

    def detailContent(self, ids):
        slug = str(ids[0]) if isinstance(ids, (list, tuple)) else str(ids)
        if slug == "diag":
            return {"list": [{"vod_id": slug, "vod_name": "GetAV 诊断",
                              "vod_pic": "", "vod_content": self._diag,
                              "vod_play_from": "说明",
                              "vod_play_url": "诊断$diag"}]}
        title, pic, eps = slug.upper(), "", []
        deadline = time.time() + BUDGET
        api, host = self._get_page("/api/movies/" + slug,
                                   deadline=min(deadline, time.time() + 8))
        if api:
            try:
                data = json.loads(api).get("data") or {}
            except Exception:
                data = {}
            if data.get("title"):
                title = str(data["title"])
            if data.get("localImg"):
                pic = "https://static.worldstatic.com" + str(data["localImg"])
            for src in data.get("videoSources") or []:
                u = str(src.get("url") or "")
                if u.startswith("http"):
                    eps.append((str(src.get("type") or "播放"), u))
        body = ""
        if not eps:
            body, host = self._get_page("/zh/videos/" + slug, deadline=deadline)
        if body:
            s = self._unescape(body)
            tm = re.search(r'property="og:title" content="([^"]+)"', s)
            if tm:
                title = unescape(tm.group(1)).replace(" | GetAV", "").strip()
            pm = re.search(r'property="og:image" content="([^"]+)"', s)
            if pm:
                pic = pm.group(1)
            eps = eps or self._play_urls(s)
        if not eps:
            hit = self._detail_cache.get(slug)
            if hit and time.time() - hit[0] < 86400:
                return {"list": [dict(hit[1])]}
            # 没直链：嗅探详情页，如实标注
            eps = [("嗅探播放", (host or self.host) + "/zh/videos/" + slug)]
        vod = {"vod_id": slug, "vod_name": title, "vod_pic": self._pic(pic, 600),
               "vod_content": "", "vod_play_from": "GetAV专线",
               "vod_play_url": "#".join("%s$%s" % e for e in eps)}
        if eps and eps[0][0] != "嗅探播放":
            self._detail_cache[slug] = (time.time(), vod)
        return {"list": [vod]}

    def _play_urls(self, s):
        urls, seen = [], set()
        for u in re.findall(r"https://[^\s\"'<>\\]+?\.(?:m3u8|mp4)(?:\?[^\s\"'<>\\]*)?", s):
            u = u.rstrip(".,)")
            if u in seen or "preview" in u.lower() or "trailer" in u.lower():
                continue
            seen.add(u)
            urls.append(u)
        def label(u):
            m = re.search(r"(2160|1440|1080|720|480|360)p?", u)
            return (m.group(1) + "p") if m else "播放"
        eps = [(label(u), u) for u in urls]
        # 同名分辨率加序号，全列出让用户选
        cnt = {}
        out = []
        for name, u in eps:
            cnt[name] = cnt.get(name, 0) + 1
            out.append((name if cnt[name] == 1 else "%s-%d" % (name, cnt[name]), u))
        return out

    def playerContent(self, flag, id, vipFlags=None):
        url = str(id)
        if re.search(r"\.(m3u8|mp4|txt)(\?|$)", url):
            return {"parse": 0, "playUrl": "", "url": url,
                    "header": {"User-Agent": UA, "Referer": self.host + "/"}}
        return {"parse": 1, "playUrl": "", "url": url,
                "header": {"User-Agent": UA, "Referer": self.host + "/"}}

    def searchContent(self, key, quick, pg="1"):
        pg = int(pg or 1)
        q = urllib.parse.quote(str(key))
        ckey = ("search", str(key), pg)
        deadline = time.time() + BUDGET
        body, _ = self._get_page("/zh/search?q=%s&page=%d" % (q, pg),
                                 deadline=min(deadline, time.time() + 8))
        if not body and deadline - time.time() > 1:
            body, _ = self._get_page("/zh/search/%s?page=%d" % (q, pg),
                                     deadline=deadline)
        if not body:
            return self._cached_list(ckey, pg, "搜索失败") or {
                "list": self._diag_card("搜索失败"), "page": pg,
                "pagecount": pg, "limit": 24, "total": 24}
        items = self._parse_list(body)
        if not items:
            self._diag = "页面%d字无卡片" % len(body)
            if pg > 1:
                return {"list": [], "page": pg, "pagecount": pg,
                        "limit": 24, "total": (pg - 1) * 24}
            return self._cached_list(ckey, pg, "搜索无结果") or {
                "list": self._diag_card("搜索无结果"), "page": pg,
                "pagecount": pg, "limit": 24, "total": 24}
        full = len(items) >= 20
        pagecount = pg + 1 if full else pg
        total = (pg + 1) * 24 if full else (pg - 1) * 24 + len(items)
        self._list_cache[ckey] = (time.time(), items, pagecount, total)
        return {"list": items, "page": pg,
                "pagecount": pagecount, "limit": 24, "total": total}

    def localProxy(self, param):
        return [403, "text/plain", b"forbidden"]
