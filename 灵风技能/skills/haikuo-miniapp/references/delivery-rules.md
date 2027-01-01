# 交付验收清单

用户 2026-11-05 19:24 钦定五铁律、23:19 裁决从头重建：**严格执行、必须服从、不可协商**。违反任一条即交付不合格。任何 FAIL 不得交付。

## 0. 用户钦定五铁律（最高优先级）

| # | 原文 | 验收 |
| --- | --- | --- |
| 1 | 类别（视频）、小程序作者（TG-灵风）、小程序分组（影视）三项都写死 | `type=video` / `author=TG-灵风` / `group=影视`，无例外 |
| 2 | 测试代码不写入交付文件，可以用另外文件写 | 交付 JSON 与全部 JS 字段零测试函数 / mock / 桩；另建 `<网站名>-海阔视界-selftest.js` 并跑通 |
| 3 | 没要求情况下产出的文件，文件名称按网站名称命名 | 全部产出以 `<网站名>-海阔视界` 为基名，两段俱全 |
| 4 | 都不需要写注释 | 交付 JSON 内全部 JS 字段、引擎 / UI 工作副本、外置自测脚本、技能内 `.js` / `.py` 零注释；Markdown 文档不算代码注释 |
| 5 | 以上严格执行，这是铁律必需服从 | 执行元规则，不单列验收项；与旧记忆 / 样本惯例冲突以本节为准 |

## 1. 框架与脚本（以样本为准）

| 检查 | PASS 条件 |
| --- | --- |
| 顶层字段 | 28 键齐备；入口 `find_rule` / `detail_find_rule` / `searchFind` / `search_url` 与样本一致；空位字段为空 |
| 三项硬编码 | `type` / `author` / `group` 写死值，不继承样本 |
| pages | JSON 编码字符串、3 项 `gz` / `uir` / `push`，`rule` 以 `js:` 开头，各带 `col_type=movie_3` 与 `name` |
| 双模块导出 | `gz` 用 `$.exports = X` 只取数；`uir` 用 IIFE + `$.exports = UI` 且 `setResult(d)` 收口 |
| UI 契约 | `renderHome` / `renderSearch` / `renderDetail` 三函数存在且参数符合 `references/sample-framework.md` 第 3 节 |
| 分区 / 分类标题行 | 单个 `text_1` 纯文本，零 HTML、零 `url`、零 `scroll_button`、零 `▍`（线路标题不适用，见第 3 节） |
| 纯文本零 HTML | 所有 `text_*` / `scroll_button` 的 `title` 无 `<b>` / `<font` / `<small` / `<span` / `&nbsp;`；富文本只在 `rich_text` |
| 分类与筛选 | 一级分类与官网实测一一对应；每个一级下全部子分类进筛选器；状态只存选项序号（纯 ASCII） |
| 零注释 | 全部 JS 字段零注释命中 0 |
| 语法 | 三页 `node --check` 全 PASS |

## 2. 水印（23:19 示例图）

| 检查 | PASS 条件 |
| --- | --- |
| 品牌常量 | `BRAND_TEXT = 'TG-灵风'` 存在 |
| 冻结块 | `brandMark` / `stampItems` 存在，行为符合 `references/brand-watermark.md` 第 2 节 |
| 承载字段 | 水印写在卡片 `desc`，不是标题 / 导航 / 独立行 |
| 出口覆盖 | `stampItems` 覆盖首页两分支、搜索、详情、banner |
| 运行时 | 自测器输出的所有卡片 `desc` 以 `TG-灵风` 开头；幂等、单行纯净 |
| 旧方案清零 | `registerTask` / `unRegisterTask` / `updateItem`（水印相关）/ 帧色 / `✦ ✧ ✳` / `coverWatermark` / `brandTargets` 零命中 |
| 位置唯一 | 品牌文本只在 `author` 与 `desc` 水印链出现 |

## 3. 爬虫与线路

