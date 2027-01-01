# 站点侦查与分类树提取

## 抓页

- 必抓四类：列表（首页/分类）、搜索结果、详情、播放。`<站点名>_cache_<md5>` 命名落盘（与自测 stub 读取名一致），供自测 stub 模式回放。
- curl 被 TLS 指纹拦截（握手失败 / 连接被中途关闭）时换 Node `fetch`（桌面 Chrome UA）；再不行试移动 UA、多 host、系统代理。实测案例：gzxxltz.com curl exit 35（TLS 握手被掐）而 Node fetch 首发即 200——curl 失败不等于站点不可达，换栈重试后才可下结论。
- 判断 HTML 结构必须拿**原始 HTML**；WebFetch 的 markdown 视图会丢包裹元素与播放区段，不能据此写选择器。
- 官方域与用户给的域名都试，确认主站 / 镜像关系。

## 认站型

| 特征 | 站型 | 要点 |
|---|---|---|
| `var maccms={"path":...}` | 苹果CMS / MacCMS | 经典路由 `/index.php/vod/type/id/{分类}/page/{页码}.html`、搜索 `/index.php/vod/search/page/{页码}/wd/{关键词}.html`、播放 `/index.php/vod/play/id/{id}/sid/{线路}/nid/{集}.html`；播放页 `var player_aaaa={...}`，`encrypt=0` 可直接取 m3u8 |
| `var maccms=` + `macplus-*` class（`macplus-vodlist` / `macplus-pannel` / `body.macplus-index`） | MacCMS「macplus」重写模板（伪静态路由） | 路由全面改版：分类 `/vodtype/{tid}.html`（分页 `/vodtype/{tid}-{页}.html`）、筛选 `/vodshow/{12 段}.html`、搜索 `/vodsearch/{URL编码词}-------------.html`（分页 `/vodsearch/{词}----------{页}---.html`，13 段占位）、播放 `/vodplay/{id}-{sid}-{nid}.html`、详情 `/voddetail/{id}.html`；筛选面板 `id="classifyList01..04"`（01=按栏目子分类，写 `subcategories`；02=按类型、03=按地区、04=按年份，写 `groups`，01 仅 1/2 有）；一级分类只进导航，子分类只进筛选器；列表卡 `macplus-vodlist__thumb`（封面 `data-original`，备注 `pic-text`）；搜索行多一层 `v-thumb` class + `<span class="play hidden-xs"></span>` 徽标，卡片正则须兼容否则搜出 0 条；播放页 `var player_aaaa={...}` 同经典版，`encrypt=0` 直出 m3u8；壳参数见 `api-contract.md` 的 vodshow 12 段槽位表 |
| `_ROUTER_DATA` / `__NUXT__` / `__NEXT_DATA__` | SSR | 用 `json.JSONDecoder().raw_decode()` 从赋值处解析，按内容找数据对象，不写死键名 |
| `<div class="stui-vodlist">` / `col5 clearfix` | 静态模板站 | 封面取 `data-original`（src 常为懒加载占位） |
| `player_aaaa.encrypt=1` / 第三方 iframe / `m.lm6.net` | 加密或第三方播放器 | 先按直连提取规则解出直链（`encrypt=0` 明文直取）；解不开 / iframe 外域再 `parse:1` 走壳 WebParse；CF challenge 亦同 |
| AES-128-CBC 加密封面与 m3u8、`videoInitialData` | XPTV 系 | 从页面 JSON 取密文与密钥材料 |
| `spade_a` / `saiz` `saio` / `encv` | CENC 加密 MP4 | 见 `api-contract.md` 加密链路 |

## 提取官网真实分类树（导航与筛选器的唯一数据源）

1. 从导航 DOM / SSR JSON 提取**全量一级分类**（名称 + 稳定标识 slug / id），按官网顺序记录；一级分类全部且只进 `homeContent()["class"]`，**所有子分类不得进 `class`**。顶部「分类」行由 `class` 渲染，一级分类不在筛选器里重复一组。
2. **逐个一级分类**打开该分类自己的页面与筛选面板，先提取**全部子分类**为独立 `subcategories` 筛选组（组名、参数 key、该组全部子分类 + 官网真实参数值），再提取该分类实际出现的其他维度存入 `groups`。子分类组置于其他维度之前；无子分类时记 `subcategories: null`，不得省略已有子分类，也不得把子分类复制到 `groups` 或塞进 `class`。不同分类的组数 / 组名 / 选项可以不同；禁止给所有分类套同一份固定模板、禁止把某分类的组复制到另一分类（用户 2026-11-06 截图的 3 个空行即由此产生）。该分类面板不存在的其他维度不登记；某维度官网本身没有任何可选值时记为 `value: []`，仅作记录，不生成筛选行。目标是一组一行，例如：

   ```
   栏目：国产剧 香港剧 台湾剧
   类型：喜剧 犯罪 动作
   地区：内地 韩国 日本
   时间：2026 2025 2024 2023
   ```

