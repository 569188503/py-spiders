# 六层多壳兼容骨架

来源：`D:\Downloads\红果.py`（4490 行 / 237330 B，2026-11-05 学习）。它一个 py 同时适配 FongMi 系（影视仓 / OK影视 `com.fongmi.android.oktv` / `com.fongmi.android.tv`）、TVBox 系、猫影视系。关键设计：**从不判断壳类型，全部用 `hasattr` / try-except / 多键兜底**。

| 层 | 红果.py 行号 | 实现 |
|---|---|---|
| L1 导入 | 25–44, 1–2 | `from base.spider import Spider as _BaseSpider` → 失败 `sys.path.append("..")` 重试 → 再失败定义空类。`from __future__ import annotations` 保护 `bytes \| None` 等新语法在低版本 Chaquopy 不炸 |
| L2 依赖 | 25–53, 55–222, 2119–2162 | 可选库全部 try/except：`AES_BACKEND` 三级 = `cryptography` → `pycryptodome` → 纯 Python `_PureAES128`（含 S 盒、密钥展开、`encrypt_block` / `decrypt_block`、CTR / CBC）；SM3 二级 = hazmat SM3 → 纯 Python。只用 `requests` + 标准库，无 lxml / bs4。`_aes_is_fast()` 驱动运行时策略 |
| L3 契约 | 4093–4135 | 可选钩子全部存在且返回中性值：`getName` / `manualVideoCheck=False` / `getDependence=[]` / `download=""` / `liveContent={}` / `isVPAYard=False` / `action=""` / `init(忽略 extend)` / `destroy()` / `isVideoFormat` 认 `.mp4` `video_mp4` `.m3u8` `mime_type=video` `qznovelvod` |
| L4 播放出口 | 4297–4367 | 直连优先（`_extract_direct`）+ 壳代理 + 本机 Range 流 + `parse:1` 兜底，详见 `api-contract.md` |
| L5 代理与入参 | 4370–4490, 4197–4277 | `proxy()` 转 `localProxy()`；返回三元组；param 多别名；tid / extend / flag / token 全部新旧格式归一 |
| L6 运行环境 | 254–412, 4393–4480 | 缓存目录逐个试写 + 配额 + 纯 Python AES 性能降级 |

## L6 细节

- 目录候选顺序：`/data/user/0/com.fongmi.android.oktv/cache`、`/data/data/com.fongmi.android.oktv/cache`、`/data/user/0/com.fongmi.android.tv/cache`、`/data/data/com.fongmi.android.tv/cache`、`/sdcard/Android/data/com.fongmi.android.oktv/cache`、`/sdcard/Android/data/com.fongmi.android.tv/cache`、`/sdcard/Download`、`tempfile.gettempdir()`、`os.getcwd()`，全失败则 `tempfile.mkdtemp()`。每个候选都**实际写入并删除测试文件**才算可用。
- 配额：最多 8 个文件 / 400 MB / 6 小时；写入用 `<path>.tmp` + `os.replace` 原子替换；命中缓存时 `os.utime(path, None)` 刷新 mtime，避免刚播就被判过期。
- 性能分化（`_aes_is_fast()`）：有原生 AES → 清晰度序 `1080,720,480,360`、下载超时 150s、并发 4；纯 Python AES → `720,480,1080,360`、超时 90s、并发 3、跳过大于 45 MB 的 1080。
- 用户指定清晰度时，缓存只认该清晰度，禁止回退命中其它清晰度缓存（否则请求 480 拿到 360 内容）。

## 五条可复用铁律

1. 不探测壳类型，全用 `hasattr` / try-except / 多键兜底；可选钩子必须存在并返回中性值。
2. 播放出口直连优先：`playerContent` 先调 `_extract_direct` 提取 `http(s)` 直链（`parse:0`），失败再依次壳代理 + 本机 HTTP Range 服务 + `parse:1`；用 `getProxyUrl()` 时不要覆盖 `do=py`，只追加业务参数。
3. 重型加解密按 `_aes_is_fast()` 分化：无原生库时优先低清晰度、缩短超时、跳过大文件。
4. 缓存目录逐个试写，绝不硬编码 `/data/data/...`；写用临时文件 + 原子替换。
5. 所有外部输入（tid / extend / param / flag / token）都做「新旧格式 + 多别名」归一，并给未知值一个安全兜底。

## 已知冗余（不要照抄）

- `_aes_is_fast()` 在 415 与 419 行重复定义两次，行为相同，无害但属冗余。
- `_cat_item()` 直接 `return _item(x)`，无独立逻辑。
- 源文件的注释量大，属外部源自身风格；交付文件按铁律 3 保持零注释。
