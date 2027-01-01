# 配置参考

本文说明 `auto-review` 的 JSON 草稿结构、全部字段约束及工作流复用与重建。决策权衡见 [规划指南](planning.md)，工作流中断后的断点接续另见 [断点接续参考](resumption.md)。完整 CLI 参数可通过 `python3 -B <skill-dir>/scripts/auto_review.py <subcommand> --help` 查询。

## 1. 导出草稿模板与配置示例

新建审查时，无需手工拼写 JSON，可直接用 `plan` 导出带全部可决策字段和默认值的可编辑草稿模板（待填项目事实留空位，由 `missing_required_facts` 明确标出）：

```bash
# 基于预设导出可编辑草稿模板（按本次审查主题命名，避免跨会话覆盖）
python3 -B <skill-dir>/scripts/auto_review.py plan --preset multi-dimension --save /tmp/auto-review-<主题>-draft.json --json

# 不基于预设，导出空白全字段草稿模板
python3 -B <skill-dir>/scripts/auto_review.py plan --blank --save /tmp/auto-review-<主题>-draft.json --json
```

最小合法草稿只需提供三项必填项目事实：`targets`、`verification` 和 `record_file_prefix`（`basis` 为可选；若用户只说“审一下最新提交”，由主 Agent 结合仓库习惯拟定推荐的 `verification` 与 `record_file_prefix` 并在确认环节回显）。省略的策略字段自动使用引擎默认值（常规整体审查 `dimensions: []`、1 轮、单节点 `default`、逐条一致即修深度 7、阻塞 `P1`、`isolated-branches`）；若要基于内置预设，只需补加 `"preset": "<预设名>"` 即可：

```json
{
  "targets": [{"scope": "当前分支的最新一次提交"}],
  "verification": "仅允许本地构建与单元测试，禁止外部写操作。",
  "record_file_prefix": "docs/reviews/latest-commit-review"
}
```

多目标、跨模型、节点覆写与自定义维度示例：

```json
{
  "scope": "当前分支相对 main 的退款接口变更及其测试",
  "targets": [
    {"id": "python", "scope": "sdk/python/"},
    {"id": "javascript", "scope": "sdk/javascript/"},
    {"id": "go", "scope": "sdk/go/"}
  ],
  "basis": [{"path": "docs/refund-api.md", "for": ["product"]}],
  "dimensions": [
    "correctness",
    "security",
    {"id": "api-compat", "name": "接口兼容性", "criteria": "不得破坏已发布公开签名与错误码契约。"},
    {"id": "i18n", "name": "国际化文案"}
  ],
  "rounds": 2,
  "initial": {
    "runs": [
      {"agent": "claude", "mode": "auto"},
      {"agent": "codex", "mode": "approve-for-me"}
    ],
    "node_by": ["target", "run"]
  },
  "synthesis_agent": {"agent": "claude", "mode": "auto"},
  "remediation": {
    "chain_by": "shared",
    "timing": "consensus",
    "depth": 9,
    "agents": [
      {"agent": "claude", "mode": "auto"},
      {"agent": "codex", "mode": "approve-for-me"}
    ]
  },
  "blocking": "P1",
  "verification": "允许各 SDK 本地单测，禁止真实外部请求。",
  "record_file_prefix": "docs/reviews/refund-review",
  "workflow": {
    "executionMode": "isolated-branches",
    "maxConcurrency": 3,
    "taskAutoAccepted": "always",
    "dagAutoAccepted": "none"
  },
  "overrides": [
    {
      "match": {"role": "remediation", "pass": "last"},
      "set": {"autoAccepted": "none"}
    }
  ]
}
```

## 2. 关键字段约束

