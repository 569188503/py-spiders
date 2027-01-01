# TV shell API 契约

Python Spider 由 Chaquopy 执行，方法返回 dict（框架负责序列化）。四种类型见已装技能 `tvbox-fongmi-framework`（Java JAR / Python / QuickJS JS / Node.js）；本技能只产 Python。

## 方法表

| 方法 | 入参 | 必须返回 |
|---|---|---|
| `homeContent(filter)` | 壳传筛选配置 | `class`（`type_id` / `type_name`）、`filters`、`list` |
| `homeVideoContent()` | 无 | `list` |
| `categoryContent(tid, pg, filter, extend)` | `tid` 为一级分类 id；旧 `base/sub` 仅作兼容输入；`extend` 可 str(JSON) 或 dict，承载子分类及其他筛选组 | `page`、`pagecount`、`limit`、`total`、`list` |
| `detailContent(ids)` | ids 为 list 或单值 | `list[0]` 含 `vod_id` `vod_name` `vod_pic` `vod_remarks` `vod_content` `vod_play_from` `vod_play_url` |
| `searchContent(key, quick=False, pg="1")` | 不同壳签名不同，必须容忍 `quick` 与字符串 `pg` | 同 category |
| `playerContent(flag, id, vipFlags=None)` | flag=线路名，id=集 token | `parse`、`jx`、`playUrl`、`url`、`header` |
| `proxy(param)` / `localProxy(param)` | dict | `[status, content-type, bytes]` 三元组 |

## 品牌水印与卡片封面角标（铁律 4）

- `vod_remarks` 是壳渲染在**卡片封面图片内部底部**的角标文本（目标效果见 `assets/brand_watermark_preview.png`），FongMi / TVBox / 猫影视都认；`vod_pic` 只放封面原图 URL，不改图片像素、不合成图片水印。
- 每条卡片必须带 `vod_remarks`，值为 `品牌` 或 `品牌 · 原备注`（示例 `TG-灵风 · 3`）；原备注为空时只写品牌。
- 封面图片内部底部居中：目标位置是白字直接叠在封面像素底部、水平居中，无背景色条、无独立图标；`_brand_mark()` 把角标规范化为单行、无前后空白 / 填充空格 / 换行。位置由壳主题渲染，API 契约里没有 position / gravity / align 字段，详见 `references/brand-watermark.md`。
- 品牌由 `_brand()` 从 `_BRAND_B64` 解码，禁止明文硬编码、禁止从站点配置读取、禁止参数化、禁止按站点关闭。
- 所有含 `list` 的返回必须过 `_stamp(result)`：`homeContent` / `homeVideoContent` / `categoryContent` / `searchContent` / `detailContent`。`_stamp` 幂等，不重复叠加。
- 壳若另支持 `vod_tag` / `style` 角标字段，可附加同品牌文本；`vod_remarks` 为必选最小集，不得替代。
- 详见 `references/brand-watermark.md`。

## 导航与筛选器（铁律 1）

唯一数据源是官网真实分类树 `<站点名>_categories.json`：**一级分类全量且只设为导航；所有子分类写进所属一级分类的筛选器，其他筛选维度也按每个一级分类各自的官网筛选面板分组，一组一行，组内选项全量**。

分类树中每个一级分类使用 `subcategories` 保存子分类筛选组，使用 `groups` 保存其他筛选维度；无子分类时 `subcategories: null`，无其他维度时 `groups: []`。子分类组放在其他筛选组之前，不得进入 `class`，不得与其他维度混组，也不得为了套用旧格式把子分类复制到 `groups`。

「子分类随网站变动」= **按官网当前分类 / 当前一级分类动态生成**，不是随机打乱选项、不是硬编码一套跨分类共用的固定组：切换到某个一级分类时，壳显示该分类的全量子分类组，以及官网面板里真实存在、且至少有一个选项的其他维度组。官网分类有增减时重跑侦查步骤刷新 `<站点名>_categories.json`，不在运行时随机抽选项。

