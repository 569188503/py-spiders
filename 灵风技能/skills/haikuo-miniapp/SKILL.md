---
name: 海阔视界小程序
description: 编写海阔视界小程序 JSON 规则，从站点 URL 产出零注释、只含运行代码的 .json。当用户说「写海阔视界小程序」「写个海阔小程序」「写 XXX 的海阔视界小程序」「/海阔」或「/海阔视界小程序」并给出站点 URL 或域名，或要求仿写、移植、修复某站海阔小程序时使用。唯一基准是瓜子影视-海阔视界样本：28 顶层键 + pages 三页（引擎 / UI 库 / TVBox 推送）+ App 加密接口爬虫。强制三项硬编码 type=video / author=TG-灵风 / group=影视、封面 desc 写 TG-灵风 品牌角标、测试代码外置、全部产出零注释、按网站名命名、播放线路完整捕获。2026-11-05 23:19 用户裁决：此前所有版本全部作废，从头重建，TG-灵风 水印按示例图写。23:55 追加：详情页线路标题全部居中；00:13 追加：单集选集居中、多集不变；00:29 追加：删除详情页线路切换按钮行；2026-11-06 09:04 用户真机裁决：详情页全部线路集数必须全部展开，08:12 的「一次只展开一条线路」作废，不得回退。10:48 追加：播放层必须提取 parse=0 直连地址（播放 url 末尾 #isVideo=true#）与播放源（每个可用线路一条 lines[]，episodes 带 source）。
agent_created: true
user-invocable: true
version: 2.0.0
---

# 海阔视界小程序

## Overview

把一个影视站点写成单个 `.json` 小程序规则。运行时是 **Rhino**（Android 海阔视界），不是 Node 或浏览器：无 `$.java()`、无 DOM、无 Promise、无 canvas；网络只有 `fetch` / `request` / `batchFetch`；输出只有 `setResult(d)` / `setPreResult` / `setError`。

**唯一基准**：`assets/samples/瓜子影视-海阔视界.json`（40903 B，SHA256 `0e3bcced6d6378bccd9dc8f05e08c8a32185ad6cf86dfc75b9ef536354c8ac38`）。2026-11-05 23:19 用户裁决：此前所有技能版本、所有自制框架与徽标/水印方案**全部作废**；本版从样本重新拆解、重新搭建，不得回退。样本只作参照，不回填、不修改原文件。

框架事实见 `references/sample-framework.md`，爬虫协议见 `references/sample-crawler.md`，水印冻结规格见 `references/brand-watermark.md`，验收见 `references/delivery-rules.md`。

## 调用方式

| 入口 | 写法 |
| --- | --- |
| 斜杠命令 | `/海阔 <站点URL>`（或 `/海阔视界小程序 <站点URL>`） |
| 按名调用 Skill | 调用技能 `海阔视界小程序`，参数填站点 URL |
| 自然语言 | 「写 `<URL>` 的海阔视界小程序」 |

命令定义 `commands/海阔视界小程序.md`（frontmatter `skills: 海阔视界小程序` + `$ARGUMENTS`）。

命中触发词立即执行任务流，**不反问、不确认、不谈方案**。唯一例外：站点完全无法访问（多 host、多 UA、curl 与 Node fetch 全部失败）——如实报告并列出已尝试清单。

## 铁律（不可协商）

### 0. 用户钦定五铁律（2026-11-05 19:24，最高优先级）

以下五条为用户原话级铁律，优先于本技能内任何模板、样本惯例与旧记忆；冲突时以本节为准。

