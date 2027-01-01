---
name: movie-spider
description: 编写影视爬虫 Python Spider（TVBox / 影视仓 / OK影视 / 猫影视 / fongmi 通用），从站点 URL 产出单个零注释、多壳兼容的交付 py 文件。当用户说「写影视爬虫」「写个爬虫源」「写 XXX 的爬虫」「/影视爬虫」并给出站点 URL 或域名，或要求仿写、移植、修复某站 TVBox py 爬虫时使用。官网一级分类全量且只写导航，所有子分类及其他筛选维度写进所属一级分类的筛选器（组内选项全量、随分类动态变化、无选项的空组不渲染）；测试代码外置、交付文件零注释、所有卡片强制写入 TG-灵风 品牌角标（Base64 冻结）；交付前跑 5 个主 API 自测。
agent_created: true
---

# 影视爬虫

## Overview

把一个影视站点写成单个 Python Spider 文件，同时适配 FongMi 系（影视仓 / OK影视 `com.fongmi.android.oktv|tv`）、TVBox 系、猫影视系。核心策略：不判断壳类型，用六层兜底覆盖差异。所有卡片强制写入 `TG-灵风` 品牌角标（铁律 4 冻结项）。交付前用独立自测脚本跑 5 个主 API、语法检查与品牌水印断言。

## 触发铁律

调用命令：`/影视爬虫 <站点URL>`。也可直接说「写 `<URL>` 的影视爬虫」，命中同一套任务流。

命中触发词（通常后跟 URL 或域名）立即执行完整任务流，**不反问、不确认、不谈方案**。唯一例外：站点完全无法访问（多 host、多 UA、curl 与 Node fetch 全部失败）——如实报告并列出已尝试清单。curl 被拦（如 TLS 指纹 exit 35）不算不可达，必须换 Node `fetch`（桌面 Chrome UA）重试后才可下结论；实测 gzxxltz.com 即 curl exit 35、Node fetch 200。

输入约定：

- 必填：站点 URL 或域名。
- 可选：目标壳、交付路径、特殊约束（官网筛选维度分组 / 清晰度线路 / 代理方式 / 加密播放链路）。缺省按默认值执行，不追问；筛选分组以官网面板为准，禁止自造。
- 默认值：一个 py 兼容多壳；导航与筛选器全量照抄官网分类树——一级分类全量且只设为导航，**所有子分类写进所属一级分类的筛选器**，其他筛选维度也按**每个一级分类各自**的官网面板一组一行、组内选项全量；不同分类的组独立采集、随官网变化，不套固定模板，某维度无选项时不生成该组（禁止只有「全部」的空行）；产出文件一律落盘工作区根目录。
- 命名规则：用户未指定文件名时，所有产出文件一律按站点名命名——交付 `<站点名>.py`、自测 `<站点名>_selftest.py`、分类树 `<站点名>_categories.json`、缓存样本 `<站点名>_cache_<md5>.txt`。

## 品牌水印（铁律 4 · 冻结项）

所有交付文件强制写入 `TG-灵风` 品牌角标，**以后写任何站都带**，不可删除、替换、参数化或按站点关闭。除非用户本人明确给出新品牌文本，否则一律原样保留。

- 角标由 `vod_remarks` 渲染，目标位置为**封面图片内部底部**（白字叠在封面像素上，不是封面下方独立横条）：原备注非空时 `TG-灵风 · <原备注>`，为空时 `TG-灵风`；`vod_pic` 只放封面原图 URL，不改图片像素、不合成图片水印。
- 封面内部底部居中：白色文字水平居中、贴底不裁切，无背景色条、无独立图标；角标文本必须单行、无前导/尾随空白、无填充空格、无换行，品牌在前原备注在后。位置由壳主题渲染，爬虫 API 无位置字段，详见 `references/brand-watermark.md`。
- 品牌文本在交付 `.py` 内**只能以 Base64 常量** `_BRAND_B64 = "VEct54G16aOO"` 存在，运行时 `base64.b64decode(...).decode("utf-8")`；全文禁止出现明文品牌。
- 骨架内置 `_brand()` / `_brand_mark()` / `_stamp()` 与末尾 `_bind_brand()` 类方法包装器，属冻结块；五个返回卡片的 API 出口 `return _stamp(...)` 一律保留。
- **目标效果基准图**：`assets/brand_watermark_preview.png`（现行唯一位置基准）——白色 `TG-灵风` 文字叠在封面图片内部底部、水平居中、无背景色条、无独立图标；`assets/brand_watermark_preview.png` 是同屏示意图，由 `scripts/gen_brand_preview.py` 按新位置生成，展示三种角标格式。2026-11-05 的「封面下方绿色横条 + 蝴蝶图标」版本已废弃，不再作为基准。位置与样式由壳主题渲染，爬虫只提供 `vod_remarks` 文本；冻结块不因位置基准变更而改动。
- 详见 `references/brand-watermark.md`；违反任一条即交付不合格。

