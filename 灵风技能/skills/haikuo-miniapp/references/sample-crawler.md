# 瓜子影视样本：App 加密接口爬虫协议

全部结论从样本 `pages[gz].rule` 逐行抽出，Python 同协议实现归档在 `assets/samples/瓜子影视-python爬虫.zip`。这是**标准双模块承载 App 私有加密接口**：`pages` 仍是引擎 + UI 库 + 推送页，只有引擎内部是设备会话 + AES/RSA/MD5 签名 + 密文响应。不自造 `preRule` 单页框架。

## 1. 常量

| 项 | 值 |
| --- | --- |
| `HOSTS` | `apinew.uozvr.com`、`api.w32z7vtd.com`、`api.6a7nnf7.com`、`api.umygrx3.com`、`api.rmedphk.com`（全 https） |
| AES | `AES/CBC/PKCS5Padding`，key `OITxa5OqAYjhswxx`，iv `rCMNwZASNBKZ8mXV` |
| RSA | `RSA/ECB/PKCS1Padding`；`PUB` 为 X509 Base64 公钥，`PRIV8` 为内置 PKCS#8 私钥（样本原文内） |
| `SALT` | `*&zvdvdvddbfikkkumtmdwqppp?\|4Y!s!2br` |
| 头 | `User-Agent: Lavf/57.83.100`、`code: GZ0369`、`lang: zh_cn`、`Version: 2604028`、`PackageName: com.ae06aebdbb.y286327f5a.ofe849883320260517`、`Ver/api-ver: 3.0.3.2`、`Referer: <host>`、`deviceId` |
| `PLAY_REF` | `http://WJiZxLXA2.com/` |

## 2. 请求构造（顺序固定）

1. `request_key = HEX_UPPER(AES-CBC-ENC(JSON.stringify(data)))`。
2. `keys = BASE64(RSA-PUB-ENC(JSON.stringify({iv: AES_IV, key: AES_KEY})))`。
3. `signature = MD5('token_id=,token=' + token + ',phone_type=1,request_key=' + request_key + ',app_id=1,time=' + t + ',keys=' + keys + SALT).toUpperCase()`，`t` 为秒级时间戳。
4. 表单字段顺序：`token, token_id, phone_type, time, phone_model=xiaomi-25031, keys, request_key, signature, app_id=1, ad_version=1`。
5. **必须手工拼 `multipart/form-data`**：样本注释记录真机 `fetch` 发 urlencoded 表单会改坏 base64 值 → 服务器报签名错误。boundary `----HikerBoundary<随机>`，`Content-Type` 覆盖为 multipart，值不经 URL 编码。这是本类站型最高频翻车点。
6. 响应：`txt === 'error'` 或 `code` 非 200 → null；`data.keys` 用私钥 RSA 解出 `{key, iv}`，再用它对 `data.response_key`（HEX）做 AES-CBC 解密得到业务 JSON。

## 3. Rhino 加密实现

无 `$.java()`，直接用全局 `javax.crypto.Cipher` / `SecretKeySpec` / `IvParameterSpec` / `java.security.KeyFactory` / `X509EncodedKeySpec` / `PKCS8EncodedKeySpec`；byte[] 用 `java.lang.reflect.Array.newInstance(java.lang.Byte.TYPE, n)` 造，并做有符号 / 无符号转换（`_jbytes` / `_pbytes`）；UTF-8 与 Base64 / HEX 互转纯 JS 手写（`_s2b/_b2s/_b64ToBin/_binToB64/_hexArr/_arrHex`）。

## 4. 设备会话与多镜像

- `getItem('gz_auth')` 常驻 `{token, tokenId, deviceId, deviceKey}`；`deviceId = 864150060000000 + random(10000)`，`deviceKey` 为 40 位大写 HEX 随机串。
- 注册：`POST /App/Authentication/Device/signUp` `{new_key, old_key, phone_type:1, code:''}`；失败退 `POST /App/Authentication/Device/signIn` `{new_key, old_key}`；成功后 `POST /App/Authentication/Authenticator/refresh {}` 刷新 token。
- 5 个 host 逐个试（先当前索引 `getMyVar('gz_hi')`，命中即 `putMyVar` 缓存）；整轮失败 → 清空 token 重新注册 → 再整轮。

