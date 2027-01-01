# -*- coding: utf-8 -*-
try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass


class Spider(BaseSpider):
    def getName(self):
        return "示例蜘蛛"

    def init(self, extend=""):
        self.extend = extend

    def homeContent(self, filter):
        return {"class": [{"type_id": "1", "type_name": "电影"}],
                "list": [{"vod_id": "1", "vod_name": "示例影片",
                          "vod_pic": "https://example.com/cover.jpg",
                          "vod_remarks": "HD"}]}

    def homeVideoContent(self):
        return {"list": self.homeContent(False)["list"]}

    def categoryContent(self, tid, pg, filter, extend):
        return {"list": self.homeContent(False)["list"],
                "page": int(pg), "pagecount": 1, "limit": 20, "total": 1}

    def detailContent(self, ids):
        return {"list": [{"vod_id": str(ids[0]), "vod_name": "示例影片",
                          "vod_pic": "https://example.com/cover.jpg",
                          "vod_play_from": "示例线路",
                          "vod_play_url": "第1集$https://example.com/play.m3u8"}]}

    def searchContent(self, key, quick, pg="1"):
        return {"list": self.homeContent(False)["list"],
                "page": int(pg), "pagecount": 1, "limit": 20, "total": 1}

    def playerContent(self, flag, id, vipFlags):
        return {"parse": 0, "url": id, "header": {}}

    def localProxy(self, param):
        return [404, "text/plain", b"not found"]
