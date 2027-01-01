# 断点接续参考

本文仅适用于历史审查工作流中途终止、整改深度耗尽仍有未收敛条目，或需承接已有阶段成果继续跑剩余任务的场景。若原工作流仍可在 CodeDAG 中直接重试或恢复，优先按 `codedag-guide` 原地恢复，无需生成新工作流；发起新审查或复用旧拓扑审查新对象时跳过本文，查阅 [配置参考](configuration.md)。

## 1. 接续前核对

生成接续工作流前，先确认以下事实：

- **可保留的成果与基线：** 核对哪些任务已被接受、对应成果所在的分支或提交（作为新 `base_ref`），以及主记录或分记录在接续基线中已真实可读。
- **已有未落盘改动：** 若中途已有代码修改尚未写入完整记录组，先核对工作区改动与对应条目，避免重复修复。
- **原工作流快照：** 接续以原工作流文件中的配置快照和记录绑定为依据，沿用原轮次编号、条目 ID、记录前缀与整改模型轮换顺序。

## 2. 三类断点接续模式（`--resume`）

接续配置为独立 JSON 文件。单链工作流可直接把字段写在顶层；多链工作流通过 `entries` 数组按 `chain` 分别指定，并可在顶层附带 `base_ref`（新的执行基线）与可选 `source_workflow`：

- **本轮初审部分完成（`initial_partial`）：** 仅重排缺失的初审节点；综合节点读取全部保留分记录与新生成的分记录，但只依赖本次新生成的初审节点。所有声明为已完成的 `completed_groups`（可写分组标识或分记录路径）必须在接续基线中可读。
  ```json
  {
    "mode": "initial_partial",
    "round": 1,
    "completed_groups": ["python-run1", "go-run1"],
    "base_ref": "integration-branch"
  }
  ```
- **本轮只剩整改（`remediation`）：** 跳过本轮初审与综合，沿用已有主记录、条目 ID 与整改序号继续选择执行者。省略 `next_pass` 时，脚本自动从主记录最后一个完整组推导下一整改序号；可用 `extra_passes` 或 `total_passes` 追加整改次数。
  ```json
  {
    "mode": "remediation",
    "round": 1,
    "extra_passes": 2,
    "base_ref": "integration-branch"
  }
  ```
- **从下一轮重审（`next_round`）：** 保留原轮次编号和审查范围，以上轮已确认成果作为 `base_ref`，从 `from_round` 起派生后续轮次任务与记录。
  ```json
  {
    "mode": "next_round",
    "from_round": 2,
    "base_ref": "integration-branch"
  }
  ```

## 3. 预览与生成命令

先预览保留成果与剩余任务，确认无误后再生成并校验新工作流：

```bash
python3 -B <skill-dir>/scripts/auto_review.py plan \
  --from .codedag/dags/orig.yaml \
  --resume /tmp/auto-review-<主题>-resume.json --json

python3 -B <skill-dir>/scripts/auto_review.py render \
  --from .codedag/dags/orig.yaml \
  --resume /tmp/auto-review-<主题>-resume.json \
  --output .codedag/dags/resumed.yaml --validate --summary
```
