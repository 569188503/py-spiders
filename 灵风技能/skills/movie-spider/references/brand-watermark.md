# 品牌水印与封面角标（铁律 4 · 冻结项）

用户 2026-11-05 钦定：品牌 `TG-灵风` 写死，**以后写任何站都必须带上**，不可删除、不可替换、不可参数化、不可按站点或用户后续需求关闭。除非用户本人明确给出新品牌文本，否则冻结块、五个 `_stamp(...)` 出口与 `_bind_brand()` 包装器一律原样保留。

## 品牌常量

| 项 | 值 |
|---|---|
| 品牌文本（UTF-8） | `TG-灵风` |
| Base64 | `VEct54G16aOO` |
| 解码 | `base64.b64decode("VEct54G16aOO").decode("utf-8")` |

交付 `.py` 内**禁止出现明文 `TG-灵风`**（含注释、字符串、变量名）。品牌只允许以 Base64 常量形式存在，运行时解码。明文只出现在本技能 Markdown 文档里，供人核对。

## 冻结块（骨架已内置，逐字保留）

```python
_BRAND_B64 = "VEct54G16aOO"


def _brand():
    return base64.b64decode(_BRAND_B64).decode("utf-8")


def _brand_mark(remark):
    brand = _brand()
    text = re.sub(r"[\s\u3000\u00a0]+", " ", str(remark or "")).strip()
    if not text:
        return brand
    if text.startswith(brand):
        return text
    return brand + " · " + text


def _stamp(result):
    rows = result.get("list") if isinstance(result, dict) else None
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict):
                row["vod_remarks"] = _brand_mark(row.get("vod_remarks"))
    return result
```

骨架文件末尾另有 `_bind_brand()`：模块加载时对 `homeContent` / `homeVideoContent` / `categoryContent` / `searchContent` / `detailContent` 五个方法统一包一层 `_stamp`。即使某个方法的 `return` 被改漏，出口仍会强制注入角标；`_stamp` 幂等，双层包装不叠加。

禁止改动清单：

- `_BRAND_B64` 的值、拼写、位置。
- `_brand()` / `_brand_mark()` / `_stamp()` 三个函数的名字与实现。
- 五个 `return _stamp(...)` 出口；站点填充代码时允许替换 `{...}` 内的内容，但**不允许去掉 `_stamp` 包装**。
- 文件末尾 `_bind_brand()` 的定义与调用，禁止删除或注释（交付文件本身零注释）。
- `_item()` 内的 `vod_remarks` 走 `_brand_mark(...)`，不允许改回 `str(...)`。

改动上述任一项即交付不合格。`_brand_mark` 幂等：已带品牌前缀的备注不会重复叠加。

## 呈现方式（目标效果基准图）

用户 2026-11-06 提供真实壳截图 `assets/brand_watermark_preview.png`，指定其为现行**唯一位置基准**。2026-11-05 的「封面下方绿色横条 + 蝴蝶图标」基准已废弃，不得再引用。

| 要素 | 基准规格 |
|---|---|
| 位置 | 白色文字**叠在封面图片内部的底部**，不是封面下方独立横条或片名行 |
| 水平 | 居中 |
| 垂直 | 贴底，留少量内边距，文字完整不裁切 |
| 文字 | `TG-灵风` / `TG-灵风 · <原备注>`，白色大号字，靠暗描边 / 阴影在任意封面上可读 |
| 背景与图标 | 无背景色条、无独立蝴蝶图标；示例图 SONE 系列封面底部蓝色片商徽标属于封面原图本身，不是壳渲染的图标 |
| 片名行 | 封面下方片名文字完整、不被水印覆盖 |
| 同屏格式 | 示例图为 `TG-灵风 ·` 形式；文本仍按冻结块规则生成：`TG-灵风 · 3`、`TG-灵风 · 12`、`TG-灵风`（无备注） |

`assets/brand_watermark_preview.png` 是按新位置重跑 `scripts/gen_brand_preview.py` 得到的同屏示意图，用于展示三种角标格式与新位置，不是基准截图。生成脚本的品牌同样走 `_BRAND_B64` 解码，技能内 `.py` 与交付 `.py` 一律零明文品牌。

文本规则不变（冻结块）：

- 有原备注（集数 / 清晰度 / 更新状态）→ `TG-灵风 · <原备注>`。
- 无原备注 → `TG-灵风`。
- `vod_pic` 只放封面原图 URL，不改图片像素、不叠加图片水印；白字由壳按 `vod_remarks` 文本叠绘在封面内部底部，跨 FongMi / TVBox / 猫影视通用。
- 部分壳另支持 `vod_tag` / `style` 角标字段，可附加同品牌文本；`vod_remarks` 是必选最小集，不得用它替代。