| # | 铁律原文 | 落地细则 |
| --- | --- | --- |
| 1 | 类别（视频）、小程序作者（TG-灵风）、小程序分组（影视）三项都写死 | `type=video` / `author=TG-灵风` / `group=影视`，禁止继承样本、站点、原作者，无例外（见 A） |
| 2 | 测试代码不写入交付文件，可以用另外文件写 | 自检 / 桩 / 验收脚本另建 `<网站名>-海阔视界-selftest.js` 并跑通；交付 JSON 与全部 JS 字段零测试函数、零 mock、零桩 |
| 3 | 没要求情况下产出的文件，文件名称按网站名称命名 | 用户未显式指定时，全部产出以 `<网站名>-海阔视界` 为基名（两段俱全），见 D |
| 4 | 都不需要写注释 | 所有产出的代码 / 规则文件零注释：交付 JSON 内全部 JS 字段、引擎与 UI 工作副本、外置自测脚本、技能内 `.js` / `.py`；Markdown 说明文档不是代码注释 |
| 5 | 以上严格执行，这是铁律必需服从 | 不得以样本惯例、框架惯例、可读性、历史模板为由打折；违反任一条即交付不合格 |

执行顺序：1 写死 → 3 命名 → 2 / 4 交付内容 → 5 逐条验收。

### A. 三项硬编码写死

生成或改写**任何**小程序 JSON 时硬编码，禁止从样本、站点、原作者继承：

| 属性 | 字段 | 写死值 |
| --- | --- | --- |
| 类别 | `type` | `video` |
| 作者 | `author` | `TG-灵风` |
| 分组 | `group` | `影视` |

样本 `author=TG-灵风` 是反例。

### B. 框架与脚本以样本为准

