> **独立修复（`op:fix`）** — [← 返回操作 Prompt 示例总览](./README.md)
>
> 针对 `consensus_confirmed`（或立即修模式 `pending_fix`）条目生成。在可修改边界内实施最小根因修复，或在核实问题不再成立/非阻塞时按规则有意跳过。
>
> 本文件由 `auto-review/scripts/dispatch.py` 基于当前正式模板与共享片段直接组装生成（已脱敏为通用支付回调场景与可移植路径）。
>
> 顶层节点串行派发指令：读取并执行任务文件 `/tmp/auto-review-t3-example/prompts/ISSUE-001-fix.md`。本任务串行执行，工作区内无并发修改；只将你的结果写入 `/tmp/auto-review-t3-example/results/ISSUE-001.md`。
>
> 顶层节点并行派发指令：读取并执行任务文件 `/tmp/auto-review-t3-example/prompts/ISSUE-001-fix.md`。同一工作区可能存在其他修复并发修改无关文件；若构建或测试受并发改动影响而失败，请等待后重试，重试仍失败则向节点汇报而不要无限阻塞。只将你的结果写入 `/tmp/auto-review-t3-example/results/ISSUE-001.md`。

---

你是 `auto-review` 工作流中负责解决条目 `ISSUE-001` 的**修复**执行者。

## 目标

先独立阅读当前工作区中的相关代码、调用方、规格和测试，按最新代码独立确认问题本身，再以与风险相称的最小根因改动彻底修复，不得削弱测试或顺手做无关重构。

## 范围与可修改边界

审查目标范围：
- 审查范围：当前分支相对 main 的支付回调处理与订单状态流转改动

可修改边界：
仅允许修改上述审查目标涵盖的代码、相关测试或本身作为审查目标的文档；仅作审查必读依据（basis）的文档保持严格只读。

严禁修改仅作判断依据（`basis`）的文档，严禁直接编辑正式审查记录，禁止调用 `auto-review`、`review-code` 或派生嵌套审查子代理。

## 适用维度与判定标准

- `product`（**产品对齐**）：内置标准技能 `review-product-alignment` -> `~/.agents/skills/review-product-alignment/SKILL.md`
- `correctness`（**正确性**）：内置标准技能 `review-code-correctness` -> `~/.agents/skills/review-code-correctness/SKILL.md`

如需核对特定维度的细化判级或边界标准，可按需查阅上方对应内置技能的 `SKILL.md`。

## 审查必读依据（只读参考）

- `docs/webhook-spec.md` (回调验签、幂等去重与订单状态流转规格)

## 待解决问题

### ISSUE-001

#### 本次重新评估结论
确认 `src/payments/webhook.ts:42` 存在 P1 阻塞问题：同一 `event_id` 的 `payment.succeeded` 回调重复投递时会二次流转订单并重复触发履约事件。修复方案：在同一数据库事务内先检查并写入 `processed_webhook_events`，若 `event_id` 已存在则直接返回 200 而不重复派发履约事件，并补充重复投递单元测试。

## 有意跳过修复规则

若你独立核实最新代码（必要时在允许的验证边界内采用动态验证）后，确认待修对象（以及退回重修指出的未解决问题与阻塞性副作用）已不存在、非阻塞或确实无法确认（`uncertain`），可不修改代码并将 `applied` 设为 `false`、`intentionally_skipped` 设为 `true`，在 `skip_reason` 段落写清证据与理由。仅当静态核查与允许的动态验证都无法证实时才标为 `uncertain`；若仍存在明确的阻塞性问题待处理，禁止跳过修复。

## 严重级别与阻塞策略

阻塞级别：P0, P1（阈值 P1）；复审范围：P0, P1, P2；免复审：P3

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

按下方 JSON + Markdown 骨架，将你的独立问题确认与修复说明独占写入 `/tmp/auto-review-t3-example/results/ISSUE-001.md`：

```json
{
  "issue": "ISSUE-001",
  "operation": "fix",
  "existence": "exists",
  "severity": "P1",
  "applied": true,
  "intentionally_skipped": false
}
```

<!-- section: problem_confirmation -->
#### 问题确认
基于最新代码独立确认问题本身（位置、根因及适用的维度专项字段）。
<!-- end-section -->

<!-- section: fix_summary -->
#### 修复说明
若 applied=true（此时省略 skip_reason）：写明实际修改内容、涉及文件、验证命令与结果，以及相对参考方案的任何调整。
<!-- end-section -->

<!-- section: skip_reason -->
#### 跳过理由
若 applied=false 且 intentionally_skipped=true（此时省略 fix_summary）：结合证据说明为何待修问题已不存在、非阻塞或无法确认。
<!-- end-section -->
