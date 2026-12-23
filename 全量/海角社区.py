# -*- coding: utf-8 -*-
"""
海角社区 - 自动线路版 v3.0（完整融合版）
功能特性：
1. 从发布页自动获取最新可用域名
2. 支持分类翻页（/category/hjll/2/ 格式）
3. 支持搜索翻页（/search_contents/关键词/2/ 格式）
4. 支持TVbox影视源五接口
5. 图片/视频代理解密
"""
import html
import base64
import json
import math
import re
import sys
import time
from urllib.parse import quote, urljoin, urlparse

import requests
import urllib3
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
from lxml import etree
from pyquery import PyQuery as pq

sys.path.append('..')
from base.spider import Spider

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class Spider(Spider):
    # ==================== 发布页配置 ====================
    RELEASE_DOMAINS = [
        'https://hjwang31.com',
        'https://hjwang30.com',
        'https://hjwang29.com',
        'https://hjw2026.com',
    ]
    REPO_URL = 'https://gitlab.com/hjw01.com/dz'

    # ==================== 解密密钥 ====================
    IMAGE_KEY = b'f5d965df75336270'
    IMAGE_IV = b'97b60394abc2fbe1'

    def __init__(self):
        self.host = None
        self._candidate_hosts = set()
        self.ext = ''
        self.session = requests.Session()
        self.direct_session = requests.Session()
        self.direct_session.trust_env = True
        self.proxies = {}
        self.proxy_retry_after = 0
        self.cover_cache = {}
        self._host_available = {}
        self.headers = {
            'User-Agent': (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/138.0.0.0 Safari/537.36'
            ),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        }
        self.default_classes = [
            {'type_name': '全部更新', 'type_id': '/'},
            {'type_name': '海角热门', 'type_id': '/order/hot/'},
            {'type_name': '今日更新', 'type_id': '/order/today/'},
            {'type_name': '海角乱伦', 'type_id': '/category/hjll/'},
            {'type_name': '海角原创', 'type_id': '/category/hjyc/'},
            {'type_name': '海角吃瓜', 'type_id': '/category/hjcg/'},
            {'type_name': '海角看片', 'type_id': '/category/hjkp/'},
            {'type_name': '海角网黄', 'type_id': '/category/hjwh/'},
            {'type_name': '海角探花', 'type_id': '/category/hjth/'},
            {'type_name': '绿帽淫妻', 'type_id': '/category/lmyq/'},
            {'type_name': '海角动漫', 'type_id': '/category/hjdm/'},
            {'type_name': '海角搬运', 'type_id': '/category/hjby/'},
        ]
        self.classes = []

    # ==================== 基础方法 ====================

    def getName(self):
        return '海角社区'

    def getDependence(self):
        return []

    def setExtendInfo(self, extend):
        self.ext = extend or ''
        return None

    def init(self, extend=''):
        """初始化：自动获取最新线路"""
        self.ext = extend or getattr(self, 'ext', '') or ''
        config = self._parse_config(self.ext)

        # 扩展配置优先
        if config.get('host'):
            self.host = str(config.get('host')).strip().rstrip('/')
            if self._probe_host(self.host):
                self.log(f'使用扩展配置 host: {self.host}')
                self.classes = self._fetch_categories() or self.default_classes
                return None

        self.host = config.get('host') or 'https://d2g4tcjau6sbon.cloudfront.net'
        self._discovered = bool(config.get('host'))
        self._deadline = 0
        self.classes = self.default_classes
        return None

    def homeLayout(self):
        return 0

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        path = urlparse(str(url or '')).path.lower()
        return path.endswith(('.m3u8', '.mp4', '.ts', '.flv'))

    def destroy(self):
        try:
            self.session.close()
            self.direct_session.close()
        except Exception:
            pass

    # ==================== 自动发现线路 ====================

    def _auto_discover_host(self):
        """从发布页获取最新可用域名"""
        # 1. 解析发布页
        for domain in self.RELEASE_DOMAINS:
            try:
                real_host = self._parse_release_page(domain)
                if real_host and self._probe_host(real_host):
                    return real_host
            except Exception as e:
                self.log(f'发布页 {domain} 解析失败: {e}')
                continue

        # 2. 从仓库获取
        try:
            repo_host = self._fetch_from_repo()
            if repo_host and self._probe_host(repo_host):
                return repo_host
        except Exception as e:
            self.log(f'仓库获取失败: {e}')

        # 3. 候选域名探测
        for host in list(self._candidate_hosts):
            if self._probe_host(host):
                return host

        return None

    def _parse_release_page(self, release_url):
        """解析发布页，解密 appConfig.data"""
        try:
            resp = self._get(release_url, timeout=15, verify=False)
            resp.raise_for_status()
            html_content = resp.text

            match = re.search(
                r'window\.appConfig\s*=\s*({[^;]+});',
                html_content,
                re.DOTALL
            )
            if not match:
                return None

            config = json.loads(match.group(1))
            data = config.get('data', '')
            key = config.get('key', '')

            if not data or not key:
                return None

            decrypted = self._decrypt_release_data(data, key)
            if not decrypted:
                return None

            hosts = self._extract_hosts_from_text(decrypted)
            if hosts:
                self._candidate_hosts.update(hosts)
                for h in hosts:
                    if h.startswith(('http://', 'https://')):
                        return h.rstrip('/')

            if decrypted.startswith(('http://', 'https://')):
                return decrypted.rstrip('/')

            return None

        except Exception as e:
            self.log(f'解析发布页异常: {e}')
            return None

    def _decrypt_release_data(self, data, key):
        """AES-ECB 解密发布页数据"""
        try:
            encrypted = base64.b64decode(data)
            key_bytes = key.encode('utf-8')
            if len(key_bytes) < 16:
                key_bytes = key_bytes.ljust(16, b'0')
            elif len(key_bytes) < 24:
                key_bytes = key_bytes.ljust(24, b'0')
            elif len(key_bytes) < 32:
                key_bytes = key_bytes.ljust(32, b'0')
            else:
                key_bytes = key_bytes[:32]

            cipher = AES.new(key_bytes, AES.MODE_ECB)
            decrypted = cipher.decrypt(encrypted)
            try:
                decrypted = unpad(decrypted, AES.block_size)
            except Exception:
                decrypted = decrypted.rstrip(b'\x00')

            return decrypted.decode('utf-8', errors='ignore')

        except Exception as e:
            self.log(f'解密失败: {e}')
            return None

    def _extract_hosts_from_text(self, text):
        """从文本中提取所有域名"""
        hosts = set()
        urls = re.findall(r'https?://[a-zA-Z0-9.-]+(?:\.[a-z]+)+', text)
        for url in urls:
            parsed = urlparse(url)
            if parsed.netloc:
                hosts.add(f'{parsed.scheme}://{parsed.netloc}')
                hosts.add(parsed.netloc)
        domains = re.findall(r'[a-zA-Z0-9][-a-zA-Z0-9]*\.[a-zA-Z]{2,}(?:\.[a-zA-Z]{2,})?', text)
        for d in domains:
            if not d.startswith(('http://', 'https://')):
                hosts.add(f'https://{d}')
                hosts.add(f'http://{d}')
        return hosts

    def _fetch_from_repo(self):
        """从仓库获取线路"""
        try:
            raw_url = f'{self.REPO_URL}/-/raw/main/config.json'
            resp = self._get(raw_url, timeout=15, verify=False)
            if resp.status_code == 200:
                data = resp.json()
                hosts = data.get('hosts', [])
                if hosts:
                    for h in hosts:
                        if self._probe_host(h):
                            return h
            return None
        except Exception:
            return None

    def _probe_host(self, host):
        """探测域名是否可用"""
        if host in self._host_available:
            return self._host_available[host]

        host = host.rstrip('/')
        if not host.startswith(('http://', 'https://')):
            host = 'https://' + host

        try:
            resp = self._get(host, timeout=8, verify=False)
            if resp.status_code == 200:
                if '海角' in resp.text or 'haijiao' in resp.text.lower():
                    self._host_available[host] = True
                    self.log(f'✅ 域名可用: {host}')
                    return True
            self._host_available[host] = False
            return False
        except Exception:
            self._host_available[host] = False
            return False

    # ==================== 动态分类 ====================

    def _fetch_categories(self):
        """从首页导航提取分类"""
        if not self.host:
            return self.default_classes
        try:
            response = self._request(self.host + '/', timeout=10)
            data = self._doc(response.text)
            classes = []
            for a in data('.tags .tag-text a, .navbar-desktop .tags a, .menu-item a').items():
                href = str(a.attr('href') or '').strip()
                name = self._clean(a.text())
                if not href or not name or name in ('全部分类', '海角首页', '海角社区', '我的订阅'):
                    continue
                classes.append({'type_id': href, 'type_name': name})
            seen = set()
            unique = []
            for c in classes:
                if c['type_id'] not in seen:
                    seen.add(c['type_id'])
                    unique.append(c)
            if unique:
                return unique
            return self.default_classes
        except Exception as e:
            self.log(f'动态获取分类失败: {e}')
            return self.default_classes

    # ==================== 五接口 ====================

    def homeContent(self, filter=False):
        classes = self.classes if self.classes else self.default_classes
        vods=self.homeVideoContent().get('list',[])
        return {'class': classes, 'list': vods or self._diag('海角域名连不上'), 'filters': {}}

    def getHomeContent(self, filter=False):
        return self.homeContent(filter)

    def homeVideoContent(self):
        """首页推荐内容"""
        diag = [{'vod_id': 'diag', 'vod_name': '海角社区 诊断', 'vod_pic': '', 'vod_remarks': '首页推荐空,进分类看诊断'}]
        if not self.host:
            return {'list': diag}
        try:
            response = self._request(self.host + '/')
            return {'list': self._parse_cards(response.text) or diag}
        except Exception as error:
            self.log('首页加载失败: %s' % error)
            return {'list': diag}

    def categoryContent(self, tid, pg, filter, extend):
        """分类内容 - 已修复翻页"""
        page = max(1, self._int(pg, 1))
        if not self.host:
            diag = [{'vod_id': 'diag', 'vod_name': '海角社区 诊断', 'vod_pic': '', 'vod_remarks': '域名未定,稍后重试或挂VPN'}] if page == 1 else []
            return {'list': diag, 'page': page, 'pagecount': page, 'limit': 20, 'total': len(diag)}
        try:
            path = str(tid or '/').strip()
            if not path.startswith('/'):
                path = '/' + path
            if path == '//':
                path = '/'

            url = self._category_url(path, page)
            self.log(f'请求分类: {url}')

            response = self._request(url)
            videos = self._parse_cards(response.text)
            page_count = self._page_count(response.text, page)
            self.log(f'分类 {tid} 第{page}页，获取{len(videos)}条，总页数{page_count}')

            if not videos and page == 1:
                videos = [{'vod_id': 'diag', 'vod_name': '海角社区 诊断', 'vod_pic': '', 'vod_remarks': '分类列表空,域名可能被拦,挂VPN或稍后重试'}]
            return {
                'list': videos,
                'page': page,
                'pagecount': page_count,
                'limit': len(videos) or 20,
                'total': page_count * (len(videos) or 20),
            }
        except Exception as error:
            self.log('分类加载失败: %s' % error)
            return {'list': [], 'page': page, 'pagecount': page, 'limit': 20, 'total': 0}

    def detailContent(self, ids):
        """详情内容"""
        raw_id = str(ids[0] if ids else '').strip()
        if not raw_id or not self.host:
            return {'list': []}
        try:
            url = urljoin(self.host + '/', raw_id)
            response = self._request(url)
            page_url = response.url or url
            data = self._doc(response.text)
            title = self._clean(data('h1.novel-title, h1').eq(0).text()) or '海角帖子'
            post_id = self._post_id(page_url)
            images = self._content_image_urls(data, page_url)
            video_plays = []
            used_urls = set()
            for index, node in enumerate(data('.dplayer[data-config]').items(), start=1):
                config = self._json(node.attr('data-config'))
                video = config.get('video') if isinstance(config, dict) else {}
                if not isinstance(video, dict):
                    continue
                h264 = self._clean_url(video.get('url'), page_url)
                h265 = self._clean_url(video.get('h_265') or video.get('h265'), page_url)
                if h264 and h264 not in used_urls:
                    used_urls.add(h264)
                    name = '视频%d H264' % index if len(data('.dplayer[data-config]')) > 1 else 'H264原画'
                    video_plays.append('%s$%s' % (name, h264))
                if h265 and h265 not in used_urls:
                    used_urls.add(h265)
                    name = '视频%d H265' % index if len(data('.dplayer[data-config]')) > 1 else 'H265原画'
                    video_plays.append('%s$%s' % (name, h265))

            play_from = []
            play_urls = []
            if video_plays:
                play_from.append('海角视频')
                play_urls.append('#'.join(video_plays))
            if not play_urls:
                return {'list': []}

            category = self._clean(data('.detail-info-desc a[href*="/category/"]').eq(0).text())
            author = self._clean(data('.novel-info h2').eq(0).text())
            remark = self._clean(data('.detail-info-desc').text())
            pic = self._proxy_image(images[0]) if images else self._stable_cover(post_id, '')
            vod = {
                'vod_id': page_url,
                'vod_name': title,
                'vod_pic': pic,
                'vod_remarks': category or '视频',
                'vod_actor': author,
                'vod_content': remark or title,
                'vod_play_from': '$$$'.join(play_from),
                'vod_play_url': '$$$'.join(play_urls),
            }
            return {'list': [vod]}
        except Exception as error:
            self.log('详情加载失败: %s' % error)
            return {'list': []}

    # ==================== 搜索（已修复翻页） ====================

    def searchContent(self, key, quick, pg='1'):
        """
        搜索内容 - 支持翻页
        搜索URL格式：/search_contents/关键词/页码/
        """
        page = max(1, self._int(pg, 1))
        keyword = str(key or '').strip()
        if not keyword or not self.host:
            return {'list': [], 'page': page, 'pagecount': page, 'limit': 20, 'total': 0}

        # 构建搜索翻页URL
        search_url = self._search_url(keyword, page)
        self.log(f'请求搜索: {search_url}')

        try:
            response = self._request(search_url)
            videos = self._parse_cards(response.text)

            # 提取总页数
            page_count = self._search_page_count(response.text, page)

            self.log(f'搜索 "{keyword}" 第{page}页，获取{len(videos)}条，总页数{page_count}')

            return {
                'list': videos,
                'page': page,
                'pagecount': page_count,
                'limit': len(videos) or 20,
                'total': page_count * (len(videos) or 20),
            }
        except Exception as error:
            self.log('搜索失败: %s' % error)
            return {'list': [], 'page': page, 'pagecount': page, 'limit': 20, 'total': 0}

    def playerContent(self, flag, id, vipFlags):
        """播放器内容"""
        value = str(id or '').strip()
        if not value.startswith(('http://', 'https://')):
            return {'parse': 1, 'playUrl': '', 'url': self.host or '', 'header': self.headers}
        result = {
            'parse': 0,
            'playUrl': '',
            'url': value,
            'header': {
                'User-Agent': self.headers['User-Agent'],
                'Accept-Encoding': 'identity',
                'Referer': self.host or '',
                'Origin': self.host or '',
            },
        }
        if '.m3u8' in value.lower():
            result['url'] = self.getProxyUrl() + '&type=hjsqn_m3u8&url=' + quote(value, safe='')
            result['type'] = 'm3u8'
            result['format'] = 'application/x-mpegURL'
            result['contentType'] = 'application/x-mpegURL'
        return result

    # ==================== 图片/视频代理 ====================

    def proxy(self, param):
        return self.localProxy(param)
    def localProxy(self, param):
        image_type = str(param.get('type') or '')
        if image_type in ('hjsqn_m3u8', 'hjsqn_media'):
            return self._media_proxy(param, image_type)
        if image_type not in ('img', 'himg'):
            return [404, 'text/plain; charset=utf-8', b'not found']
        try:
            image_url = str(param.get('url') or '').strip()
            if image_type == 'himg':
                post_id = re.sub(r'\D+', '', str(param.get('id') or ''))
                if not post_id:
                    raise ValueError('缺少帖子 ID')
                image_url = self.cover_cache.get(post_id, '')
                if not image_url:
                    response = self._request('%s/archives/%s/' % (self.host, post_id))
                    urls = self._content_image_urls(self._doc(response.text), response.url)
                    if not urls:
                        raise ValueError('帖子没有封面')
                    image_url = urls[0]
                    self.cover_cache[post_id] = image_url
            if not image_url:
                raise ValueError('缺少图片地址')
            encrypted = self._get(
                image_url,
                headers={
                    'User-Agent': self.headers['User-Agent'],
                    'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                    'Referer': self.host + '/',
                },
                timeout=25,
                verify=False,
            )
            encrypted.raise_for_status()
            image = self._decrypt_image(encrypted.content)
            return [200, self._mime(image), image]
        except Exception as error:
            self.log('图片代理失败: %s' % error)
            return [500, 'text/plain; charset=utf-8', b'image proxy failed']

    def _media_proxy(self, param, media_type):
        media_url = str(param.get('url') or '').strip()
        if not media_url.startswith(('http://', 'https://')):
            return [500, 'text/plain; charset=utf-8', b'invalid media url']
        try:
            response = self._get(
                media_url,
                headers=self._media_headers(),
                timeout=(10, 35),
                verify=False,
                allow_redirects=True,
            )
            response.raise_for_status()
            content = response.content
            if media_type == 'hjsqn_m3u8':
                content = self._decode_hls_manifest(content)
                if not content.lstrip().startswith(b'#EXTM3U'):
                    self.log('HLS 清单解码失败')
                    return [500, 'text/plain; charset=utf-8', b'invalid hls manifest']
                playlist = content.decode('utf-8-sig', errors='replace')
                lines = []
                for line in playlist.splitlines():
                    value = line.strip()
                    if value.startswith('#') and 'URI="' in value:
                        line = re.sub(
                            r'URI="([^"]+)"',
                            lambda match: 'URI="%s"' % urljoin(response.url, match.group(1)),
                            line,
                        )
                        lines.append(line)
                        continue
                    if value and not value.startswith('#'):
                        lines.append(urljoin(response.url, value))
                    else:
                        lines.append(line)
                body = ('\n'.join(lines) + '\n').encode('utf-8')
                return [200, 'application/vnd.apple.mpegurl', body, {
                    'Content-Type': 'application/vnd.apple.mpegurl',
                    'Cache-Control': 'no-cache',
                    'Access-Control-Allow-Origin': '*',
                }]
            content_type = str(response.headers.get('Content-Type') or '').lower()
            if content.startswith(b'\x47'):
                content_type = 'video/mp2t'
            elif not content_type or content_type == 'image/jpeg':
                content_type = 'application/octet-stream'
            return [200, content_type, content, {
                'Cache-Control': 'no-cache',
                'Access-Control-Allow-Origin': '*',
            }]
        except Exception as error:
            self.log('视频代理失败: %s' % error)
            return [500, 'text/plain; charset=utf-8', b'media proxy failed']

    @staticmethod
    def _decode_hls_manifest(content):
        value = bytes(content or '').strip()
        for _ in range(3):
            if value.lstrip().startswith(b'#EXTM3U'):
                return value
            match = re.match(rb'[A-Za-z0-9+/]+={0,2}', value)
            if not match:
                break
            encoded = match.group(0)
            if len(encoded) < 16 or len(encoded) < len(value) * 0.9:
                break
            encoded += b'=' * ((4 - len(encoded) % 4) % 4)
            try:
                decoded = base64.b64decode(encoded, validate=False)
            except Exception:
                break
            if not decoded or decoded == value:
                break
            value = decoded.strip()
        return value

    # ==================== 请求辅助 ====================

    def _request(self, url, timeout=22):
        if not getattr(self,'_deadline',0) or time.time()>self._deadline:
            self._deadline=time.time()+13
        timeout=max(2,min(8,self._deadline-time.time()))
        try:
            return self._request_once(url, timeout)
        except Exception:
            if not getattr(self,'_discovered',False):
                self._discovered=True
                h=self._auto_discover_host()
                if h and h.rstrip('/')!=self.host.rstrip('/'):
                    old=self.host; self.host=h.rstrip('/')
                    return self._request_once(url.replace(old,self.host), max(2,min(8,self._deadline-time.time())))
            raise
    def _request_once(self, url, timeout=8):
        response = self._get(
            url, headers=self.headers, timeout=timeout, verify=False, allow_redirects=True
        )
        response.raise_for_status()
        response.encoding = response.apparent_encoding or 'utf-8'
        return response

    def _get(self, url, **kwargs):
        if not self.proxies or time.time() < self.proxy_retry_after:
            return self.direct_session.get(url, **kwargs)
        try:
            response = self.session.get(url, **kwargs)
            self.proxy_retry_after = 0
            return response
        except (requests.exceptions.ProxyError, requests.exceptions.ConnectionError) as error:
            self.proxy_retry_after = time.time() + 30
            self.direct_session.cookies.update(self.session.cookies)
            self.log('代理不可用，改用直连: %s' % error)
            return self.direct_session.get(url, **kwargs)

    def _media_headers(self):
        return {
            'User-Agent': self.headers['User-Agent'],
            'Accept': '*/*',
            'Accept-Encoding': 'identity',
            'Referer': self.host + '/',
            'Origin': self.host,
        }

    # ==================== 解析辅助 ====================

    def _parse_cards(self, html_text):
        """解析列表卡片（分类和搜索通用）"""
        data = self._doc(html_text)
        videos = []
        seen = set()
        for row in data('.xqbj-list-rows').items():
            anchor = row.find('.xqbj-list-rows-image > a[title]').eq(0)
            href = str(anchor.attr('href') or '').strip()
            title = self._clean(anchor.attr('title') or anchor.find('.xqbj-list-rows-image-title').text())
            post_id = self._post_id(href)
            if not href or not title or not post_id or post_id in seen:
                continue
            seen.add(post_id)
            image = anchor.find('img[z-image-loader-url]').eq(0)
            raw_pic = str(image.attr('z-image-loader-url') or '').strip().strip('`')
            if raw_pic.startswith(('http://', 'https://')):
                pic = self._proxy_image(raw_pic)
            else:
                pic = self._stable_cover(post_id, raw_pic)
            category = self._clean(row.find('a[href*="/category/"]').eq(0).text())
            count = self._clean(row.find('.list-text-play').eq(0).text())
            remark = category
            if count and count.isdigit():
                remark = ('%s · ' % category if category else '') + count + '项'
            videos.append({
                'vod_id': urljoin(self.host + '/', href),
                'vod_name': title,
                'vod_pic': pic,
                'vod_remarks': remark,
                'style': {'type': 'rect', 'ratio': 1.33},
            })
        return videos

    def _content_image_urls(self, data, page_url):
        result = []
        for node in data('.text.text-content img[z-image-loader-url]').items():
            raw = str(node.attr('z-image-loader-url') or '').strip().strip('`')
            absolute = urljoin(page_url, raw) if raw else ''
            if self._valid_content_image(absolute) and absolute not in result:
                result.append(absolute)
        return result

    def _stable_cover(self, post_id, fallback=''):
        if post_id:
            if fallback and fallback.startswith(('http://', 'https://')):
                return self._proxy_image(fallback)
            if fallback:
                self.cover_cache[str(post_id)] = str(fallback)
            return self.getProxyUrl() + '&type=himg&id=' + quote(str(post_id), safe='') + '&f=cover.jpg'
        return self._proxy_image(fallback) if fallback else ''

    def _proxy_image(self, url):
        if not str(url or '').startswith(('http://', 'https://')):
            return ''
        return self.getProxyUrl() + '&type=img&url=' + quote(str(url), safe='') + '&f=cover.jpg'

    # ==================== 翻页工具（分类 + 搜索） ====================

    def _category_url(self, path, page):
        """
        构造分类翻页URL
        格式：/category/hjll/2/
        """
        if path.startswith('http'):
            base = path.rstrip('/')
        else:
            base = (self.host + path).rstrip('/')

        if page <= 1:
            return base + '/'

        return base + '/' + str(page) + '/'

    def _page_count(self, html_text, current):
        """从分类页分页器中提取总页码"""
        data = self._doc(html_text)
        max_page = current

        # 从 total 链接提取
        total_link = data('.van-pagination__item.total a, .van-pagination__item--page.total a')
        if total_link:
            href = str(total_link.attr('href') or '')
            match = re.search(r'/(\d+)/?$', href)
            if match:
                max_page = max(max_page, self._int(match.group(1), current))

        # 从所有分类分页链接中提取
        for anchor in data('a[href*="/category/"]').items():
            href = str(anchor.attr('href') or '')
            match = re.search(r'/category/[^/]+/(\d+)/?$', href)
            if match:
                max_page = max(max_page, self._int(match.group(1), current))

        return max(max_page, current)

    def _search_url(self, keyword, page):
        """
        构造搜索翻页URL
        格式：/search_contents/关键词/2/
        """
        encoded_keyword = quote(keyword, safe='')
        base = f'{self.host}/search_contents/{encoded_keyword}'

        if page <= 1:
            return base + '/'

        return base + '/' + str(page) + '/'

    def _search_page_count(self, html_text, current):
        """从搜索页分页器中提取总页码"""
        data = self._doc(html_text)
        max_page = current

        # 从 total 链接提取
        total_link = data('.van-pagination__item.total a, .van-pagination__item--page.total a')
        if total_link:
            href = str(total_link.attr('href') or '')
            match = re.search(r'/(\d+)/?$', href)
            if match:
                max_page = max(max_page, self._int(match.group(1), current))

        # 从所有搜索分页链接中提取
        for anchor in data('a[href*="/search_contents/"]').items():
            href = str(anchor.attr('href') or '')
            match = re.search(r'/search_contents/[^/]+/(\d+)/?$', href)
            if match:
                max_page = max(max_page, self._int(match.group(1), current))

        return max(max_page, current)

    def _decrypt_image(self, encrypted):
        if not encrypted or len(encrypted) % AES.block_size:
            raise ValueError('图片密文长度无效')
        raw = AES.new(self.IMAGE_KEY, AES.MODE_CBC, self.IMAGE_IV).decrypt(encrypted)
        try:
            return unpad(raw, AES.block_size)
        except Exception:
            return raw.rstrip(b'\x00')

    def _doc(self, value):
        text = value.decode('utf-8', errors='ignore') if isinstance(value, bytes) else str(value or '')
        try:
            parser = etree.HTMLParser(encoding='utf-8', recover=True)
            root = etree.fromstring(text.encode('utf-8', errors='ignore'), parser=parser)
            return pq(root) if root is not None else pq('<html></html>')
        except Exception:
            return pq('<html></html>')

    def _parse_config(self, value):
        if isinstance(value, dict):
            return value
        text = str(value or '').strip()
        if text.startswith('{'):
            try:
                return json.loads(text)
            except Exception:
                pass
        if text.startswith(('http://', 'https://')):
            return {'host': text}
        return {}

    def _set_proxy(self, value):
        proxy = str(value or '').strip()
        self.proxies = {}
        self.proxy_retry_after = 0
        self.session.proxies.clear()
        if not proxy:
            return
        if '://' not in proxy:
            proxy = 'http://' + proxy
        self.proxies = {'http': proxy, 'https': proxy}
        self.session.proxies.update(self.proxies)

    @staticmethod
    def _json(value):
        try:
            return json.loads(html.unescape(str(value or '')))
        except Exception:
            return {}

    @staticmethod
    def _clean_url(value, page_url):
        url = html.unescape(str(value or '')).replace('\\/', '/').strip()
        return urljoin(page_url, url) if url else ''

    @staticmethod
    def _post_id(value):
        match = re.search(r'/archives/(\d+)', str(value or ''))
        return match.group(1) if match else ''

    @staticmethod
    def _valid_content_image(url):
        low = str(url or '').lower()
        return (
            low.startswith(('http://', 'https://'))
            and not any(x in low for x in ('default-avatar', '/logo', '/icon', 'loading', 'qrcode'))
        )

    @staticmethod
    def _clean(value):
        return re.sub(r'\s+', ' ', html.unescape(str(value or ''))).strip()

    @staticmethod
    def _int(value, default=0):
        try:
            return int(value)
        except Exception:
            return default

    @staticmethod
    def _mime(data):
        if data.startswith(b'\x89PNG'):
            return 'image/png'
        if data.startswith(b'GIF8'):
            return 'image/gif'
        if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
            return 'image/webp'
        if data.startswith(b'\xff\xd8'):
            return 'image/jpeg'
        return 'application/octet-stream'

    def log(self, msg):
        print('[海角社区]', msg)
    def _diag(self,msg):
        return [{"vod_id":"diag","vod_name":"⚠️ "+msg,"vod_pic":"","vod_remarks":"诊断"}]
