# 第 20–21 天端到端回归与验收汇总方案

> 前置：三端已部署到集成环境；契约未变更；`docs/03` 的缺口已给出结论。
> 工具：`tools/run_suite.py`（执行）+ `tools/summarize.py`（汇总）。

## 1 执行顺序（失败即停或降级）

| 阶段 | 命令 | 判定 |
| --- | --- | --- |
| 0 自检 | `pytest -m offline` | 必须全绿；失败视为测试工程缺陷，先修 |
| 1 P0 冒烟 | `pytest -m e2e -k p0 --base-url ...` | **任何失败阻断**（P0 必须通过） |
| 2 契约 | `pytest -m contract --base-url ...` | 失败登记缺陷，按契约不符处理 |
| 3 P1 | `pytest -m p1 --base-url ... --upload-endpoint ...` | 失败按严重度分派 |
| 4 P2 | `pytest -m p2 --base-url ...` | 同上 |
| 5 安全 | `pytest -m security --base-url ... --web-dir ../web` | 上传/硬删/密钥任一失败按 P0 处理 |
| 6 慢用例 | `pytest -m slow --run-slow --base-url ...` | AI 超时、性能 |
| 7 人工项 | `docs/04-manual-checklists.md` | 截图归档到 `docs/frontend/` |

一键：
```bash
python tools/run_suite.py \
  --base-url http://127.0.0.1:8000/api/v1 \
  --web-dir ../web \
  --upload-endpoint /wardrobe-items/images \
  --run-slow
python tools/summarize.py --junit reports/junit.xml --out reports/summary.md
```

## 2 缺陷分级（与 P0 验收一致）

| 级别 | 定义 | 处理 |
| --- | --- | --- |
| 严重 | 财务口径/安全底线/P0 主流程不可用 | 阻断放行，当日修复 |
| 一般 | 功能可用但契约不符或边界错误 | 本迭代修复，复测后放行 |
| 轻微 | 文案/字段语义/体验瑕疵 | 可下轮修 |

分派原则：契约不符优先判“实现方”；契约缺口先冻结再判责。

## 3 判定规则（避免“跳过=通过”）

1. 跳过项必须归入三类之一：**未实现**（模块未交付）、**契约缺口**（docs/03）、**环境限制**（无密钥/无 Docker）；
2. 报告中“完成范围”只统计**已执行**用例，不得把 skip 计入通过率；
3. P1/P2 若整体未交付，明确写“未开始/未完成”，不得写“通过”。

## 4 汇总模板（summarize.py 输出 + 人工补充）

```markdown
# 集成验收汇总（第 21 天）

## 结论
- P0：通过 / 不通过（必须明确）
- P1：完成 x/y 项，遗留 …
- P2：完成 x/y 项，遗留 …

## 数据
- 用例：N（通过 a / 失败 b / 跳过 c）
- 失败缺陷：D-xx（严重度、责任方、预计修复）
- 未验证项：契约缺口 #1/#3…（附原因）

## 遗留项
| 编号 | 描述 | 严重度 | 责任方 | 计划完成 |
| --- | --- | --- | --- | --- |

## 附件
- junit：reports/junit.xml
- 人工检查截图：docs/frontend/day19/…
```

## 5 复测触发条件

- 任一“严重”修复后：重跑对应 marker + P0 冒烟；
- 契约变更后：先改 `itlib/contract.py` 与冻结文档，再全量回归；
- 上传端点/冷却触发/时钟接口落地后：去掉对应 skip，补跑 security/p2/cooling。

## 6 第 21 天交付物清单

1. `reports/summary.md`（自动生成 + 人工结论）；
2. 缺陷清单（编号、严重度、责任方、状态）；
3. 未验证项与原因（契约缺口/环境限制）；
4. 完成范围声明（P0 必须通过；P1/P2 标注完成比例）；
5. 复测记录（谁、何时、哪条命令、结果）。