1. 顶层 **28 字段**照样本；入口 `find_rule=js:$.require("gz").home()`、`detail_find_rule=...detail()`、`searchFind=js:putMyVar('keyword', MY_KEYWORD||getParam('kw'));$.require("gz").search()`、`search_url=hiker://empty?kw=**`；`col_type=movie_3`、`detail_col_type=text_3`、`sdetail_col_type=*` + `sdetail_find_rule=*`；空位字段留空。不新增、不删减、不自造框架。
2. `pages` 是 **JSON 编码字符串**，数组 3 项：`gz`（引擎）、`uir`（UI 库）、`push`（TVBox 推送），每项 `rule` 以 `js:` 开头、自带 `col_type=movie_3` 与 `name`。
3. `gz` 用 `$.exports = X` **只取数**，不 `setResult`；`uir` 用 IIFE + `$.exports = UI`，由 `setResult(d)` 收口；`push` 独立子页。数据契约见 `references/sample-framework.md`。
4. 分类 / 地区 / 排序 / 年份**以官网实测为准**；样本 `CLASSES/AREAS/SORTS` 写死且未见官网实测记录，属反例，不得照抄。官网一级分类 → 导航，每个一级下全部子分类 → 筛选器。
5. **播放线路完整捕获**：引擎层 `gz` 必须把所有云播 / 清晰度 / 线路 / 分集原样收录进 `lines: lines`，禁止「试到第一个可用就 break」、禁止只取 `lines[0]`（样本这两处是反例）；UI 层 `uir` 按第 11 条**把全部线路的集数全部展开**，两者不冲突。
6. 零注释、测试外置（铁律 0 第 2 / 4 条）。样本三页 JS 共 32 处注释，只归档在 `assets/samples/`，不得照抄。
7. **真机实测坑**（历史真机截图确证，不得重犯）：`text_1` / `text_2` / `text_center_1` 等纯文本 `col_type` 的 `title` **不解析 HTML**，拼 `<b>` / `&nbsp;` / `<span>` / `<small>` / `<font>` 会逐字打印成乱码；富文本只用 `rich_text`（样本 `UI.setDesc`）。`scroll_button` 横向按钮行会被壳**固定补右侧 `>` 展开箭头**并撑偏下方封面网格；`extra.textSize: 5` 在 `scroll_button` 上真机不生效。因此分区 / 分类标题行只用**单个 `text_1` 纯文本**，零 HTML、零 `url`、零 `scroll_button`、零 `▍` 竖条（线路标题按第 8 条居中，不受此条约束）。
8. **线路标题全部居中**（2026-11-05 23:55 用户真机截图指令）：详情页 `renderDetail` 中每条线路的名称行用 `col_type:'text_center_1'`，所有线路一致；纯文本、零 HTML、零 `extra` 自造 `align` / `gravity` 字段，禁止用 `text_1` 或 `rich_text` + HTML `text-align` 实现。样本 `text_center_1` 是合法居中类型（分页 / 「暂无数据」已用），不改壳主题、不改图片像素。2026-11-06 00:13 真机复核：居中生效、分隔线保留；超长线路名的截断形式仍未验证。2026-11-06 09:04 复核：全部线路名称行恢复为纯文本零 `url` 的居中标题，不带切换 `url`、不带选中态（08:12 的单线路切换方案已作废），不得据此给名称行拼 HTML 或选中态标记。
9. **单集选集也居中，多集保持不变**（2026-11-06 00:13 用户真机截图指令）：详情页每条线路 `eps.length === 1` 时，该集用 `col_type:'text_center_1'` 居中（与线路标题同一类型，保留 `url` 可点击）；`eps.length > 1` 时仍按集数 >50/>20/>8 取 `text_5/4/3/2` 网格，**布局完全不变**。禁止给单集补空占位元素凑列、禁止自造对齐字段、禁止把多集网格一并改成居中。
10. **详情页禁止线路切换按钮行**（2026-11-06 00:29 用户真机截图指令）：`renderDetail` 不得生成 `names.length > 1` 的 `scroll_button` 线路切换行（`✓ 蓝光专线4 / 蓝光专线3 / … / >`）；它与下方「每条线路标题 + 选集分组」重复，且壳会固定补右侧 `>` 箭头。正倒序 `scroll_button` 按钮行保留；`lineNames` 仍作线路标题的 fallback，`curLine` 留在契约里但 UI 不消费。09:04 起全部线路集数展开，不需要线路切换；`sd_line` 不再被 UI 消费（首页导航点击时的重置写入仅作兼容保留，不得据此恢复切换逻辑）。
11. **全部线路集数全部展开**（2026-11-06 09:04 用户真机截图指令）：08:12 的「一次只展开一条线路」在真机上表现为「线路：共4条」下只有「蓝光专线4」有 6 集，「蓝光专线3 / 蓝光专线1 / 蓝光专线2」只剩三个居中空标题、看不到任何集数，用户明确要求「线路集数要全部展开来」。因此 `renderDetail` 必须遍历**全部** `lines[]`：每条线路先输出 `text_center_1` 居中名称行（纯文本、零 HTML、零 `url`、零选中态），再原样输出该线路**全部** `episodes`（单集居中 / 多集网格按第 9 条）。**禁止** `var cur = parseInt(getMyVar('sd_line','0'),10)`、禁止 `if (li2 !== cur) continue;`、禁止给线路名称行挂切换 `url`、禁止只渲染 `lines[0]` 或 `lines[cur]`；`sd_line` 不被 UI 读取（首页导航的重置写入仅作兼容保留，不得据此恢复切换逻辑）。引擎层仍按第 5 条全量返回 `lines: lines`。第 10 条「无线路切换按钮行」、第 8 条「全部线路名称居中」、第 9 条「单集居中 / 多集不变」保持不变；不新增 `scroll_button` 行 / 第 4 个 `pages` 子页 / 顶层键。**已知取舍**：壳会把详情页所有带可播放 `url` 的选集项按 `setResult` 顺序串成一个播放列表，全展开时 08:12 截图里的「第18集 第19集 第01集 第02集 第03…」跨线路串集会重现；这是用户 09:04 看过真机效果后的明确取舍，不得擅自改回单线路。若日后要求「全展开 + 不串集」，必须先取得壳按线路分组播放列表的字段依据，不得自造 `extra` 键。
12. **播放：提取播放直连（parse=0）地址及播放源**（2026-11-06 10:48 用户指令）：`parse=0` 是「无需二次解析的媒体直链」的 TVBox / 海阔术语，**不是本技能的顶层字段**（样本 28 顶层键无 `parse`，不得往 JSON 顶层加 `parse` 键，也不得自造 `#parse=0#` 标记）。海阔小程序里的落地写法是播放 url 末尾 `#isVideo=true#`：本地 50 个成熟样本中 33 个使用，4 个注释直写「直连 m3u8（parse=0）」，社区开发手册（hikerskill / SKILL.md）口诀亦为「返回真地址 + `#isVideo=true#`」。引擎层 `gz` 必须同时提取两样东西：① **直连地址**——`showOne` 等接口返回的 `http(s)` 媒体直链，经 `_playUrl(raw)` 清洗已有标记与 header 声明（幂等）、拼 `;{Referer@…&&User-Agent@…}`（仅本类 CDN 明确校验 Lavf UA 时保留；该手册口诀「播放地址默认裸，防盗链才带头」），末尾加 `#isVideo=true#`；非 `http(s)` 开头一律返回空串并保留 `toast://解析失败`，**禁止**把网页地址 / `video://` / 需嗅探的 `parse=1` 地址冒充直连，**禁止**给失败兜底加直连标记。② **播放源**——每个可用云播 / 线路 / 清晰度维度各建一条 `lines[]`（第 5 条全量捕获），`lines[].name` 即播放源名称并作为详情页居中线路标题展示，`episodes[].source` 显式携带该播放源名称，`url` 为该源下每集的直连地址。`_playUrl` 幂等（重复调用不叠加标记与 header），UI 层只消费 `name` / `url`，不消费 `source`、不往输出元素自造字段。**未真机验证**：`;{Referer@…&&User-Agent@…}` 与 `#isVideo=true#` 同时出现时的壳解析顺序——本地样本分别使用二者、无组合先例；若真机播放异常，优先去掉 header 声明、保留直连标记。

