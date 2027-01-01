---
name: lingfeng-spider-suite
description: 灵风影视爬虫闭环技能包——爬虫编写（movie-spider）→ 测试（spider-tester Ultimate 12 阶段）→ 交付（双回传/配置同步/全量回归）。用户要求写影视爬虫、修复 TVBox py 爬虫、测试验证蜘蛛能不能用、壳里没数据排查、交付上架时使用。代理（spider-proxy）仅当用户以命令「/代理」触发时启用；封面解密（cover-decrypt）没封面时默认尝试逆向解密，「/封面解密」也可显式触发。海阔视界小程序（haikuo-miniapp）以「/海阔」命令触发，写海阔 JSON 规则。监控平台（spider-monitor）以「/监控平台」触发，批量监控维护蜘蛛舰队、凌晨巡查修复。TVBox / 影视仓 / OK影视 / 猫影视 / FongMi 多壳兼容。
---

# 灵风影视爬虫闭环技能包

爬虫 → 测试 → 交付，一条闭环。六个子技能，其中代理**要命令才能触发**，封面解密没封面默认尝试：

| 子技能 | 路径 | 触发 | 职责 |
|---|---|---|---|
| 影视爬虫 | `skills/movie-spider/SKILL.md` | `/影视爬虫 <URL>` 或写/修爬虫 | 从站点 URL 写出单个零注释、多壳兼容的交付 py |
| 爬虫测试器 | `skills/spider-tester/SKILL.md` | 测试/验收蜘蛛 | 12 阶段全链实测、双壳精确模拟、环境拦与真故障区分 |
| 代理 | `skills/spider-proxy/SKILL.md` | **仅 `/代理` 命令** | 直连优先代理兜底、代理改写链接解析、本地 HLS 代理改写、localProxy、代理辅助测试、去代理还原播放 URL |
| 封面解密 | `skills/cover-decrypt/SKILL.md` | 没封面默认尝试 / `/封面解密` | magic bytes 真图校验、AES-CBC 前端 JS 协议逆向、localProxy 回源解密、封面代理改写 |
| 海阔视界小程序 | `skills/haikuo-miniapp/SKILL.md` | `/海阔 <URL>` | 从站点 URL 写海阔视界小程序 JSON 规则（type=video/author=TG-灵风/group=影视 写死、零注释、测试外置） |
| 监控平台 | `skills/spider-monitor/SKILL.md` | `/监控平台` | 零依赖本地平台批量监控蜘蛛：三段判定/健康分/异常自行修复/待观察查官网失效删活着修/凌晨巡查双回传 |

未触发 `/代理` 时交付纯直连、不加代理，闭环中遇到代理问题先报告并等用户命令。封面为空/不显示/magic 非真图时**默认尝试逆向解密**（前端 JS 协议逆向 + localProxy 回源 + magic 验证），不等命令。

## 闭环流程

### 1. 爬虫编写 / 修复（movie-spider）
按 `skills/movie-spider/SKILL.md` 标准任务流：侦查站点与分类树全量提取 → 骨架生成（六层多壳兜底、品牌水印冻结、零注释）→ 独立自测 5 主 API。修复已有蜘蛛同样走此标准：先复现、查官网换可用地址（核对站点特征防仿冒）、壳兼容层重做，不靠猜。
- 壳规范：`skills/spider-tester/SHELL_COMPAT.md`（酷鱼 5.0.0 + 多仓版，Chaquopy Python 3.8、无 curl_cffi）
- 参考：`skills/movie-spider/references/`（api-contract / shell-compat / site-recon / brand-watermark / delivery-rules）

### 2. 测试验收（spider-tester）
```bash
pip install -r requirements.txt
python skills/spider-tester/scripts/test_runner.py <蜘蛛文件名.py> [蜘蛛文件路径]
# 代理辅助复测（防代理改写链接类故障漏检）：
SPIDER_PROXY_PREFIX=https://your-proxy.example/ python skills/spider-tester/scripts/test_runner.py <文件.py> <路径>
```
12 阶段：load / shellcompat / init / home / homeVideo / category / page2 / detail / play / playcheck / search / cover。
判定口径：
- 正常只给全链实测通过：category/detail/play/playcheck 全 ok，核心 warn 不判正常
- 有分类但数据空 + 无拦截证据 = 真故障，回到第 1 步修复，修完重测
- home 全空 + 级联失败 = 环境拦（出口被拦，真机可能正常），不硬判失效、不删
- 判正常的文件加代理模式复测一遍，防代理改写链接类漏检；代理模式数据空按代理技能第 2 节修（须用户 `/代理` 触发）
- cover 阶段封面 magic 不符：报告分型（被拦/加密/伪装后缀），加密封面默认按封面解密技能逆向修复（AES-CBC 前端 JS 协议、localProxy 回源、magic 验证）
- quick 扫描只查语法，不得覆盖全链判定/分类/队列；无自测/未实测不判正常；冒烟 home 静态分类不算数据、不给 pass
- 真机确认机制：用户真机确认可播逐个登记名单；真机确认 + 环境拦级联证据（吞异常返空/超时/空响应后级联 fail）+ 无硬故障才判正常，未确认不放行、real_fail 不压过（详见 `skills/spider-tester/references/verdict-mapping.md`）

### 3. 交付
- 交付单个零注释 `.py`（原文件名一字不改）+ 独立自测脚本 + 验证表（逐 API PASS/FAIL、根因与修复）
- 双回传：修复版同步到分发位置与源位置（同名直接覆盖），拉回核验 sha256 一致
- 配置同步：新增/删除/失效的 py 同步更新 TVBox 配置条目（按纯净/全量分类进对应配置，失效删条目，待观察未确认不删）
- 全量回归：每次交付或修复后串行跑全部已交付蜘蛛自测，失败区分已知挂 / 环境出网拦 / 待定性 / 真失败
- 真机确认：测试器过 ≠ 壳里一定能播，最终以真机壳内起播/拖进度为准；真机报坏第一时间回第 1 步修

### 4. 监控维护（spider-monitor）
交付的蜘蛛进监控平台长期维护：三段判定、测试器复核、健康分/状态机；每天凌晨 3 点巡查不良文件，待观察查官网失效删/活着修，异常自行修复双回传，配置同步。搭建与铁律见 `skills/spider-monitor/SKILL.md`，平台代码 `skills/spider-monitor/platform/` 复制即用。

## 铁律
- 交付文件零注释、测试代码外置、品牌水印冻结项原样保留
- 分类全量：一级分类只进导航，子分类与筛选维度全量进筛选器，不删减不自造
- 纯直连优先，代理仅作辅助测试/兜底，交付不强制代理
- 没封面默认逆向解密（用户真机确认）
- 滑动验证在蜘蛛内程序化建会话（测试器 12 阶段 health 100，待真机确认）
- 不凑 PASS：测不通写证据分级（真故障/环境拦/待定性），不硬判、不假报
