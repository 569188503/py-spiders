# 瓜子影视样本：框架与脚本（唯一基准）

全部结论从 `assets/samples/瓜子影视-海阔视界.json` 的 `pages` 三份 `rule` 逐行抽出。样本原文 40903 B，SHA256 `0e3bcced6d6378bccd9dc8f05e08c8a32185ad6cf86dfc75b9ef536354c8ac38`。

## 1. 顶层 28 字段

| 组 | 字段与值 |
| --- | --- |
| 身份 | `title=瓜子影视`、`author=海豚🐬TG @hshsjk9`、`version=20261021`(int)、`url=hiker://empty`、`icon=https://gz360.tv/favicon.ico`、`type=video`、`group=影视`、`ua=mobile` |
| 入口 | `find_rule=js:$.require("gz").home()`、`detail_find_rule=js:$.require("gz").detail()`、`search_url=hiker://empty?kw=**`、`searchFind=js:putMyVar('keyword', MY_KEYWORD\|\|getParam('kw'));$.require("gz").search()` |
| 展示 | `col_type=movie_3`、`detail_col_type=text_3`、`sdetail_col_type=*` + `sdetail_find_rule=*` |
| 空位 | `preRule` / `proxy` / `last_chapter_rule` / `class_name` / `class_url` / `area_name` / `area_url` / `sort_name` / `sort_url` / `year_name` / `year_url` 全空 |
| pages | JSON 编码字符串，3 项，每项带 `col_type=movie_3` 与 `name` |

三项硬编码写死 `type=video` / `author=TG-灵风` / `group=影视`；样本 `author` 是反例。

`searchFind` 只把关键词写进规则级变量，实际搜索在 `gz.search()`；搜索框用 `$(hiker://empty?page=fypage&kw=...).rule(...)` 开子页。

## 2. pages 三页

| page | 行数 / 字节 | 导出 | 职责 |
| --- | --- | --- | --- |
| `gz` | 553 / 22158 | `$.exports = X` | 只取数：Java 桥、加解密、设备会话、请求核心、数据整形、`home/search/detail`；不 `setResult` |
| `uir` | 333 / 12714 | IIFE → `$.exports = UI` | `renderHome/renderSearch/renderDetail` + `navs/filters/banner/pageBtns/setDesc/tvboxUI/sectionTitle`，`setResult(d)` 收口 |
| `push` | 41 / 1363 | 无 | `hiker://page/push?pushurl=` → `request(tvip+'/action', body='do=push&url=...')`，IP 存 `hikertvboxset` |

## 3. UI 数据契约

```
renderHome({navs, sections|listItems, filters, page, hasMore, clsName, banner, search})
renderSearch({items:[{title,pic,desc,url}]})
renderDetail({poster, intro, meta, referer, lines, lineNames, curLine, sortable, tvboxShow, tvbox})
```

输出元素：`{title, pic_url, desc, url, col_type, extra}`，由 `setResult(d)` 收口。

引擎侧播放数据契约（10:48）：`lines[].name` 为播放源名称；`lines[].episodes[]` 为 `{name, url, source}`，`url` 是 `parse=0` 直连（末尾 `#isVideo=true#`），`source` 是该集所属播放源名称。UI 只消费 `name` / `url`，`source` 不进输出元素；顶层 28 键无 `parse` 字段。

## 4. 样本 UI 真实写法