目标样式（组名取官网面板左侧标签，选项只写名称本身，每组单独一行）：

```
栏目：全部 国产剧 香港剧 台湾剧
类型：全部 喜剧 犯罪 动作
地区：全部 内地 韩国 日本
时间：全部 2026 2025 2024 2023
```

效果图见 `assets/filter_groups_preview.png`（含已废弃旧样式对照），可用 `scripts/gen_filter_preview.py` 重跑生成；该图为格式示意，组名 / key / 选项一律以目标站官网筛选面板为准，不是固定四组。

```python
class_list = [{"type_id": c["type_id"], "type_name": c["type_name"]} for c in CATEGORY_TREE]
filters = {}
for c in CATEGORY_TREE:
    groups = []
    source_groups = []
    if c.get("subcategories"):
        source_groups.append(c["subcategories"])
    source_groups.extend(c.get("groups", []))
    for g in source_groups:
        opts = [{"n": n, "v": v} for n, v in g["value"]]
        if not opts:
            continue
        values = [{"n": "全部", "v": ""}]
        values += opts
        groups.append({"key": g["key"], "name": g["name"], "value": values})
    filters[c["type_id"]] = groups
```

- `class` 按官网顺序收录全部一级分类，`type_id` / `type_name` 原样照抄，不增、不减、不合并、不重排。顶部「分类」行由 `class` 渲染，一级分类**不**在筛选器里重复成一组，**所有子分类不得进入 `class`**。
- `filters[type_id]` 是**筛选对象数组**：先把 `subcategories` 生成为独立的子分类筛选组，再把 `groups` 中每个官网维度生成一个对象，顺序与官网面板一致；`key` 取官网真实参数名，`name` 取官网面板分组名（栏目 / 类型 / 地区 / 时间 等）。子分类组使用其真实 key（例如 `class` / `cate` / 官网参数名），不得省略；禁止把子分类与其他维度合并成单个「分类」组，禁止自造维度。
- **按一级分类独立生成**：`CATEGORY_TREE` 里每个 `type_id` 的 `subcategories` 登记该分类全量子分类，`groups` 只登记该分类官网筛选面板里实际出现的其他维度，不同分类的组数 / 组名 / 选项可以不同。禁止给所有分类套同一份固定维度模板，禁止把某分类的组复制到另一个分类。官网该分类面板没有的维度不登记；该分类完全没有子分类和其他维度时 `filters[type_id] = []`（壳不渲染任何筛选行）。
- **禁止空组**：某维度在该分类下**没有任何真实选项**时不生成该组，即绝不输出 `value` 只有 `[{"n":"全部","v":""}]` 的对象——壳会把它渲染成只有「全部」的空行（用户 2026-11-06 截图实测：5 行筛选里前 3 行是这种空行）。分类树落盘时可保留空选项组作记录，但生成 `filters` 前必须过滤掉。
- 每组 `value` 首项固定 `{"n":"全部","v":""}`，其后按官网顺序收录该子分类或维度**全部**选项；`n` 只写选项本身（`国产剧` / `喜剧` / `内地` / `2026`），**禁止拼 `按栏目:` `按类型:` `按地区:` 之类维度前缀**，禁止把子分类、年份与类型 / 地区选项混进同一组；`v` 取官网真实参数值 / 路径段。
- 官网筛选面板中真实存在的维度与选项一律全量收录。仅**面板中不存在、由爬虫自造或历史遗留**的失效参数（`sort_type` / `gender` / `topic(cate_*)` / `background` / `setting` 等）才删除，不得拼进 URL 冒充筛选——路径分类多传参数会 404。
- 禁止以「实测 `total=0` / 无数据 / 点进去空 / 不能播放 / 播放页报错 / 参数已失效」为由删减官网一级分类、子分类、维度组或组内选项；实测结果只用于 `categoryContent` 的 URL 拼接、可用性标记与兜底。「官网本来就没有该维度 / 该维度选项为空」不属于删减，按上一条防空组规则处理。
- 每个一级分类、每个子分类组、每个其他维度组都建**独立** list，禁止共用同一对象（会互相污染）。
- `categoryContent` 里 tid 归一：先拆旧 `base/sub` → 查 `LEGACY_TID` 兼容老收藏/老壳缓存 → 未知 tid 兜底到默认一级分类；`extend` 按 `subcategories` 与 `groups` 声明的 `key` **逐个取值、多组同时生效**，每个 key 映射到官网真实参数，未选择的 key 不传空值，取值须属于该组的全量选项集合。子分类通过筛选器 key 传递；旧 `base/sub` 中的 sub 仅作兼容输入，可映射到子分类筛选值，参数型维度走 URL query，不得把子分类写回导航。
- 一级分类即使播放链路异常也保留在导航；播放异常按播放出口「直连优先 + 三层兜底」处理，不删导航项。

