# 灵风影视爬虫闭环技能包 LFBIBI-PY

爬虫编写 → 测试验收 → 交付上架，一条闭环。面向 TVBox / 影视仓 / OK影视 / 猫影视 / FongMi 系 Python Spider。

## 闭环

```
写/修爬虫 (skills/movie-spider) → 12阶段实测 (skills/spider-tester) → 交付 (双回传/配置同步/全量回归)
        ↑                                                              |
        └──────────── 真机报坏 / 测试真故障，第一时间回修 ────────────┘
```

1. **爬虫**：从站点 URL 侦查分类树全量提取，骨架生成单个零注释、多壳兼容交付 py（六层兜底、品牌水印冻结）。
2. **测试**：测试器 Ultimate 12 阶段全链实测，双壳精确模拟（酷鱼影视 5.0.0 + 多仓版，Chaquopy Python 3.8、无 curl_cffi/brotli），自动区分环境拦与真故障。
3. **交付**：原文件名双回传覆盖并核验 sha256，TVBox 配置同步增删，串行全量回归，真机壳内起播/拖进度确认。

## 快速开始

```bash
pip install -r requirements.txt
# 测试一个蜘蛛
python skills/spider-tester/scripts/test_runner.py 示例蜘蛛.py skills/spider-tester/examples/示例蜘蛛.py
# 代理辅助复测（防代理改写链接类故障漏检）
SPIDER_PROXY_PREFIX=https://your-proxy.example/ python skills/spider-tester/scripts/test_runner.py <文件.py> <路径>
```

写新爬虫：读 `skills/movie-spider/SKILL.md`，从 `skills/movie-spider/assets/spider_skeleton.py` 复制骨架填充。

## 目录

- `SKILL.md` 闭环主入口（AI Agent 触发与流程）
- `skills/movie-spider/` 影视爬虫技能：SKILL.md、references/（API 契约/壳兼容/站点侦查/品牌水印/交付规则）、assets/（骨架与效果图）、scripts/（自测模板）
- `skills/spider-tester/` 测试器技能：SKILL.md、SHELL_COMPAT.md 双壳规范、scripts/test_runner.py、examples/、tests/
- `skills/spider-proxy/` 代理技能（**仅 `/代理` 命令触发**）：直连优先代理兜底、代理改写链接解析、本地 HLS 代理改写、localProxy、代理辅助测试、去代理还原播放 URL
- `skills/cover-decrypt/` 封面解密技能（**没封面默认尝试**，`/封面解密` 也可触发）：magic bytes 真图校验、AES-CBC 前端 JS 协议逆向、localProxy 回源解密、封面代理改写
- `skills/haikuo-miniapp/` 海阔视界小程序技能（`/海阔 <URL>` 触发）：从站点 URL 写海阔 JSON 规则，type=video / author=TG-灵风 / group=影视 写死、封面 desc 品牌角标、零注释、测试外置、播放线路完整捕获
- `skills/spider-monitor/` 监控平台技能（`/监控平台` 触发）：零依赖 Python+SQLite 本地平台（127.0.0.1:8766）批量监控蜘蛛舰队，三段判定/健康分/状态机、异常自行修复、待观察查官网失效删活着修、凌晨巡查双回传；`platform/` 复制改 config 即用，别人也能搭同样的平台

## 判定口径

正常只给全链实测通过（category/detail/play/playcheck 全 ok）；有分类数据空无网络证据 = 真故障；home 全空级联失败 = 环境拦（真机可能正常，不硬判失效）；仅 playcheck 未过 = 待定性。不凑 PASS。quick 语法扫描不得覆盖全链判定/分类/队列，无自测/未实测不判正常；冒烟 home 静态分类不算数据、不给 pass。真机确认机制（名单制）：用户真机确认可播 + 环境拦级联证据 + 无硬故障才判正常，未确认不放行、真失败不压过。详见 `skills/spider-tester/references/verdict-mapping.md`。

## 已验证方法

- **封面解密默认尝试（用户真机确认）**：没封面/magic 非真图时逆向前端 JS 图片协议（实证 AES-128-CBC/NoPadding、key/iv 在公开协议 JS、WebP 变体同套加密），localProxy 回源解密、剥填充、magic 验证后按真格式返回；key/iv 动态现取跟随轮换。
- **滑动验证程序化会话（测试器 12 阶段 health 100，待真机确认）**：验证 token+sig 程序化 POST 跳转建会话，签名现取不硬编码，失效自动重走一次。
- **真机确认 + 环境拦级联判定（多站真机确认）**：测试出口被 CF/WAF/地区/API 拦时蜘蛛吞异常返空（超时、空列表、空响应 JSONDecodeError 后级联 fail），用户真机确认可播且无硬故障、失败全为级联类时判正常；仅 playcheck 被 CDN 按出口 403/451/伪装 404 拦同理。未确认不放行，真失败不压过。
- **冒烟静态分类不 pass（真机排查实证）**：home 须有真实 list 数据才算通过，写死静态分类曾造成假正常。
- **okhttp UA 重试保留原头（真机排查实证）**：playcheck 换壳同款 UA 重试只换 UA、保留 Referer 等头，避免 Referer 白名单 CDN 二次误判。
- **Brotli 陷阱（真机没数据实证）**：双壳无 brotli，Accept-Encoding 声明 br 致源站回 Brotli、壳内乱码整站无数据而 VM 测试器假 PASS；只写 `gzip, deflate`，测试器 br 静态审计 fail + `find_spec` 屏蔽 brotli/curl_cffi。
- **待观察查官网铁律**：待观察文件都去官网看，官网失效直接删除清理，官网打得开正常就修复；每天凌晨 3 点巡查不良文件、异常自行修复（见 spider-monitor）。

## 在 Muse 里使用

把本仓库克隆到 Muse 的自定义技能目录，技能会自动被发现：

```bash
git clone https://github.com/lfbibi/LFBIBI-PY.git ~/workspace/custom-skills/lfbibi-py
pip install -r ~/workspace/custom-skills/lfbibi-py/requirements.txt
```

然后直接对 Muse 说：

- 「用影视爬虫技能写这个站：<站点URL>，测试器验收后交付」
- 「按影视爬虫技能修复这个 py，测试器同步兼容优化」
- 「用测试器测一下这个蜘蛛能不能用」
- 「/代理 <蜘蛛文件>」——启用代理技能（直连优先、代理兜底、改写链接解析、HLS 本地代理改写）
- 「/封面解密 <蜘蛛文件>」——显式启用封面解密技能（没封面时本来就默认尝试逆向解密）
- 「/海阔 <站点URL>」——写海阔视界小程序 JSON 规则
- 「/监控平台」——搭建影视蜘蛛 PY 监控平台并巡查维护（凌晨巡查、异常自行修复、待观察查官网）

代理技能要命令才能触发，未触发时交付纯直连；封面解密没封面默认尝试逆向。

Muse 会读 `SKILL.md` 主入口，走爬虫编写 → 12 阶段测试验收 → 交付闭环。

单独手动测一个蜘蛛：

```bash
python3 ~/workspace/custom-skills/lfbibi-py/skills/spider-tester/scripts/test_runner.py <蜘蛛.py> <蜘蛛.py路径>
# 看 12 阶段结果、健康分与根因建议；代理辅助复测：
SPIDER_PROXY_PREFIX=https://your-proxy.example/ python3 ~/workspace/custom-skills/lfbibi-py/skills/spider-tester/scripts/test_runner.py <蜘蛛.py> <蜘蛛.py路径>
```

更新技能：

```bash
cd ~/workspace/custom-skills/lfbibi-py && git pull
```
