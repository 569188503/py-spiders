# -*- coding: utf-8 -*-

import json
import re
import sys
import time
import hashlib
import random
import urllib.parse
from base64 import b64decode, b64encode
from urllib.parse import parse_qs
import html as _html
try:
    import requests
except Exception:
    requests = None
try:
    from pyquery import PyQuery as pq
except Exception:
    pq = None
sys.path.append('..')
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def fetch(self, url, headers=None, timeout=5, **kw):
            import urllib.request
            if kw.get('params'):
                url = url + ('&' if '?' in url else '?') + urllib.parse.urlencode(kw['params'])
            req = urllib.request.Request(url, headers=headers or {})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
            class R:
                pass
            resp = R(); resp.status_code = 200; resp.text = body.decode('utf-8','ignore'); resp.content = body; resp.headers = {}
            resp.json = lambda: json.loads(resp.text)
            return resp
_MINOR_TERMS = ("萝莉","幼女","学生妹","校服","未成年","儿童","小学生","中学生","高中生","lolita","loli","underage")
def _blocked_minor(text):
    low = str(text or "").lower()
    return any(x in low for x in _MINOR_TERMS)
from concurrent.futures import ThreadPoolExecutor


class Spider(_BaseSpider):

    def __init__(self, *a, **kw):
        try:
            super().__init__(*a, **kw)
        except Exception:
            pass
        self.bili_wbi_keys = None
        self.bili_wbi_expire = 0
        self.bili_areas = []
        self.dyufdata = {}
        self._home_cache = (0, [])

    def init(self, extend=""):
        if not hasattr(self, "bili_wbi_keys"):
            self.__init__()
        return None

    def fetch(self, url, headers=None, timeout=5, **kw):
        # 统一超时，避免单平台拖死首页/分类
        try:
            return super().fetch(url, headers=headers, timeout=timeout, **kw)
        except TypeError:
            pass
        if requests is not None:
            return requests.get(url, headers=headers or {}, timeout=timeout,
                                params=kw.get('params'), cookies=kw.get('cookies'))
        return _BaseSpider.fetch(self, url, headers=headers, timeout=timeout, **kw)

    def getName(self):
        return "直播"

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def destroy(self):
        pass

    headers = [
        {
            # 特殊UA绕过B站风控 [^90^]
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 Edg/126.0.0.0"
        },
        {
            "User-Agent": "Dart/3.4 (dart:io)"
        }
    ]

    excepturl = 'https://www.baidu.com'

    hosts = {
        "huya": ["https://www.huya.com", "https://mp.huya.com"],
        "douyu": "https://www.douyu.com",
        "wangyi": "https://cc.163.com",
        "bili": ["https://api.live.bilibili.com", "https://api.bilibili.com"]
    }

    referers = {
        "huya": "https://live.cdn.huya.com",
        "douyu": "https://m.douyu.com",
        "bili": "https://live.bilibili.com"
    }

    playheaders = {
        "wangyi": {
            "User-Agent": "ExoPlayer",
            "Connection": "Keep-Alive",
            "Icy-MetaData": "1"
        },
        "bili": {
            'Accept': '*/*',
            'Icy-MetaData': '1',
            'referer': 'https://live.bilibili.com',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36'
        },
        'huya': {
            'User-Agent': 'ExoPlayer',
            'Connection': 'Keep-Alive',
            'Icy-MetaData': '1'
        },
        'douyu': {
            'User-Agent': 'libmpv',
            'Icy-MetaData': '1'
        }
    }

    # WBI签名相关常量 [^30^]
    MIXIN_KEY_ENC_TAB = [
        46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
        33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
        61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11,
        36, 20, 34, 44, 52
    ]

    def _get_bili_wbi_keys(self):
        """获取B站WBI密钥 [^30^]"""
        try:
            # 检查缓存
            if self.bili_wbi_keys and time.time() < self.bili_wbi_expire:
                return self.bili_wbi_keys
            
            # 从导航接口获取 - 使用特殊UA [^90^]
            resp = self.fetch(
                'https://api.bilibili.com/x/web-interface/nav',
                headers={
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
                    'Referer': 'https://www.bilibili.com/'
                }
            ).json()
            
            if not resp.get('data', {}).get('wbi_img'):
                return None
            
            img_url = resp['data']['wbi_img']['img_url']
            sub_url = resp['data']['wbi_img']['sub_url']
            
            # 提取文件名作为key
            img_key = img_url.rsplit('/', 1)[1].split('.')[0]
            sub_key = sub_url.rsplit('/', 1)[1].split('.')[0]
            
            self.bili_wbi_keys = (img_key, sub_key)
            self.bili_wbi_expire = time.time() + 86400  # 24小时过期
            
            return self.bili_wbi_keys
        except Exception as e:
            print(f"获取B站WBI密钥失败: {e}")
            return None

    def _get_mixin_key(self, orig: str):
        """生成mixin_key [^30^]"""
        return ''.join([orig[i] for i in self.MIXIN_KEY_ENC_TAB])[:32]

    def _enc_wbi(self, params: dict):
        """WBI签名 [^30^]"""
        keys = self._get_bili_wbi_keys()
        if not keys:
            return params
        
        img_key, sub_key = keys
        mixin_key = self._get_mixin_key(img_key + sub_key)
        
        # 添加时间戳
        params['wts'] = round(time.time())
        
        # 排序参数
        params = dict(sorted(params.items()))
        
        # 过滤特殊字符
        params = {
            k: ''.join(filter(lambda c: c not in "!'()*", str(v)))
            for k, v in params.items()
        }
        
        # 计算签名
        query = urllib.parse.urlencode(params)
        w_rid = hashlib.md5((query + mixin_key).encode()).hexdigest()
        
        params['w_rid'] = w_rid
        return params

    def process_bili(self):
        """获取B站分类列表 - 使用WBI签名 [^30^]"""
        try:
            # 尝试获取分类列表 - 使用特殊UA和WBI签名
            params = {'need_entrance': 1, 'parent_id': 0}
            signed_params = self._enc_wbi(params)
            
            data = self.fetch(
                f'{self.hosts["bili"][0]}/room/v1/Area/getList',
                params=signed_params,
                headers=self.headers[0]
            ).json()
            
            if data.get('code') == 0 and data.get('data'):
                # 保存分类数据供后续使用
                self.bili_areas = data['data']
                return ('bili', [{'key': 'cate', 'name': '分类',
                                  'value': [{'n': i['name'], 'v': str(i['id'])}
                                            for i in data['data']]}])
            return 'bili', None
        except Exception as e:
            print(f"bili处理错误: {e}")
            # 使用默认分类
            return 'bili', [{'key': 'cate', 'name': '分类',
                            'value': [{'n': '网游', 'v': '2'}, {'n': '手游', 'v': '3'},
                                      {'n': '单机', 'v': '6'}, {'n': '娱乐', 'v': '1'},
                                      {'n': '电台', 'v': '5'}, {'n': '虚拟主播', 'v': '9'},
                                      {'n': '生活', 'v': '10'}, {'n': '知识', 'v': '11'},
                                      {'n': '赛事', 'v': '13'}]}]

    def process_douyu(self):
        try:
            self.dyufdata = self.fetch(
                f'{self.referers["douyu"]}/api/cate/list',
                headers=self.headers[1]
            ).json()
            return ('douyu', [{'key': 'cate', 'name': '分类',
                               'value': [{'n': i['cate1Name'], 'v': str(i['cate1Id'])}
                                         for i in self.dyufdata['data']['cate1Info']]}])
        except Exception as e:
            print(f"douyu错误: {e}")
            return 'douyu', None

    def _subcats(self):
        return {
            'huya': [('一起看','2135'),('英雄联盟','1'),('王者荣耀','2336'),('星秀','1663'),('交友','4079'),('体育','2356'),('二次元','2633'),('户外','2165'),('三角洲行动','9449'),('和平精英','3203'),('我的世界','1732'),('主机游戏','1964'),('音乐','3793'),('原创','6861'),('地下城与勇士','2'),('穿越火线','4'),('QQ飞车','9'),('炉石传说','393'),('第五人格','3115')],
            'douyu': [('一起看','c2_208'),('网游竞技','c1_1'),('单机热游','c1_15'),('手游休闲','c1_9'),('娱乐天地','c1_2'),('颜值','c1_8'),('科技文化','c1_11'),('语音互动','c1_20'),('语音直播','c1_18'),('正能量','c1_13'),('赛车竞技','c1_22')],
            'bili': [('网游','c1_2'),('手游','c1_3'),('单机','c1_6'),('娱乐','c1_1'),('电台','c1_5'),('虚拟主播','c1_9'),('生活','c1_10'),('知识','c1_11'),('赛事','c1_13')],
            'wangyi': [('风华正茂','9079'),('蛋仔派对','9141'),('梦幻西游电脑版','3'),('梦幻西游手游','25'),('逆水寒手游','9148'),('倩女幽魂手游','30'),('逆水寒','9051'),('炉石传说','1005'),('第五人格','9045'),('守望先锋','1007'),('大话西游手游','28'),('永劫无间','9133')],
        }

    def homeContent(self, filter=False):
        classes = [
            {'type_name': '虎牙', 'type_id': 'huya'},
            {'type_name': '斗鱼', 'type_id': 'douyu'},
            {'type_name': 'B站', 'type_id': 'bili'},
            {'type_name': '网易CC', 'type_id': 'wangyi'},
        ]
        filters = {
            'huya': [{'key': 'cate', 'name': '小分类', 'value': [
                {'n': '全部', 'v': ''}, {'n': '一起看', 'v': '2135'}, {'n': '英雄联盟', 'v': '1'},
                {'n': '王者荣耀', 'v': '2336'}, {'n': '星秀', 'v': '1663'}, {'n': '交友', 'v': '4079'},
                {'n': '体育', 'v': '2356'}, {'n': '二次元', 'v': '2633'}, {'n': '户外', 'v': '2165'},
                {'n': '三角洲行动', 'v': '9449'}, {'n': '和平精英', 'v': '3203'}, {'n': '我的世界', 'v': '1732'},
                {'n': '主机游戏', 'v': '1964'}, {'n': '音乐', 'v': '3793'}, {'n': '原创', 'v': '6861'},
                {'n': '地下城与勇士', 'v': '2'}, {'n': '穿越火线', 'v': '4'}, {'n': 'QQ飞车', 'v': '9'},
                {'n': '炉石传说', 'v': '393'}, {'n': '第五人格', 'v': '3115'}]}],
            'douyu': [{'key': 'cate', 'name': '小分类', 'value': [
                {'n': '全部', 'v': ''}, {'n': '一起看', 'v': 'c2_208'}, {'n': '网游竞技', 'v': 'c1_1'},
                {'n': '单机热游', 'v': 'c1_15'}, {'n': '手游休闲', 'v': 'c1_9'}, {'n': '娱乐天地', 'v': 'c1_2'},
                {'n': '颜值', 'v': 'c1_8'}, {'n': '科技文化', 'v': 'c1_11'}, {'n': '语音互动', 'v': 'c1_20'},
                {'n': '语音直播', 'v': 'c1_18'}, {'n': '正能量', 'v': 'c1_13'}, {'n': '赛车竞技', 'v': 'c1_22'}]}],
            'bili': [{'key': 'cate', 'name': '小分类', 'value': [
                {'n': '全部', 'v': ''}, {'n': '网游', 'v': 'c1_2'}, {'n': '手游', 'v': 'c1_3'},
                {'n': '单机', 'v': 'c1_6'}, {'n': '娱乐', 'v': 'c1_1'}, {'n': '电台', 'v': 'c1_5'},
                {'n': '虚拟主播', 'v': 'c1_9'}, {'n': '生活', 'v': 'c1_10'}, {'n': '知识', 'v': 'c1_11'},
                {'n': '赛事', 'v': 'c1_13'}]}],
            'wangyi': [{'key': 'cate', 'name': '小分类', 'value': [
                {'n': '全部', 'v': ''}, {'n': '风华正茂', 'v': '9079'}, {'n': '蛋仔派对', 'v': '9141'},
                {'n': '梦幻西游电脑版', 'v': '3'}, {'n': '梦幻西游手游', 'v': '25'}, {'n': '逆水寒手游', 'v': '9148'},
                {'n': '倩女幽魂手游', 'v': '30'}, {'n': '逆水寒', 'v': '9051'}, {'n': '炉石传说', 'v': '1005'},
                {'n': '第五人格', 'v': '9045'}, {'n': '守望先锋', 'v': '1007'}, {'n': '大话西游手游', 'v': '28'},
                {'n': '永劫无间', 'v': '9133'}]}],
        }
        return {'class': classes, 'filters': filters,
                'list': self.homeVideoContent().get('list', [])}

    def homeVideoContent(self):
        now = time.time()
        if self._home_cache[1] and now - self._home_cache[0] < 60:
            return {'list': list(self._home_cache[1])}
        cards = []
        for tid in ('huya', 'douyu', 'bili', 'wangyi'):
            try:
                r = self.categoryContent(tid, '1', False, {})
                cards = [c for c in r.get('list', []) if c.get('vod_id') != 'diag'][:30]
            except Exception:
                cards = []
            if cards:
                break
        if cards:
            self._home_cache = (now, list(cards))
            return {'list': cards}
        return {'list': [{'vod_id': 'diag', 'vod_name': '聚合直播诊断', 'vod_pic': '',
                          'vod_remarks': '直播列表拉取失败，检查网络或稍后刷新'}]}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        if not hasattr(self, 'bili_wbi_keys'):
            self.__init__()
        extend = extend if isinstance(extend, dict) else {}
        if '_sub@@' in str(tid):
            _plat, _cate = str(tid).split('_sub@@', 1)
            tid, extend = _plat, {'cate': _cate}
        try:
            pg_num = int(pg)
        except Exception:
            pg_num = 1
        pg = str(max(1, pg_num))
        vdata = []
        pagecount = 9999
        try:
            if tid == 'wangyi':
                vdata, pagecount = self.wyccContent(tid, pg, filter, extend, vdata)
            elif 'bili' in str(tid):
                vdata, pagecount = self.biliContent(tid, pg, filter, extend, vdata)
            elif 'huya' in str(tid):
                vdata, pagecount = self.huyaContent(tid, pg, filter, extend, vdata)
            elif 'douyu' in str(tid):
                vdata, pagecount = self.douyuContent(tid, pg, filter, extend, vdata)
        except Exception:
            vdata, pagecount = [], pg_num
        if pg_num == 1 and str(tid) in ('huya','douyu','bili','wangyi') and not extend.get('cate'):
            folders = [self.buildvod(vod_id=f"{tid}_sub@@{v}", vod_name='📂 ' + n,
                                     vod_pic='', vod_remarks='小分类', vod_tag=1,
                                     style={"type": "oval", "ratio": 1})
                       for n, v in self._subcats()[str(tid)]]
            vdata = folders + list(vdata or [])
        seen = set(); clean = []
        for c in vdata or []:
            vid = str(c.get('vod_id') or '')
            if not vid or vid in seen or _blocked_minor(c.get('vod_name')):
                continue
            seen.add(vid)
            if c.get('vod_name'):
                c['vod_name'] = _html.unescape(str(c['vod_name'])).replace('$', ' ').replace('#', ' ')
            if c.get('vod_pic'):
                c['vod_pic'] = _html.unescape(str(c['vod_pic']))
            clean.append(c)
        if not clean:
            if pg_num == 1:
                clean = [{'vod_id': 'diag', 'vod_name': '聚合直播诊断', 'vod_pic': '',
                          'vod_remarks': '该平台列表为空，检查网络或换平台'}]
            pagecount = pg_num
        return {'list': clean, 'page': pg_num, 'pagecount': pagecount,
                'limit': len(clean), 'total': len(clean)}

    def wyccContent(self, tid, pg, filter, extend, vdata):
        cate = str(extend.get('cate') or '')
        if cate:
            if int(pg) > 1:
                return vdata, int(pg)
            params = {'format': 'json', 'start': 0, 'size': '100'}
        else:
            params = {'format': 'json', 'start': (int(pg) - 1) * 20, 'size': '20'}
        response = self.fetch(f'{self.hosts["wangyi"]}/api/category/live/', params=params, headers=self.headers[0]).json()
        for i in response['lives']:
            if cate and str(i.get('gametype')) != cate:
                continue
            if i.get('cuteid'):
                bvdata = self.buildvod(
                    vod_id=f"wangyi@@{i['cuteid']}",
                    vod_name=i.get('title'),
                    vod_pic=i.get('cover'),
                    vod_remarks=i.get('nickname'),
                    style={"type": "rect", "ratio": 1.33}
                )
                vdata.append(bvdata)
        return vdata, (1 if cate else 9999)

    def biliContent(self, tid, pg, filter, extend, vdata):
        """B站分类内容 - 使用WBI签名绕过风控 [^30^][^90^]"""
        try:
            # 分类列表 - 显示子分类
            if extend.get('cate') and pg == '1' and 'click' not in tid:
                cate = str(extend['cate']).replace('c1_', '')
                if not getattr(self, 'bili_areas', None):
                    try:
                        self.process_bili()
                    except Exception:
                        pass
                if hasattr(self, 'bili_areas'):
                    for area in self.bili_areas:
                        if str(area['id']) == cate:
                            for sub_area in area.get('list', []):
                                v = self.buildvod(
                                    vod_id=f"click_bili@@{cate}@@{sub_area['id']}",
                                    vod_name=sub_area.get('name'),
                                    vod_pic=sub_area.get('pic'),
                                    vod_tag=1,
                                    style={"type": "oval", "ratio": 1}
                                )
                                vdata.append(v)
                            return vdata, 1
                # 如果没有找到子分类，直接返回空，让用户进入房间列表
                return vdata, 1
            
            # 房间列表 - 使用getList接口并添加WBI签名 [^30^]
            if 'click' in tid:
                # 子分类房间
                ids = tid.split('_')[1].split('@@')
                tid = ids[0]
                parent_area_id = ids[1]
                area_id = ids[2]
            else:
                # 默认使用分类ID作为parent_area_id，area_id为0表示该分类下所有
                parent_area_id = str(extend.get('cate') or '2').replace('c1_', '')
                area_id = 0
            
            # 现行可用接口 room/v1/area/getRoomList（second/getList 现返 -352）
            api_url = f'{self.hosts["bili"][0]}/room/v1/area/getRoomList'
            params = {
                'parent_area_id': parent_area_id or 0,
                'area_id': area_id,
                'page': pg,
                'page_size': 30,
            }
            data = self.fetch(api_url, params=params, headers=self.headers[0]).json()
            if isinstance(data.get('data'), list):
                data = {'code': data.get('code'), 'data': {'list': data['data'], 'has_more': 1}}
            if data.get('code') == 0:
                room_list = data.get('data', {}).get('list', [])
                for room in room_list:
                    if room.get('roomid'):
                        # 处理在线人数显示
                        online = room.get('online', 0)
                        if online > 10000:
                            online_str = f"{online / 10000:.1f}万"
                        else:
                            online_str = str(online)
                        
                        v = self.buildvod(
                            f"bili@@{room['roomid']}",
                            room.get('title', '未知标题'),
                            room.get('cover') or room.get('user_cover') or room.get('system_cover'),
                            f"{online_str}人",
                            0,
                            room.get('uname', ''),
                            style={"type": "rect", "ratio": 1.33}
                        )
                        vdata.append(v)
                
                # 检查是否有更多数据
                has_more = data.get('data', {}).get('has_more', 0)
                if not has_more:
                    pagecount = int(pg)
                else:
                    pagecount = 9999
            else:
                print(f"B站API返回错误: {data.get('message', '未知错误')} (code: {data.get('code')})")
                pagecount = 1
            
            return vdata, pagecount
            
        except Exception as e:
            print(f"B站内容获取错误: {e}")
            return vdata, 1

    def huyaContent(self, tid, pg, filter, extend, vdata):
        gid = ''
        if 'click' in str(tid):
            gid = str(tid).split('@@')[-1]
        elif extend.get('cate'):
            gid = str(extend['cate'])
        game = f'&gameId={gid}' if gid else ''
        data = self.fetch(f'{self.hosts["huya"][0]}/cache.php?m=LiveList&do=getLiveListByPage&tagAll=0{game}&page={pg}',
                          headers=self.headers[1]).json()
        for i in data['data']['datas']:
            if i.get('profileRoom'):
                v = self.buildvod(
                    f"huya@@{i['profileRoom']}",
                    i.get('introduction'),
                    i.get('screenshot'),
                    str(int(i.get('totalCount', '1')) / 10000) + '万',
                    0,
                    i.get('nick'),
                    style={"type": "rect", "ratio": 1.33}
                )
                vdata.append(v)
        return vdata, 9999

    def douyuContent(self, tid, pg, filter, extend, vdata):
        cate = str(extend.get('cate') or '')
        if cate.startswith('c1_') and pg == '1' and 'click' not in str(tid):
            if not getattr(self, 'dyufdata', None):
                self.process_douyu()
            subs = [i for i in self.dyufdata['data']['cate2Info']
                    if str(i['cate1Id']) == cate[3:] and not _blocked_minor(i.get('cate2Name'))]
            subs.sort(key=lambda x: -(x.get('count') or 0))
            for i in subs[:150]:
                vdata.append(self.buildvod(
                    vod_id=f"click_douyu@@{i['cate2Id']}",
                    vod_name=i.get('cate2Name'),
                    vod_pic=i.get('icon') or i.get('pic'),
                    vod_remarks=str(i.get('count') or '') + '个房间',
                    vod_tag=1,
                    style={"type": "oval", "ratio": 1}
                ))
            return vdata, 1
        path = f'/japi/weblist/apinc/allpage/6/{pg}'
        if 'click' in str(tid):
            path = f"/gapi/rkc/directory/mixList/2_{str(tid).split('@@')[-1]}/{pg}"
        elif cate.startswith('c2_'):
            path = f'/gapi/rkc/directory/mixList/2_{cate[3:]}/{pg}'
        data = self.fetch(f'{self.hosts["douyu"]}{path}', headers=self.headers[1]).json()
        for i in data['data']['rl']:
            vdata.append(self.buildvod(
                vod_id=f"douyu@@{i['rid']}",
                vod_name=i.get('rn'),
                vod_pic=i.get('rs16'),
                vod_year=str(int(i.get('ol', 1)) / 10000) + '万',
                vod_remarks=(i.get('nn') or '') + (' · ' + i['c2name'] if i.get('c2name') else ''),
                style={"type": "rect", "ratio": 1.33}
            ))
        return vdata, 9999

    def detailContent(self, ids):
        if not hasattr(self, 'bili_wbi_keys'):
            self.__init__()
        try:
            raw = ids[0] if isinstance(ids, (list, tuple)) else ids
            parts = str(raw).split('@@')
            if parts[0] == 'wangyi':
                vod = self.wyccDetail(parts)
            elif parts[0] == 'bili':
                vod = self.biliDetail(parts)
            elif parts[0] == 'huya':
                vod = self.huyaDetail(parts)
            elif parts[0] == 'douyu':
                vod = self.douyuDetail(parts)
            else:
                vod = self.handle_exception(Exception('未知平台'))
        except Exception as e:
            vod = self.handle_exception(e)
        vod = self._normalize_detail(vod, parts[0] if 'parts' in locals() else '')
        return {'list': [vod]}

    def _normalize_detail(self, vod, platform):
        if not isinstance(vod, dict):
            vod = {}
        vod.setdefault('vod_name', '聚合直播')
        vod['vod_name'] = _html.unescape(str(vod['vod_name'])).replace('$', ' ').replace('#', ' ')
        froms = str(vod.get('vod_play_from') or '聚合直播专线').split('$$$')
        urls = str(vod.get('vod_play_url') or '').split('$$$')
        new_froms, new_urls = [], []
        for li, line in enumerate(urls):
            eps = []
            for ep in line.split('#'):
                if '$' not in ep:
                    continue
                name, value = ep.split('$', 1)
                # 虎牙/网易: 平台@@base64([清晰度,url,...]) 展开成清晰度选集
                m = re.match(r'^(huya|wangyi)@@([A-Za-z0-9+/=]+)$', value)
                if m:
                    try:
                        pairs = json.loads(self.d64(m.group(2)))
                    except Exception:
                        pairs = []
                    if isinstance(pairs, list) and len(pairs) >= 2:
                        for i in range(0, len(pairs) - 1, 2):
                            q, u = str(pairs[i]), _html.unescape(str(pairs[i + 1]))
                            if u.startswith('http'):
                                eps.append('%s$%s@@%s' % (q.replace('$', ' ').replace('#', ' '),
                                                          m.group(1), self.e64(u)))
                        continue
                # 斗鱼: 平台@@base64(清晰度列表)@@base64(会话) 展开
                m = re.match(r'^douyu@@([A-Za-z0-9+/=]+)@@([A-Za-z0-9+/=]+)$', value)
                if m:
                    try:
                        pairs = json.loads(self.d64(m.group(1)))
                    except Exception:
                        pairs = []
                    if isinstance(pairs, list) and len(pairs) >= 2:
                        for i in range(0, len(pairs) - 1, 2):
                            q = str(pairs[i]).replace('$', ' ').replace('#', ' ')
                            single = self.e64(json.dumps([pairs[i], pairs[i + 1]]))
                            eps.append('%s$douyu@@%s@@%s' % (q, single, m.group(2)))
                        continue
                # B站等已是清晰度选集；集名若是标题则改第1集
                if platform == 'bili' or name not in (vod['vod_name'],):
                    eps.append('%s$%s' % (name.replace('$', ' ').replace('#', ' '), _html.unescape(value)))
                else:
                    eps.append('第1集$%s' % _html.unescape(value))
            if eps:
                new_froms.append(froms[li] if li < len(froms) else '线路%d' % (li + 1))
                new_urls.append('#'.join(eps))
        if not new_urls:
            new_froms, new_urls = ['诊断'], ['第1集$diag']
        vod['vod_play_from'] = '$$$'.join(new_froms)
        vod['vod_play_url'] = '$$$'.join(new_urls)
        return vod

    def wyccDetail(self, ids):
        try:
            cuteid = str(ids[1])
            found = None
            for start in (0, 100, 200):
                data = self.fetch(f'{self.hosts[ids[0]]}/api/category/live/',
                                  params={'format': 'json', 'start': start, 'size': '100'},
                                  headers=self.headers[0]).json()
                for item in data.get('lives', []):
                    if str(item.get('cuteid')) == cuteid:
                        found = item
                        break
                if found:
                    break
            if not found:
                return self.handle_exception(Exception('房间不在热门列表或已下播'))
            vod = self.buildvod(vod_name=found.get('title') or '网易CC直播',
                                vod_pic=found.get('cover') or '',
                                vod_remarks=found.get('nickname') or '',
                                vod_director=found.get('nickname') or '')
            m3u8 = _html.unescape(str(found.get('m3u8') or ''))
            if not m3u8.startswith('http'):
                return self.handle_exception(Exception('无播放地址'))
            vod['vod_play_from'] = '网易CC专线'
            vod['vod_play_url'] = '第1集$wangyi@@' + self.e64(m3u8)
            return vod
        except Exception as e:
            return self.handle_exception(e)

    def biliDetail(self, ids):
        """
        B站直播详情 - 使用playUrl接口获取多清晰度
        """
        try:
            room_id = ids[1]
            
            # 获取房间信息
            info_res = self.fetch(
                f'{self.hosts["bili"][0]}/room/v1/Room/get_info?room_id={room_id}',
                headers=self.headers[0]
            ).json()
            
            if info_res.get('code') != 0:
                return self.handle_exception(Exception("获取房间信息失败"))
            
            room_info = info_res['data']
            title = room_info.get('title', 'B站直播')
            
            vod = self.buildvod(
                vod_name=title,
                type_name=f"{room_info.get('parent_area_name', '')}/{room_info.get('area_name', '')}",
                vod_director=room_info.get('uname', ''),
                vod_remarks=f"在线{room_info.get('online', 0)}人"
            )
            
            # 获取播放地址信息
            play_res = self.fetch(
                f'{self.hosts["bili"][0]}/room/v1/Room/playUrl?cid={room_id}&qn=10000&platform=web',
                headers={
                    **self.headers[0],
                    'Referer': 'https://live.bilibili.com/',
                    'Origin': 'https://live.bilibili.com'
                }
            ).json()
            
            if play_res.get('code') != 0:
                return self.handle_exception(Exception("获取播放地址失败"))
            
            play_data = play_res['data']
            accept_quality = play_data.get('accept_quality', ['10000', '400', '250', '150'])
            quality_desc = {item['qn']: item['desc'] for item in play_data.get('quality_description', [])}
            
            # 构建清晰度列表
            qualities = []
            for qn in sorted([int(q) for q in accept_quality], reverse=True):
                desc = quality_desc.get(qn, f'清晰度{qn}')
                qualities.append(f"{desc}$bili@@{room_id}@@{qn}")
            
            vod['vod_play_from'] = 'B站直播'
            vod['vod_play_url'] = '#'.join(qualities)
            return vod
            
        except Exception as e:
            print(f"B站详情错误: {e}")
            return self.handle_exception(e)

    def huyaDetail(self, ids):
        """
        虎牙播放详情 - 参考最新三合一.js重构
        支持多线路多清晰度选择
        核心算法：通过房间信息API获取uid、streamName和rateArray，为每个清晰度生成签名URL
        清晰度说明：
        - 蓝光8M/6M/4M/10M = 8000/6000/4000/10000 kbps = 1080P+
        - 蓝光 = 3000 kbps = 1080P
        - 超清 = 2000 kbps = 1080P (官方标准)
        - 高清 = 1200 kbps = 720P
        - 标清/流畅 = 500-800 kbps = 480P/540P
        """
        try:
            room_id = ids[1]
            
            # 1. 获取房间信息
            api_url = f'{self.hosts[ids[0]][1]}/cache.php?m=Live&do=profileRoom&roomid={room_id}'
            res = self.fetch(api_url, headers=self.headers[0])
            
            if res.status_code != 200:
                return self.handle_exception(Exception(f"API请求失败: {res.status_code}"))
            
            data = res.json()
            if not data or not data.get('data'):
                return self.handle_exception(Exception("房间数据为空"))
            
            room_data = data['data']
            
            # 2. 提取关键信息
            uid = room_data.get('profileInfo', {}).get('uid')
            stream_info = room_data.get('stream', {})
            live_data = room_data.get('liveData', {})
            
            if not uid:
                return self.handle_exception(Exception("缺少uid"))
            
            # 3. 获取streamName和码率信息
            base_stream_list = stream_info.get('baseSteamInfoList', [])
            if not base_stream_list:
                return self.handle_exception(Exception("无直播流信息"))
            
            # 获取第一个CDN的streamName作为基准
            base_stream = base_stream_list[0]
            stream_name = base_stream.get('sStreamName')
            if not stream_name:
                return self.handle_exception(Exception("无法获取streamName"))
            
            # 4. 构建VOD对象
            vod = self.buildvod(
                vod_name=live_data.get('introduction', '虎牙直播'),
                type_name=live_data.get('gameFullName', ''),
                vod_director=live_data.get('nick', ''),
                vod_remarks=live_data.get('contentIntro', ''),
            )
            
            # 5. 获取所有CDN线路
            cdn_list = []
            for stream in base_stream_list:
                cdn_type = stream.get('sCdnType', 'AL')
                flv_url = stream.get('sFlvUrl', '')
                hls_url = stream.get('sHlsUrl', '')
                stream_name_cdn = stream.get('sStreamName', stream_name)
                
                if flv_url:
                    cdn_list.append({
                        'cdn': cdn_type,
                        'flv_base': flv_url,
                        'hls_base': hls_url,
                        'stream_name': stream_name_cdn,
                        'priority': stream.get('iWebPriorityRate', 0)
                    })
            
            # 按优先级排序
            cdn_list.sort(key=lambda x: x['priority'], reverse=True)
            
            # 6. 获取清晰度列表 (rateArray)
            rate_array = stream_info.get('rateArray', [])
            
            # 如果没有rateArray，尝试从vMultiStreamInfo获取
            if not rate_array and 'vMultiStreamInfo' in room_data:
                rate_array = room_data['vMultiStreamInfo']
            
            # 如果仍然没有，使用默认清晰度（按虎牙官方标准）
            if not rate_array:
                rate_array = [
                    {'sDisplayName': '蓝光4M', 'iBitRate': 4000},
                    {'sDisplayName': '蓝光', 'iBitRate': 3000},
                    {'sDisplayName': '超清', 'iBitRate': 2000},  # 2000kbps = 1080P
                    {'sDisplayName': '高清', 'iBitRate': 1200},   # 1200kbps = 720P
                    {'sDisplayName': '流畅', 'iBitRate': 500}
                ]
            
            # 过滤和排序清晰度
            # 虎牙的rateArray中，iBitRate就是码率值，sDisplayName是显示名称
            # 需要确保：超清=2000kbps(1080P)，高清=1200kbps(720P)
            filtered_rates = []
            seen_bitrates = set()
            
            for rate in rate_array:
                bit_rate = rate.get('iBitRate', 0)
                name = rate.get('sDisplayName', '')
                
                # 跳过重复的码率
                if bit_rate in seen_bitrates:
                    continue
                
                # 修正清晰度名称，确保符合虎牙标准
                # 2000kbps应该是超清(1080P)，不是高清
                if bit_rate == 2000 and ('高清' in name or '720' in name):
                    name = '超清'  # 强制修正为超清
                elif bit_rate == 1200 and ('标清' in name or '480' in name):
                    name = '高清'  # 1200kbps对应高清
                elif bit_rate == 2000 and name == '原画':
                    name = '超清'  # 修正原画为超清
                
                seen_bitrates.add(bit_rate)
                filtered_rates.append({
                    'sDisplayName': name,
                    'iBitRate': bit_rate
                })
            
            # 按码率从高到低排序
            sorted_rates = sorted(filtered_rates, key=lambda x: x['iBitRate'], reverse=True)
            
            # 7. 为每个CDN生成各清晰度的播放URL
            play_lines = []
            line_names = []
            
            for cdn_idx, cdn in enumerate(cdn_list[:3]):  # 最多取3个CDN
                cdn_name = cdn['cdn']
                line_names.append(f"线路{cdn_idx + 1}({cdn_name})")
                
                qualities = []
                for rate in sorted_rates:
                    quality_name = rate['sDisplayName']
                    bit_rate = rate['iBitRate']
                    
                    # 生成该清晰度的URL
                    quality_url = self._generate_huya_play_url(
                        cdn, uid, stream_name, bit_rate
                    )
                    
                    qualities.extend([quality_name, quality_url])
                
                # 编码该线路的所有清晰度
                encoded_qualities = self.e64(json.dumps(qualities))
                play_lines.append(f"{live_data.get('introduction', '直播')}${ids[0]}@@{encoded_qualities}")
            
            # 8. 构建播放数据
            vod['vod_play_from'] = "$$$".join(line_names)
            vod['vod_play_url'] = "$$$".join(play_lines)
            
            return vod
            
        except Exception as e:
            return self.handle_exception(e)
    
    def _generate_huya_play_url(self, cdn, uid, stream_name, bit_rate):
        """
        生成虎牙播放URL，参考最新三合一.js算法
        关键：ratio参数必须正确设置为iBitRate值（如2000、4000等）
        """
        # 基础URL构建
        flv_base = cdn['flv_base']
        stream = cdn['stream_name']
        
        # 生成时间戳和签名参数
        timestamp = int(time.time())
        seqid = f"{uid}{timestamp}"
        ss = hashlib.md5(f"{seqid}|huya_adr|102".encode()).hexdigest()
        ws_time = hex(timestamp + 21600)[2:]  # 16进制，有效期6小时
        
        # 计算wsSecret
        ws_secret = hashlib.md5(
            f"DWq8BcJ3h6DJt6TY_{uid}_{stream_name}_{ss}_{ws_time}".encode()
        ).hexdigest()
        
        # 构建基础URL
        base_url = f"{flv_base}/{stream}.flv"
        
        # 关键修复：ratio参数直接使用iBitRate值
        # 超清=2000，高清=1200，蓝光=3000/4000/6000/8000
        if bit_rate > 0:
            ratio_param = f"ratio={bit_rate}"
        else:
            # 原画/0码率时，使用默认2000或从URL推断
            ratio_param = "ratio=2000"
        
        # 构建完整URL
        play_url = (
            f"{base_url}?{ratio_param}&wsSecret={ws_secret}&wsTime={ws_time}"
            f"&ctype=huya_adr&seqid={seqid}&uid={uid}"
            f"&fs=bgct&ver=1&t=102"
        )
        
        return play_url

    def douyuDetail(self, ids):
        """
        斗鱼播放详情 - 参考最新三合一.js重构
        核心算法：设备ID生成 -> 获取加密密钥 -> 计算签名 -> 获取播放地址
        修复：切换分辨率只能播放1秒的问题
        方案：存储房间号和码率信息，在playerContent中实时获取对应码率的URL
        """
        try:
            channel = ids[1]
            headers = self.gethr(0, zr=f'{self.hosts[ids[0]]}/{channel}')
            
            # 1. 初始化会话和设备ID (参考JS中的initialize和setupDeviceId)
            session = {}
            
            device_id = self._generate_random_hex(32)
            session['dy_did'] = device_id
            session['mantine-color-scheme-value'] = 'light'
            
            # 2. 获取房间基本信息
            betard_res = self.fetch(f'{self.hosts[ids[0]]}/betard/{channel}', headers=headers).json()
            if not betard_res or not betard_res.get('room'):
                return self.handle_exception(Exception("获取房间信息失败"))
            
            room_info = betard_res['room']
            vname = room_info.get('room_name', '斗鱼直播')
            
            vod = self.buildvod(
                vod_name=vname,
                vod_remarks=room_info.get('second_lvl_name', ''),
                vod_director=room_info.get('nickname', ''),
            )
            
            # 3. 获取安全密钥 (参考JS中的getSecurityKey)
            sec_url = f"{self.hosts[ids[0]]}/wgapi/livenc/liveweb/websec/getEncryption?did={device_id}"
            sec_res = self.fetch(sec_url, headers=headers).json()
            
            if not sec_res or sec_res.get('error') != 0:
                return self.handle_exception(Exception("获取加密密钥失败"))
            
            security_data = sec_res['data']
            secret_key = security_data.get('key')
            random_str = security_data.get('rand_str')
            enc_time = security_data.get('enc_time', 1)
            enc_data = security_data.get('enc_data')
            
            # 4. 计算签名 (参考JS中的computeSignature)
            current_time = int(time.time())
            
            # 迭代计算MD5
            current = random_str
            for _ in range(enc_time):
                current = hashlib.md5(f"{current}{secret_key}".encode()).hexdigest()
            
            signature = hashlib.md5(f"{current}{secret_key}{channel}{current_time}".encode()).hexdigest()
            
            # 5. 请求播放地址 (参考JS中的requestStreamData)
            play_payload = {
                'enc_data': enc_data,
                'tt': str(current_time),
                'did': device_id,
                'auth': signature,
                'cdn': '',
                'rate': '',
                'hevc': '0',
                'fa': '0',
                'ive': '0'
            }
            
            play_api = f"{self.hosts[ids[0]]}/lapi/live/getH5PlayV1/{channel}"
            
            # 构建请求头带Cookie
            play_headers = headers.copy()
            cookie_str = '; '.join([f"{k}={v}" for k, v in session.items()])
            play_headers['Cookie'] = cookie_str
            play_headers['Content-Type'] = 'application/x-www-form-urlencoded'
            
            play_res = requests.post(play_api, data=play_payload, headers=play_headers, timeout=6).json()
            
            if not play_res or play_res.get('error') != 0:
                # 尝试旧版API
                play_res = self._try_legacy_douyu_api(channel, device_id, signature, current_time, play_headers)
                if not play_res:
                    return self.handle_exception(Exception("获取播放地址失败"))
            
            stream_info = play_res.get('data', {})
            
            # 6. 检查并更新设备ID (参考JS中的checkAndUpdateDeviceId)
            rtmp_live = stream_info.get('rtmp_live', '')
            if rtmp_live:
                did_match = re.search(r'did=([a-f0-9]{32})', rtmp_live)
                if did_match and did_match.group(1) != device_id:
                    device_id = did_match.group(1)
                    session['dy_did'] = device_id
                    # 重新请求
                    play_payload['did'] = device_id
                    play_res = requests.post(play_api, data=play_payload, headers=play_headers, timeout=6).json()
                    if play_res and play_res.get('error') == 0:
                        stream_info = play_res.get('data', {})
            
            # 7. 提取播放URL和多码率信息
            stream_url = None
            if stream_info.get('rtmp_url') and stream_info.get('rtmp_live'):
                stream_url = f"{stream_info['rtmp_url']}/{stream_info['rtmp_live']}"
            elif stream_info.get('hls_url'):
                stream_url = stream_info['hls_url']
            
            if not stream_url:
                return self.handle_exception(Exception("无法获取播放地址"))
            
            # 8. 构建多码率选项
            multirates = stream_info.get('multirates', [])
            
            # 关键修复：存储房间号和码率信息，而不是直接存储URL
            # 这样在切换清晰度时可以重新获取对应码率的签名URL
            qualities = []
            
            if multirates:
                # 按码率排序
                sorted_rates = sorted(multirates, key=lambda x: x.get('bit', 0), reverse=True)
                for rate in sorted_rates:
                    bit_rate = rate.get('rate', -1)
                    name = rate.get('name', f"{bit_rate}P")
                    
                    # 存储格式：码率值，用于playerContent中重新获取URL
                    # 使用特殊标记#来区分这是码率值而不是URL
                    qualities.extend([name, f"#{bit_rate}"])
            else:
                # 只有原画
                qualities = ['原画', '#-1']
            
            # 同时存储房间号和设备信息，用于重新获取URL
            # 格式：房间号|设备ID|签名信息（base64编码）
            session_info = {
                'channel': channel,
                'device_id': device_id,
                'secret_key': secret_key,
                'random_str': random_str,
                'enc_time': enc_time,
                'enc_data': enc_data
            }
            encoded_session = self.e64(json.dumps(session_info))
            
            # 9. 构建播放数据
            # vod_play_url格式：房间名$平台@@base64(清晰度列表)@@base64(会话信息)
            encoded_qualities = self.e64(json.dumps(qualities))
            vod['vod_play_from'] = '斗鱼直播'
            vod['vod_play_url'] = f"{vname}${ids[0]}@@{encoded_qualities}@@{encoded_session}"
            
            return vod
            
        except Exception as e:
            return self.handle_exception(e)
    
    def _generate_random_hex(self, length):
        """生成随机十六进制字符串"""
        hex_chars = '0123456789abcdef'
        return ''.join(random.choice(hex_chars) for _ in range(length))

    def _try_legacy_douyu_api(self, channel, device_id, signature, timestamp, headers):
        """尝试使用旧版API获取播放地址"""
        try:
            legacy_payload = {
                'did': device_id,
                'tt': str(timestamp),
                'sign': signature,
                'cdn': '',
                'rate': '-1',
                'ver': 'Douyu_223061205',
                'iar': '1',
                'ive': '1',
                'hevc': '0',
                'fa': '0'
            }
            legacy_api = f"https://www.douyu.com/lapi/live/getH5Play/{channel}"
            res = requests.post(legacy_api, data=legacy_payload, headers=headers, timeout=6)
            return res.json() if res.status_code == 200 else None
        except:
            return None
    
    def _get_douyu_play_url(self, channel, device_id, secret_key, random_str, enc_time, enc_data, rate):
        """
        获取斗鱼指定码率的播放URL（带签名）
        用于切换清晰度时重新获取URL
        """
        try:
            current_time = int(time.time())
            
            # 重新计算签名
            current = random_str
            for _ in range(enc_time):
                current = hashlib.md5(f"{current}{secret_key}".encode()).hexdigest()
            
            signature = hashlib.md5(f"{current}{secret_key}{channel}{current_time}".encode()).hexdigest()
            
            # 构建请求
            play_payload = {
                'enc_data': enc_data,
                'tt': str(current_time),
                'did': device_id,
                'auth': signature,
                'cdn': '',
                'rate': str(rate) if rate > 0 else '',
                'hevc': '0',
                'fa': '0',
                'ive': '0'
            }
            
            play_api = f"https://www.douyu.com/lapi/live/getH5PlayV1/{channel}"
            
            headers = {
                'User-Agent': self.headers[0]['User-Agent'],
                'Referer': f'https://www.douyu.com/{channel}',
                'Origin': 'https://www.douyu.com',
                'Cookie': f'dy_did={device_id}; mantine-color-scheme-value=light',
                'Content-Type': 'application/x-www-form-urlencoded'
            }
            
            play_res = requests.post(play_api, data=play_payload, headers=headers, timeout=6).json()
            
            if not play_res or play_res.get('error') != 0:
                # 尝试旧版API
                return self._get_douyu_play_url_legacy(channel, device_id, signature, current_time, rate)
            
            stream_info = play_res.get('data', {})
            
            # 检查设备ID是否匹配
            if stream_info.get('rtmp_live'):
                did_match = re.search(r'did=([a-f0-9]{32})', stream_info['rtmp_live'])
                if did_match and did_match.group(1) != device_id:
                    # 设备ID不匹配，使用新设备ID重新获取
                    return self._get_douyu_play_url(channel, did_match.group(1), secret_key, random_str, enc_time, enc_data, rate)
            
            if stream_info.get('rtmp_url') and stream_info.get('rtmp_live'):
                return f"{stream_info['rtmp_url']}/{stream_info['rtmp_live']}"
            elif stream_info.get('hls_url'):
                return stream_info['hls_url']
            
            return None
        except Exception as e:
            print(f"获取斗鱼播放URL失败: {e}")
            return None
    
    def _get_douyu_play_url_legacy(self, channel, device_id, signature, timestamp, rate):
        """使用旧版API获取斗鱼播放URL"""
        try:
            legacy_payload = {
                'did': device_id,
                'tt': str(timestamp),
                'sign': signature,
                'cdn': '',
                'rate': str(rate) if rate > 0 else '-1',
                'ver': 'Douyu_223061205',
                'iar': '1',
                'ive': '1',
                'hevc': '0',
                'fa': '0'
            }
            legacy_api = f"https://www.douyu.com/lapi/live/getH5Play/{channel}"
            
            headers = {
                'User-Agent': self.headers[0]['User-Agent'],
                'Referer': f'https://www.douyu.com/{channel}',
                'Cookie': f'dy_did={device_id}',
                'Content-Type': 'application/x-www-form-urlencoded'
            }
            
            res = requests.post(legacy_api, data=legacy_payload, headers=headers, timeout=6)
            if res.status_code == 200:
                data = res.json()
                if data.get('error') == 0:
                    stream_info = data.get('data', {})
                    if stream_info.get('rtmp_url') and stream_info.get('rtmp_live'):
                        return f"{stream_info['rtmp_url']}/{stream_info['rtmp_live']}"
            return None
        except:
            return None

    def searchContent(self, key, quick=False, pg="1"):
        keyword = str(key or '').strip()
        if not keyword or _blocked_minor(keyword):
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 0, 'total': 0}
        found = []
        for tid in ('huya', 'douyu', 'bili', 'wangyi'):
            try:
                r = self.categoryContent(tid, '1', False, {})
                for c in r.get('list', []):
                    if c.get('vod_id') == 'diag':
                        continue
                    hay = str(c.get('vod_name') or '') + str(c.get('vod_remarks') or '') + str(c.get('vod_director') or '')
                    if keyword.lower() in hay.lower():
                        found.append(c)
            except Exception:
                pass
            if len(found) >= 30:
                break
        if not found:
            found = [{'vod_id': 'diag', 'vod_name': '聚合直播诊断', 'vod_pic': '',
                      'vod_remarks': '热门列表里没搜到，换主播名试试'}]
        return {'list': found[:30], 'page': 1, 'pagecount': 1,
                'limit': len(found[:30]), 'total': len(found[:30])}

    def playerContent(self, flag, id, vipFlags=None):
        try:
            raw = _html.unescape(str(id or ''))
            if raw == 'diag' or not raw:
                return {'parse': 0, 'url': '', 'header': {}, 'msg': '暂无播放地址'}
            ids = raw.split('@@')
            p, url = 0, ''
            if ids[0] in ['wangyi', 'huya'] and len(ids) > 1:
                decoded = self.d64(ids[1])
                try:
                    parsed = json.loads(decoded)
                except Exception:
                    parsed = decoded
                if isinstance(parsed, list):
                    url = parsed[1] if len(parsed) > 1 else ''
                else:
                    url = parsed
            elif ids[0] == 'bili':
                p, url = self.biliplay(ids)
            elif ids[0] == 'douyu':
                p, url = self.douyuplay(ids)
            elif raw.startswith('http'):
                url = raw
            if isinstance(url, (list, tuple)):
                url = url[1] if len(url) > 1 else ''
            url = _html.unescape(str(url or ''))
            if not url.startswith('http'):
                return {'parse': 0, 'url': '', 'header': {}, 'msg': '未取到播放地址，房间可能已下播'}
            header = self.playheaders.get(ids[0], {}) if ids else {}
            return {'parse': 0, 'url': url, 'header': dict(header)}
        except Exception:
            return {'parse': 0, 'url': '', 'header': {}, 'msg': '播放解析失败，房间可能已下播'}

    def biliplay(self, ids):
        """
        B站播放解析 - 使用playUrl接口获取指定清晰度直播流
        ids: [平台, 房间号, 清晰度qn]
        支持多线路返回
        """
        try:
            room_id = ids[1]
            qn = ids[2] if len(ids) > 2 else '10000'
            
            # 使用playUrl接口获取直播流
            play_url = f'{self.hosts["bili"][0]}/room/v1/Room/playUrl?cid={room_id}&qn={qn}&platform=web'
            data = self.fetch(play_url, headers={
                **self.headers[0],
                'Referer': 'https://live.bilibili.com/',
                'Origin': 'https://live.bilibili.com'
            }).json()
            
            if data.get('code') != 0:
                return 1, self.excepturl
            
            play_data = data['data']
            durl_list = play_data.get('durl', [])
            
            if not durl_list:
                return 1, self.excepturl
            
            # 构建多线路结果 [线路1, URL1, 线路2, URL2, ...]
            urls = []
            for idx, item in enumerate(durl_list, 1):
                url = item.get('url')
                if url:
                    urls.extend([f'线路{idx}', url])
            
            # 如果只有一条线路，直接返回URL
            if len(urls) == 2:
                return 0, urls[1]  # 直接返回URL字符串
            
            return 0, urls
            
        except Exception as e:
            print(f"B站播放错误: {e}")
            return 1, self.excepturl

    def huyaplay(self, ids):
        """
        虎牙播放解析 - 返回所有清晰度选项供用户选择
        ids[1] 格式: base64编码的 [清晰度名称1, URL1, 清晰度名称2, URL2, ...]
        """
        try:
            # ids[1] 是编码后的播放地址列表 [名称1, URL1, 名称2, URL2, ...]
            decoded = json.loads(self.d64(ids[1]))
            # decoded 是一个列表，奇数索引是名称，偶数索引是URL
            return 0, decoded
        except Exception as e:
            print(f"虎牙播放解析错误: {e}")
            return 1, self.excepturl

    def douyuplay(self, ids):
        """
        斗鱼播放解析 - 实时获取对应码率的播放URL
        ids格式: [平台, base64(清晰度列表), base64(会话信息)]
        清晰度列表: [名称1, #码率1, 名称2, #码率2, ...]
        #表示这是码率值，需要重新获取URL
        """
        try:
            if len(ids) < 3:
                # 兼容旧格式
                decoded = json.loads(self.d64(ids[1]))
                return 0, decoded
            
            # 解析清晰度列表和会话信息
            qualities = json.loads(self.d64(ids[1]))
            session_info = json.loads(self.d64(ids[2]))
            
            channel = session_info['channel']
            device_id = session_info['device_id']
            secret_key = session_info['secret_key']
            random_str = session_info['random_str']
            enc_time = session_info['enc_time']
            enc_data = session_info['enc_data']
            
            # 为每个清晰度实时获取播放URL
            result = []
            for i in range(0, len(qualities), 2):
                name = qualities[i]
                rate_marker = qualities[i + 1]
                
                # 解析码率值（去掉#前缀）
                if rate_marker.startswith('#'):
                    rate = int(rate_marker[1:])
                else:
                    rate = -1
                
                # 实时获取对应码率的URL
                play_url = self._get_douyu_play_url(
                    channel, device_id, secret_key, random_str, 
                    enc_time, enc_data, rate
                )
                
                if play_url:
                    result.extend([name, play_url])
            
            if not result:
                return 1, self.excepturl
            
            return 0, result
        except Exception as e:
            print(f"斗鱼播放解析错误: {e}")
            return 1, self.excepturl

    def localProxy(self, param):
        pass

    def e64(self, text):
        try:
            text_bytes = text.encode('utf-8')
            encoded_bytes = b64encode(text_bytes)
            return encoded_bytes.decode('utf-8')
        except Exception as e:
            print(f"Base64编码错误: {str(e)}")
            return ""

    def d64(self, encoded_text):
        try:
            encoded_bytes = encoded_text.encode('utf-8')
            decoded_bytes = b64decode(encoded_bytes)
            return decoded_bytes.decode('utf-8')
        except Exception as e:
            print(f"Base64解码错误: {str(e)}")
            return ""

    def josn_to_params(self, params, skip_empty=False):
        query = []
        for k, v in params.items():
            if skip_empty and not v:
                continue
            query.append(f"{k}={v}")
        return "&".join(query)

    def params_to_json(self, query_string):
        parsed_data = parse_qs(query_string)
        result = {key: value[0] for key, value in parsed_data.items()}
        return result

    def buildvod(self, vod_id='', vod_name='', vod_pic='', vod_year='', vod_tag='', vod_remarks='', style='',
                 type_name='', vod_area='', vod_actor='', vod_director='',
                 vod_content='', vod_play_from='', vod_play_url=''):
        vod = {
            'vod_id': vod_id,
            'vod_name': vod_name,
            'vod_pic': vod_pic,
            'vod_year': vod_year,
            'vod_tag': 'folder' if vod_tag else '',
            'vod_remarks': vod_remarks,
            'style': style,
            'type_name': type_name,
            'vod_area': vod_area,
            'vod_actor': vod_actor,
            'vod_director': vod_director,
            'vod_content': vod_content,
            'vod_play_from': vod_play_from,
            'vod_play_url': vod_play_url
        }
        vod = {key: value for key, value in vod.items() if value}
        return vod

    def getpq(self, url, headers=None, cookies=None):
        data = self.fetch(url, headers=headers, cookies=cookies).text
        if pq is None:
            raise RuntimeError('pyquery unavailable')
        try:
            return pq(data)
        except Exception as e:
            print(f"解析页面错误: {str(e)}")
            return pq(data.encode('utf-8'))

    def gethr(self, index, rf='', zr=''):
        headers = self.headers[index]
        if zr:
            headers['referer'] = zr
        else:
            headers['referer'] = f"{self.referers[rf]}/"
        return headers

    def handle_exception(self, e):
        print(f"报错: {str(e)}")
        return {'vod_name': '聚合直播诊断', 'vod_remarks': '详情拉取失败，房间可能已下播', 'vod_play_from': '诊断', 'vod_play_url': '第1集$diag'}