3. 选项名只取官网显示的**纯名称**（`国产剧` / `喜剧` / `内地` / `2026`），禁止把组名拼进 `n` 形成 `按栏目:国产剧` / `按类型:情感` / `按地区:韩国`；子分类、年份不得与类型 / 地区选项混进同一组；禁止把全部维度压成单个「分类」组。
4. 逐个实测子分类与其他维度选项的真实 URL / 参数与可用性，结果只用于 `categoryContent` 拼接与兜底；`total=0`、无数据、点进去空一律照常收录，禁止删项。
5. 把树落盘 `<站点名>_categories.json`，结构：`[{"type_id":"...","type_name":"...","subcategories":{"key":"...","name":"...","value":[["子分类名","参数值"],...]},"groups":[{"key":"...","name":"...","value":[["名称","参数值"],...]},...]}]`。每个 `type_id` 的 `subcategories` 可为 `null`（无子分类），`groups` 独立且可为 `[]`（无其他筛选维度）；组内 `value` 可为 `[]`（官网无选项，仅作记录、生成 `filters` 时跳过）。该文件是验收比对基准，不得事后删改分组或选项。官网分类有增减时重跑本步骤刷新该文件，不在运行时随机抽选项或跨站套模板。
6. 仅当参数**不属于官网筛选面板任何真实分组**（自造 / 历史遗留）时，实测无效才删除；官网面板里真实存在的分组与选项一律保留。多传给路径分类会 404 的自造参数尤其要删。
7. 校验一级分类播放链路：先按 `references/api-contract.md`「播放页直连提取规则」从播放页提取直连地址与播放源（`_extract_direct`），直链实测可播才 `parse:0` 返回；分集不是视频流、播放页报错、直链提取失败的类型仅记录异常并按「直连优先 + 三层兜底」降级，**不删 `class` 导航项**。
8. 老壳收藏 / 老缓存带来的旧 tid 建立 `LEGACY_TID`，映射到数据最接近的现行分类，不返回冒充的重复数据。
9. 落盘后自检：`class` 项数 = 官网一级分类数且只含一级分类，子分类零混入；`subcategories` 在所属 `filters[type_id]` 中独立成组且位于其他维度之前，子分类名 / 值 / 数量 / 顺序与官网一致；每个 `filters[type_id]` 的组数 = **非空子分类组数 + 该分类官网有选项的其他维度数**（可因分类而异、可为 0）；每组 `value` 项数 = 该子分类或维度选项数 + 1；**任何组 `value` 不得少于 2 项**，即不得出现只有「全部」的空组；组名 / key / 选项名 / 值 / 顺序逐项一致，无额外组、无混合组、无带维度前缀的选项名；各分类的组集合按官网各自独立，不被替换成同一份模板。

## 反检测要点

- 验证码弹窗：优先找站点自带的验证接口或无验证镜像；选择器准备多级回退，避免单一选择器失效导致全站空数据。
- 滑动验证程序化会话（测试器 12 阶段 health 100，待真机确认）：站点带滑块验证时，先侦查验证链路——验证页/接口下发 token 与签名参数，程序化 POST token + sig 跳转即可建立会话（Set-Cookie 落 Session），后续抓取复用同一会话；签名参数从入口 URL/页面现取，不硬编码过期 sig。会话失效（又跳验证页）时自动重走一遍验证链再重试一次，不无限循环。真机壳内无浏览器交互，验证必须在蜘蛛内程序化完成，不能指望用户手动滑。
- TLS 指纹：curl 不通换 Node `fetch`；必要时带完整浏览器头（UA / Accept-Language / Referer / Accept）。
- CF challenge：可用 `parse:1` 让壳走 WebParse 真实浏览器环境解析。
- 加密播放：先确认密钥材料来源（页面 JSON / `spade_a` / `key_seed`），再决定是否走 `localProxy` 整机解密或 Range 流式解密。
- 任何反检测改造都要给出根因与实测证据，禁止凭猜测改参数。

## 网络层硬规则

- 交付文件用 `requests`，**不依赖壳的 `self.fetch`**（真机上静默失败 → 「分类在但列表空」）。
- `requests.Session` 设 `trust_env=False`（屏蔽系统代理环境变量）、`verify=False`（老设备证书）；桌面 Chrome UA 为主、移动 UA 作重试备选。
- GET 3–4 次重试 + 线性退避；响应过短或缺少关键标记视为失败重试。
- 关键状态用类属性 / 模块级默认值兜底，不能只靠 `init()` 赋值（部分壳与测试不调 init）。