## 站点路由实测档：macplus 模板 vodshow 12 段槽位（命中即按此拼 URL）

MacCMS「macplus」重写模板（特征：`macplus-vodlist` / `var maccms=` 共存）的筛选路由是**固定 12 段** `/vodshow/{s1}-{s2}-...-{s12}.html`，槽位语义以官网页面 href 实测为准，逐槽验证后才能写进 `categoryContent`：

| 槽位 | 语义 | 实测有效的填充形态（gzxxltz.com，2026-11-06） |
|---|---|---|
| s1 | 分类 tid（导航只用一级 id；子栏目 id 由子分类筛选组传入） | 一级 `2`；选择子分类筛选时 `13` 等 |
| s2 | 地区 | `内地`（空筛选必须留空段） |
| s3 | 排序（`time`/`hits`/`score`，仅翻页 URL 出现） | `time` |
| s4 | 类型——**已废弃**，官方模板不再读该槽 | 传值返回 `total=0` 空列表（响应 200），不得使用 |
| s8 | 页码 | p2+ 生效，p1 填 `1` 或留空均可 |
| s12 | 类型（现行生效槽）/ 年份 | `古装`、`2026` |

实测规则（全部以响应体列表非空 + 列表内容随参数变化为准，不能只看 HTTP 200）：

- 类型筛选：p1 用 `/{tid}-----------{类型}.html`（s12 填类型）；翻页 `/{tid}-------{页}---{类型}.html`（s8=页码，s12=类型）。`s4` 槽填类型的 12 段 URL 返回 200 但 `total=0` 空列表，是站点改版遗留的死槽。
- 地区筛选：p1 用 `/{tid}-{地区}----------.html`；翻页 `/{tid}-{地区}-------{页}---.html`。地区后多一段（11 段 URL）返回 200 但空列表。
- 年份筛选：p1 用 `/{tid}-----------{年份}.html`；翻页 `/{tid}-------{页}---{年份}.html`。
- 纯分类翻页：`/vodshow/{tid}-------{页}---.html`（12 段）或 `/vodtype/{tid}-{页}.html` 均可；`/vodshow/{tid}--time------{页}---.html`（排序在 s3）亦有效。
- 404（`System Error` 页）出现在：段数错误、s1 为栏目子 id 带 s8 翻页（如 `/vodshow/13-------1---.html`）——栏目子 id 翻页必须走 `/vodshow/13--------2---.html`（12 段空槽）。
- 空列表与 404 必须区分：`vodshow/46`（官网 Netflix 分类）本身 `total=0` 属正常空分类，照常收录导航；自造槽位导致的 404 / 空列表是拼 URL 错误，必须修正槽位而不是删分类。
- 搜索：p1 `/vodsearch/{URL编码词}-------------.html`（词后 13 段）；翻页 `/vodsearch/{词}----------{页}---.html`（10 段 + 页码 + 3 段）。搜不到时不返回错误，返回空 list。
- 翻页 pagecount 解析：取 `title="尾页"` href 里的页码数字（vodshow 系 `-N---` / `-N`，vodtype 系 `{tid}-{N}`，vodsearch 系 `-N---`）；总条数取 `共&nbsp;<span class="text-green">N</span>`，两处都可能为空（空分类 / 搜索页无总数），须容错为 1 / 0。

