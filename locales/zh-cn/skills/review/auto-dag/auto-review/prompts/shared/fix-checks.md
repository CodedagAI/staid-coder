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
