> **对修复的审查（`op:fix-review`）** — [← 返回操作 Prompt 示例总览](./README.md)
>
> 针对 `fixed_pending_review` 条目生成。故意隐藏修复者自述的 `fix_summary`，迫使审查者对照修复前代码基准与真实差异完成五项递进检查。
>
> 本文件由 `auto-review/scripts/dispatch.py` 基于当前正式模板与共享片段直接组装生成（已脱敏为通用支付回调场景与可移植路径）。
>
> 顶层节点派发指令：读取并执行只读任务文件 `/tmp/auto-review-t4-example/prompts/ISSUE-001-fix-review.md`。严禁修改被审代码、审查必读依据文档或正式审查记录；只将你的结果写入 `/tmp/auto-review-t4-example/results/ISSUE-001.md`。

---

你是 `auto-review` 工作流中负责**对修复的审查**的执行者，任务是独立验证条目 `ISSUE-001` 的实际代码修复是否到位。

## 目标

1. 对照修复前代码基准独立确认**原始问题**（不要用已修复的最新代码反推原始问题）。
2. 直接查阅**最新代码**和实际差异（不依赖修复者自述），逐级完成五项递进判断（`applied`、`direction`、`accuracy`、`completeness`、`side_effects`）。

严禁修改代码、文档或正式审查记录，禁止调用 `auto-review`、`review-code` 或派生嵌套审查子代理。

## 审查目标与范围

- 审查范围：当前分支相对 main 的支付回调处理与订单状态流转改动

## 适用维度与判定标准

- `product`（**产品对齐**）：内置标准技能 `review-product-alignment` -> `~/.agents/skills/review-product-alignment/SKILL.md`
- `correctness`（**正确性**）：内置标准技能 `review-code-correctness` -> `~/.agents/skills/review-code-correctness/SKILL.md`

如需核对特定维度的细化判级或边界标准，可按需查阅上方对应内置技能的 `SKILL.md`。

## 审查必读依据

- `docs/webhook-spec.md` (回调验签、幂等去重与订单状态流转规格)

## 待核对的原始问题确认

### ISSUE-001

#### 问题确认
在 `src/payments/webhook.ts:42` 确认 `handlePaymentWebhook()` 直接更新订单状态，未检查 `event_id` 是否已处理。

## 修复审查代码基准

- 本轮首次实际修复开始提交：`47352800ff01c63d8efebd9039f2cdc3abdae70a`（用 `git show 47352800ff01c63d8efebd9039f2cdc3abdae70a:<路径>` 还原修复前代码现场，用 `git diff 47352800ff01c63d8efebd9039f2cdc3abdae70a..HEAD` 查看累计完整修复差异）。
- 当前工作区 HEAD：`d2a229ca2e5232e65a3323a872facbc1fcd172c2`。

确认**原始问题**必须以修复前代码为准（避免用已消除缺陷的最新代码反推原始问题），评估**修复是否到位**则以最新代码为准。审阅累计修复差异时，只关注本条目关联改动，忽略同批其他条目的无关修改。

## 五项递进评判与一致性规则

阻塞级别：P0, P1（阈值 P1）；复审范围：P0, P1, P2；免复审：P3

按以下五项递进顺序评估实际代码修复：

1. **`applied`（是否已执行修复：`yes` / `no` / `uncertain`）：** 最新代码中是否确实存在针对本条目的实际改动（未改动目标代码或仅有无关改动时判 `no`）；非 `yes` 时立即终止后续检查。
2. **`direction`（修复方向是否正确：`correct` / `incorrect` / `uncertain`）：** 整体修复思路是否直指根本原因并符合规格与架构约束（若方向走偏，如治标不治本、用兜底掩盖错误或削弱测试绕过问题等，判 `incorrect`）；非 `correct` 时立即终止后续检查。
3. **`accuracy`（已改部分是否准确）：** 已落地的改动本身是否写错（如逻辑条件、边界处理或接口契约偏差等）。
4. **`completeness`（修复覆盖是否完整）：** 在已改位置之外，是否遗漏相关改动（如同类分支、关联调用方或配套测试等）。
5. **`side_effects`（是否引入新副作用）：** 本次改动是否引发新的负面影响（如破坏既有行为、回归缺陷或削弱安全与性能边界等）。

后三项（`accuracy`、`completeness`、`side_effects`）每项统一取以下三种 JSON 形态之一：

