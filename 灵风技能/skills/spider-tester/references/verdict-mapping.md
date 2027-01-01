# 判定映射参考：真机确认机制与环境拦级联

测试器 12 阶段只产出每阶段证据，最终判定（正常/待观察/异常确认）由本映射给出。
以下规则均经真机实证：用户真机报正常而测试环境报坏时，先怀疑测试出口与判定映射，
复测适配判定，不硬判蜘蛛失效。真机结果优先于测试环境结论。

## 三条总原则

1. **正常只给全链实测通过**：category/detail/play/playcheck 全 ok，核心 warn 不判正常；
   仅语法通过、无自测、未实测一律不判正常（待观察·未实测）。
2. **环境拦不硬判失效**：测试出口（云主机/海外出口）被 Cloudflare、WAF、地区或
   API 白名单拦截时，蜘蛛常见写法是吞异常返空——home 只剩静态分类、
   homeVideo/category/page2/search 全空列表、空响应触发 JSONDecodeError，
   随后 detail/play 级联 fail。这类失败不是蜘蛛故障证据。
3. **真机确认是证据，不是放宽**：`user_confirmed` 只对用户真机已确认可播的单个
   蜘蛛登记（名单制），且必须同时满足环境拦证据与无硬故障条件（见下）；
   未确认不放行，`real_fail` 不被压过，不全局放宽。

## 冒烟判定：静态分类不算数据

通用冒烟（home/category/detail/search/player 快速探活）判定 pass 的条件是
home 的 `list` 或 category 的 `list` 至少一步有**真实数据**：

```python
def _has_data(step, result):
    if not isinstance(result, dict):
        return bool(result)
    if step == "player":
        return bool(str(result.get("url") or "").strip())
    return bool(result.get("list"))  # home 只看 list，静态 class 不算数据
```

实证教训：WAF 拦截时蜘蛛 home 只剩写死的静态分类，曾被冒烟误判 pass（假正常），
掩盖了真实状态。分类有真实数据仍可 pass，不误伤只给分类的正常写法；
全空判待定性，网络类错误判环境拦，语法/导入/逻辑错判真失败。

## 测试器阶段映射 `map_tester_stages(stages, user_confirmed=False)`

输入 12 阶段结果（stage/status/error），输出 `(分类, 判定依据)`，
分类 ∈ pass / network_blocked（环境拦）/ needs_live_review（待定性）/ real_fail（真失败）。

判定顺序（先硬故障，后环境拦，最后真故障）：

1. **shellcompat fail = 真失败**：双壳兼容静态审计不过，真机必无数据。
2. **load/init fail**：硬依赖壳外库（壳内无此库）= 真失败；测试环境缺依赖
   = 环境拦待补依赖复测；init 慢超时但 detail/play/playcheck 全过 = 正常
   （仅 playcheck 未过 = 待定性）；load 网络类失败（顶层请求被出口拦）= 环境拦。
3. **核心四阶段无 fail**：category/detail/play/playcheck 必须全 ok 才 pass，
   任一 warn（尤其分类空列表）= 待定性，不判正常。
4. **真机确认 + 环境拦级联 = 正常**（核心新增规则）：`user_confirmed` 且
   失败不止 playcheck 时，若同时满足——
   - 有环境拦证据：网络类错误词（timeout/403/444/cloudflare/challenge/
     proxyerror/连接重置等）、home 全空、分类或搜索空列表、空响应 JSONDecodeError；
   - 每个失败阶段都是级联类：超时、级联文案（未返回可用分类/分类列表为空/
     未解析出播放地址/详情阶段未通过）、网络类错误、空列表；
   - load/init/shellcompat 无硬故障（已由第 1、2 步保证）；
   - 不是「detail 已通而 play 真失败」（detail ok 且 play 失败非级联时不放行）；
   则判 pass，依据注明「用户真机确认正常；测试出口环境拦级联失败」。
   未真机确认的同类写法仍按下面规则判环境拦待观察或真故障，不放行。
5. **home 全空 + 级联 = 环境拦待观察**：出口重置/拦截，真机可能正常。
6. **有分类但 category/search 数据空 + 无网络拦截证据 = 真失败**：
   站点改版/解析失效的典型模式，真机同样没数据，必须修。
7. **仅 playcheck 失败且 CDN 403/451、其余核心全 ok**：CDN 按出口 IP/地区
   白名单拦截，不是蜘蛛故障。真机确认过判正常，未确认判环境拦待观察，
   等真机证据。CDN 伪装 404（返回 HTML 错误页）同理，但 404 也可能是真死链，
   **仅真机确认时才判正常**，未确认不放行。
8. 级联失败带网络拦截证据、或核心失败为超时/网络类 = 环境拦待观察；
   仅 playcheck 未过且无上述证据 = 待定性；其余核心失败 = 真失败。

配套的测试器内修复（已在 `scripts/test_runner.py` 落地）：

- **okhttp UA 重试保留原头**：playcheck 首次 HTTP 失败后换壳同款
  `okhttp/3.15` UA 重试时，只换 UA、保留蜘蛛给的 Referer 等头；
  旧版全丢头，Referer 白名单 CDN 会二次误判。
- **playcheck CDN 403/451 诊断建议**：单独提示「多为 CDN 按出口 IP/地区
  白名单拦截，核心链通时以真机为准」，不与一般播放失败混报。

## 三段判定 `judge_attempts(cats, user_confirmed=False)`

首次失败不判定失效：自动复测至多 3 次（第二次复测用测试器 12 阶段复核），
综合每次分类输出 `(verdict, basis, confidence, final_category)`，
verdict ∈ normal / observe（待观察）/ abnormal（异常确认）/ pending_confirm（待确认）。

- 语法错误 1 次定案异常；已知挂、仅语法通过（无自测）判待观察不判正常。
- 全部 pass = 正常；有 pass 且失败均为网络类（network_blocked/timeout）
  = 正常（恢复观察）。
- **真机确认 + 有 pass + 失败均为空数据/网络类**
  （needs_live_review/network_blocked/timeout）= 正常：吞异常返空的写法在
  出口被拦时自测/冒烟只剩空数据，测试器复核（含真机确认级联映射）通过后
  判正常；出现 real_fail 则不被压过，按混合/异常规则走。
- 结果混合且真失败 ≥2 = 异常确认（抽样通过不掩盖）；全真失败 = 异常确认；
  全超时 = 异常确认；网络类占多或持续为空 = 待观察。
- 每次判定记录依据与置信度；修复队列只收异常确认，待观察不删配置。

## 真机确认名单维护

- 名单按蜘蛛登记（如配置项 `user_confirmed_normal: ["<显示名>", ...]`），
  只在用户真机明确确认可播后加入，逐个登记不批量放行。
- 加入后跑正式复测对齐判定并记录依据；若后续出现 real_fail 或用户真机
  改报不能播，移出名单按真故障修复。
- 同一蜘蛛的判定在平台、空间与汇报口径必须一致后再报告。
