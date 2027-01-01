# 开箱即用的 `auto-review` 典型工作流预设

在风险与规模相近的改动之间，绝大多数 `auto-review` 拓扑与规则保持不变，每次通常只需微调**审查目标**、**审查必读依据**、**审查方式**（常规整体审查、自定义维度或内置多维）与**模型分工**。借助统一命令行入口 [`auto_review.py`](../../../skills/review/auto-dag/auto-review/scripts/auto_review.py)，**日常使用无需手敲命令——只需在对话中告诉 Agent 需求，Agent 会自动依次执行 `preflight`、`plan`、`render` 与 `summary`**。

> 想先看运行期每个底层环节（初审、复审、修复、对修复的审查与复审修复审查）实际发给 Agent 的完整 Prompt 长什么样？详见 [组装后的操作 Prompt 示例](../prompts/README.md)。

## 递增能力预设阶梯

每一档预设都在前一档的基础上叠加一项核心能力：

| 预设档位 | 预置工作流文件 | 拓扑结构与默认维度 | 节点数 | 适用场景 |
|---|---|---|---:|---|
| **快速体验** | [`quick-demo.yaml`](./quick-demo.yaml) | 1 轮、单节点、整改深度 3；`[]`（不限定维度常规整审，不依赖原子技能） | 4 | 首次低成本试跑，走通初审、复审、修复与独立验证闭环 |
| **轻量整审** | [`lightweight.yaml`](./lightweight.yaml) | 1 轮、单节点、整改深度 7；`[]`（不限定维度常规整体审查，不依赖原子技能） | 8 | 日常轻量改动，不拆分多维子任务，全部问题进入终态后自动空过 |
| **多维审查** | [`multi-dimension.yaml`](./multi-dimension.yaml) | 1 轮、单节点、整改深度 7；普通档 6 维（`correctness`、`necessity`、`consistency` + `product`、`architecture`、`test`，缺依据删对齐维） | 8 | 日常 PR 与核心功能主力，借助 Staid Coder 原子技能分维把关 |
| **双模型双审** | [`dual-model-review.yaml`](./dual-model-review.yaml) | 1 轮、Claude Code \|\| Codex 并行初审 → 综合 → 9 次交替整改；全面档 9 维（缺依据删对齐维） | 12 | 高风险或核心模块改动，兼顾双模型并行盲审与交替核验 |

> **需要 3 轮多轮重审（36 个节点）？** 直接让 Agent 选择 `multi-round` 预设，或运行 `auto_review.py render --preset multi-round` 展开，无需维护静态长文件。
>
> **关于整改阶段的跨模型交替：** `quick-demo`、`lightweight` 与 `multi-dimension` 静态预设保持 `default` 执行者以兼容单模型环境；本机同时装有 Claude Code 与 Codex 时，在草稿中为整改阶段开启跨模型交替不增加节点数，也不要求多 worktree。

## 前置准备

1. 准备 Python 3.9+ 运行环境（仅依赖标准库）。
2. 安装 Staid Coder 中文审查技能（`npx skills@latest add CodedagAI/staid-coder/locales/zh-cn --skill '*'`；若仅使用 `quick-demo`、`lightweight` 或自定义维度，单独安装 `auto-review` 即可独立运行）。
3. 安装 CodeDAG CLI（`cdg`）与 `codedag@codedag` 插件，并确认：
   ```bash
   cdg --version
   cdg auth status --local
   ```
4. 在待审查的 Git 仓库执行 `cdg init` 并确保工作区干净。若以 `isolated-branches` 运行双模型并行初审，建议在 `cdg init` 时至少注册 2 个 Git worktree。

## 方式一：让 Agent 通过 `auto-review` 自动编排（推荐）

直接用自然语言说明审查范围和档位偏好，Agent 会完成预检、发现依据与 `REVIEW.md`、编辑系统临时 JSON 草稿、预览展开结果、调用 `render --validate` 生成并校验工作流，并在完成后通过 `summary` 汇报结论：

```text
用 auto-review 按 multi-dimension 预设审查当前分支相对 main 的支付回调处理改动，
参考 docs/webhook-spec.md 和仓库里的 REVIEW.md，缺少依据的对齐维度自动去掉。
先生成并校验工作流交我确认，再提交执行。
```

## 方式二：基于预置示例按本机安装路径重建

本目录下的 4 份 `.yaml` 示例内置可移植配置快照（不含本机路径），并为保证单文件自包含而在命令中内联了 `--context-stdin` 上下文。用 `render --from` 按当前本机技能安装路径重建时，上下文会自动外置到 `.codedag/local/auto-review/contexts/`，节点命令会精简为单行 `--context-file` 调用：

```bash
python3 -B ~/.agents/skills/auto-review/scripts/auto_review.py render \
  --from ./locales/zh-cn/examples/review/workflows/lightweight.yaml \
  --target "当前分支的最新一次提交" \
  --verification "仅允许运行本地单元测试。" \
  --output .codedag/dags/lightweight.yaml \
  --validate --summary
```

如需在示例基础上微调维度、多目标或权限档位，先用 `plan --from <示例.yaml> --save /tmp/auto-review-<主题>-draft.json` 导出草稿并编辑，再运行 `render --config /tmp/auto-review-<主题>-draft.json --output .codedag/dags/<名称>.yaml --validate`。

## 方式三：直接生成 3 轮 `multi-round` 预设（36 节点）

```bash
python3 -B ~/.agents/skills/auto-review/scripts/auto_review.py render \
  --preset multi-round \
  --target "v1.2.0 之后鉴权与计费模块的全部改动与测试" \
  --verification "允许本地单测与集成测试，外部服务使用 mock。" \
  --record-file-prefix docs/reviews/auth-multi-round \
  --output .codedag/dags/auth-multi-round.yaml \
  --validate --summary
```

提交执行与汇总结果：

```bash
cdg dag submit .codedag/dags/lightweight.yaml
cdg dag status
python3 -B ~/.agents/skills/auto-review/scripts/auto_review.py summary \
  --workflow .codedag/dags/lightweight.yaml
```