13. **详情封面本地解密图不得拼后缀**（2026-12-21 真机截图确证）：封面加密站本地解密后 `poster.pic` 为 `file://…webp` 本地文件，`renderDetail` 若无条件拼 `pic_url: pic + '@Referer=' + referer`、`url: pic + '#.jpg#'` 会破坏本地路径，详情大封面空白（列表无此后缀不受影响）。**仅 `http(s)` 图**拼 `@Referer=` / `#.jpg#`；`file://` 等非 http 图 `pic_url` / `url` 原样返回，写法 `pic_url: p.pic ? (/^https?:/i.test(p.pic) ? p.pic + '@Referer=' + (data.referer || '') : p.pic) : ''`（`url` 同理）。封面解密取图顺序：优先 WebP 变体（体积小），**变体下载 / 解密 / magic 校验任一失败必须回退原图**再解密，单路异常 `try/catch` 不中断、不直接放弃封面；解密结果须 magic 校验（JPEG `FF D8` / WebP `RIFF`）后才写缓存文件。

### C. TG-灵风 封面水印（2026-11-05 23:19 用户示例图，冻结项）

用户示例图：每张封面**底部整宽绿色渐变横条**，条内白色大字 `TG-灵风 · 202…`（原备注被卡片宽度截断），三列卡片格式一致，片名行完整。该效果由**壳把封面角标字段渲染成底部横条**得到，小程序只提供文本，不改图片像素。

- 字段：样本 `movie_3` 卡片的 **`desc`**（首页分区、分类列表、搜索结果、详情页封面、banner 全部经过水印函数）。
- 文本：`TG-灵风 · <原备注>`；原备注为空 → `TG-灵风`；原备注已以品牌开头 → 原样返回（幂等）；压成单行、去前后空白、品牌必须在首。
- 冻结块：`BRAND_TEXT='TG-灵风'`、`brandMark(remark)`、`stampItems(list)`，见 `assets/ui_base.js` 与 `references/brand-watermark.md`。与技能 `影视爬虫` 铁律 4 的 `vod_remarks` 水印同源（该技能用 Base64 常量 `VEct54G16aOO`；本技能因 `author` 必须明文，用明文常量）。
- 禁止：把品牌写成分区标题右侧徽标 / 导航胶囊 / 筛选行 / 选集行 / 封面栏下方独占一行的小字；禁止任何动效（`registerTask` / `updateItem` / 帧色 / `✦ ✧ ✳`）；禁止改品牌文本、参数化、按站点开关；禁止在 `pic_url` 上叠加 overlay 或自造 `align` / `gravity` 字段。
- 绿条、居中、字号、截断由壳主题渲染，**不是小程序能控制的**；未真机验证项见 `references/brand-watermark.md` 第 5 节。