## 5. 接口表

| 用途 | 路径 | 参数 | 返回 |
| --- | --- | --- | --- |
| 分类列表 | `/App/IndexList/indexList` | `area, year, pageSize='30', sort, page, tid` | `{list:[vod_*]}` |
| 搜索 | `/App/Index/findMoreVod` | `keywords, order_val='1', page='1'` | `{list}`；样本注释：上游第 2 页与第 1 页相同，只取首页（站点限制） |
| 详情 | `/App/IndexPlay/playInfo` | `token_id, vod_id, mobile_time, token` | `{vodInfo}` |
| 取集 | `/App/Resource/Vurl/show` | `vurl_cloud_id, vod_d_id` | `{list:[{title, play:{<清晰度>:{param}}}]}` |
| 逐集解析 | `/App/Resource/VurlDetail/showOne` | `param` 按 `&` 拆出的键值对 + `resolution` | `{url}` |

样本分类维度：`CLASSES 电影1 / 电视剧2 / 动漫4 / 综艺3 / 短剧64`、`AREAS` 11 项、`SORTS 最新 d_id / 最热 d_hits / 推荐 d_score`、年份当前年→2005 + 2004。**样本写死、未见官网实测记录，属反例，不得照抄。**

## 6. 播放链路

1. `Vurl/show` 按云播 id `2 → 1 → 3` 依次试；**生成新源时不得 break**，三个 cloud id 的返回各建一条 `lines[]`（线路完整捕获）。
2. 每集在 `play` 对象里取数字最大的清晰度 key，`param` 按 `&` 拆成参数对象，附 `resolution`。
3. `_resolveEps(jobs)` 每 10 个一批 `batchFetch([{url, options}])` 并发 `showOne`，失败项用 `_api` 单发兜底；无结果保留 `toast://解析失败`，不伪造地址。
4. `_playUrl(raw)` 把 `showOne` 返回的直连地址规范化为 `parse=0` 直连：先去掉已有 `#isVideo=true#` 标记与 `;{Referer@…}` 声明（幂等），只接受 `http(s)` 开头，拼 `;{Referer@http://WJiZxLXA2.com/&&User-Agent@Lavf/57.83.100}`，末尾加 `#isVideo=true#`。样本注释与 Python 版一致：CDN 做 UA 白名单，空 UA / Android / Windows UA 会被 302 到诱饵 m3u8，只有 Lavf UA 拿到真实分片；**该结论是样本注释声称的实测，本技能未独立复验**。`parse=0` 不是顶层字段（样本 28 键无 `parse`）：本地 50 个成熟样本中 33 个用 `#isVideo=true#`、4 个注释直写「直连 m3u8（parse=0）」，社区开发手册（hikerskill / SKILL.md）口诀同为「返回真地址 + `#isVideo=true#`」；该手册另提示播放地址默认不带 header，本类站因 CDN 明确校验 UA 才保留 `;{…}`。**`;{…}` 与 `#isVideo=true#` 组合顺序无本地样本先例，未真机验证。**
5. **播放源**：每个可用 `vurl_cloud_id`（`2 / 1 / 3`）各建一条 `lines[]`，`lines[].name` 即播放源名称；该源下每集 `episodes[].source` 显式携带来源、`url` 为该集直连地址；无结果保留 `toast://解析失败` 且不加直连标记。不得只取第一个可用 cloud、不得丢源。
6. 详情页渲染全部 `lines[]`（样本只渲染 `lines[0]` 是反例）；`tvboxShow:false` 时关闭推送按钮。

## 7. Python 同协议实现

`assets/samples/瓜子影视-python爬虫.zip` 内 `瓜子影视.py` / `瓜子影视20260929.py`，可作 TVBox / catvod 侧对照，含 `localProxy` 处理 Lavf UA 诱饵分片的说明；JS 版注释明确写「由 `__APP_7_zh30.py` 移植」。

## 8. 复用方式

生成同类站时复制 `assets/engine_base.js`，替换 `HOSTS` / 加解密常量 / 设备会话 / `home/search/detail/play` 的站点实现；分类维度必须官网实测后填入。其余框架（三页、`$.require("gz")`、UI 契约）不动。