- **`targets`：** 必填非空数组。`scope` 建议按提交与修改语义简洁描述，避免逐个罗列文件清单。仅有 1 个目标时可省 `id`（主记录为 `<prefix>-r{轮次}.md`）；2 个及以上目标时每个 `id` 须唯一且匹配 `^[a-z0-9][a-z0-9-]{0,31}$`。每个目标可单独覆写 `dimensions` 和追加 `basis`。
- **`basis`：** 可选数组（审查必读依据；无核心必读文档时可省略）。仅填入缺少它就无法完成本次主体判断的核心规格、架构、UI 或测试文档，避免填入常规仓库开发规范（如 `AGENTS.md`、`CLAUDE.md`、`REVIEW.md` 等）或泛背景文档。每项可写路径字符串或对象 `{"path": "...", "for": ["product"], "note": "..."}`；通用必读依据可省略 `for`。
- **`dimensions`：** 可选字段。写 `[]` 或无预设时省略，表示常规整体审查（不限定具体维度，每目标 1 个整体审查单元，且 `initial.node_by` 不能包含 `"dimension"`）。指定维度时，内置维度仅接受 9 个稳定英文 ID；同一目标内禁止重复声明同一维度（独立重复审查通过 `initial.runs` 表达）。需同一审查者联合审多个维度时，写成嵌套数组（如 `[["correctness", "consistency"], "security"]`）。自定义维度须提供 `id` 与 `name`，`criteria` 为可选非空字符串（省略时按名称、依据与工程实践审查），且 `id` 不得与内置 ID 冲突。
- **`initial.runs` / `synthesis_agent` / `remediation.agents`：** 元素可写 `"default"`、`"claude"`、`"codex"`，或对象 `{"agent": "...", "mode": "...", "model": "...", "effort": "..."}`。多轮审查中，`remediation.agents` 除按整改序号循环外，每轮还会将起始位置顺移一位（双模型配置下奇数轮与偶数轮的首个整改节点互换模型）；当 `initial.runs` 仅有 1 路且该执行者位于多模型 `remediation.agents` 中时，初审也会按轮次同步交替，确保每轮首个整改节点继续与本轮初审错开。以上均为默认行为，需要固定或指定特定轮次模型时可通过 `overrides` 覆盖。
- **`remediation.timing` 与 `depth`：** 逐条一致即修（`"consensus"`）要求 `depth >= 3`；初审后立即修（`"immediate"`）每轮只排 1 次整改且禁止填写 `depth`。
- **`blocking`：** 单一标量阈值 `"P0"`、`"P1"`、`"P2"` 或 `"P3"`（默认 `"P1"`）。
- **`verification`：** 必填非空字符串，明确允许的动态验证方式、测试环境和副作用禁令；用户未主动说明时，由主 Agent 按项目情况给出安全推荐值并在确认环节回显。
- **`record_file_prefix`：** 必填非空字符串（无论是否使用预设）。须为仓库内可被 Git 正常跟踪的相对路径，禁止指向 `.codedag/`、`.git/` 或被 `.gitignore` 忽略且未跟踪的路径（运行期需随分支在节点间传递状态并同步回退）；若不希望过程记录进入主分支，可在收尾汇总后归档到本地并清理（见 [审查方法与结果解释](review-methodology.md)）。用户未指定时，由主 Agent 按项目文档目录习惯和本次审查主题拟定推荐路径并在确认环节回显。
- **`subagent_concurrency`：** 可选正整数（`>= 1`，省略时默认 `4`），表示工作流任意时刻同时活跃的子 Agent 并发总上限；渲染时脚本按初审阶段与整改阶段各自的实际并行节点数自动分摊到每个节点（写入多单元初审与整改节点指令）。通过 `plan --preset/--blank --save` 导出草稿时，脚本会按本机静态 CPU 核数与物理总内存自动预填推荐值。
- **`workflow`：** 可选对象，支持 `executionMode`（`"isolated-branches"` 或 `"shared-workspace"`）、`baseRef`、`maxConcurrency`（仅限制 CodeDAG 并发节点/顶层会话/工作区数，节点内部派发的 subagent 另计）、`excludeWorkspaces`、`taskAutoAccepted`、`dagAutoAccepted` 与 `mergeConflictAgent`。
- **`overrides`：** 可选数组。节点展开后按顺序评估规则，`match` 支持 `role`、`agent`（按当前生效执行者匹配）、`round`、`chain`、`target`、`dimension_group`、`run` 与 `pass`（正整数或 `"last"`）。每条规则须至少提供 `set` 或 `append_node_instructions` 之一：`set` 覆写匹配节点的 `agent`、`mode`、`model`、`effort` 或 `autoAccepted`（同节点同字段冲突时报错）；`append_node_instructions` 在命中顶层节点的 prompt 末尾追加附加说明（在不破坏脚本协议与正式记录完整性的前提下优先级高于上文默认规则，可覆盖默认审查或执行要求；仅作用于顶层节点，不自动写入底层操作子任务文件；多条规则命中同一节点时按顺序拼接）。命中 0 个任务时在预览告警。

## 3. 复用与重建

`--config`、`--preset`、`--from` 与 `--blank` 互斥，每次只能单选一种起点；快照中不持久化本机 `skills_root`，每次重建均按当前环境解析技能路径（如需临时覆写，可在本次命令传 `--skills-root`）：

```bash
# 从旧工作流导出可编辑草稿，修改目标与记录前缀后再生成
python3 -B <skill-dir>/scripts/auto_review.py plan --from .codedag/dags/old.yaml --save /tmp/auto-review-<主题>-draft.json

# 按当前模板与本机安装路径原样重建
python3 -B <skill-dir>/scripts/auto_review.py render --from .codedag/dags/old.yaml --output .codedag/dags/rebuilt.yaml --validate
```