### D. 产出文件命名

仅当用户未显式指定文件名时生效：全部产出以 `<网站名>-海阔视界` 为基名，网站名与后缀两段缺一不可。`<网站名>` = 主机名，剥离协议、`www.`、端口、路径与查询串。

| 产出 | 文件名 |
| --- | --- |
| 交付小程序 | `<网站名>-海阔视界.json` |
| 引擎 / UI 工作副本 | `<网站名>-海阔视界-engine.js` / `-ui.js` |
| 分类树基准 | `<网站名>-海阔视界-categories.json` |
| 独立自测脚本 | `<网站名>-海阔视界-selftest.js` |
| 样本拆解目录 | `<网站名>-海阔视界-extract/` |
| 效果预览图 | `<网站名>-海阔视界-preview.png` |

验证表只在对话回复中给出，不落盘；用户要求落盘时用 `<网站名>-海阔视界-report.md`。

### E. 严格执行

与任何旧记忆、旧技能版本、样本惯例冲突时以本文件为准。此前 19:34 / 19:47 / 19:58 / 20:34 / 21:45 / 22:23 各版徽标与水印规格**全部作废**，不得回退。

## 标准任务流

1. **拆解样本**：`python scripts/extract_rule.py <样本.json|zip> --name <网站名>`，得到 `pages/*.js`、入口 JS 段、`manifest.json`。
2. **实测站点**：官网分类树、筛选参数、列表 / 搜索 / 详情 / 播放接口，落 `<网站名>-海阔视界-categories.json`；记录全部播放源、每源分集与直连地址形态（第 12 条）。
3. **复制骨架**：`assets/engine_base.js` + `assets/ui_base.js` + `assets/push_base.js` 另存为工作副本（按 D 命名），按站点填充常量与解析函数；App 加密接口站按 `references/sample-crawler.md` 替换请求 / 解密 / 播放段。
4. **构建**：`python scripts/build_json.py --title <标题> --engine <engine.js> --ui <ui.js> --push <push.js> --out <网站名>-海阔视界.json`，自动写死三项硬编码、去注释、注入水印。
5. **自测与交付**：另建 `<网站名>-海阔视界-selftest.js` 跑通 `scripts/selftest.js`；按 `references/delivery-rules.md` 逐项给 PASS / FAIL，任一 FAIL 不得交付。

## 资源索引

| 文件 | 用途 |
| --- | --- |
| `assets/samples/瓜子影视-海阔视界.json` | 唯一基准样本原文（含注释，仅作参照 / 反例） |
| `assets/samples/瓜子影视-python爬虫.zip` | 同协议 TVBox / catvod Python 实现对照 |
| `assets/samples/tg-lingfeng-watermark.png` | 用户示例图等价的水印规格示意图（自绘，无第三方内容） |
| `assets/engine_base.js` | 零注释引擎基准：从样本 `gz.js` 去注释、修反例得到 |
| `assets/ui_base.js` | 零注释 UI 基准：样本 `uir.js` 契约 + `BRAND_TEXT` / `brandMark` / `stampItems` 水印冻结块 |
| `assets/push_base.js` | 零注释 TVBox 推送子页基准 |
| `references/sample-framework.md` | 28 键、pages 三页、UI 数据契约、col_type 全集、真机实测坑与反例清单 |
| `references/sample-crawler.md` | AES-CBC + RSA + MD5 签名 multipart、设备会话、5 个接口、播放链路、parse=0 直连与播放源 |
| `references/brand-watermark.md` | 水印冻结规格、字段映射、禁止事项、未验证项 |
| `references/delivery-rules.md` | 五铁律 + 框架 + 水印 + 线路 + 零注释验收清单 |
| `scripts/extract_rule.py` | 样本拆解器 |
| `scripts/build_json.py` | JSON 构建器 |
| `scripts/selftest.js` | 独立自测器（静态断言 + Rhino stub 动态跑） |
| `commands/海阔视界小程序.md` | 斜杠命令定义 |
