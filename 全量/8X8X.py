# -*- coding: utf-8 -*-
# 8x8x官网: https://www.7xb38c.com/

import sys,re,json,base64,time
from concurrent.futures import ThreadPoolExecutor,as_completed
from urllib.parse import quote
sys.path.append('..')
try:
    from base.spider import Spider as _Base
except ImportError:
    class _Base:
        def fetch(self,url,headers=None,**kw):
            import requests as rq
            kw.pop('timeout',None);r=rq.get(url,headers=headers,timeout=15,**kw)
            r.encoding='utf-8';return r

try:
    import curl_cffi.requests as cr
    _HAS_CFFI=True
except ImportError:
    _HAS_CFFI=False
    import requests as cr

_H=[104,116,116,112,115,58,47,47,119,119,119,46,51,97,98,102,117,103,57,50,100,46,99,111,109]
H=bytes(_H).decode()
HOSTS=[H,"https://www.7xb38c.com"]  # 内置候选+官网域名并行竞速
BDS=["/krnfg","/cou345w"]  # 已知 body path,先直试免 init 联网发现
U="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
CATS={1:"大陆",2:"日韩",3:"欧美",4:"动漫",5:"三级"}
TC=None

# ── 动态发现 body path ──
def _discover_body(session):
    """从 SPA 壳中提取 body 路径前缀, 失败返回默认值"""
    try:
        kw={"timeout":10}
        if _HAS_CFFI:kw["impersonate"]="chrome120"
        r=session.get(H+"/",**kw)
        r.raise_for_status()
        js_name=re.search(r'src=/assets/(app\.[a-f0-9]+\.js)',r.text)
        if not js_name:return"/cou345w"
        r2=session.get(H+"/assets/"+js_name.group(1),**kw)
        r2.raise_for_status()
        seg=re.search(r'atob\("([^"]+)"\)',r2.text)
        if not seg:return"/cou345w"
        return"/"+base64.b64decode(seg.group(1)).decode()
    except Exception as e:
        print(f"[8x8x] body discover failed: {e}, using default")
        return"/cou345w"