## 线路与分集拼接

- `vod_play_from` 用 `$$$` 拼多个线路；`vod_play_url` 同样 `$$$` 分段，段内用 `#` 拼集，每集格式为 `名称$播放标识`。
- 播放标识用带版本前缀的 token，例如 `hg-episode-v1:<q>:<vid>`；解析时兼容旧格式 `hg-episode-v1:<vid>`（旧格式默认清晰度）。
- 清晰度从 **flag 线路名** 与 **token** 双路解析：线路名映射表 `灵风/1080 → 1080`、`高清 → 720`、`标准 → 540`、`流畅 → 480`、`极速 → 360`，并接受纯数字。旧壳只传线路名时也能正确选清晰度。
- 所有线路完整捕获，禁止因「重复」「疑似失效」擅自过滤删除。

## 播放出口：直连优先 + 三层兜底（L4）

`playerContent` 按以下顺序取出口，第 1 层命中即返回，**禁止跳过直连提取直接落到 `parse:1`**：

1. **播放直连（最优先，新增）**：调 `_extract_direct(flag, id)` 从播放页提取直连地址与播放源；提取到 `http(s)://` 直链 → `parse: 0` + 直链 + `header`（UA，站点按需补 Referer）。`_extract_direct` 为站点实现钩子，骨架默认返回空串；返回值必须是 `(url, header)` 元组，`url` 不是 `http(s)` 前缀时按未提取到处理（防误返回 token / `proxy://` 等 scheme——分片嵌套非 http scheme 播不出的坑同样适用于这里）。
2. **壳代理（OK影视 / 多数壳）**：`hasattr(self, "getProxyUrl")` → 用壳返回 URL，**保留其自带 `do=py`**，只追加业务参数（`vid` / `q` / 标记位），返回 `parse:0`。禁止覆盖 `do`、禁止另起一套代理协议。
3. **本机 Range 流（FongMi 更友好）**：无 `getProxyUrl` → `ThreadingHTTPServer` 绑 `127.0.0.1`，端口 9990–9999 逐个试，daemon 线程；返回 `http://127.0.0.1:<port>/xxx.mp4?vid=&q=`，`parse:0`。服务端必须支持 `do_HEAD` / `do_GET`、`Range` 解析（含 `bytes=-N` 后缀形式）、`206` + `Content-Range`、`416` + `bytes */total`、`Accept-Ranges: bytes`。
4. **兜底**：前三条都失败 → `parse:1` + 官网首页 URL + UA，让壳走 WebParse。

### 播放页直连提取规则（`_extract_direct` 站点实现）

- **还原播放页**：由集 token 反解出官网 `vodplay/{vid}-{sid}-{nid}.html`（或站点实际播放页形态），带桌面 Chrome UA + `Referer: 站点域` 请求；token 归一沿用 `api-contract.md` 的兼容规则（`vodplay/(\d+)-` 提取主 id，防非数字剔除压错 id）。
- **提取优先级**：`player_aaaa` JSON 的 `url`（`encrypt=0` 明文直取；`encrypt=1` 解密成功也作直连）→ `<iframe src>` → `<source src>` → 正则扫播放页内的 `.m3u8` / `.mp4` 完整直链。
- **播放源**：提取到的直链就是 `playerContent` 返回的 `url`（即播放源地址），`parse:0` 直接交给播放器；`detailContent` 的 `vod_play_from` / `vod_play_url` 播放源线路仍按「线路与分集拼接」全量捕获，两者不互替。
- **校验**：直链必须是完整 `http(s)://` URL；实测直链可播（播放器能起播、分片可下载）才采用，实测失效则返回空走兜底，不返回明知失效的直链。
- **header**：默认桌面 Chrome UA；CDN 校验 Referer 的站点实测确认后补 `Referer`（先实测是否真校验，很多「强校验」早已过时）；禁止把 Referer 拼进 url。
- 提取失败、异常一律返回 `("", {})` 降级，不抛错、不阻塞兜底链；直连层失败不得影响第 2–4 层。

