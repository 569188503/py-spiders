# 壳兼容规范（酷鱼影视 5.0.0 / 酷鱼影视多仓版，2026-12-21 实测反编译）

## 样本
- 酷鱼影视_5.0.0.apk：95,454,419B，sha256 b63ab622…，arm64-v8a，FongMi 系（com.fongmi.android.tv）
- 酷鱼影视_多仓.apk：50,552,818B，sha256 f6a50433…，armeabi-v7a，catvod 系
- 两壳均 Chaquopy 内置 **Python 3.8**（libpython3.8.so，build.json python_version=3.8）
- 内置库：requests 2.32.4、bs4 4.14.3、lxml 4.6.3、pyquery 2.0.1、pycryptodome 3.9.4、jsonpath、ujson、cachetools。**无 curl_cffi**，蜘蛛不能依赖它。
- 加载：app.py `spider(cache, api)` 下载 py 到缓存目录，`SourceFileLoader(name, path).load_module().Spider()`；api 非 http 时把 api 字符串本身当源码写文件。模块名=文件名去扩展名。每次进站重新下载覆盖缓存文件（清缓存/重载配置才更新）。

## 铁律级约束（两壳交集，违反=壳里没数据）
1. **Python 3.8 语法**：禁用 match、X|Y 类型标注（运行时求值）、3.9+ 标准库 API。
2. **必须 `class Spider(BaseSpider)`**（from base.spider import Spider，带 fallback）；多仓版基类核心方法全 `@abstractmethod`，未重写 init/homeContent/homeVideoContent/categoryContent/detailContent/searchContent/playerContent 则实例化直接失败。
3. **单例**：基类 __new__ 单例，__init__ 可能不重复执行，状态放 init 里重置。
4. 方法签名（壳实际调用）：
   - `init(extend)` extend 为字符串（配置 ext 原样，可能为空串）
   - `homeContent(filter)` filter 为 bool
   - `homeVideoContent()`
   - `categoryContent(tid, pg, filter, extend)` tid/pg 为字符串，filter bool，**extend 为 dict**（壳 str2json 解析后传入）
   - `detailContent(ids)` ids 为 list（壳 str2json 解析）
   - `searchContent(key, quick)` 多仓版 2 参；5.0.0 版 `searchContent(key, quick, pg='1')` 3 参。**交集写法：`def searchContent(self, key, quick, pg='1')`**，另可加 searchContentPage(key, quick, pg) 供多仓分页搜索。
   - `playerContent(flag, id, vipFlags)` vipFlags 为 list
   - `localProxy(param)` param 为 dict；返回 [状态码, Content-Type, bytes/str] 列表（catvod 协议）
   - 可选：liveContent(url)、isVideoFormat(url)、manualVideoCheck()、action(action)、destroy()、getName()、getDependence()
5. **返回值必须 json.dumps 可序列化**（壳 app.py 对 home/category/detail/search/player/action 做 json.dumps(ensure_ascii=False)）；返回 dict，字段 class/list/filters/page/pagecount/limit/total、vod_id/vod_name/vod_pic/vod_remarks、vod_play_from/vod_play_url、parse/url/header。vod_id 用字符串。
6. home 先联网采集分类易超时判空：静态分类秒回，filter=False 不带 filters。

## 基类注入方法差异
- 两壳都有：fetch/post（默认 timeout=5！）、html、regStr、str2json、loadModule。
  - regStr 参数序相反：5.0.0 (reg, src)，多仓 (src, reg)。蜘蛛不要依赖 regStr，自己 re.search。
  - fetch：5.0.0 有 params 参数，多仓无；post：5.0.0 (params/data/json)，多仓 post(url, data) + postJson。交集：只用 fetch(url, headers=, timeout=) / 自己 requests。
- 仅 5.0.0 有：getProxyUrl(local=True) 返回 `http://127.0.0.1:<port>/proxy?do=py`、getCache/setCache/delCache（本地 /cache 接口）、log、removeHtmlTags、cleanText、loadSpider、json2str。多仓版无这些，依赖它们的多仓会 AttributeError，须 hasattr 兜底或自实现。
- 本地代理：播放/封面走 `getProxyUrl() + '&url=...'` 拼参，壳回调 localProxy(param dict)；多仓无 getProxyUrl 时自拼 `http://127.0.0.1:9978/proxy?do=py`（dex 内 9978 端口）。

## 超时/UA
- 基类 fetch/post 默认 timeout=5 秒，蜘蛛自己 requests 须显式给超时且总耗时控制在壳等待内（home/category 慢站实测 40s+ 会被判空，静态分类+分段超时）。
- 壳播放器 UA 为 okhttp/ExoPlayer 系；蜘蛛请求 UA 自带，站点按 UA 拦截时优先 Safari/okhttp 实测。

## 测试器对齐（2026-12-21 已改，备份 backups/shell-compat-2026-12-21/）
- load 阶段 ast feature_version=(3,8) 语法检查。
- 实例化前检查核心方法已重写（模拟多仓抽象基类）。
- categoryContent 先传 extend={}（壳真实行为）。
- search 签名梯子 2参→3参→1参，非 2 参兼容降 warn。
- tester stub base/spider.py 已吸收两壳方法集。

## 测试器 Ultimate（2026-12-21）
- 12 阶段：load/shellcompat/init/home/homeVideo/category/page2/detail/play/playcheck/search/cover。
- 双壳模拟：Python3.8语法、curl_cffi硬依赖拦截(壳内无此库)、核心方法重写、签名必填参数审计、init ext原值(SPIDER_EXT)、getProxyUrl/regStr依赖警告、超时叠加启发式。
- 返回校验：JSON严格可序列化、vod_id字符串/字段缺失、vod_pic绝对URL、pagecount数字、vod_play_url的$格式、play parse/header类型；home有分类无list、category/search空列表全覆盖。
- 判定：正常只给category/detail/play/playcheck全ok；有分类但数据空+无网络证据=真故障(代理改写链接解析失效模式)；home全空级联=环境拦(出口重置模式)；仅playcheck未过=待定性。真机确认+环境拦级联判定、冒烟静态分类不pass见 references/verdict-mapping.md。
- 播放深检：m3u8下钻分片真字节、okhttp UA重试(只换UA保留Referer等原头)、playcheck CDN 403/451出口白名单诊断、parse=1网页降warn、封面magic bytes、localProxy协议回源校验。
- 报告：health_score健康分+diagnosis根因建议写入tester_basis。
- 抽样验证：代理改写链接故障样本直连pass/代理模式real_fail(真机代理改写链接才是故障触发条件)；出口重置样本network_blocked。

## Brotli 陷阱（真机没数据实证）
- 双壳 Chaquopy 无 brotli 库。蜘蛛请求头声明 `Accept-Encoding: gzip, deflate, br` 时，支持 Brotli 的源站真回 br 压缩，壳内 requests 解不开、r.text 乱码、解析 0 条整站没数据；VM 装了 brotli，测试器全链 PASS 是假象。
- 规矩：Accept-Encoding 只写 `gzip, deflate`，永不声明 br（session 头与单请求头两处都查）。测试器已对齐：静态审计声明 br 判 shellcompat fail，运行时用 `find_spec` 屏蔽 brotli/curl_cffi 模拟壳环境（旧 `find_module` 在 Python 3.12 已失效、拦截实际没生效）。
- home 冷启动空 list 也不行：部分壳不调 homeVideoContent，home 须有界等待（≤6 秒）带真实 list 返回。
- charset 缺失/latin-1 时强制 utf-8，防标题乱码。