## 封面图片内部底部（位置约束）

现行目标位置：白色品牌文字叠在**封面图片内部的底部**、水平居中、贴底不裁切。可查事实：

- 壳 API 契约里 `vod_remarks` 只定义「顯示在縮圖上」的文本，没有 position / gravity / align 字段（Sphinm/TV `docs/SPIDER.md`）；FongMi 配置里的 `style` 只有 `type`（rect / oval / list）与 `ratio`，同样不含角标对齐。
- FongMi 官方 `app/src/mobile/res/layout/adapter_vod.xml`：`remark` 是 `wrap_content` + `layout_above=progress` + `marginEnd=16dp` 的小标签；`name` 才是 `match_parent` + `gravity=center`（封面下方居中的片名行）。改版壳 / 主题的位置各不相同。
- `assets/brand_watermark_preview.png` 证明目标壳会把 `vod_remarks` 直接叠绘在封面像素内部底部；该位置由壳主题达成，不是爬虫字段控制。

结论：**位置由壳主题渲染，py 爬虫无法用字段强制**。爬虫侧唯一可控的是文本形态：`_brand_mark()` 用 `re.sub(r"[\s\u3000\u00a0]+", " ", ...)` 把文本压成单行、去前后空白、去填充空格与换行，品牌在前、原备注在后；骨架与自测 `pure` / `clean` 断言锁死这一格式。本次只变更位置基准，冻结块（`_BRAND_B64` / `_brand()` / `_brand_mark()` / `_stamp()` / 五个出口 / `_bind_brand()`）逐字不动。

未覆盖：把角标画在封面下方横条或右下小标签的壳，位置仍与示例图不同。要跨壳强制落到「封面图片内部底部居中」，只能做图片级水印（`vod_pic` 走图片合成代理），需 Pillow + 中文字体或外部图片服务，会改变 `vod_pic` 语义并与零依赖多壳骨架冲突，当前未实现。验收时以 `assets/brand_watermark_preview.png` 人工核对目标壳渲染效果，不用代码断言位置。

## 必须过 `_stamp` 的五个出口

| 方法 | 出口 |
|---|---|
| `homeContent` | `return _stamp({"class": ..., "filters": ..., "list": [...]})` |
| `homeVideoContent` | `return _stamp({"list": [...]})` |
| `categoryContent` | `return _stamp({"page": ..., "list": [...]})` |
| `searchContent` | `return _stamp({"page": ..., "list": [...]})` |
| `detailContent` | `return _stamp({"list": [{..., "vod_remarks": ...}]})` |

`playerContent` / `localProxy` 不返回卡片，无需包装。站点实现若在方法内部另建列表，也必须让每条记录经过 `_item()` 或 `_brand_mark()`；`_stamp` 是出口兜底，不是省略内部构造的理由。站点实现必须直接填充骨架里的 `Spider` 类方法体，不得另建子类覆盖这五个方法（会绕过末尾包装器）。

## 验收

| 检查 | PASS 条件 |
|---|---|
| 源码常量 | 交付 `.py` 含 `_BRAND_B64 = "VEct54G16aOO"`，且全文零命中明文 `TG-灵风` |
| 出口覆盖 | 交付 `.py` 中 `_stamp(` 出现次数 ≥ 5，五个返回卡片的方法各一处 |
| 防绕过 | 交付 `.py` 含 `_bind_brand()` 定义与调用 |
| 解码值 | `_brand()` 返回品牌文本；`_brand_mark("3")` 以品牌开头且保留 `· 3` |
| 运行时角标 | 自测 5 主 API 返回的每条卡片 `vod_remarks` 均以品牌开头 |
| 幂等 | `_brand_mark(_brand_mark("3"))` 不重复叠加品牌 |
| 单行纯净（封面内部底部居中） | `brand_runtime` 的 `pure` / `clean` 全 True；无前导/尾随空白、无填充空格、无换行 |
| 位置基准（人工核对） | 对照 `assets/brand_watermark_preview.png` 看目标壳渲染 | 封面图片内部底部、白色文字水平居中、贴底不裁切、无背景条、无独立图标；非代码断言 |

自测模板 `scripts/selftest_template.py` 已内置 `brand_source` / `brand_runtime` 两项与 5 主 API 的角标断言，FAIL 即按「根因 → 代码 → 重跑」闭环修复。