| 组件 | 样本写法（去注释后保留） |
| --- | --- |
| 导航 | `UI.navs(d, navs, current)`：`scroll_button` 胶囊，选中 `extra.backgroundColor=PINK(#FFE3E8)`、未选 `GRAY(#F2F2F2)`；点击 `lazyRule` → `putMyVar('sd_cls', id)` + `clearMyVar('sd_filter')` + `putVar('sd_filter','{}')` + `putMyVar('sd_page','1')` + `refreshPage(true)`；末尾 `line_blank` |
| 筛选 | `UI.filters(d, filters, 'sd_filter')`：**每维一行** → 行首标签 `scroll_button`（`backgroundColor:''`）→ 各选项 `scroll_button`（选中 `✓` + PINK / 未选 GRAY）→ `blank_block`；状态 `getVar/putVar('sd_filter')` **只存选项序号（纯 ASCII）**，点击 `lazyRule` → `putVar` → `putMyVar('sd_page','1')` → `refreshPage(true)`；末尾 `line_blank` |
| 分区标题 | `UI.sectionTitle(d, title, icon, url)`：样本用 `col_type:'text_icon'` + 空 `pic_url`（右侧绿色圆点占位）。**真机结论**：改为单个 `text_1` 纯文本，零 HTML、零 `url`、零 `▍`（仅分区 / 分类标题；详情页线路标题见下行，改用 `text_center_1` 居中） |
| 搜索框 | `col_type:'input'` + `extra.onChange` / `defaultValue`，`page=fypage` 开子页 |
| 分页 | `UI.pageBtns`：`text_center_1` + `lazyRule` 改 `sd_page` + `refreshPage(false)` |
| 轮播 | `UI.banner`：`pic_1_card` + `registerTask` / `updateItem`，失败 `unRegisterTask` |
| 详情页 | 大封面 `movie_1_vertical_pic_blur` + 仅 `http(s)` 图拼 `pic + '@Referer=' + referer` / `pic + '#.jpg#'`，`file://` 本地解密图原样返回不拼后缀（拼后缀破坏本地路径致详情封面空白，2026-12-21 真机截图确证）；封面解密优先 WebP 变体、失败回退原图、`meta` 用 `text_1` 独立行、简介 `UI.setDesc` 用 `rich_text` 折叠、正倒序 `scroll_button`（保留）、**线路切换 `scroll_button` 按钮行已整体删除**（00:29）、**每条线路名称行 `text_center_1` 居中**（23:55：纯文本零 HTML、零 `extra` 对齐字段，全部线路一致）、**单集选集 `eps.length===1` 也用 `text_center_1` 居中，多集保持不变**（00:13）、选集多集仍按集数 >50/>20/>8 取 `text_5/4/3/2`、**全部线路集数全部展开**（09:04：遍历全部 `lines[]`，每条线路先输出零 `url` 的居中名称行，再输出该线路**全部** `episodes`；无 `cur` / `sd_line` 读取、无 `continue` 跳过、无名称行切换 `url`；08:12 单线路方案作废；引擎仍全量返回 `lines`） |
| 推送 | `UI.tvboxUI`：`scroll_button` 开关 / 设 IP / 推送当前页 |

**col_type 全集（样本 + 同类样本统计）**：`movie_1/2/3`、`movie_1_vertical_pic_blur`、`scroll_button`、`text_center_1`、`text_1/2/3/4/5`、`text_icon`、`line/line_blank`、`blank_block`、`rich_text`、`input`、`pic_1_card/pic_1_full`、`list_1`、`icon_round_small_4`、`flex_button`、`card_pic_1`。

`extra` 已见键：`id` / `backgroundColor` / `textSize` / `lineSpacing` / `lineVisible` / `gradient` / `height` / `img` / `textColor` / `onChange` / `defaultValue`。**无 `align` / `gravity` / `overlay` / `position`**，不得自造。

## 5. 真机实测坑（历史截图确证，必须遵守）

