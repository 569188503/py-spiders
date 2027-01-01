#!/usr/bin/env python3
# py 监控平台自测：全在临时目录夹具里跑，绝不碰真实蜘蛛。
import json, subprocess, sys, tempfile, threading, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from monitor import Monitor
from server import make_server

FAILS = []
def check(label, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + label + ((" " + str(extra)) if extra else ""))
    if not cond:
        FAILS.append(label)

def write(p, text):
    p.write_text(text, encoding="utf-8")

def main():
    with tempfile.TemporaryDirectory(prefix="py-monitor-test-") as td:
        root = Path(td); watch = root / "watch"; watch.mkdir()
        base = root / "platform"; base.mkdir()
        cfg = {"host": "127.0.0.1", "port": 0, "watch_dirs": [str(watch)],
               "known_down": ["橘汁视频", "SpankBang"], "selftest_timeout": 30,
               "data_dir": "data", "backups_dir": "backups",
               "spiders_dir": str(root / "no-spiders"), "catalog_path": "data/catalog.json",
               "schedule": {"enabled": False}, "verdict_interval_sec": 0, "tester_enabled": False}
        cfg_path = base / "config.json"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

        write(watch / "good.py", '_BRAND_B64="x"\nVALUE=1\n')
        write(watch / "good_selftest.py", "import sys; print('all PASS'); sys.exit(0)\n")
        write(watch / "net.py", '_BRAND_B64="x"\n')
        write(watch / "net_selftest.py", "import sys; print('URLError: urlopen error blocked'); sys.exit(1)\n")
        write(watch / "real.py", '_BRAND_B64="x"\n')
        write(watch / "real_selftest.py", "import sys; print('player FAIL parse=1'); sys.exit(1)\n")
        write(watch / "noself.py", '_BRAND_B64="x"\nVALUE=2\n')
        (watch / "enc.py").write_bytes(b'\xef\xbb\xbf_BRAND_B64="x"\r\nVALUE=3')
        write(watch / "enc_selftest.py", "import sys; print('PASS'); sys.exit(0)\n")

        m = Monitor(config_path=cfg_path, base_dir=base)

        r = m.check_one("good")
        check("好文件 PASS", r["category"] == "pass", r)
        check("PASS 后 known-good 快照存在", (base / "backups/good/known-good.py").exists()
              and (base / "backups/good/known-good.sha256").exists())

        r = m.check_one("noself")
        check("无自测标 no_selftest 不误报", r["category"] == "no_selftest", r)

        r = m.check_one("net")
        check("网络失败分类 network_blocked", r["category"] == "network_blocked", r)
        q = {x["name"]: x for x in m.list_queue()}
        check("network_blocked 只观察不入待修队列", q.get("net", {}).get("status") == "observe", q.get("net"))

        r = m.check_one("real"); m.check_one("real")
        q = {x["name"]: x for x in m.list_queue()}
        check("真失败入队 pending_agent", q.get("real", {}).get("status") == "pending_agent", q.get("real"))
        check("入队去重（同文件一条）", len([x for x in m.list_queue() if x["name"] == "real"]) == 1)
        check("repair_queue.json 已导出", (base / "data/repair_queue.json").exists())

        # 编码修复：BOM/CRLF/缺末尾换行
        rep = m.repair("enc")
        data = (watch / "enc.py").read_bytes()
        check("编码修复后复检 PASS", rep["category"] == "pass", rep)
        check("BOM/CRLF 已清且有末尾换行",
              not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data and data.endswith(b"\n"))

        # 语法坏 -> syntax_error -> 从 known-good 恢复
        write(watch / "good.py", "def broken(:\n")
        r = m.check_one("good")
        check("语法坏分类 syntax_error", r["category"] == "syntax_error", r)
        rep = m.repair("good")
        check("从 known-good 恢复并复检 PASS", rep["category"] == "pass", rep)
        check("恢复后内容为好版本", "VALUE=1" in (watch / "good.py").read_text(encoding="utf-8"))
        q = {x["name"]: x for x in m.list_queue()}
        check("恢复后队列自动销项", q.get("good", {}).get("status") == "resolved_auto", q.get("good"))
        check("修复前备份存在", any(a["action"] == "backup" for a in rep["actions"])
              and len(list((base / "backups/good").glob("*.py"))) >= 2)

        # 回滚逻辑：改坏后用备份回滚
        bak = m.make_backup("good", watch / "good.py")
        write(watch / "good.py", "VALUE=999\n")
        m.rollback("good", bak)
        check("回滚恢复备份内容", "VALUE=1" in (watch / "good.py").read_text(encoding="utf-8"))

        # queue-done 销项
        check("queue-done 可销项", m.queue_done("real", "自测销项"))
        q = {x["name"]: x for x in m.list_queue()}
        check("销项后状态 done", q.get("real", {}).get("status") == "done")

        # 历史记录
        h = m.history("good")
        check("历史/修复记录可查", len(h["runs"]) >= 3 and len(h["repairs"]) >= 1,
              f"runs={len(h['runs'])} repairs={len(h['repairs'])}")

        # 健康评分 / 故障状态机 / 智能诊断 / 趋势
        files = {f["name"]: f for f in m.list_files()}
        check("健康分字段齐全", all(k in files["good"] for k in
              ("health_score", "success_rate", "avg_duration", "p95_duration",
               "consecutive_failures", "state", "state_label", "diagnosis", "suggestion")),
              files["good"])
        check("好文件健康分高于真失败", files["good"]["health_score"] > files["real"]["health_score"],
              f"good={files['good']['health_score']} real={files['real']['health_score']}")
        check("连续真失败为确认故障", files["real"]["state"] == "confirmed_fault"
              and files["real"]["consecutive_failures"] >= 2, files["real"]["state"])
        check("故障后首次 PASS 为恢复观察", files["good"]["state"] == "recovery_observe",
              files["good"]["state"])
        check("无自测状态与诊断", files["noself"]["state"] == "no_selftest"
              and "无自测" in files["noself"]["diagnosis"], files["noself"]["diagnosis"])
        check("单次真失败为疑似异常", Monitor.derive_state("real_fail", None, 1) == "suspected")
        check("入队真失败为确认故障", Monitor.derive_state("real_fail", "pending_agent", 1) == "confirmed_fault")
        check("无历史按最新状态给分", Monitor.compute_health("pass", [])["health_score"] == 85
              and Monitor.compute_health("real_fail", [])["health_score"] == 10)
        s = m.summary()
        check("summary 平均健康分与状态计数", 0 <= s["avg_health"] <= 100
              and s["confirmed_fault"] >= 1 and "suspected" in s, s.get("avg_health"))
        tr = m.trend(7)
        check("趋势 7 天结构", len(tr) == 7 and all(
              {"date", "total", "pass", "fail", "normal_rate", "abnormal",
               "repair_success_rate"} <= set(x) for x in tr)
              and tr[-1]["total"] >= 1 and tr[-1]["normal_rate"] is not None, tr[-1])
        check("summary runtime 实时状态", s["runtime"]["service"] == "running"
              and "last_checked_at" in s["runtime"] and "09:40" in s["runtime"]["patrol_schedule"], s["runtime"])
        check("summary alerts 预警结构", isinstance(s["alerts"], list)
              and all({"level", "type", "message", "threshold"} <= set(a) for a in s["alerts"])
              and s["alert_thresholds"]["health_min"] == 70, s["alerts"])
        check("队列筛选搜索/状态/类型/排序",
              len(m.list_queue(q="real")) >= 1
              and all(x["status"] == "observe" for x in m.list_queue(status="observe"))
              and all(x["category"] == "network_blocked" for x in m.list_queue(category="network_blocked"))
              and m.list_queue(sort="first_seen") == sorted(m.list_queue(), key=lambda x: x["first_seen"] or ""))

        # 可信度三段判定夹具
        check("判定全真失败异常确认", Monitor.judge_attempts(["real_fail"]*3)[0] == "abnormal"
              and Monitor.judge_attempts(["real_fail"]*3)[2] >= 90)
        check("判定网络后恢复正常", Monitor.judge_attempts(["network_blocked", "pass"])[0] == "normal")
        check("判定混合待观察", Monitor.judge_attempts(["real_fail", "network_blocked", "pass"])[0] == "observe")
        check("判定真失败占多异常确认", Monitor.judge_attempts(["real_fail", "pass", "real_fail"])[0] == "abnormal")
        check("判定语法一次定案", Monitor.judge_attempts(["syntax_error"])[0] == "abnormal"
              and "确定性" in Monitor.judge_attempts(["syntax_error"])[1])
        check("判定全网络待观察不进真故障", Monitor.judge_attempts(["network_blocked"]*3)[0] == "observe")
        check("判定无自测不判正常", Monitor.judge_attempts(["no_selftest"])[0] == "observe")
        check("判定空数据混合未确认不判正常",
              Monitor.judge_attempts(["needs_live_review", "pass", "needs_live_review"])[0] == "observe")
        check("判定空数据真机确认+测试器通过判正常",
              Monitor.judge_attempts(["needs_live_review", "pass", "needs_live_review"],
                                     user_confirmed=True)[0] == "normal")
        check("判定真失败真机确认不压过",
              Monitor.judge_attempts(["real_fail", "pass", "real_fail"],
                                     user_confirmed=True)[0] == "abnormal")
        _q = m.check_one("net", mode="quick")
        check("quick不覆盖全链判定", _q["verdict"] == "observe"
              and {f["name"]: f for f in m.list_files()}["net"]["verdict"] == "observe", _q)
        _st = lambda **kw: [{"stage": k, "status": v, "error": kw.get(k+"_err","")} for k, v in kw.items() if not k.endswith("_err")]
        check("测试器映射全过 pass", Monitor.map_tester_stages(_st(load="ok",init="ok",home="ok",category="ok",page2="ok",detail="ok",play="ok",playcheck="ok",search="warn"))[0] == "pass")
        check("测试器映射加载失败 real_fail", Monitor.map_tester_stages(_st(load="fail"))[0] == "real_fail")
        check("测试器映射分类超时 network_blocked", Monitor.map_tester_stages(_st(load="ok",init="ok",home="ok",category="timeout",detail="fail",play="fail",playcheck="skip"))[0] == "network_blocked")
        check("测试器映射仅播放验证 needs_live_review", Monitor.map_tester_stages(_st(load="ok",init="ok",home="ok",category="ok",detail="ok",play="ok",playcheck="fail"))[0] == "needs_live_review")
        _cdn403 = _st(load="ok",init="ok",home="ok",category="ok",detail="ok",play="ok",
                       playcheck="fail",playcheck_err="所有抽样播放地址均不可用 HTTP 403")
        check("测试器映射CDN403未确认 network_blocked", Monitor.map_tester_stages(_cdn403)[0] == "network_blocked")
        check("测试器映射CDN403真机确认 pass", Monitor.map_tester_stages(_cdn403, user_confirmed=True)[0] == "pass")
        _cdn403_core_bad = _st(load="ok",init="ok",home="ok",category="ok",detail="ok",play="fail",
                               playcheck="fail",playcheck_err="HTTP 403")
        check("测试器映射CDN403核心坏不给pass", Monitor.map_tester_stages(_cdn403_core_bad, user_confirmed=True)[0] != "pass")
        _env_cascade = _st(load="ok",init="ok",home="ok",category="warn",category_err="categoryContent 返回空列表",
                           detail="fail",detail_err="分类列表为空, 无法测试详情接口",
                           play="fail",play_err="详情未解析出播放地址",playcheck="skip",
                           search="warn",search_err="searchContent 返回空列表")
        check("测试器映射环境拦级联未确认不给pass", Monitor.map_tester_stages(_env_cascade)[0] != "pass")
        check("测试器映射环境拦级联真机确认 pass", Monitor.map_tester_stages(_env_cascade, user_confirmed=True)[0] == "pass")
        _env_timeout = _st(load="ok",init="ok",home="ok",category="timeout",category_err="超过 45s 未返回",
                           detail="fail",detail_err="分类列表为空",play="fail",play_err="详情未解析出播放地址",playcheck="skip")
        check("测试器映射分类超时真机确认 pass", Monitor.map_tester_stages(_env_timeout, user_confirmed=True)[0] == "pass")
        _static_class = _st(load="ok", shellcompat="ok", init="ok", home="warn",
                            home_err="home有分类无list", category="warn",
                            category_err="categoryContent 返回空列表",
                            detail="fail", detail_err="分类列表为空, 无法测试详情接口",
                            play="fail", play_err="详情未解析出播放地址", playcheck="skip",
                            search="warn", search_err="searchContent 返回空列表")
        check("测试器映射静态分类空数据未确认不给pass",
              Monitor.map_tester_stages(_static_class)[0] != "pass")
        check("测试器映射静态分类空数据真机确认 pass",
              Monitor.map_tester_stages(_static_class, user_confirmed=True)[0] == "pass")
        _huahuo = _st(load="ok", shellcompat="warn",
                      shellcompat_err="单请求timeout=20s偏大", init="ok", home="warn",
                      home_err="home有分类无list(真机只有分类没数据模式,靠homeVideo兜底则降级)",
                      homeVideo="warn", homeVideo_err="homeVideoContent 返回空列表",
                      category="warn", category_err="categoryContent 返回空列表",
                      page2="warn", page2_err="第2页返回空列表",
                      detail="fail", detail_err="分类列表为空, 无法测试详情接口",
                      play="fail", play_err="详情未解析出播放地址", playcheck="skip",
                      search="warn", search_err="searchContent 返回空列表", cover="skip")
        check("测试器映射花火403吞空未确认不给pass",
              Monitor.map_tester_stages(_huahuo)[0] != "pass")
        check("测试器映射花火403吞空真机确认 pass",
              Monitor.map_tester_stages(_huahuo, user_confirmed=True)[0] == "pass")
        rf = {f["name"]: f for f in m.list_files()}["real"]
        check("真失败走完三段判定字段", rf["verdict"] == "abnormal" and rf["confidence"] >= 90
              and len(rf["attempts_detail"]) == 3 and "3次检测" in rf["verdict_basis"], rf["verdict_basis"])
        nf = {f["name"]: f for f in m.list_files()}["net"]
        check("网络失败判定待观察", nf["verdict"] == "observe" and len(nf["attempts_detail"]) == 3, nf["verdict_basis"])
        check("summary 待确认计数", "pending_confirm" in m.summary()
              and "verdict_counts" in m.summary())

        # API
        server, _ = make_server(monitor=m, host="127.0.0.1", port=0)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True); t.start()
        try:
            def get(path):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as resp:
                    return resp.status, resp.read().decode("utf-8")
            code, body = get("/")
            check("API 首页 200", code == 200 and "监控平台" in body and "平均健康分" in body)
            code, body = get("/api/status")
            s = json.loads(body)
            check("API status 汇总", code == 200 and s["total"] == 5, s.get("total"))
            check("API status 带平均健康分", "avg_health" in s and "confirmed_fault" in s)
            code, body = get("/api/trend?days=7")
            check("API trend 7 天", code == 200 and len(json.loads(body)["trend"]) == 7)
            code, body = get("/api/files")
            check("API files 列表", code == 200 and len(json.loads(body)["files"]) == 5)
            code, body = get("/api/queue")
            check("API queue", code == 200 and "queue" in json.loads(body))
            code, body = get("/api/queue?status=observe&sort=last_seen")
            check("API queue 筛选", code == 200 and all(
                  x["status"] == "observe" for x in json.loads(body)["queue"]))
            check("API status runtime/alerts", "runtime" in s and "alerts" in s)
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/check",
                data=json.dumps({"name": "good", "quick": True}).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=10) as resp:
                check("API check 受理 202", resp.status == 202)
            for _ in range(50):
                if not m.progress.get("running"):
                    break
                time.sleep(0.1)
            code, body = get("/api/history?name=good")
            check("API history", code == 200 and len(json.loads(body)["runs"]) >= 1)
        finally:
            server.shutdown()


    # ---------- 分类目录 / quarantine / 通用冒烟 ----------
    with tempfile.TemporaryDirectory(prefix="py-monitor-cat-") as td:
        root = Path(td); watch = root / "watch"; watch.mkdir()
        base = root / "platform"; base.mkdir()
        spiders = root / "spiders"
        for d in ("纯净/影视", "全量/成人", "纯净/短剧", "全量/影视", "data"):
            (spiders / d).mkdir(parents=True)
        cfg = {"host": "127.0.0.1", "port": 0, "watch_dirs": [str(watch)],
               "known_down": [], "selftest_timeout": 30, "smoke_timeout": 10,
               "data_dir": "data", "backups_dir": "backups",
               "spiders_dir": str(spiders), "catalog_path": "data/catalog.json",
               "only_film_spiders": True, "schedule": {"enabled": False}, "verdict_interval_sec": 0, "tester_enabled": False}
        cfg_path = base / "config.json"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        write(watch / "good.py", '_BRAND_B64="x"\n')
        write(watch / "good_selftest.py", "import sys; sys.exit(0)\n")
        good_spider = (
            "from base.spider import Spider as _B\n"
            "class Spider(_B):\n"
            "    def homeContent(self, filter=False):\n"
            "        return {'class': [{'type_id': '1', 'type_name': '电影'}], 'list': [{'vod_id': 'a', 'vod_name': '甲'}]}\n"
            "    def categoryContent(self, tid, pg, filter=False, extend=None):\n"
            "        return {'list': [{'vod_id': 'a', 'vod_name': '甲'}]}\n"
            "    def detailContent(self, ids):\n"
            "        return {'list': [{'vod_id': 'a', 'vod_play_from': '源', 'vod_play_url': '第1集$http://x/1.m3u8'}]}\n"
            "    def searchContent(self, key, quick=False):\n"
            "        return {'list': [{'vod_id': 'a', 'vod_name': '甲'}]}\n"
            "    def playerContent(self, flag, id, vipFlags=None):\n"
            "        return {'parse': 0, 'url': id}\n")
        write(spiders / "纯净/影视/good.py", good_spider)
        write(spiders / "全量/成人/good.py",
              "class Spider:\n"
              "    def homeContent(self, filter=False): return {}\n"
              "    def categoryContent(self, tid, pg, filter=False, extend=None): return {'list': []}\n"
              "    def searchContent(self, key, quick=False): return {'list': []}\n")
        write(spiders / "纯净/短剧/net.py",
              "class Spider:\n"
              "    def homeContent(self, filter=False): raise ConnectionError('Connection refused 502')\n")
        write(spiders / "全量/影视/bad.py",
              "raise RuntimeError('quarantine 不应被执行')\n")
        catalog = {"items": [
            {"local_path": "纯净/影视/good.py", "source_category": "纯净",
             "content_category": "影视", "site_name": "好站"},
            {"local_path": "全量/影视/bad.py", "source_category": "全量",
             "content_category": "影视", "site_name": "坏站",
             "quarantine": True, "risk": "high"}]}
        (spiders / "data/catalog.json").write_text(
            json.dumps(catalog, ensure_ascii=False), encoding="utf-8")

        m2 = Monitor(config_path=cfg_path, base_dir=base)
        found = m2.discover()
        check("分类发现总数与消歧唯一", len(found) == 5 and len(set(found)) == 5, list(found))
        check("根目录原名不变", "good" in found and found["good"]["source_category"] == "现有")
        check("同名分类消歧+display/rel", "纯净·影视·good" in found
              and "全量·成人·good" in found
              and found["纯净·影视·good"]["display_name"] == "纯净·影视·好站"
              and found["纯净·影视·good"]["rel_path"] == "spiders/纯净/影视/good.py",
              found.get("纯净·影视·good"))
        s2 = m2.summary()
        check("summary by_source/by_content/quarantine",
              s2["by_source"] == {"现有": 1, "纯净": 2, "全量": 2}
              and s2["by_content"].get("影视") == 3 and s2["quarantine"] == 1, s2)
        check("list_files 分类过滤",
              len(m2.list_files(source="纯净")) == 2
              and len(m2.list_files(content="成人")) == 1
              and len(m2.list_files(category="quarantine")) == 1)

        smoke_py = str(Path(__file__).resolve().parent / "smoke.py")
        def smoke(path):
            r = subprocess.run([sys.executable, smoke_py, str(path), "--timeout", "10"],
                               capture_output=True, text=True, timeout=30)
            return json.loads(r.stdout.strip().splitlines()[-1])
        v = smoke(spiders / "纯净/影视/good.py")
        check("smoke 好蜘蛛 pass 且五步 ok", v["verdict"] == "pass"
              and all(v["steps"][k]["status"] == "ok"
                      for k in ("home", "category", "detail", "search", "player")), v)
        v = smoke(spiders / "全量/成人/good.py")
        check("smoke 空蜘蛛 needs_live_review", v["verdict"] == "needs_live_review", v)
        v = smoke(spiders / "纯净/短剧/net.py")
        check("smoke 网络错 network_blocked", v["verdict"] == "network_blocked", v)
        write(root / "static.py",
              "class Spider:\n"
              "    def homeContent(self, filter=False):\n"
              "        return {'class': [{'type_id': '1', 'type_name': '电影'}], 'list': []}\n"
              "    def categoryContent(self, tid, pg, filter=False, extend=None): return {'list': []}\n"
              "    def searchContent(self, key, quick=False): return {'list': []}\n")
        v = smoke(root / "static.py")
        check("smoke 仅静态分类不判pass", v["verdict"] == "needs_live_review", v)

        r = m2.check_one("纯净·影视·good")
        check("分类无自测走冒烟 pass", r["category"] == "pass"
              and r.get("check_method") == "smoke", r)
        r = m2.check_one("全量·成人·good")
        check("分类空蜘蛛待定性不入待修", r["category"] == "needs_live_review", r)
        r = m2.check_one("全量·影视·bad")
        check("quarantine 不执行检测", r["category"] == "quarantine"
              and len(m2.history("全量·影视·bad")["runs"]) == 0, r)
        check("quarantine 不入修复队列",
              all(q["name"] != "全量·影视·bad" for q in m2.list_queue()))
        names = [x["name"] for x in m2.check_many(source="纯净", limit=1)]
        check("check_many 按分类+限量", names == ["纯净·影视·good"], names)

        snap = m2.export_snapshot()
        item = [f for f in snap["files"] if f["name"] == "纯净·影视·good"][0]
        check("快照带分类字段且无绝对路径",
              item["source_category"] == "纯净" and item["rel_path"].startswith("spiders/")
              and "path" not in item and "selftest_path" not in item, item)

        server, _ = make_server(monitor=m2, host="127.0.0.1", port=0)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True); t.start()
        try:
            from urllib.parse import quote
            def get2(path):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            f = get2("/api/files?source=" + quote("纯净"))["files"]
            check("API files source 过滤", len(f) == 2
                  and all(x["source_category"] == "纯净" for x in f), len(f))
            f = get2("/api/files?content=" + quote("成人"))["files"]
            check("API files content 过滤", len(f) == 1, len(f))
            f = get2("/api/files?category=quarantine")["files"]
            check("API files category 过滤", len(f) == 1 and f[0]["quarantine"], len(f))
        finally:
            server.shutdown()

    print(f"\n{'全部 PASS' if not FAILS else '失败: ' + ', '.join(FAILS)}")
    return 1 if FAILS else 0

if __name__ == "__main__":
    sys.exit(main())
