# Staid Coder — AI 多维代码审查与自动整改

[![Reviewed with Staid Coder](https://img.shields.io/badge/Reviewed%20with-Staid%20Coder-0969da)](https://github.com/CodedagAI/staid-coder)

**由 [CodeDAG](https://codedag.com/zh) 开源的工程技能集，首发聚焦多维代码审查与自动整改专题。**

使用 Claude Code 或 Codex 从 9 个专业维度审查代码；借助 CodeDAG 自动完成单模型或跨模型初审、独立复审去噪、独立分支自动修复、修复验证与多轮重审。

[工作方式与包含技能](#工作方式与包含技能) · [安装使用](#安装使用) · [真实案例（52 → 12）](#真实案例52-条初审意见--12-条验证修复) · [快速体验与工作流预设](#快速体验与典型工作流预设) · [命名由来](#为什么叫-staid) · [English](../../README.md) · 简体中文

---

## 工作方式与包含技能

Staid Coder 将代码审查组织为三层递进能力：聚焦单一视角的原子审查技能、并行编排多维度的复合审查技能，以及无人值守的全自动审查与修复流程。

### 1. 原子审查技能（9 个维度）

每个原子技能只聚焦一个独立的审查视角，可按需直接单独调用：

- **通用代码审查维度（6 个）：**
  - [`review-code-correctness`](./skills/review/atomic/review-code-correctness/SKILL.md) **正确性**：排查局部逻辑错误，如状态、并发与边界处理缺陷。
  - [`review-code-necessity`](./skills/review/atomic/review-code-necessity/SKILL.md) **必要性**：识别多余实现、过度防御及低价值兼容层。
  - [`review-code-consistency`](./skills/review/atomic/review-code-consistency/SKILL.md) **一致性**：检查重复实现、绕过既有共享能力与约定漂移。
  - [`review-code-security`](./skills/review/atomic/review-code-security/SKILL.md) **安全性**：排查可由真实攻击路径触发的越权、注入与敏感信息风险。
  - [`review-code-performance`](./skills/review/atomic/review-code-performance/SKILL.md) **性能**：识别热路径冗余开销、规模瓶颈与资源泄漏风险。
  - [`review-code-maintainability`](./skills/review/atomic/review-code-maintainability/SKILL.md) **可维护性**：排查抬高长期理解、修改与扩展成本的结构退化。
- **规范对齐审查维度（3 个）：**
  - [`review-product-alignment`](./skills/review/atomic/review-product-alignment/SKILL.md) **产品对齐**：核验实际产品行为与产品意图是否一致（支持静态与动态验证）。
  - [`review-architecture-alignment`](./skills/review/atomic/review-architecture-alignment/SKILL.md) **架构对齐**：静态核验实际代码架构与既定架构决策、契约是否一致。
  - [`review-test-alignment`](./skills/review/atomic/review-test-alignment/SKILL.md) **测试对齐**：静态核验测试代码与预期测试场景、验收断言是否一致。

### 2. 复合审查技能（ [`review-code`](./skills/review/composite/review-code/SKILL.md) ）

统一的多维审查入口。调用 [`review-code`](./skills/review/composite/review-code/SKILL.md) 后，它会确认审查范围与依据，按需并行调度上述多个原子技能，对发现做语义去重、化解维度分歧，并按优先级汇总输出审查报告。

*上述 9 个原子技能与 [`review-code`](./skills/review/composite/review-code/SKILL.md) 仅需 Claude Code 或 Codex 即可独立运行。*

### 3. 全自动审查与修复（ [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md) ，基于 CodeDAG）

当一次审查产出几十条意见时，甄别误报、核实分歧、修复阻塞问题并独立验证改动是否到位，很快就会变成繁琐的人工负担。 [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md) 将同一套 9 维审查标准编排为 [CodeDAG](https://codedag.com/zh) 无人值守工作流：**你只需负责开头确认设置和最后决定是否合入，中间整套审查与修复闭环全部由 CodeDAG 自动跑完，全程无需盯守或介入**——包括初审（任选 Claude Code、Codex 或两者并行）、独立复审、独立分支自动修复、修复后独立验证，以及按设定开启下一轮全新会话重审：

```mermaid
flowchart TD
  IN(["人工初始设定<br/>范围 · 模型 · 轮数<br/>代码与文档"])

  subgraph S1["1. 自动初审 · 任选其一或并行"]
    CC["Claude Code<br/>全新会话独立初审"]
    CX["Codex<br/>全新会话独立初审"]
    SYN["分级分流<br/>（双模型时自动<br/>合并去重）"]
    CC --> SYN
    CX --> SYN
  end

  IN --> CC
  IN --> CX

  EX(["记录备案<br/>无需修改"])

  subgraph S2["2. CodeDAG 全自动逐条复审与修复 · 独立分支"]
    MR["独立复审<br/>核验成立性、风险<br/>与修复成本"]
    NB(["无需修改"])
    FX["自动修复代码<br/>最小根因改动"]
    FR["独立验证修复<br/>对照修复前后代码"]
    RS(["已解决"])
    MR -->|"误报或非阻塞"| NB
    MR -->|"确认为阻塞问题"| FX
    FX --> FR
    FR -.->|"未到位<br/>打回重修"| FX
    FR -->|"验证通过"| RS
  end

  SYN -->|"低优先级 P3<br/>（可选建议）"| EX
  SYN -->|"中高优先级 P0–P2<br/>（致命–建议）"| S2

  GATE{{"本轮处理完成<br/>已达设定总轮数？<br/>（建议共 1–3 轮）"}}
  NEXT(["自动进入下一轮 ↻<br/>用全新会话重审<br/>修复后的代码"])
  DONE(["自动完成<br/>交由人工决定合入<br/>无遗留阻塞问题"])

  EX --> GATE
  NB --> GATE
  RS --> GATE
  GATE -->|"未达到"| NEXT
  GATE -->|"已达到"| DONE

  classDef io fill:#f6f8fa,stroke:#6e7781,color:#24292f
  classDef review fill:#ddf4ff,stroke:#0969da,color:#0a3069
  classDef fix fill:#fff8c5,stroke:#bf8700,color:#4d2d00
  classDef done fill:#dafbe1,stroke:#1a7f37,color:#116329
  classDef skip fill:#f3f4f6,stroke:#8c959f,color:#57606a
  classDef gate fill:#fbefff,stroke:#8250df,color:#3d1f73

  class IN,NEXT io
  class CC,CX,SYN,MR,FR review
  class FX fix
  class RS,DONE done
  class EX,NB skip
  class GATE gate
```

*优先级说明：`P0` 致命 · `P1` 重要 · `P2` 建议 · `P3` 可选（默认将 `P0`–`P1` 设为阻塞合入，`P0`–`P2` 进入独立复审，`P3` 仅记录备案、不阻塞合入，以上阈值均可按需调整）。*

*灵活配置：初审可任选 Claude Code 或 Codex 其一，也可两者并行以获得跨模型视角；总轮数按改动风险自行设定（推荐日常改动跑 1 轮，高风险或发布前跑 2–3 轮）。*

---

## 安装使用

建议整组安装全部 11 个技能，避免单独安装 [`review-code`](./skills/review/composite/review-code/SKILL.md) 或 [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md) 时遗漏其调用的 9 个原子审查技能。

> **中英文版本请二选一：** 中英文版本包含同名技能，请只选择其中一种语言安装，不要同时安装，以免造成覆盖或调用混乱。

**安装简体中文版：**

```bash
# 安装全部 11 个技能（推荐）
npx skills@latest add CodedagAI/staid-coder/locales/zh-cn --skill '*'

# 或浏览并按需勾选单个技能
npx skills@latest add CodedagAI/staid-coder/locales/zh-cn
```

**或安装英文版：**

```bash
# 安装全部 11 个技能（推荐）
npx skills@latest add CodedagAI/staid-coder --skill '*'

# 或浏览并按需勾选单个技能
npx skills@latest add CodedagAI/staid-coder
```

### [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md) 前置依赖

前 10 个技能无额外依赖。运行 [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md) 前，请先完成 Python 3.9+ 与 CodeDAG 环境准备：

1. **安装 Python 3.9+：** `auto-review` 脚本（`scripts/auto_review.py`）仅依赖 Python 3.9+ 标准库。
2. **安装 CodeDAG CLI（`cdg`）并登录：** 参考 [安装与登录指南](https://codedag.com/zh/docs/get-started/installation)，确认 `cdg --version` 与 `cdg auth status --local` 正常。
3. **安装 CodeDAG Guide 插件（`codedag@codedag`）：** 参见 [`CodedagAI/codedag-plugin-marketplace`](https://github.com/CodedagAI/codedag-plugin-marketplace)。
4. **初始化目标仓库：** 在待审查的仓库根目录执行 `cdg init`。

---

## 为什么叫 "Staid"？

"Staid" 的本义是稳重、严谨、不追逐浮躁风潮。在这里，**STAID** 也代表 **Specification-Tested, Agent-Iterated Development**（以规格测试为基准、由 Agent 迭代的开发方法）——这是我们对 "Vibe Coding" 的解药：把具体实现大胆委派给 Agent，同时牢牢守住规格、测试与跨模型审查的工程底线。我们将按实战成熟度逐专题开源这套技能体系，首发即代码审查与自动整改。

---

## 真实案例：52 条初审意见 → 12 条验证修复

在 CodeDAG 登录与计费模块上使用 [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md) 运行 Claude Code 与 Codex 跨模型自动审查，第一轮实测数据如下：

| 第一轮跨模型审查指标 | 数量 |
|---|---:|
| Claude Code 独立提出的意见 | 40 |
| Codex 独立提出的意见 | 22 |
| 合并去重后的意见总数 | 52 |
| 低优先级可选意见（`P3`，跳过复审） | 23 |
| 经独立复审确认为误报或不阻塞的意见 | 17 |
| 最终自动修复并独立验证通过的阻塞问题 | 12 |

后续两轮在最新代码上换干净会话重扫，分别继续修复并验证通过了 13 条与 3 条高危问题，直至阻塞问题清零。

---

## 设计亮点

- **从初审到修复验证全程自动化：** 不止停留在输出评论，而是将初审、复审、自动修复、修复后审查与多轮重审串成无人值守闭环；你只需开头定范围、结尾决定是否合入。
- **显式工作流编排与隔离，保证确定性执行：** 通过 CodeDAG 将各环节拆为显式编排的独立任务，每步都在全新会话与独立 Git 分支中推进，避免单技能执行时的随机跳步与自我辩护，修复者也不审自己的补丁。
- **多模型全链路配合：** Claude Code 与 Codex 既可在初审阶段并行盲审、合并去重以覆盖不同视角，也可在整改链中交替承担对抗式复审、修复与验证，减少单模型盲区。
- **性价比把关与分级降噪：** 按真实场景、触发概率与维护成本过滤过度防御和低价值挑刺，低优先级条目直接备案免复审，只有扛过独立复审的共识阻塞项才会修改代码。
- **显式分维，专治 AI 编码通病：** 将 9 个维度显式拆开按需组合，兼顾代码质量与产品、架构、测试对齐（按语义识别现有文档并兼容 `REVIEW.md`）；其中「必要性」专治大模型过度设计与过度防御，「一致性」专补上下文与记忆受限导致的不一致。
- **支持低副作用真实动态验证：** 不止静态读代码，可按产品形态通过测试、CLI、接口调用，或用 browser use / computer use 实际操作 UI 核验真实行为与修复效果。
- **运行过程可控且实时可观察：** 相比直接写脚本调用 Agent CLI，通过 CodeDAG 与 YAML 工作流运行，你可以随时暂停、中断并在原会话恢复单个节点或整个工作流，实时查看节点状态与执行日志，必要时也能直接接入原生会话纠偏；更多优势详见 [何时用 CodeDAG](https://codedag.com/zh/docs/introduction/when-to-use) 与 [设计理念](https://codedag.com/zh/docs/introduction/design-philosophy)。

---

## 快速体验与典型工作流预设

为降低初次理解与日常复用门槛，我们提供 **4 份开箱即用的工作流预设**（外加 `--preset multi-round` 一键展开 3 轮 36 节点重审）与统一命令行入口 [`auto_review.py`](./skills/review/auto-dag/auto-review/scripts/auto_review.py)。实际使用时**无需手敲命令行**，只需在对话中告诉 Agent 审查范围与偏好，Agent 会自动确定审查方式、微调维度与模型分工并调用脚本生成合规工作流（详见 [工作流预设与快速体验指南](./examples/review/workflows/README.md)；想提前查看各环节 subagent 实际收到的完整指令，见 [组装后的操作 Prompt 示例](./examples/review/prompts/README.md)）：

- **快速体验（[`quick-demo.yaml`](./examples/review/workflows/quick-demo.yaml)）：** 1 轮、单节点、整改深度 3，不限定维度常规整审（`dimensions: []`，共 4 节点），不依赖 9 个原子技能，适合首次低成本跑通完整闭环。
- **轻量整审（[`lightweight.yaml`](./examples/review/workflows/lightweight.yaml)）：** 1 轮、单节点、整改深度 7，不限定维度常规整体审查（`dimensions: []`，共 8 节点），不拆多维子任务、不依赖原子技能；本机同时装有 Claude Code 与 Codex 时推荐在整改阶段开启跨模型交替。
- **多维审查（[`multi-dimension.yaml`](./examples/review/workflows/multi-dimension.yaml)）：** 1 轮、单节点、整改深度 7，默认普通档 6 维（`correctness`、`necessity`、`consistency` + `product`、`architecture`、`test`，缺依据删对齐维，共 8 节点），适合日常 PR 与核心功能改动。
- **双模型双审（[`dual-model-review.yaml`](./examples/review/workflows/dual-model-review.yaml)）：** 1 轮、Claude Code ∥ Codex 并行初审 → 综合去重 → 9 次交替模型整改（共 12 节点），默认全面档 9 维（缺依据可删对齐维），适合高风险核心模块；发布前可让 Agent 使用 `multi-round` 预设展开为 3 轮 36 节点多轮重审。

---

## 支持与徽章

认同这套稳重工程实践？欢迎 Star 本仓库，或在你的项目 README 中添加徽章：

[![Reviewed with Staid Coder](https://img.shields.io/badge/Reviewed%20with-Staid%20Coder-0969da)](https://github.com/CodedagAI/staid-coder)

```markdown
[![Reviewed with Staid Coder](https://img.shields.io/badge/Reviewed%20with-Staid%20Coder-0969da)](https://github.com/CodedagAI/staid-coder)
```

---

## 相关链接与许可证

- [CodeDAG 官网](https://codedag.com/zh) · [文档](https://codedag.com/zh/docs) · [CodeDAG 仓库](https://github.com/CodedagAI/codedag-home) · [社区讨论](https://github.com/CodedagAI/codedag-home/discussions)
- 本仓库采用 [MIT License](../../LICENSE) 开源。