## 标准任务流（5 步，按序执行）

### 1. 侦查站点与提取分类树

- 抓四类页面落盘工作区：列表页、搜索页、详情页、播放页，统一 `<站点名>_cache_<md5>` 命名（与自测 stub 读取名一致）。curl 被 TLS 指纹拦截时换 Node `fetch`（桌面 Chrome UA）。
- 认站型：MacCMS / 苹果CMS（`var maccms=`）、MacCMS macplus 重写模板（`macplus-*` class + `/vodtype` `/vodshow` `/vodsearch` `/vodplay` 伪静态路由，筛选为固定 12 段槽位，详见 `references/api-contract.md` 实测档）、Vue/React SSR（`_ROUTER_DATA` / `__NUXT__`）、静态 HTML、第三方播放器 iframe、CF challenge、加密播放（AES / m3u8 / CENC）。详见 `references/site-recon.md`。
- 提取官网真实分类树：全量一级分类 + **逐个一级分类各自的全部子分类与其他筛选维度**。子分类单独存为该一级分类的 `subcategories`（`key` / `name` / 全量选项 + 真实参数值），其他筛选维度存入 `groups`；子分类筛选组不得省略、不得塞进 `class`，无子分类时记 `subcategories: null`。按官网顺序落盘 `<站点名>_categories.json`，作为导航与筛选器的唯一数据源及验收比对基准。不同分类的组数 / 组名 / 选项随官网变化，禁止跨分类复制组或套固定模板；该分类不存在的维度不登记，某维度官网无选项记 `value: []`（仅记录、生成 `filters` 时跳过）；官网分类增减时重跑本步刷新该文件。禁止自造维度、禁止把维度名拼进选项名、禁止把多维度压成单个「分类」组；逐条实测选项的真实路径 / 参数与可用性，结果只用于 URL 拼接与兜底，不得据此删减分组或选项；面板中不存在的失效参数不得写进筛选器。
- 站点存在验证码 / TLS 指纹对抗 / 加密播放时，先按 `references/site-recon.md` 处理反检测链路，再进入第 2 步。

### 2. 生成交付文件

