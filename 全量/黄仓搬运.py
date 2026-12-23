#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
黄色仓库 TVBox py 视频源
作者: h
"""
import sys
import time
import re
import json
import base64
import gzip
import urllib.parse
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED

sys.path.append("../../")
try:
    from base.spider import Spider
except:
    class Spider:
        pass

class Spider(Spider):
    # 仅硬编码导航站地址，黄色仓库域名全部动态获取
    NAV_URL = "https://x99dh.cc/"
    SITE_NAME = "黄色仓库"
    # 导航站移动端打不开时的保底候选（探活须命中真实列表标记才胜出，错域名不会误选）
    FALLBACK_HOSTS = ["https://www.hsck.sbs", "https://hsck3.cctv38.com",
                      "https://hsck123.com", "https://www.hsck123.com"]
    BUDGET = 11.0

    def __init__(self):
        self.header = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 16; 2510DRK44C Build/BP2A.250605.031.A3) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/143.0.7499.192 Mobile Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Cache-Control": "max-age=0",
            "Referer": "https://www.hsck.sbs/"
        }
        self.candidate_hosts = []
        self._diag = ""
        self._cached_host = None
        self._cache_time = 0
        self._cache_ttl = 1800

        self.producers = [
            "麻豆传媒", "91制片厂", "蜜桃影像", "果冻传媒", "星空无限",
            "天美传媒", "精东影业", "皇家华人", "糖心Vlog", "萝莉社",
            "性视界传媒", "兔子先生", "草霉视频", "玩偶姐姐", "爱豆传媒",
            "91茄子", "扣扣传媒", "SA国际传媒", "杏吧原创", "大象传媒",
            "乌托邦", "69传媒", "成人头条", "乌鸦传媒", "香蕉视频"
        ]
        self.custom_tags = ["春药", "精油", "按摩", "人妻"]

    def getName(self):
        return "黄色仓库"

    def init(self, extend=""):
        # init 轻量零网络：域名发现推迟到首次内容请求并共用其总时限，
        # 原先 init 里导航站(8s)+探活最坏十几秒，壳打开源就转圈
        pass

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url

    def manualVideoCheck(self):
        pass

    def _fetch_hosts_from_nav(self, timeout=4):
        """从 x99dh.cc 动态获取黄色仓库的所有候选域名"""
        try:
            saved_referer = self.header.get("Referer", "")
            self.header["Referer"] = ""
            try:
                html = self.fetch(self.NAV_URL, timeout=timeout)
            except urllib.error.HTTPError as e:
                html = e.read().decode("utf-8", errors="ignore")
            finally:
                self.header["Referer"] = saved_referer

            # 解码 encodedData: base64 decode -> URL decode -> JSON
            m = re.search(r"encodedData\s*=\s*'([^']+)'", html)
            if not m:
                m = re.search(r'encodedData\s*=\s*"([^"]+)"', html)
            if not m:
                return []

            raw = base64.b64decode(m.group(1)).decode("utf-8")
            data = json.loads(urllib.parse.unquote(raw))

            hosts = []
            for item in data:
                if item.get("name") == self.SITE_NAME:
                    for u in item.get("urls", []):
                        host = u.get("url", "")
                        if host:
                            # 去掉 /enter 后缀，只保留纯域名
                            host = host.rsplit("/enter", 1)[0]
                            if host.startswith("http"):
                                hosts.append(host)
                    break
            return hosts
        except Exception:
            return []

    def _get_host(self, deadline=None):
        if deadline is None:
            deadline = time.time() + self.BUDGET
        now = time.time()
        if self._cached_host and (now - self._cache_time) < self._cache_ttl:
            return self._cached_host
        # 导航站发现（限时）+ 保底候选一起并行竞速，导航站挂了也不死
        if not self.candidate_hosts or (now - self._cache_time) >= self._cache_ttl:
            left = deadline - time.time()
            if left > 2:
                found = self._fetch_hosts_from_nav(timeout=min(4.0, left - 1))
                if found:
                    self.candidate_hosts = found
        cands = list(self.candidate_hosts)
        for h in self.FALLBACK_HOSTS:
            if h not in cands:
                cands.append(h)
        left = deadline - time.time()
        if left <= 0.5:
            return self._cached_host or self.FALLBACK_HOSTS[0]
        def test_host(host):
            try:
                test_url = host + "/index.php/vod/type/id/2/page/1.html"
                html = self.fetch(test_url, timeout=min(4.0, max(0.5, deadline - time.time())))
                if "stui-vodlist__box" in html or ("href" in html and "vodlist" in html):
                    return host
            except Exception:
                pass
            return None
        ex = ThreadPoolExecutor(max_workers=len(cands))
        try:
            pending = {ex.submit(test_host, h) for h in cands}
            while pending:
                left = deadline - time.time()
                if left <= 0:
                    break
                done, pending = wait(pending, timeout=left, return_when=FIRST_COMPLETED)
                if not done:
                    break
                for f in done:
                    try:
                        result = f.result()
                    except Exception:
                        result = None
                    if result:
                        self._cached_host = result
                        self._cache_time = time.time()
                        return result
        finally:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                ex.shutdown(wait=False)
        self._diag = "候选域名全不通(%d个)" % len(cands)
        # 全失败不锁死保底域名 30 分钟：只短缓存，下次请求重新发现
        self._cached_host = self.FALLBACK_HOSTS[0]
        self._cache_time = time.time() - self._cache_ttl + 60
        return self._cached_host

    def _diag_card(self, what):
        return [{"vod_id": "diag", "vod_name": "黄仓搬运 诊断", "vod_pic": "",
                 "vod_remarks": (what + " " + self._diag)[:90]}]

    def fetch(self, url, timeout=10):
        req = urllib.request.Request(url, headers=self.header, method="GET")
        # 自动处理 gzip
        req.add_header("Accept-Encoding", "gzip, deflate")
        response = urllib.request.urlopen(req, timeout=timeout)
        data = response.read()
        # 尝试解压 gzip
        try:
            if response.headers.get("Content-Encoding") == "gzip":
                data = gzip.decompress(data)
        except:
            pass
        return data.decode("utf-8", errors="ignore")

    def homeContent(self, filter):
        deadline = time.time() + self.BUDGET
        host = self._get_host(deadline)
        classes = [
            {"type_id": "type_2", "type_name": "中字"},
            {"type_id": "type_5", "type_name": "日韩"},
            {"type_id": "type_3", "type_name": "国产"},
            {"type_id": "type_4", "type_name": "欧美"},
            {"type_id": "type_1", "type_name": "麻豆"},
            {"type_id": "search_producer", "type_name": "片商"},
            {"type_id": "search_custom", "type_name": "自定义词条"}
        ]
        filters = {
            "search_producer": [{"key": "producer", "name": "片商", "value": [{"n": n, "v": n} for n in self.producers]}],
            "search_custom": [{"key": "custom", "name": "词条", "value": [{"n": t, "v": t} for t in self.custom_tags]}]
        }
        url = host + "/index.php/vod/type/id/2/page/1.html"
        try:
            html = self.fetch(url, timeout=max(0.5, deadline - time.time()))
            videos = self._parse_list(html)
        except Exception as e:
            videos = []
            self._diag = type(e).__name__
        if not videos:
            videos = self._diag_card("首页列表失败")
        return {"class": classes, "filters": filters, "list": videos}

    def homeVideoContent(self):
        deadline = time.time() + self.BUDGET
        host = self._get_host(deadline)
        url = host + "/index.php/vod/type/id/2/page/1.html"
        try:
            html = self.fetch(url, timeout=max(0.5, deadline - time.time()))
            videos = self._parse_list(html)
        except Exception as e:
            videos = []
            self._diag = type(e).__name__
        return {"list": videos or self._diag_card("首页列表失败")}

    def categoryContent(self, tid, pg, filter, extend):
        deadline = time.time() + self.BUDGET
        host = self._get_host(deadline)
        videos, pagecount = [], 1
        if tid.startswith("type_"):
            cid = tid.replace("type_", "")
            url = host + f"/index.php/vod/type/id/{cid}/page/{pg}.html"
        elif tid == "search_producer":
            keyword = extend.get("producer", "麻豆传媒") if extend else "麻豆传媒"
            url = host + f"/index.php/vod/search/page/{pg}/wd/{urllib.parse.quote(keyword)}.html"
        elif tid == "search_custom":
            keyword = extend.get("custom", "春药") if extend else "春药"
            url = host + f"/index.php/vod/search/page/{pg}/wd/{urllib.parse.quote(keyword)}.html"
        else:
            return {"list": self._diag_card("未知分类"), "page": 1, "pagecount": 1, "limit": 36, "total": 1}
        try:
            html = self.fetch(url, timeout=max(0.5, deadline - time.time()))
            videos = self._parse_list(html)
            pagecount = self._get_pagecount(html)
        except Exception as e:
            videos = []
            self._diag = type(e).__name__
        if not videos:
            if int(pg or 1) > 1:
                return {"list": [], "page": int(pg), "pagecount": int(pg), "limit": 36, "total": (int(pg) - 1) * 36}
            return {"list": self._diag_card("列表失败/无内容"), "page": 1,
                    "pagecount": 1, "limit": 36, "total": 1}
        return {"list": videos, "page": int(pg), "pagecount": pagecount, "limit": 36, "total": pagecount * 36}

    def detailContent(self, ids):
        deadline = time.time() + self.BUDGET
        host = self._get_host(deadline)
        vid = ids[0]
        if str(vid) == "diag":
            return {"list": [{"vod_id": "diag", "vod_name": "黄仓搬运 诊断",
                              "vod_pic": "", "vod_content": self._diag or "域名/列表请求失败，稍后重试或挂VPN再试",
                              "vod_play_from": "说明", "vod_play_url": "诊断$diag"}]}
        list_title = ""
        list_remark = ""
        list_pic = ""
        if "||||" in vid:
            parts = vid.split("||||", 3)
            vid = parts[0]
            if len(parts) > 1:
                list_title = parts[1]
            if len(parts) > 2:
                list_remark = parts[2]
            if len(parts) > 3:
                list_pic = parts[3]

        if vid.startswith("/"):
            url = host + vid
        elif vid.startswith("http"):
            url = vid
        else:
            url = host + "/" + vid.lstrip("/")

        try:
            html = self.fetch(url, timeout=max(0.5, deadline - time.time()))
        except Exception as e:
            html = ""
            self._diag = type(e).__name__

        title = list_title
        if not title:
            m = re.search(r'<h3[^>]*class="title"[^>]*>(.*?)</h3>', html, re.S)
            if m:
                title = re.sub(r'<[^>]+>', '', m.group(1)).strip()
        if not title:
            m = re.search(r'<title>(.*?)</title>', html, re.S)
            if m:
                title = m.group(1).strip()

        pic = list_pic
        if not pic:
            m = re.search(r'data-original="([^"]+)"', html)
            if m:
                pic = m.group(1)

        desc = f"{list_title}\n{list_remark}" if list_title or list_remark else ""
        if not desc:
            m = re.search(r'<p[^>]*class="desc[^"]*"[^>]*>(.*?)</p>', html, re.S)
            if m:
                desc = re.sub(r'<[^>]+>', '', m.group(1)).strip()

        play_url = ""
        m = re.search(r'<iframe[^>]+src="([^"]+player[^"]+)"', html, re.S)
        if m:
            iframe_src = m.group(1)
            vm = re.search(r'[?&]video_url=([^&"]+)', iframe_src)
            if vm:
                play_url = urllib.parse.unquote(vm.group(1))
            else:
                play_url = iframe_src
        if not play_url:
            m = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', html)
            if m:
                play_url = m.group(1)

        vod = {
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "vod_content": desc,
            "vod_play_from": "黄色仓库",
            "vod_play_url": f"黄色仓库${play_url}" if play_url else "暂无播放地址$diag",
            "vod_remarks": "" if play_url else "未解析到播放地址 " + self._diag
        }
        if not vod["vod_name"]:
            vod["vod_name"] = "黄仓搬运 诊断"
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        if str(id) == "diag" or not id:
            return {"parse": 0, "url": "", "msg": "未解析到播放地址 " + self._diag}
        return {"parse": 0, "url": id, "header": self.header}

    def searchContent(self, key, quick, pg="1"):
        deadline = time.time() + self.BUDGET
        host = self._get_host(deadline)
        all_videos, seen = [], set()
        keyword = key
        def fetch_page(page):
            try:
                url = host + f"/index.php/vod/search/page/{page}/wd/{urllib.parse.quote(keyword)}.html"
                html = self.fetch(url, timeout=max(0.5, deadline - time.time()))
                return self._parse_list(html)
            except Exception:
                return []
        ex = ThreadPoolExecutor(max_workers=5)
        try:
            pending = {ex.submit(fetch_page, p) for p in range(1, 6)}
            while pending and len(all_videos) < 120:
                left = deadline - time.time()
                if left <= 0:
                    break
                done, pending = wait(pending, timeout=left, return_when=FIRST_COMPLETED)
                if not done:
                    break
                for f in done:
                    try:
                        for v in f.result():
                            if v["vod_id"] not in seen:
                                seen.add(v["vod_id"])
                                all_videos.append(v)
                    except Exception:
                        pass
        finally:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                ex.shutdown(wait=False)
        all_videos = all_videos[:120]
        if not all_videos:
            return {"list": self._diag_card("搜索无结果/失败"), "page": 1,
                    "pagecount": 1, "limit": 1, "total": 1}
        return {"list": all_videos, "page": 1, "pagecount": 1, "limit": len(all_videos), "total": len(all_videos)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def localProxy(self, param):
        return [404, "text/plain", b""]

    def _parse_list(self, html):
        videos = []
        if not html or len(html) < 500:
            return videos
        # 以 stui-vodlist__box 为锚点匹配影片块
        boxes = re.findall(r'<div class="stui-vodlist__box">(.*?)</div>\s*</li>', html, re.S)
        if not boxes:
            # 兜底：尝试更宽泛的匹配
            boxes = re.findall(r'<div class="stui-vodlist__box">(.*?)</div>', html, re.S)
        for box in boxes:
            # 标题
            title = ""
            m = re.search(r'title="([^"]+)"', box)
            if m:
                title = m.group(1).strip()
            if not title:
                m = re.search(r'<h4[^>]*class="title"[^>]*>.*?<a[^>]*>(.*?)</a>', box, re.S)
                if m:
                    title = re.sub(r'<[^>]+>', '', m.group(1)).strip()

            # 图片
            pic = ""
            m = re.search(r'data-original="([^"]+)"', box)
            if m:
                pic = m.group(1)

            # 链接
            link = ""
            m = re.search(r'href="(/index\.php/vod/play/[^"]+)"', box)
            if m:
                link = m.group(1)

            # 副标题：观看数 + 日期
            remark = ""
            views = ""
            date_str = ""
            m = re.search(r'<span class="pull-right">([^<]+)</span>', box)
            if m:
                views = m.group(1).strip()
            m = re.search(r'<span class="pull-right">[^<]+</span>([^<]+)</p>', box, re.S)
            if m:
                date_str = m.group(1).strip()
            if date_str and views:
                remark = f"{date_str}👀{views}"
            elif date_str:
                remark = date_str
            elif views:
                remark = views

            if title and link:
                encoded_id = f"{link}||||{title}||||{remark}||||{pic}"
                videos.append({
                    "vod_id": encoded_id,
                    "vod_name": title,
                    "vod_pic": pic,
                    "vod_remarks": remark,
                    "vod_content": f"{title}\n{remark}"
                })
        return videos

    def _get_pagecount(self, html):
        if not html:
            return 1
        pages = re.findall(r'page/(\d+)\.html', html)
        if pages:
            return max(int(p) for p in pages)
        if '下一页' in html or '下一頁' in html or 'next' in html.lower():
            return 999
        return 1

    def destroy(self):
        pass