| 检查 | PASS 条件 |
| --- | --- |
| 线路完整 | 全部云播 / 清晰度 / 线路 / 分集收录；无「试到第一个可用就 break」 |
| 线路完整 | 引擎 `gz` 全量返回 `lines: lines`，不丢线路、不 break |
| 播放直连（parse=0）与播放源（10:48 用户指令） | 引擎有 `_playUrl`；成品 url 以 `http(s)` 开头、末尾 `#isVideo=true#`；`toast://解析失败` 不带直连标记；`_playUrl` 幂等（重复调用不叠加标记 / header）；`episodes[].source` 存在且等于该 `lines[].name`；顶层 28 键无 `parse`、代码零命中 `#parse=0#`；运行时 `_playUrl('http://x/a.m3u8')` 以 `#isVideo=true#` 结尾，`_playUrl('')` / `_playUrl('video://x')` 返回空串 |
| 全部线路集数展开（09:04 用户指令） | `renderDetail` 段**零命中** `var cur = parseInt(getMyVar('sd_line'` / `if (li2 !== cur) continue;` / `lines[cur]`；`for (var li2 = 0; li2 < lines.length; li2++)` 遍历全部线路，每条线路都有名称行 + 该线路**全部**带 `url` 的选集项；运行时 `setResult` 输出的选集数等于所有 `lines[].episodes` 之和，且不随 `sd_line` 变化 |
| 线路名称行纯文本 | 全部线路名称行都输出且 `col_type='text_center_1'`；**全部零 `url`**、零 HTML、零选中态；不新增 `scroll_button` 行、不新增 `pages` 子页 |
| 线路标题居中（23:55 用户指令） | 每条线路名称行 `col_type='text_center_1'`，全部线路一致；纯文本零 HTML、零 `extra` 自造 `align` / `gravity` 字段；运行时 `setResult` 输出中线路行全部为 `text_center_1` |
| 单集居中 / 多集不变（00:13 用户指令） | `eps.length===1` 的选集项 `col_type='text_center_1'` 且保留 `url`；`eps.length>1` 仍为按集数取 `text_5/4/3/2` 的原始网格；无空占位元素、无自造对齐字段 |
| 详情页无线路切换按钮行（00:29 用户指令） | `renderDetail` 段无 `names.length > 1`、无线路名 `scroll_button`、无 `✓ ` 选中态；运行时输出无线路名 `scroll_button` 元素；正倒序按钮行仍保留。09:04 后详情页段应零命中 `sd_line`（`sd_line` 不由 UI 读取；首页导航的重置写入不计入详情页段） |
| 详情封面本地图不拼后缀（2026-12-21 真机截图确证） | `renderDetail` 仅 `http(s)` 图拼 `@Referer=` / `#.jpg#`；`file://` 本地解密图 `pic_url` / `url` 原样返回，运行时断言 file 图无后缀、http 图有后缀；封面解密优先 WebP 变体，变体失败回退原图，单路异常不中断，magic 校验后写缓存 |
| 加密链路 | App 加密站按 `references/sample-crawler.md`：multipart 手工拼、RSA 解 `keys` → AES 解 `response_key`、设备会话常驻 |
| 失败兜底 | 无解析结果保留 `toast://解析失败`，不伪造地址 |
| 分类实测 | 分类维度来自官网实测，不是样本写死常量 |

## 4. 自测与交付

| 检查 | PASS 条件 |
| --- | --- |
| 自测脚本 | 独立文件 `<网站名>-海阔视界-selftest.js`，`scripts/selftest.js` 跑通且 0 FAIL |
| 动态跑 | Rhino stub 下 `home` / `search` / `detail` 可执行，`setResult` 收到数组 |
| 文件命名 | 按 `<网站名>-海阔视界` 基名 |
| 验证表 | 在对话回复中给出，不落盘；用户要求落盘时用 `<网站名>-海阔视界-report.md` |