- 从 `assets/spider_skeleton.py` 复制骨架，按站点填充；`CATEGORY_TREE` 必须填入 `<站点名>_categories.json` 的全量内容（`type_id` / `type_name` / `subcategories` / `groups`，组内 `key` / `name` / `value` 一项不少、顺序不变），每个 `type_id` 的 `subcategories`、`groups` 及选项 list 独立、不共用同一对象。骨架 `homeContent` 会把非空 `subcategories` 作为子分类筛选组置于其他维度之前，并跳过无选项组，不得删改；骨架已含六层多壳兜底，详见 `references/shell-compat.md`。
- 导航按铁律 1：官网一级分类全量、按官网顺序写入 `homeContent` 的 `class`（`type_id` / `type_name` 原样照抄），顶部「分类」行由 `class` 渲染，一级分类不在筛选器里重复，**子分类也不得进入 `class`**。筛选器按铁律 1 分组：`filters[type_id]` 一个对象数组，先将该一级分类的 `subcategories` 生成为子分类筛选组，再按该分类官网面板把其他维度一组一行（`key` / `name` 取官网真实值）；组内 `value` 首项「全部」+ 空值、其后全量子分类或维度选项按官网顺序；`n` 只写纯选项名（`国产剧` / `喜剧` / `内地` / `2026`），禁止 `按栏目:` `按类型:` `按地区:` 前缀，禁止子分类与类型 / 地区 / 年份混组。子分类与其他维度随官网 / 一级分类动态变化：不同 `type_id` 的组数、组名、选项各自独立，禁止套同一份固定模板；某维度无真实选项时**不生成该组**，绝不输出 `value` 只有「全部」的空组（壳会渲染成空行），该分类完全无子分类和其他维度时 `filters[type_id] = []`。每个一级分类、每个筛选组建**独立** list。`categoryContent` 从一级分类的 `subcategories` 与各 `groups` 按 `key` 逐个解析 `extend`、多组同时生效；旧 `base/sub` tid 仅作兼容输入，不得据此把子分类写回导航。禁止以「无数据 / 点进去空 / 不能播放 / 参数失效」为由删减官网一级、子分类、维度组或选项；「官网本来就没有该维度 / 选项为空」不属删减。
- API 契约与返回字段见 `references/api-contract.md`；播放出口必须直连优先 + 三层兜底：`playerContent` 先调 `_extract_direct` 提取播放直连（`parse:0` 直链 + 播放源 header），提取不到再依次壳代理 → 本机 Range 流 → `parse:1` WebParse。
- 网络层用 `requests`，**禁止依赖壳的 `self.fetch`**；播放环节先从播放页提取直连地址与播放源（`player_aaaa` / iframe / source / 正则 `.m3u8` `.mp4`，详见 `references/api-contract.md` 直连提取规则），直链 `parse:0` 直接返回；所有播放线路完整捕获，禁止过度过滤删除。
- 交付文件零注释（铁律 3），测试代码零入交付文件（铁律 2）。
- 品牌水印（铁律 4）：原样保留 `_BRAND_B64` 常量、`_brand()` / `_brand_mark()` / `_stamp()` 冻结块、五个 `return _stamp(...)` 出口与末尾 `_bind_brand()`；所有卡片经 `_item()` 或 `_brand_mark()`，禁止明文品牌。

### 3. 独立自测

- 复制 `scripts/selftest_template.py` 到工作区另存 `<站点名>_selftest.py`，改 CONFIG（含 `site`）后运行。
- 必测 5 个主 API：`homeContent`、`categoryContent`、`detailContent`、`searchContent`、`playerContent`；外加 `python -m py_compile` 语法检查、直连层静态断言 `direct_source`（`_extract_direct` 定义 + `playerContent` 调用 + `http(s)` 前缀守卫 + 双 parse 分支）、品牌水印 `brand_source` / `brand_runtime` 与 5 主 API 逐卡片角标断言。
- 网络不通时用落盘 `<站点名>_cache_` 样本走 stub 模式；stub 取样顺序：工作区 `<站点名>_cache_<md5>` 优先，缺失时回退 `fixtures/` 同名样本（`MANIFEST.json` 查 URL 映射，仅限命中同模板的站点）；断言真实字段（一级分类数、子分类数、各分类筛选组数、选项数、列表非空、分页、播放出口），并用 `<站点名>_categories.json` 逐项比对 `class` 与 `filters`（一级 id / 名称 / 顺序，子分类独立成组且在其他维度之前，各组 key / 组名 / 顺序、选项名 / 值 / 顺序、无缺项无多项），另断言 `class` 无子分类、`empty_groups=0`（无只有「全部」的空组）、选项名不含 `:` / `：`（防维度前缀混入）、各分类组集合不被替换成同一模板，禁止只验「函数不报错」。
- 失败按「根因 → 代码 → 重跑」闭环迭代，直到全 PASS。

### 4. 逐条验收

按 `references/delivery-rules.md` 的清单复核四条铁律（含品牌水印冻结项）与六层骨架，逐项给 PASS / FAIL。

### 5. 交付

- 交付单个零注释 `.py`、独立自测脚本、验证表（逐 API PASS/FAIL、根因与修复）。
- 每次交付或修复蜘蛛后，自动串行跑全量批量回归（全部已交付蜘蛛自测），结果随交付一并汇报；失败须区分已知挂、出网受限误报与真故障，不先下结论。
- 不在交付文件内附说明、示例或 README；说明只出现在对话回复里。

## 硬性规范