class Spider(_Base):
    def __init__(self):
        # 巡查20261223: 壳未调init就调home/homeVideo时不崩(init零网络,壳再调init(extend)覆盖)
        try:
            self.init("")
        except Exception:
            pass
    def init(self,extend=""):
        self._s=cr.Session()
        self._s.headers.update({"User-Agent":U,"Accept-Language":"zh-CN,zh;q=0.9"})
        self._s.verify=False
        self._bd=None;self._host=None;self._diag=""  # init 不联网,首次取页竞速

    def getName(self):return"8x8x"
    def isVideoFormat(self,u):return".m3u8"in u or".mp4"in u
    def manualVideoCheck(self):return False

    def _diag_card(self,what="列表失败"):
        return[{"vod_id":"diag","vod_name":"8X8X 诊断","vod_pic":"","vod_remarks":(what+" "+getattr(self,"_diag",""))[:90]}]
    def _get(self,url,timeout=10):
        # 共享总时限 10s:候选域名 x 已知 body path 并行竞速,真实页面(>1500字非SPA壳)才算活
        deadline=time.time()+timeout
        if url.startswith("http"):cands=[(url,None,None)]
        else:
            hosts=[self._host]+[h for h in HOSTS if h!=self._host] if self._host else HOSTS
            bds=[self._bd]+[b for b in BDS if b!=self._bd] if self._bd else BDS
            cands=[(h+bd+url,h,bd) for h in hosts for bd in bds]
        def one(c):
            u,h,bd=c;left=max(1.0,deadline-time.time())
            try:
                kw={"timeout":left}
                if _HAS_CFFI:kw["impersonate"]="chrome120"
                import requests as _rq
                sess=_rq.Session();sess.headers.update({"User-Agent":U})
                r=sess.get(u,**kw)
                if r.status_code==200 and len(r.text)>1500:return(r.text,h,bd)
                return(None,h,f"{h} HTTP{r.status_code}/{len(r.text)}字")
            except Exception as e:return(None,h,f"{h} {type(e).__name__}")
        if self._host and self._bd and not url.startswith("http"):
            t,_,_=one((self._host+self._bd+url,self._host,self._bd))
            if t:return t
        notes=[];ex=ThreadPoolExecutor(max_workers=len(cands))
        try:
            futs=[ex.submit(one,c) for c in cands]
            for f in as_completed(futs,timeout=max(1.0,deadline-time.time())):
                t,h,bd=f.result()
                if t:
                    if h:self._host=h;self._bd=bd
                    return t
                notes.append(str(bd))
        except Exception:notes.append("超时")
        finally:ex.shutdown(wait=False,cancel_futures=True)
        self._diag=" ".join(notes)[:120]
        return""

    def _tags(self):
        global TC
        if TC is not None:return TC
        h=self._get("/");g={}
        if not h:TC=g;return g
        for gm in re.finditer(r'<div class=tag-group data-group-id=\d+><span class=tag-group-label>([^<]+)</span>(.*?)</div>',h,re.DOTALL):
            gn=gm.group(1);inner=gm.group(2)
            ts=re.findall(r'<a href=(/tags/[^/]+/)\s[^>]*>([^<]+)</a>',inner)
            if ts:g[gn]=ts
        TC=g;return g

    def _cards(self,h):
        v=[]
        for m in re.finditer(r'<a href=(/vd/(\d+)/)\s[^>]*>(.*?)</a>',h,re.DOTALL):
            inner=m.group(3)
            tm=re.search(r'<div class=card-title>(.*?)</div>',inner)
            im=re.search(r'data-src=([^\s>]+)',inner)
            v.append({"vod_id":m.group(1),"vod_name":tm.group(1)if tm else"N/A","vod_pic":im.group(1)if im else"","vod_remarks":""})
        return v

    def homeContent(self,filter=False):
        t=self._tags();cs=[]
        for cid,cn in sorted(CATS.items()):cs.append({"type_id":str(cid),"type_name":cn})
        for gn in sorted(t.keys()):
            for url,name in t[gn]:cs.append({"type_id":url,"type_name":f"[{gn}] {name}"})
        return{"class":cs}

    def homeVideoContent(self):
        h=self._get("/")
        v=self._cards(h)[:30]if h else[]
        return{"list":v or self._diag_card("首页失败")}

    def categoryContent(self,tid,pg=1,filter=False,extend=None):
        try:
            pn=max(int(str(pg)),1)
            base=tid.rstrip("/")if tid.startswith("/tags/")else f"/category/{int(tid)}"
            h=self._get(f"{base}/page/{pn}/")
            if not h:return{"list":self._diag_card() if pn==1 else[],"page":pn,"pagecount":pn}
            mp=re.search(r'data-max=(\d+)',h);pc=int(mp.group(1))if mp else pn
            v=self._cards(h)
            if not v and pn==1:v=self._diag_card("解析空")
            return{"list":v,"page":pn,"pagecount":pc,"limit":len(v),"total":pc*len(v)if v else 0}
        except Exception as e:self._diag=str(e)[:80];return{"list":self._diag_card(),"page":1,"pagecount":1}

    def detailContent(self,ids):
        vid=ids[0]
        if not vid.startswith("/vd/"):vid=f"/vd/{vid.strip('/')}/"
        h=self._get(vid)
        if not h:return{"list":[{"vod_id":ids[0],"vod_name":"8X8X 诊断","vod_pic":"","vod_content":getattr(self,"_diag",""),"vod_play_from":"诊断","vod_play_url":"提示$diag"}]}
        tm=re.search(r'<title>(.*?)</title>',h);title=tm.group(1).replace(" - 8x8x","")if tm else""
        pm=re.search(r'data-poster=([^\s>]+)',h);pic=pm.group(1).strip('"').strip("'")if pm else""
        mm=re.search(r'data-m3u8=([^\s>]+)',h)
        if not mm:return{"list":[{"vod_id":ids[0],"vod_name":title,"vod_pic":pic}]}
        m3u8_path=mm.group(1).strip('"').strip("'")
        pf=[];pu=[]
        for i,rn in enumerate(["data-route1","data-route2","data-route3"],1):
            rm=re.search(rf'{rn}=([^\s>]+)',h)
            if rm:
                rt=rm.group(1).strip('"').strip("'")
                full_m3u8=rt.rstrip("/")+"/"+m3u8_path.lstrip("/")
                pf.append(f"线路{i}")
                pu.append(f"线路{i}${full_m3u8}")
        return{"list":[{"vod_id":ids[0],"vod_name":title,"vod_pic":pic,"type_name":"","vod_year":"","vod_area":"","vod_remarks":"","vod_actor":"","vod_director":"","vod_content":"","vod_play_from":"$$$".join(pf),"vod_play_url":"$$$".join(pu)}]}

    def playerContent(self,flag,id,vipFlags=None):
        if id and".m3u8"in id:return{"url":id,"header":{"User-Agent":U,"Referer":(self._host or H)+"/"}}
        d=self.detailContent([id])
        if d and d.get("list"):
            urls=d["list"][0].get("vod_play_url","").split("$$$")
            if urls:
                first=urls[0]
                if"$"in first:first=first.split("$",1)[1]
                return{"url":first,"header":{"User-Agent":U,"Referer":(self._host or H)+"/"}}
        return{"url":""}

    def searchContent(self,key,quick=False,pg=1):
        try:
            pn=max(int(str(pg)),1)
            url=f"{H}/api/search/video?keyword={quote(key)}&page={pn}"
            kw={"timeout":10}
            if _HAS_CFFI:kw["impersonate"]="chrome120"
            r=self._s.get(url,**kw);r.raise_for_status()
            data=r.json()
            if data.get("code")!=0:return{"list":[]}
            dl=data.get("data",{})
            videos=[]
            for item in dl.get("list",[]):
                videos.append({"vod_id":f"/vd/{item['id']}/","vod_name":item.get("title",""),"vod_pic":item.get("litpic",""),"vod_remarks":item.get("typename","")})
            return{"list":videos,"page":pn,"pagecount":dl.get("total_pages",pn),"limit":len(videos),"total":dl.get("total",0)}
        except Exception as e:self._diag=str(e)[:80];return{"list":self._diag_card("搜索失败"),"page":1,"pagecount":1}

    def localProxy(self,param):return[404,"text/plain",b""]
