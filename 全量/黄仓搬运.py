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
from concurrent.futures import ThreadPoolExecutor, as_completed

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
        self.candidate_hosts = self._fetch_hosts_from_nav()
        # 预热缓存：在 init 阶段完成探活，避免首次内容请求时等待
        self._get_host()

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url

    def manualVideoCheck(self):
        pass

    def _fetch_hosts_from_nav(self):
        """从 x99dh.cc 动态获取黄色仓库的所有候选域名"""
        try:
            saved_referer = self.header.get("Referer", "")
            self.header["Referer"] = ""
            try:
                html = self.fetch(self.NAV_URL, timeout=8)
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

    def _get_host(self):
        now = time.time()
        # 缓存未过期，直接信任返回，不再发请求验证
        if self._cached_host and (now - self._cache_time) < self._cache_ttl:
            return self._cached_host

        # 缓存过期或无缓存，重新从导航站获取域名
        if not self.candidate_hosts or (now - self._cache_time) >= self._cache_ttl:
            self.candidate_hosts = self._fetch_hosts_from_nav()

        if not self.candidate_hosts:
            self._cached_host = "https://www.hsck.sbs"
            self._cache_time = now
            return self._cached_host

        def test_host(host):
            try:
                # 用真实业务URL验证，不只是首页
                test_url = host + "/index.php/vod/type/id/2/page/1.html"
                html = self.fetch(test_url, timeout=4)
                if "stui-vodlist__box" in html or ("href" in html and "vodlist" in html):
                    return host
            except Exception as e:
                pass
            return None

        with ThreadPoolExecutor(max_workers=len(self.candidate_hosts)) as executor:
            futures = {executor.submit(test_host, h): h for h in self.candidate_hosts}
            for future in as_completed(futures):
                result = future.result()
                if result:
                    self._cached_host = result
                    self._cache_time = now
                    for f in futures:
                        f.cancel()
                    return result

        # 全部失败，使用保底
        self._cached_host = "https://www.hsck.sbs"
        self._cache_time = now
        return self._cached_host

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
        host = self._get_host()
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
            html = self.fetch(url)
            videos = self._parse_list(html)
        except Exception as e:
            videos = []
        return {"class": classes, "filters": filters, "list": videos}

    def homeVideoContent(self):
        host = self._get_host()
        url = host + "/index.php/vod/type/id/2/page/1.html"
        try:
            html = self.fetch(url)
            videos = self._parse_list(html)
        except:
            videos = []
        return {"list": videos}

    def categoryContent(self, tid, pg, filter, extend):
        host = self._get_host()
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
            return {"list": [], "page": 1, "pagecount": 1, "limit": 36, "total": 0}
        try:
            html = self.fetch(url)
            videos = self._parse_list(html)
            pagecount = self._get_pagecount(html)
        except Exception as e:
            videos = []
        return {"list": videos, "page": int(pg), "pagecount": pagecount, "limit": 36, "total": pagecount * 36}

    def detailContent(self, ids):
        host = self._get_host()
        vid = ids[0]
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
            html = self.fetch(url)
        except:
            html = ""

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
            "vod_remarks": "",
            "vod_content": desc,
            "vod_play_from": "黄色仓库",
            "vod_play_url": f"黄色仓库${play_url}" if play_url else ""
        }
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        return {"parse": 0, "url": id, "header": self.header}

    def searchContent(self, key, quick, pg="1"):
        host = self._get_host()
        all_videos = []
        keyword = key

        def fetch_page(page):
            try:
                url = host + f"/index.php/vod/search/page/{page}/wd/{urllib.parse.quote(keyword)}.html"
                html = self.fetch(url, timeout=8)
                return self._parse_list(html)
            except:
                return []

        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(fetch_page, p): p for p in range(1, 11)}
            for future in as_completed(futures):
                all_videos.extend(future.result())
                time.sleep(0.1)
        return {"list": all_videos, "page": 1, "pagecount": 1, "limit": len(all_videos), "total": len(all_videos)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def localProxy(self, param):
        return [200, "video/MP2T", "", ""]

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