1. 四条交付铁律为强制验收项，违反任一条即交付不合格，详见 `references/delivery-rules.md`。
2. 六层多壳兜底一层都不能省，详见 `references/shell-compat.md`；播放出口直连优先：`_extract_direct` 必须实现并首先被 `playerContent` 调用，直链 `parse:0` 返回；`getProxyUrl()` 存在时**保留壳自带 `do=py`**，只追加业务参数。
3. 所有可选钩子必须存在且返回中性值，防壳回调 AttributeError。
4. 缓存目录逐个试写，禁止硬编码单一 Android 路径。
5. 技能内所有 `.py` 文件（骨架、自测模板、交付文件）同样零注释；Markdown 说明文档不算代码注释。
6. 品牌水印为冻结项：`_BRAND_B64` 常量、`_brand()` / `_brand_mark()` / `_stamp()`、五个 `_stamp(...)` 出口与 `_bind_brand()` 包装器不得删除、改名、参数化或替换；任何站点一律保留，详见 `references/brand-watermark.md`。
7. 分类全量与分组硬规则：官网一级分类全量、按序且只进 `class`；**所有子分类必须写进所属一级分类的 `filters[type_id]`，独立作为子分类筛选组，禁止写进 `class`**；其他官网筛选维度按该一级分类各自面板一组一行，组名 / key / 全量选项按序照抄，每组首项「全部」空值、选项名不带维度前缀。子分类与其他维度随官网分类动态变化：各 `type_id` 的组独立采集、禁止跨分类套同一模板；某维度无真实选项时不生成该组，绝不输出 `value` 只有「全部」的空组，该分类完全无子分类和其他维度时给空数组。禁止把子分类与其他维度压成单个「分类」组、禁止混合组、分类树之外不设维度；任何删减、合并、重排官网一级分类、子分类或维度组均判铁律 1 FAIL，详见 `references/api-contract.md` 与 `references/site-recon.md`。

## 资源索引

| 文件 | 用途 |
|---|---|
| `assets/spider_skeleton.py` | 零注释交付骨架，复制后按站点填充 |
| `assets/brand_watermark_preview.png` | 品牌水印现行目标位置基准（真实壳截图，2026-11-06） |
| `assets/brand_watermark_preview.png` | 新位置同屏示意图（生成脚本重跑覆盖，非基准截图） |
| `assets/filter_groups_preview.png` | 筛选器分组样式目标效果图（一组一行 + 旧样式废弃对照，非真实壳截图） |
| `scripts/selftest_template.py` | 独立自测脚本模板，5 主 API + 分类树分组全量 `tree_match` 断言（含防维度前缀）+ 品牌水印断言 + stub/live 双模式 |
| `scripts/gen_brand_preview.py` | 新位置示意图生成脚本（Pillow + 微软雅黑，零注释，输出到 assets） |
| `scripts/gen_filter_preview.py` | 筛选器分组效果图生成脚本（零注释，实跑重生成 `assets/filter_groups_preview.png`） |
| `fixtures/` | 已验证站点原始 HTML 样本（`MANIFEST.json` 记录 URL→文件映射），当前收录 macplus 模板站 gzxxltz.com 全链路样本；新站命中同模板时可直接取用作 stub 回放与正则回归 |
| `references/shell-compat.md` | 六层多壳兼容骨架（源自红果.py 实测） |
| `references/api-contract.md` | TV shell API 契约、导航与筛选器分组全量规则、站点路由实测档（macplus vodshow 12 段槽位表）、播放出口直连优先 + 三层兜底与直连提取规则、返回格式 |
| `references/site-recon.md` | 站点侦查、分类树与筛选维度分组提取、反检测要点 |
| `references/brand-watermark.md` | 品牌水印冻结铁律、Base64 常量、五个出口、验收方法 |
| `references/delivery-rules.md` | 四条铁律与逐条验收清单 |

## 请求头硬规矩
- `Accept-Encoding` 只写 `gzip, deflate`，**永不声明 `br`**：双壳 Chaquopy 无 brotli，源站回 Brotli 压缩时壳内解不开、乱码整站没数据，VM 有 brotli 测试器会假 PASS（真机实证）。session 头与单请求头两处都查。
- home 冷启动有界等待（≤6 秒）带真实 `list` 返回，不秒回空 list（部分壳不调 homeVideoContent）；charset 缺失/latin-1 强制 utf-8。
