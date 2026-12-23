# -*- coding: utf-8 -*-
import sys, re, json, base64, threading, time, random
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import requests, urllib3
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from urllib.parse import unquote, quote, urljoin, urlparse

urllib3.disable_warnings()
sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except ImportError:
    class BaseSpider: pass


# ===== Spider =====
class Spider(BaseSpider):
    session = requests.Session()
    HOSTS = [
        'https://222.ajsck.cc',
        'https://333.9990hsck.cc',
        'https://hscangku.com',
        'https://456260.xyz',
        'https://567955.xyz',
    ]
    DEFAULT_CATEGORIES = [
        {'type_id':'1','type_name':'日韩AV'},{'type_id':'2','type_name':'国产系列'},
        {'type_id':'3','type_name':'欧美'},{'type_id':'4','type_name':'成人动漫'},
        {'type_id':'8','type_name':'无码中文字幕'},{'type_id':'9','type_name':'有码中文字幕'},
        {'type_id':'10','type_name':'日本无码'},{'type_id':'7','type_name':'日本有码'},
        {'type_id':'26','type_name':'骑兵破解'},{'type_id':'15','type_name':'国产视频'},
        {'type_id':'21','type_name':'欧美高清'},{'type_id':'22','type_name':'动漫剧情'}
    ]

    BUDGET = 11.0
    def __init__(self):
        super().__init__()
        self._debug = False
        self._categories_cache = list(self.DEFAULT_CATEGORIES)
        # 构造/init 零网络：原先 __init__ 串行探 5 域名x(首页+内页)8s，
        # VM 实测 ctor 31.7s，手机上打开源就转圈。域名在首次请求时并行竞速选出。
        self.host = self.HOSTS[0]
        self._host_ok = False
        self._diag = ""

    def _log(self, msg):
        if self._debug: print(f'[hsck] {msg}')

    def getName(self): return 'hsck'
    def isVideoFormat(self, url): return '.m3u8' in url or '.mp4' in url or '.ts' in url or url.startswith('magnet:')
    def manualVideoCheck(self): return False
    def destroy(self): pass
    def localProxy(self, param):
        try:
            p = param or {}
            if p.get('type') == 'hsck_cover':
                url = p.get('url', '')
                if not url or not url.startswith('http'):
                    return [404, 'text/plain', '']
                r = self.session.get(url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': self.host + '/'}, timeout=8, verify=False)
                if r.status_code == 200 and r.content:
                    ct = r.headers.get('Content-Type', 'image/jpeg')
                    if 'image' not in ct:
                        ct = 'image/jpeg'
                    return [200, ct, r.content]
        except Exception as e:
            self._log(f'localProxy fail: {e}')
        return [404, 'text/plain', '']

    def init(self, extend=''):
        self.session.verify = False
        try:
            self.session.headers.update(self._get_headers())
        except Exception:
            pass

    def _get_headers(self, referer=None):
        return {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Referer': referer or (self.host + '/')
        }

    def _proxy_url(self, url):
        if not url: return ''
        try:
            base = self.getProxyUrl()
        except Exception:
            base = ''
        if base:
            return base + '&do=py&type=hsck_cover&f=cover.jpg&url=' + quote(url, safe='')
        return url

    def _fetch_one(self, host, path, referer, deadline, session=None):
        """单域名抓取；成功 (text, final_host, session)，失败 (None, note, None)。
        壳站/换域名：请求内页被 301 到新域名首页(丢路径)时，在新域名上重试原路径
        (原串行探活就是这么找到活域名的)；重试仍丢路径才判壳站。"""
        sess = session or requests.Session()
        cur_host = host
        for hop in range(2):
            left = deadline - time.time()
            if left <= 0.3:
                return None, '%s:超时' % urlparse(cur_host).netloc, None
            try:
                r = sess.get(cur_host + path,
                             headers=self._get_headers(referer or cur_host + '/'),
                             timeout=min(6.0, left), verify=False)
            except Exception as e:
                return None, '%s:%s' % (urlparse(cur_host).netloc, type(e).__name__), None
            final = urlparse(r.url)
            if path not in ('', '/') and final.path in ('', '/'):
                new_host = '%s://%s' % (final.scheme, final.netloc)
                if hop == 0 and new_host != cur_host:
                    cur_host = new_host
                    continue
                return None, '%s:壳站丢路径' % urlparse(cur_host).netloc, None
            if r.status_code == 200 and len(r.text or '') > 1000:
                r.encoding = 'utf-8'
                return r.text, '%s://%s' % (final.scheme, final.netloc), sess
            return None, '%s:%s/%d字' % (urlparse(cur_host).netloc, r.status_code, len(r.text or '')), None
        return None, '%s:壳站丢路径' % urlparse(cur_host).netloc, None

    def _fetch(self, url, referer=None, retries=3, deadline=None):
        """总时限封顶：先试已知好域名(保 session cookie)，不通再五域名并行竞速。
        原先 retries=3x15s+逐个备用域名15s，最坏一百多秒。"""
        if deadline is None:
            deadline = time.time() + self.BUDGET
        parsed = urlparse(url if url.startswith('http') else urljoin(self.host, url))
        path = parsed.path + (('?' + parsed.query) if parsed.query else '')
        notes = []
        if self._host_ok:
            left = deadline - time.time()
            if left > 0.5:
                text, host_or_note, sess = self._fetch_one(
                    self.host, path, referer, min(deadline, time.time() + 5.0),
                    session=self.session)
                if text:
                    self.host = host_or_note
                    return text
                notes.append(host_or_note)
                self._host_ok = False
        left = deadline - time.time()
        if left <= 0.5:
            self._diag = ' '.join(notes) + ' 超时'
            return ''
        hosts = [self.host] + [h for h in self.HOSTS if h != self.host]
        ex = ThreadPoolExecutor(max_workers=len(hosts))
        try:
            pending = {ex.submit(self._fetch_one, h, path, referer, deadline)
                       for h in hosts}
            while pending:
                left = deadline - time.time()
                if left <= 0:
                    break
                done, pending = wait(pending, timeout=left, return_when=FIRST_COMPLETED)
                if not done:
                    break
                for f in done:
                    try:
                        text, host_or_note, sess = f.result()
                    except Exception:
                        continue
                    if text:
                        self.host = host_or_note
                        self.session = sess
                        self._host_ok = True
                        self._log(f'竞速胜出: {self.host}')
                        return text
                    notes.append(host_or_note)
        finally:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                ex.shutdown(wait=False)
        self._diag = ' '.join(notes)
        return ''

    def _diag_card(self, what):
        return [{'vod_id': 'diag', 'vod_name': '黄色仓库 诊断', 'vod_pic': '',
                 'vod_remarks': (what + ' ' + self._diag)[:90]}]

    @staticmethod
    def _decode_b64(s):
        try: return base64.b64decode(s).decode('utf-8')
        except: return s

    # ===== 分类 =====
    def _update_categories(self, text):
        seen_ids = {c['type_id'] for c in self._categories_cache}
        seen_names = {c['type_name'] for c in self._categories_cache}
        def clean_title(raw): return re.sub(r'<[^>]+>', '', raw).strip().replace(' ', '')
        menus = re.findall(r'<ul[^>]*class=["\'][^"\']*(?:pannel__menu|header__menu)[^"\']*["\'][^>]*>(.*?)</ul>', text, re.S)
        scope = '\n'.join(menus) if menus else text
        links = re.findall(r'<a[^>]+href=["\']/vodtype/(\d+)(?:-\d+)?\.html["\'][^>]*>(.*?)</a>', scope, re.S)
        for tid, raw_name in links:
            name = clean_title(re.sub(r'\d+', '', raw_name))
            if not name or name in seen_names or name in ['首页','留言','求片','APP','专题','排行榜','最新']: continue
            if tid not in seen_ids:
                self._categories_cache.append({'type_id': tid, 'type_name': name})
                seen_ids.add(tid); seen_names.add(name)

    def _get_category_name(self, tid):
        for cat in self._categories_cache:
            if cat['type_id'] == str(tid): return cat['type_name']
        return f'分类_{tid}'

    # ===== 列表解析（修复：过滤广告 pa-thumb） =====
    def _parse_list(self, html):
        items, seen_vids = [], set()
        cards = re.findall(r'<li[^>]*>(.*?)</li>', html, re.S)
        for card in cards:
            if 'stui-vodlist__box' not in card:
                continue
            a_match = re.search(r'<a[^>]+href="([^"]+)"', card)
            if not a_match:
                continue
            href = a_match.group(1).strip()
            # 【修复】过滤广告外链（只保留站内 /v5/ 或 /vodplay/）
            if not (href.startswith('/v5/') or href.startswith('/vodplay/')):
                continue
            # 【修复】过滤带 pa-thumb 的广告卡片（双重保险）
            if 'pa-thumb' in card:
                continue
            vid_match = re.search(r'/(?:v5|vodplay)/(\d+)', href)
            if not vid_match:
                continue
            vid = vid_match.group(1)
            if vid in seen_vids:
                continue
            seen_vids.add(vid)
            title = ''
            h4 = re.search(r'<h4[^>]*class="title"[^>]*>\s*<a[^>]*>(.*?)</a>', card, re.S)
            if h4:
                title = h4.group(1).strip()
            else:
                t_attr = re.search(r'title="([^"]+)"', card)
                if t_attr:
                    title = t_attr.group(1).strip()
                else:
                    inner = re.search(r'<a[^>]*>(.*?)</a>', card, re.S)
                    if inner:
                        title = re.sub(r'<[^>]+>', '', inner.group(1)).strip()
            if not title:
                title = vid
            pic = ''
            img = re.search(r'data-original="([^"]+)"', card)
            if img:
                pic = img.group(1)
                if pic.startswith('//'):
                    pic = 'http:' + pic
                elif pic.startswith('/'):
                    pic = self.host + pic
            remarks = ''
            t_span = re.search(r'<span[^>]*class="[^"]*pic-text[^"]*">(.*?)</span>', card, re.S)
            if t_span:
                remarks = re.sub(r'<[^>]+>', '', t_span.group(1)).strip()
            items.append({'vod_id': vid, 'vod_name': title, 'vod_pic': self._proxy_url(pic), 'vod_remarks': remarks})
        self._log(f'解析到 {len(items)} 个视频')
        return items

    def _get_list(self, tid, page, deadline=None):
        url = f'{self.host}/vodtype/{tid}-{page}.html'
        html = self._fetch(url, referer=f'{self.host}/vodtype/{tid}-1.html', deadline=deadline)
        if html:
            try:
                self._update_categories(html)
            except Exception:
                pass
            return self._parse_list(html)
        return []

    # ===== 首页/分类 =====
    def homeContent(self, filter):
        deadline = time.time() + self.BUDGET
        cats = self._categories_cache
        items = self._get_list(cats[0]['type_id'], 1, deadline=deadline) if cats else []
        if not items:
            items = self._diag_card('首页列表失败')
        return {'class': self._categories_cache, 'filters': {}, 'type': '影视', 'list': items, 'page': 1, 'pagecount': 1, 'limit': len(items), 'total': len(items)}

    def homeVideoContent(self):
        if self._categories_cache:
            items = self._get_list(self._categories_cache[0]['type_id'], 1)
            return {'list': items or self._diag_card('首页列表失败')}
        return {'list': self._diag_card('无分类')}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if str(tid) == 'diag':
            return {'list': self._diag_card('诊断'), 'page': 1, 'pagecount': 1, 'limit': 1, 'total': 1}
        items = self._get_list(tid, page)
        if not items:
            if page > 1:
                return {'list': [], 'page': page, 'pagecount': page, 'limit': 40, 'total': (page - 1) * 40}
            return {'list': self._diag_card('列表失败/无内容'), 'page': 1, 'pagecount': 1, 'limit': 1, 'total': 1}
        pagecount = page + 1 if len(items) >= 30 else page
        return {'list': items, 'page': page, 'pagecount': pagecount, 'limit': len(items), 'total': pagecount * 40}

    # ===== 详情 =====
    def detailContent(self, ids):
        vid = str(ids[0] if isinstance(ids, list) else ids)
        if vid == 'diag':
            return {'list': [{'vod_id': 'diag', 'vod_name': '黄色仓库 诊断', 'vod_pic': '',
                              'vod_play_from': '说明', 'vod_play_url': '诊断$diag',
                              'vod_content': self._diag or '域名/列表请求失败，稍后重试或挂VPN再试'}]}
        detail = self._fetch_detail(vid)
        if not detail:
            detail = {'vod_id': vid, 'vod_name': f'视频_{vid}', 'vod_pic': '',
                      'vod_play_from': '在线播放', 'vod_play_url': f'线路1${self.host}/v5/{vid}-1-1.html',
                      'vod_remarks': '详情失败 ' + self._diag, 'vod_content': '详情页抓取失败：' + self._diag}
        else:
            if not detail.get('vod_name'):
                detail['vod_name'] = f'视频_{vid}'
        return {'list': [detail]}

    def _fetch_detail(self, vid):
        deadline = time.time() + self.BUDGET
        url = f'{self.host}/v5/{vid}-1-1.html'
        html = self._fetch(url, referer=self.host, deadline=deadline)
        if not html and deadline - time.time() > 1:
            url = f'{self.host}/voddetail/{vid}.html'
            html = self._fetch(url, referer=self.host, deadline=deadline)
        return self._parse_detail(html, vid) if html else None

    def _parse_detail(self, html, vid):
        title = ''
        m = re.search(r'<title>(.*?)</title>', html, re.S)
        if m:
            full_title = m.group(1).strip()
            parts = full_title.split(' - ')
            if len(parts) >= 2:
                title = ' - '.join(parts[:-1]).strip()
            else:
                title = full_title
        if not title:
            h3_matches = re.findall(r'<h3[^>]*class="title"[^>]*>(.*?)</h3>', html, re.S)
            for h3 in h3_matches:
                clean = re.sub(r'<[^>]+>', '', h3).strip()
                if clean and clean not in ['目录', '精选内容', '']:
                    title = clean
                    break
        if not title:
            m = re.search(r'<h1[^>]*class="title"[^>]*>(.*?)</h1>', html, re.S)
            if m:
                title = re.sub(r'<[^>]+>', '', m.group(1)).strip()
        if not title:
            title = f'视频_{vid}'

        cover = ''
        m = re.search(r'data-original="([^"]+)"', html)
        if m:
            cover = m.group(1)

        aid = asid = anid = ak = ''
        for var in ['AID', 'ASID', 'ANID', 'AK']:
            patterns = [
                r"var\s+" + var + r"\s*=\s*'([^']+)'",
                var + r"\s*=\s*'([^']+)'",
                r'var\s+' + var + r'\s*=\s*"([^"]+)"',
                var + r'\s*=\s*"([^"]+)"',
            ]
            for p in patterns:
                v = re.search(p, html)
                if v:
                    if var == 'AID': aid = v.group(1)
                    elif var == 'ASID': asid = v.group(1)
                    elif var == 'ANID': anid = v.group(1)
                    elif var == 'AK': ak = v.group(1)
                    break

        self._log(f'提取参数: AID={aid}, ASID={asid}, ANID={anid}, AK={ak[:20] if ak else "empty"}...')

        play_url = f'{self.host}/v5/{vid}-1-1.html'
        if aid and ak:
            play_url += f'?aid={aid}&asid={asid}&anid={anid}&ak={ak}'

        return {
            'vod_id': vid,
            'vod_name': title,
            'vod_pic': self._proxy_url(cover) if cover else '',
            'vod_play_from': '在线播放',
            'vod_play_url': f'线路1${play_url}',
            'vod_content': title,
        }

    # ===== 播放器 =====
    def playerContent(self, flag, id, vipFlags=None):
        deadline = time.time() + self.BUDGET
        if str(id) == 'diag' or not id:
            return {'parse': 0, 'url': '', 'msg': '诊断：' + self._diag}
        self._log(f'playerContent: id={id[:120] if len(id) > 120 else id}')
        if '.m3u8' in id or '.mp4' in id:
            return {'parse': 0, 'url': id, 'header': {'User-Agent': 'Mozilla/5.0', 'Referer': self.host}}

        detail_url = id
        html = ''
        if id.startswith(self.host):
            html = self._fetch(id, referer=self.host, deadline=deadline)
        elif 'aid=' not in id:
            vid_match = re.search(r'/(\d+)-1-1\.html', id)
            if vid_match:
                detail_url = f'{self.host}/v5/{vid_match.group(1)}-1-1.html'
                html = self._fetch(detail_url, referer=self.host, deadline=deadline)

        if html:
            m = re.search(r'["\'](https?://[^\s"\'<>]+\.(?:m3u8|mp4)[^\s"\'<>]*)["\']', html)
            if m:
                return {'parse': 0, 'url': m.group(1), 'header': {'Referer': self.host}}

        if html:
            m3u8 = self._extract_player_aaaa(html)
            if m3u8:
                return {'parse': 0, 'url': m3u8, 'header': {'Referer': self.host}}

        aid = asid = anid = ak = ''
        # 优先用刚抓到的详情页里的参数（和当前会话 cookie 配套），URL 里的是详情页生成时的旧值，可能已过期
        if html:
            for var in ['AID', 'ASID', 'ANID', 'AK']:
                patterns = [
                    r"var\s+" + var + r"\s*=\s*'([^']+)'",
                    var + r"\s*=\s*'([^']+)'",
                    r'var\s+' + var + r'\s*=\s*"([^"]+)"',
                    var + r'\s*=\s*"([^"]+)"',
                ]
                for p in patterns:
                    v = re.search(p, html)
                    if v:
                        if var == 'AID': aid = v.group(1)
                        elif var == 'ASID': asid = v.group(1)
                        elif var == 'ANID': anid = v.group(1)
                        elif var == 'AK': ak = v.group(1)
                        break
        if not (aid and ak) and 'aid=' in id:
            try:
                ps = dict(p.split('=') for p in id.split('?')[1].split('&'))
                aid = ps.get('aid',''); asid = ps.get('asid','1'); anid = ps.get('anid','1'); ak = ps.get('ak','')
            except: pass

        self._log(f'player 提取参数: AID={aid}, ASID={asid}, ANID={anid}, AK={ak[:20] if ak else "empty"}...')

        if aid and ak:
            count_url = self.host + '/static/count.php'
            gx = random.randint(100, 800)
            gy = random.randint(100, 600)
            dt = random.randint(2000, 5000)
            data = {
                'id': aid, 'sid': asid, 'nid': anid, 'tk': ak, 'g': '1',
                'x': gx, 'y': gy, 'dt': dt,
                'sw': 1920, 'sh': 1080,
                'tz': -480, 't': int(time.time()*1000)
            }
            headers = self._get_headers(referer=detail_url)
            headers.update({
                'X-Requested-With': 'XMLHttpRequest',
                'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                'Origin': self.host,
            })
            for retry in range(3):
                if deadline - time.time() <= 0.5:
                    break
                try:
                    self._log(f'请求 count.php (重试{retry}): id={aid}, sid={asid}, nid={anid}')
                    r = self.session.post(count_url, data=data, headers=headers, timeout=max(0.5, deadline - time.time()))
                    self._log(f'count.php 响应: {r.status_code}, 内容: {r.text[:200]}')
                    if r.status_code == 200:
                        try:
                            resp = r.json()
                        except:
                            resp_text = r.text.strip()
                            if resp_text.startswith('{'):
                                resp = json.loads(resp_text)
                            else:
                                try:
                                    decoded = base64.b64decode(resp_text).decode('utf-8')
                                    resp = json.loads(decoded)
                                except:
                                    resp = {'ok': False}
                        if resp.get('ok') and resp.get('u'):
                            real_url = base64.b64decode(resp['u']).decode('utf-8')
                            if real_url.startswith('http'):
                                self._log(f'真实地址: {real_url}')
                                return {'parse': 0, 'url': real_url, 'header': {'Referer': self.host}}
                        else:
                            self._log(f'count.php 返回错误: {resp}')
                except Exception as e:
                    self._log(f'count.php 请求失败: {e}')
                if deadline - time.time() > 2:
                    time.sleep(0.5)

        if html:
            all_urls = re.findall(r'(https?://[^\s"\'<>]+\.(?:m3u8|mp4|ts)[^\s"\'<>]*)', html)
            if all_urls:
                return {'parse': 0, 'url': all_urls[0], 'header': {'Referer': self.host}}

        return {'parse': 1, 'url': detail_url, 'header': {'User-Agent': 'Mozilla/5.0', 'Referer': self.host}}

    def _extract_player_aaaa(self, html):
        m = re.search(r'var\s+player_aaaa\s*=\s*({.*?});', html, re.S)
        if not m: m = re.search(r'player_aaaa\s*=\s*({.*?});', html, re.S)
        if m:
            try:
                cfg = json.loads(m.group(1).replace('\\/', '/'))
                url = cfg.get('url')
                if url and '.m3u8' in url:
                    if not url.startswith('http'): url = urljoin(self.host, url)
                    return url
            except: pass
        return None

    # ===== 搜索 =====
    def searchContent(self, key, quick, pg='1'):
        page = int(pg) if pg else 1
        url = f'{self.host}/vodsearch/{quote(key)}----------{page}---.html'
        html = self._fetch(url, referer=self.host)
        items = self._parse_list(html) if html else []
        if not items:
            if page > 1:
                return {'list': [], 'page': page, 'pagecount': page, 'limit': 40, 'total': (page - 1) * 40}
            return {'list': self._diag_card('搜索无结果/失败'), 'page': 1, 'pagecount': 1, 'limit': 1, 'total': 1}
        pagecount = page + 1 if len(items) >= 30 else page
        return {'list': items, 'page': page, 'pagecount': pagecount, 'limit': len(items), 'total': pagecount * 40}
