---
name: spider-monitor
description: 影视蜘蛛 PY 监控平台——零依赖 Python+SQLite 本地平台（127.0.0.1:8766），批量监控 TVBox py 蜘蛛能否正常运行观看：三段判定、测试器 Ultimate 复核、健康分/状态机、异常自行修复、待观察查官网失效删/活着修、配置同步与双回传。用户要求搭建监控平台、巡查不良文件、批量检测/维护蜘蛛舰队、凌晨定时巡查时使用。触发词「/监控平台」。
---

# 影视蜘蛛 PY 监控平台

闭环第五环：写（movie-spider）→ 测（spider-tester）→ 交付 → **监控维护（本技能）**。平台代码在 `platform/`，零依赖标准库，任何装了 Python 3.9+ 的机器可跑。

## 搭建（别人照此即可用同样的平台）

```bash
cp -r skills/spider-monitor/platform ~/workspace/py-monitor
cd ~/workspace/py-monitor
cp config.example.json config.json   # 按需改 spiders_dir / proxy_prefix / 开关
mkdir -p ~/workspace/spiders data backups logs incoming
./start.sh        # http://127.0.0.1:8766/ 只绑本机、无鉴权、绝不暴露公网
./status.sh       # 状态；./stop.sh 停止
python3 selftest.py   # 平台自测
```

- 蜘蛛落盘：`~/workspace/spiders/<纯净|全量>/<内容分类>/`（影视/短剧/直播/成人/其他），原文件名不改；成人→全量，正常→纯净，自行检测内容分类，不问用户。
- 测试器复核自动找 `platform/tester/test_runner.py`，找不到回退闭环包 `skills/spider-tester/scripts/test_runner.py`；测试器依赖见仓库根 `requirements.txt`（装进 `platform/tester/vendor/` 或系统环境均可，壳内无 curl_cffi、仅测试机用）。
- 手机看：平台只绑本机手机打不开；要手机版就把 `data/snapshot.json` 同步到一个只读展示页（空间/静态页），不做假按钮假装能直连本机。

## 平台构成（platform/）

| 文件 | 职责 |
|---|---|
| `monitor.py` | 核心：检测/分类/三段判定/健康分/状态机/修复队列/快照导出 |
| `server.py` + `static/` | Web 服务与黑金界面（六模块：总览/数据分析/异常中心/智能修复/文件管理/系统设置） |
| `smoke.py` | 无自测蜘蛛冒烟（home 须有真实 list，静态分类不算数据） |
| `config_sync.py` | 拉 TVBox 配置（KY/x）查新 py 自动接入（下载/安全扫描/分类落盘/原名覆盖/备份） |
| `config_writeback.py` | 配置回写：以平台为准增删条目同步 KY/x（默认 dry-run，`--apply` 落地） |
| `intake_scan.py` + `INTAKE.md` | 新 py 接入流程（zip 扫描/影视判定/同名先备份不拿坏覆盖好） |
| `pan_upload.py` | 网盘后台回传（FlareDrive 类写 API，Basic 认证、带浏览器 UA、拉回核 sha256；凭据只走环境变量 `PAN_ADMIN_PASSWORD`，永不写文件） |
| `selftest.py` | 平台自测（含判定映射/真机确认/quick 不覆盖判定等用例） |

## 检测与判定