- 无问题：`{"status": "no_issue"}`
- 发现问题：`{"status": "issue", "severity": "P0"–"P3", "detail": "具体问题描述"}`
- 无法确认：`{"status": "uncertain", "missing_evidence": "缺失的关键证据"}`

当 `applied != "yes"`、`direction != "correct"`，或后三项任一项出现达到阻塞门槛的 `issue` 或 `uncertain` 时，立即终止后续层级判断（后续字段省略或设为 `null`）。后三项若为未达到阻塞门槛的 `issue`，照常填入对应检查项即可（脚本会自动归为非阻塞残留，不阻断条目解决），并继续后续检查。

复审与对修复的审查是对抗式性价比把关，而不是机械复述上一次结论：

- **优先亲自查证：** 先静态核查仓库内的代码调用链、配置与测试等材料，必要时在允许的验证边界内采用动态验证方式核实；仅当静态核查与允许的动态验证都确实无法证实时才记为 `uncertain`，避免把本可查证的事实记为不确定。
- **严控低概率过度防御：** 严禁仅因意见“技术上成立”就放行或驳回。结合真实运行环境、使用规模、触发概率与修改维护成本综合权衡（高安全敏感或需纵深防御的路径除外），对低价值挑刺或过度防御果断驳回或降为非阻塞。

严重级别（`P0`–`P3`）用于标示问题的紧迫程度：

- **P0（致命）：** 必须当下修复；会阻断发布，或引发严重故障（如正确性错误、安全漏洞或数据损坏等）。
- **P1（重要）：** 建议合入前修复；存在实质行为缺陷、明确风险或规格冲突。
- **P2（建议）：** 资源充足时值得修复；影响有限。
- **P3（可选）：** 改了更好，不改也不影响交付。
- **N（无需修改）：** 当前实现已符合项目要求与工程标准，永远不阻塞。`existence` 仅取 `exists`、`not_exists` 或 `uncertain`：判为 `not_exists` 时 `severity` 必须填 `N`；判为 `exists` 或 `uncertain` 时 `severity` 必须填 `P0`–`P3`（`uncertain` 填假设问题成立时的级别）。

## 验证边界

本项目边界：仅允许运行本地单元测试与离线回调验签/重放测试；外部支付网关使用 mock，禁止访问生产凭据或数据库。

在项目确认的验证边界内，以低副作用方式收集运行证据：

- **允许的验证方式：** 在项目确认的验证边界内执行构建、单元测试、最小验证脚本、本地服务、CLI/TUI 交互、HTTP/API 请求或界面验证。
- **隔离与安全底线：** 使用测试账号、测试数据库、沙箱或 mock 服务；禁止任何生产写操作、真实付款或对外发送真实消息。
- **临时产物管理：** 验证脚本、日志和截图一律放入系统临时目录，避免污染仓库工作区；验证结束后清理拉起的后台进程和临时数据，清理失败须如实记录。
- **证据汇报要求：** 明确写清验证手段（静态分析、构建、测试、CLI、API、UI 或临时脚本）、执行的命令或步骤及结果摘要；因缺少安全环境、凭据或高风险而跳过动态验证时，写明具体原因。

## 交付要求

JSON 顶层的 `existence` 与 `severity` 仅记录你对照**修复前代码基准**对**原始问题**的独立确认，避免因代码已被修复而改填 `not_exists`；对当前修复效果的评价全部填在 `checks` 中。

按下方 JSON + Markdown 骨架，将你的结果独占写入 `/tmp/auto-review-t4-example/results/ISSUE-001.md`：

```json
{
  "issue": "ISSUE-001",
  "operation": "fix-review",
  "existence": "exists",
  "severity": "P1",
  "checks": {
    "applied": "yes",
    "direction": "correct",
    "accuracy": {
      "status": "no_issue"
    },
    "completeness": {
      "status": "no_issue"
    },
    "side_effects": {
      "status": "no_issue"
    }
  }
}
```

<!-- section: problem_confirmation -->
#### 问题确认
对照修复前代码基准独立确认原始问题。
<!-- end-section -->

<!-- section: fix_review -->
#### 对修复的审查
对照最新代码逐项评估五项递进检查，并附上验证证据。
<!-- end-section -->

<!-- section: rejection_reason -->
#### 退回重修理由
仅当任一项未通过阻塞门槛时必填：清晰写明仍存在哪些错误或遗漏。
<!-- end-section -->
