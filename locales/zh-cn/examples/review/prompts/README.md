# 组装后的 `auto-review` 操作 Prompt 示例

在 [`../workflows/`](../workflows/README.md) 下的工作流预设中，多单元初审节点和整改节点会在运行期调用 `dispatch`，把模板、共享规范片段、上下文切片与结果骨架拼装成独立任务文件，再派发给对应的 subagent 执行。本目录收录了这些**运行期实际组装出来的完整 Prompt 成品**（直接由脚本基于正式模板渲染，并脱敏为通用支付回调场景），方便你在安装前直观评估每个环节的审查粒度与约束边界。

> 这些示例存放在 `examples/` 目录下仅供人类阅读参考，安装技能时不会被复制到 Agent 的技能目录中，也不占用运行期上下文。

## 全生命周期示例目录

| 阶段 | 操作类型 | 示例文件 | 重点关注 |
|---|---|---|---|
| **1. 单元初审（内置专项维度）** | `op:review` | [`01-initial-review-builtin.md`](./01-initial-review-builtin.md) | 要求先读内置技能 `SKILL.md` 并沿用其 `P0`–`P3` 判级标准，不重复定义通用级别，也不含 `N` |
| **1b. 单元初审（常规整体审查）** | `op:review` | [`01b-initial-review-general.md`](./01b-initial-review-general.md) | 不限定维度（`dimensions: []`），不依赖内置原子技能，展开通用 `P0`–`P3` 定义 |
| **2. 独立复审（普通对抗式复审）** | `op:meta-review` | [`02-meta-review.md`](./02-meta-review.md) | 对抗式核验问题存在性、阻塞性、根因分析与修复方案（JSON 头部含 `agreement` 字段），并附 `N` 配对规则 |
| **2b. 独立复审（跳过核验）** | `op:meta-review` | [`02b-meta-review-skip-verification.md`](./02b-meta-review-skip-verification.md) | 修复者主动跳过修改后触发；带入 `skip_reason`，仅核验存在性与阻塞性（不含 `agreement`） |
| **3. 独立修复** | `op:fix` | [`03-fix.md`](./03-fix.md) | 限定可修改边界与最小根因修复，包含有意跳过规则，顶部附顶层节点按冲突二选一的串行 / 并行派发指令 |
| **4. 对修复的审查** | `op:fix-review` | [`04-fix-review.md`](./04-fix-review.md) | 故意切掉修复者的 `fix_summary`，迫使审查者对照修复前 `git show` / `git diff` 基准完成五项递进检查 |
| **5. 对修复审查的复审** | `op:fix-meta-review` | [`05-fix-meta-review.md`](./05-fix-meta-review.md) | 补丁被驳回后触发；独立复核上一轮修复审查结论与退回重修理由，排查误驳回、遗漏或过度防御 |

## 未单列的其他运行期变体说明

- **自定义或混合维度：** 当单元同时包含内置与自定义维度时，`op:review` 会声明内置维度沿用各自 `SKILL.md` 的判级标准，并为自定义维度展开通用 `P0`–`P3` 定义。
- **共享工作区代码基准：** 在 `executionMode: "shared-workspace"` 模式下，`op:fix-review` 与 `op:fix-meta-review` 的「修复审查代码基准」一节会从 `fix_start_commit` 切换为基于 `baseRef` 与当前工作区的综合核查指引。
- **单单元初审：** 当初审节点仅负责 1 个审查单元时，工作流 YAML 节点内会直接呈现完整审查正文并通过 `record --input` 落盘，无需再经 `dispatch`（可直接查看 [`../workflows/lightweight.yaml`](../workflows/lightweight.yaml) 的任务 1）。