- 检测链：`py_compile` 语法 → 静态安全扫描 → 有专属 `_selftest.py` 跑自测、无自测跑冒烟+测试器；串行或限并发 ≤4（并行探活会误报 500）。
- 基础分类：pass / known_down / network_blocked / needs_live_review / real_fail / syntax_error / timeout / no_selftest / unknown。
- **三段判定**：首次失败进待确认，自动复测至多 3 次，第二次复测自动用测试器 Ultimate 12 阶段复核，最终正常/异常确认/待观察，记录判定依据；队列只收异常确认。
- **正常只给全链实测通过**（category/detail/play/playcheck 全 ok）；quick 只查语法、不得覆盖全链判定/分类/队列；无自测/未实测不判正常（假正常是平台第一大坑）。
- 环境拦 vs 真故障：home 全空+级联 = 环境拦（出口被 CF/WAF/地区拦，真机可能正常，不硬判失效）；有分类数据空+无拦截证据 = 真故障；仅 playcheck 被 CDN 403/451/伪装 404 拦 = 待定性。
- **真机确认机制** `user_confirmed_normal`（config 名单制）：用户真机确认可播 + 环境拦级联证据（吞异常返空/超时/空响应后级联 fail）+ load/init/shellcompat 无硬故障 → 判正常；未确认不放行、real_fail 不压过、detail 通而 play 真失败不放行。用户真机说好而平台报坏，先怀疑测试器/出口、适配测试器，不硬判蜘蛛失效。
- 健康分 0–100（成功率 50 + 最新状态 30 + 耗时稳定性 20）、故障状态机、7 天趋势、预警阈值在 config。

## 铁律（维护规矩，逐条服从）

1. **原名覆盖**：修复文件原文件名原路径直接覆盖回分发位置，不改名；拉回核 sha256。
2. **一边修一边优化升级兼容**：修蜘蛛的同时持续优化测试器/平台并做壳兼容适配；不能解决先上网搜开源仓库与相关网站学习再实现。
3. **异常自行修**：待观察/异常第一时间自行修复，不等用户安排；检查到异常就要修。
4. **待观察查官网**：待观察文件都去官网看，官网失效直接删除（平台/catalog/配置/网盘同步删、`expired_confirmed` 登记），官网打得开正常就修复。涉未成年分类的站不修复、保留待观察等用户拍板。
5. **按 movie-spider 标准修复**：纯直连、零注释、品牌水印、分类全量；测试器同步兼容优化；没封面默认逆向解密（cover-decrypt）；代理仍要 `/代理` 命令才触发，交付纯直连、代理只辅助测试。
6. **配置同步**：PY 增删/失效同步更新纯净 KY.json 与全量 x.json（纯净进 KY、全量进 x，失效删条目，待观察未确认不删）。
7. **新 py 接入**：先测试能不能用再上传分发位置，一样文件略过，不能用先修复，修复不了删除。
8. **技能只收实践实证**：方法真机验证有用才写进技能，未验证不进。
9. **不凑 PASS**：测不通写证据分级（真故障/环境拦/待定性），判定数字与展示页必须一致才报告。

## 巡查流程（定时任务模板）

每天凌晨 3 点（用户定；可改）跑一轮，例外才报、正常不报：

1. 保活：查 `http://127.0.0.1:8766/api/status`，不通 `./start.sh` 拉起并核对 counts，坏数据不进展示页。
2. 配置同步：`config_sync.py --apply` 拉两配置接入新 py，`incoming/` 同样接入，新接入当轮检测。
3. 轮转检测：quick 全扫只查语法；异常/待观察/unknown/待确认优先全测，其余按最旧轮转约 100/天，三段判定+测试器+代理辅助复测。
4. 异常/待观察立即处理：查官网（铁律 4），失效删、活着按 movie-spider 修，测试器 12 阶段 PASS 才销项。
5. 双回传：修复版传展示页文件区 + 网盘原路径原名覆盖核 sha；配置增删同步覆盖 KY/x 核验；删除同步删网盘文件。
6. snapshot 同步展示页并核验计数；台账追加记录本轮接入/修复/删除。
7. 报告只报例外：新接入、修好了什么、删除失效、新异常修不了、宕机、回传失败。

巡查正文模板与判定细节见 `references/patrol.md`；判定映射见 `../spider-tester/references/verdict-mapping.md`；壳规范见 `../spider-tester/SHELL_COMPAT.md`。

## 脱敏与凭据

- 仓库内一律占位：网盘 `your-pan.example`、代理 `your-proxy.example`；使用者改 config 与脚本常量为自己的地址。
- 网盘/账号凭据只存安全存储、运行时走环境变量，永不进聊天/记忆/普通文件/仓库。
