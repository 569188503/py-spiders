# 批量 py 上传接入流程

用户 2026-12-21 定：明天上传大量 py 文件监控，坏的自行修复；只监控影视 py，
其它不相关的暂时不要；修复后的文件上传回空间「影视蜘蛛PY监控平台」。

## 用户怎么传
在聊天里直接发 .py 文件或 zip 压缩包，说一句「监控这些」即可。
收到后把文件放进 `incoming/`（zip 不用手动解，扫描器会读包内 py）。

## 接入步骤（Muse 执行）
1. `python3 intake_scan.py` 扫描 incoming/（含 zip 内 py）：语法、影视蜘蛛判定
   （homeContent/categoryContent/detailContent/searchContent/playerContent/_BRAND_B64
   命中 ≥3）、与 workspace 现有同名文件比对哈希、是否有自测。
2. 无关 py（非影视蜘蛛）列清单跳过，不进监控、不修复。
3. 同名文件：先把 workspace 现有版备份到 `backups/intake/<名>/<时间戳>.py`，
   再处理上传版；上传版坏而现有版好的，不拿坏的覆盖好的，先在暂存区修。
4. 影视 py 落到 workspace 根目录后进监控：有自测的直接纳入；无自测的按
   movie_spider 标准补自测，或先以 include_names 纳入语法监控并注明。
5. 串行检测（语法 + 自测播放链），失败分类：已知挂/环境出网拦/待定性/真失败。
6. 真失败自行修复：改前备份、纯直连、零注释、品牌水印、分类全量；
   修完自测 + 平台复检 + 全量回归，PASS 后销项。
7. 修复 PASS 的文件上传回空间（upload_repaired_file）并核验，
   再同步监控快照（import_snapshot）到空间。
8. 汇报：接入几个、跳过几个无关、几个正常、几个修好、几个修不了及证据。

## 每日配置同步（自动发现新 py）
用户 2026-12-21 定：每天拉取纯净 KY.json 与全量 x.json 两个配置地址，
发现新文件自动拉取到监控平台监控维护。
- 配置源：纯净 https://your-pan.example/raw/tvbox/KY.json
  全量 https://your-pan.example/raw/tvbox/x.json
- 脚本：`python3 config_sync.py`（dry-run 只报告）；
  `python3 config_sync.py --apply`（下载新 py 并入库）。
- 逻辑：容错解析配置 → 提取 .py 站点并解析相对 URL → 与 catalog 的
  source_url 集合比对 → 输出 JSON（new/removed/changed_config/counts）。
  配置哈希记录在 data/config_state.json，changed_config 标记配置是否变化。
- --apply：新 py 下载后先安全静态扫描（高风险 quarantine 隔离、不执行），
  按来源×内容分类落盘 ~/workspace/spiders/<纯净|全量>/<分类>/，
  追加 catalog 条目并做语法检查；铁律：不修改文件名，拉取什么样就什么样，同名直接覆盖（覆盖前本地备份），
  不覆盖已有好文件。落盘后监控平台递归发现即纳入监控，
  随后按轮转检测/冒烟与修复流程维护，修复 PASS 双回传空间与网盘原位。
- removed（配置里没了的）只报告、不删除文件与 catalog 条目。
- 每日巡查（09:40）先跑 config_sync.py --apply 再做轮转检测；
  有新接入或配置变化时在巡查报告中列明。

## 配置回写（PY 删减/增加同步 KY.json/x.json）
用户 2026-12-21 定：PY 文件删减或增加，纯净 KY.json 与全量 x.json 同步按分类更新，
纯净的站放纯净配置、全量的站放全量配置。
- 脚本：`python3 config_writeback.py`（默认 dry-run 输出增/删/迁清单）；
  `--fetch` 拉网盘现行配置比对；`--apply` 写本地 incoming/configs 副本（改前备份、JSON 校验）。
- 逻辑：以平台 DB source_category（纯净/全量）为准比对两配置 sites 的 py 条目；
  新增按分类生成条目（api 用 source_url 原样，无 source_url 的合并文件用 ./py/ 或 ./X/py/ 相对路径，
  文件须先传网盘对应目录）；配置有平台无的删条目；分类变更两配置间迁移；
  非 py 条目（csp_/js/采集/直播/parses 等）原样保留。
- 开关：config.json `config_writeback_enabled` 默认 false，关时 --apply 拒绝执行；
  口径确认后开开关。每日巡查在 config_sync 后跑 dry-run，开关开后才 --apply 并浏览器覆盖网盘原路径、拉回核验。

## 长期规矩（用户 2026-12-21 定）
以后用户给的任何 py 文件，一律自行检测内容并分纯净/全量：成人内容→全量，正常影视/短剧/直播→纯净；再按内容分类（影视/短剧/直播/成人/其他）放进 spiders/<纯净|全量>/<内容分类>/，原文件名不改、同名直接覆盖（覆盖前本地备份），纳入监控检测修复，修复后按原路径双回传空间与网盘。判定走可信度三段流程（首次失败待确认、复测至多3次、正常/异常/待观察记判定依据）。

## 灵风 PY 测试器集成（2026-12-21）
测试器装在 tester/（spider_tester.py + test_runner.py 9阶段 + base/spider.py）。平台检测三段判定中，首次失败后的第二次复测自动用 test_runner 复核（config tester_enabled=true、tester_timeout=170），阶段结果映射分类并记录 tester_category/tester_basis/tester_stages，页面显示「测试器复核」徽标。测试器抽样首集/首线，深度不如专属自测（如红果 ep4），真失败占多仍异常确认。测试器 Web UI 端口 8765 与万灵知识库冲突，平台只用 test_runner 引擎，不启动其 UI。
