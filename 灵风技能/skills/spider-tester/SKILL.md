---
name: lingfeng-spider-tester
description: 灵风PY爬虫测试器 Ultimate——TVBox/影视仓/FongMi 系 Python Spider 12 阶段全链实测。用户要求测试、验证、修复影视爬虫 py 文件、判断蜘蛛能不能用、壳里没数据排查时使用。双壳精确模拟（Chaquopy Python 3.8）、环境拦与真故障自动区分、播放深检。
---

# 灵风PY爬虫测试器 Ultimate

## 触发
- 测试/验证某个 TVBox Python 爬虫（Spider）能不能用
- 修复蜘蛛前复现、修复后验收
- 壳里只有分类没数据、加载无数据、不能播放等真机故障排查

## 用法
```bash
pip install -r requirements.txt
python skills/spider-tester/scripts/test_runner.py <蜘蛛文件名.py> [蜘蛛文件路径]
# 结果增量落盘 skills/spider-tester/scripts/.test_results/<md5>.json，stdout 输出 ASCII 摘要
# 代理辅助复测（防代理改写链接类故障漏检）：
SPIDER_PROXY_PREFIX=https://your-proxy.example/ python skills/spider-tester/scripts/test_runner.py <文件.py> <路径>
# 配置 ext 原值注入：
SPIDER_EXT='<ext原值>' python skills/spider-tester/scripts/test_runner.py <文件.py> <路径>
```

## 12 阶段
load / shellcompat / init / home / homeVideo / category / page2 / detail / play / playcheck / search / cover
每阶段 ok/warn/skip/fail/timeout + 证据 + 耗时；汇总 health_score 健康分 + diagnosis 根因建议。

## 双壳兼容（详见 SHELL_COMPAT.md）
- 酷鱼影视 5.0.0（FongMi 系）+ 酷鱼影视多仓版（catvod 系），均 Chaquopy Python 3.8、无 curl_cffi/brotli
- shellcompat 静态审计：3.8 语法、核心方法重写、签名必填参数、getProxyUrl/regStr 依赖警告、超时叠加启发式
- curl_cffi 硬依赖拦截：壳内 ImportError 整站无数据，硬依赖判真故障，try 兜底放行
- **Brotli 陷阱（真机没数据实证）**：双壳无 brotli，`Accept-Encoding` 声明 `br` 时源站回 Brotli 压缩、壳内解不开乱码整站 0 条，VM 有 brotli 测试器假 PASS。蜘蛛只写 `gzip, deflate` 永不声明 br；测试器静态审计声明 br 判 shellcompat fail，运行时 `find_spec` 屏蔽 brotli/curl_cffi 模拟壳（旧 `find_module` 在 Python 3.12 已失效）。home 冷启动须有界等待带真实 list，部分壳不调 homeVideoContent
- 返回严格校验：JSON 可序列化、vod_id 字符串、字段缺失、vod_pic 绝对 URL、pagecount 数字、vod_play_url 的 $ 格式、parse/header 类型

## 判定口径（详见 references/verdict-mapping.md）
- 正常只给全链实测通过：category/detail/play/playcheck 必须全 ok，核心 warn 不判正常
- 有分类但分类/搜索数据空 + 无网络拦截证据 = 真故障（站点改版/代理改写链接解析失效）
- home 全空 + 级联失败 = 环境拦（出口被重置/拦截，真机可能正常，不硬判失效）
- 仅 playcheck 未过 = 待定性；shellcompat fail = 真故障
- 播放深检：m3u8 下钻分片真字节、okhttp UA 重试（只换 UA、保留 Referer 等原头，旧版全丢头会让 Referer 白名单 CDN 二次误判）、parse=1 网页降 warn、封面 magic bytes、localProxy 回源校验；playcheck CDN 403/451 单独诊断为出口 IP/地区白名单拦截，核心链通时以真机为准
- quick 扫描不覆盖判定（实证教训）：quick 只查语法/静态项，**不得覆盖全链判定、分类与修复队列**；无自测/未实测不判正常。曾有每小时 quick 把判定刷成全正常、待观察清零，靠好快照才恢复——quick 结果只能作增量提示，全链判定以 12 阶段实测为准
- 冒烟静态分类不 pass：home 须有真实 `list` 数据（或 category 有数据）才算通过，写死的静态 `class` 不算数据——WAF 拦时只剩静态分类曾被冒烟误判 pass（假正常）
- 真机确认机制（名单制）：用户真机确认可播的蜘蛛逐个登记 `user_confirmed_normal`；真机确认 + 环境拦级联证据（出口被 CF/WAF/地区/API 拦时蜘蛛吞异常返空：超时、空列表、空响应 JSONDecodeError 后 detail/play 级联 fail）+ load/init/shellcompat 无硬故障 + 失败全为级联/网络/空数据类时判正常。未确认不放行；detail 已通而 play 真失败不放行；real_fail 不被压过；不全局放宽
- 仅 playcheck 被 CDN 按出口 403/451 拦（伪装 404 同理）、其余核心全 ok：真机确认过判正常，未确认判环境拦待观察等真机证据；404 可能是真死链，未确认绝不放行
- 三段判定：首次失败不判定失效，复测至多 3 次（第二次用测试器复核）综合判定正常/待观察/异常确认并记录依据；真机确认 + 有通过 + 失败均为空数据/网络类判正常

## 注意
- 单直连测试不够：判正常的文件定期加代理模式复测，防代理改写链接类故障
- 测试器过 ≠ 壳里一定能播，最终以真机壳内起播/拖进度为准