## localProxy 契约

- `proxy(param)` 直接 `return self.localProxy(param)`（部分壳调 `proxy` 而非 `localProxy`）。
- 参数兜底：`vid` / `id` / `mediaId`；仍取不到时遍历 param 所有值，取第一个长度 ≥10 的纯数字串。清晰度取 `q` / `quality`。
- 返回 `[200, "video/mp4", plain_bytes]`；失败返回 `[500, "text/plain; charset=utf-8", msg_bytes]`，消息内含最后一次失败原因与 traceback，便于定位。
- 顺序：查缓存 → 取播放模型 → 按清晰度序逐个尝试（每档再查一次该档缓存）→ 下载 → 解密 → 校验 `ftyp` / `moov` → 写缓存 → 返回。
- 下载健壮性：HEAD 探长度 → 失败用 `Range: bytes=0-0` 读 `Content-Range` 取总长；分片 1–2 MB 并行（workers ≤ 6），任一片失败或总长 < 95% 回退整文件单线程。

## 加密播放链路速查（站点命中时展开）

匿名设备注册（ttEncrypt，body = 6B 魔数 + 32B random + AES-CBC(sha512(gzip) + gzip)）→ 六神签名 `x-ladon / x-khronos / x-argus / x-gorgon / x-helios / x-medusa / x-ss-stub` → 播放模型接口 → `spade_a` 派生 16B content key → 加密 MP4 的 CENC 处理：解析 moov/stbl 的 `stsz` `stco|co64` `stsc` `saiz` `saio` 取每样本 8B IV（补 8B 零成 16B counter）→ AES-CTR 解样本 → `encv/enca` 按 `frma` 还原真实编码（一律改 hvc1 会导致只有声音）、`sinf` 盒改 `free` 并清零 → 裸 MP4。

## 坑

- m3u8 分片 URI 不要嵌套 `proxy://...`：ExoPlayer / IJK 只认 `http(s)://` scheme，列表能加载但播不出画面。列表走代理即可，分片只做相对转绝对。
- 解析 SSR 数据时按内容找对象（例如遍历 `loaderData.values()` 找含 `recommendList` 的），不要写死键名 `category_$` / `category_page`。
- 搜索翻页优先用官网真实 `page` 参数；官网不认 page 时才用多关键词轮换兜底，禁止把「第 2 页」变成另一个搜索词的结果而冒充分页。
- 详情 id 归一必须兼容播放 token：壳可能把整段 `vodplay/{id}-{sid}-{nid}.html` 传回 `detailContent(ids)` / `playerContent(id)`。先 `re.search(r"vodplay/(\d+)-")` 提取主 id，再对其余输入做非数字剔除；直接 `re.sub(r"\D","",...)` 会把 `86111-1-1` 压成 `8611111` 打开错误影片（实测命中）。
- 模板站卡片正则必须覆盖**所有**列表变体：同一站搜索行是 `v-thumb macplus-vodlist__thumb` + `<span class="play">` 徽标、列表页无 `play` span——正则写死单一形态会让 5 主 API 里的 searchContent 返回 0 条（实测命中）。多形态用 `(?:...)?` 可选组兼容，逐形态用落盘样本回归。
- 筛选 URL 改版判别法：先抓官网筛选面板 `href` 原样字符串数段（`split('-')` 长度），再对照自家拼出的 URL；官网 href 即现役槽位真相，模板 JS 里残留的旧路由（如 `vod/show/class/{名}.html`）是死链接，404 不要采用。