1. `text_1` / `text_2` / `text_center_1` 等纯文本 `col_type` 的 `title` **不解析 HTML**：拼 `<b>` / `&nbsp;` / `<span style>` / `<small>` / `<font color>` 会逐字打印成乱码（20:34 截图）。富文本只用 `rich_text`（样本 `UI.setDesc` 已验证可解析 HTML）。
2. `col_type:'scroll_button'` 的横向按钮行会被壳**固定补一个右侧 `>` 展开箭头**，代码里不存在、删字段无效；该行还会把下方 `movie_3` 封面网格撑偏（22:23 截图）。分区 / 分类标题行不得用 `scroll_button`；详情页线路切换 `scroll_button` 行已于 00:29 整体删除（与线路标题重复且壳补 `>` 箭头），仅正倒序按钮行保留。09:04 复核：线路集数全部展开后不需要切换入口，名称行一律零 `url`，仍不新增任何行、不使用 `scroll_button`，因此不会触发补箭头。
3. `extra.textSize: 5` 在 `scroll_button` 上**真机不生效**（与 15 渲染同大，22:23 截图）。不得宣称字号已缩小。
4. 壳顶部「热播影视 / 瓜子影视 / 低端影视」是**壳自带的源切换 tab**，`setResult` 改不到；分类按钮行末尾的 `›` 是壳对横向按钮行的固定补充，都不是小程序代码产物。
5. 线路标题居中只能用样本已有的 `text_center_1`（23:55 真机截图：`text_1` 左对齐不合要求）；纯文本 `col_type` 不解析 HTML、`extra` 无 `align` / `gravity`，因此不得用 HTML `text-align` 或自造对齐字段实现居中。分区 / 分类标题仍用 `text_1`，两者互不替代。00:13 真机截图补充：单集选集（如「HD中字」）在 `text_2` 两列网格里只占左半格，改为 `eps.length===1` 时用 `text_center_1` 居中；多集两列铺满的网格**保持不变**，不得补空占位元素凑列。
6. **壳把详情页全部带可播放 `url` 的选集项按 `setResult` 顺序串成一个播放列表**（08:12 播放器截图：集数条出现「第18集 第19集 第01集 第02集 第03…」，即 A 线路末尾紧接 B 线路开头），播放器的「上一个 / 下一个 / 列表」会跨线路跳；壳**没有**按线路分组播放列表的 `extra` 字段。官方 `layout-design.md` 10.7 因此把「多线路重复列出所有剧集」列为缺陷，本地 50 个成熟样本也用 `lines[cur]` 单线路渲染。**但 09:04 用户真机裁决优先**：单线路展开导致「线路：共4条」下只有第 1 条线路有集数、其余 3 条只剩居中空标题，用户明确要求「线路集数要全部展开来」。因此本技能**按用户裁决全展开并接受播放器串集**；08:12 的「唯一可行解是单线路」结论作废，不得据此擅自改回。若日后要求「全展开 + 不串集」，必须先取得壳按线路分组播放列表的字段依据，不得自造 `extra` 键。

## 6. 反例清单（样本里不得照抄的做法）

| # | 样本做法 | 本技能要求 |
| --- | --- | --- |
| 1 | `author=海豚🐬TG @hshsjk9` | 写死 `TG-灵风` |
| 2 | 三页 JS 共 32 处注释（gz 18 / uir 11 / push 3） | 交付零注释；样本只归档 |
| 3 | 分类 / 地区 / 排序 / 年份写死，未见官网实测记录 | 官网实测分类树，一级进导航、全部子分类进筛选 |
| 4 | 云播 id `2→1→3` 试到第一个可用就 break，只建一条 line | 线路完整捕获，每个 cloud id 各建一条 line |
| 5 | 详情页硬编码只渲染 `lines[0]`，其余线路数据丢弃 | 引擎全量返回 `lines`，UI 遍历全部 `lines[]` 把**每条线路集数全部展开**（09:04）；禁止只渲染 `lines[0]` / `lines[cur]`、禁止跳过其余线路（08:12 单线路方案作废） |
| 6 | 纯文本按钮 title 拼 `<b><font>` 与 `\u2018\u2018\u2019\u2019` 前缀 | 纯文本按钮零 HTML、零乱码字符；选中态靠 `✓` + `backgroundColor` |
| 7 | `getVar/putVar` 与 `getMyVar/putMyVar` 混存筛选状态 | 状态只存选项序号（纯 ASCII）；`putVar` 可用性真机待验证，生成新源时优先实测 |
