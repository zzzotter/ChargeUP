# 契约缺口与用例处理

> 冻结契约：`docs/frontend/day1/页面清单-用户流程-线框.docx` §7（2026-11-28 三方决定冻结）。
> 以下 5 处契约未覆盖，直接影响 P1/P2 用例的“强断言”。处理原则：**不猜实现，可配置钩子 + 明确 skip 原因**。
> 其中 #2 已由实现补齐 `/cooling`（契约仍待回写）；#1/#3/#4/#5 仍为开口。

## #1 图片上传端点未定义（R-13）

- **现象**：§7.2 只定义 `POST /wardrobe-items`（字段 `imageHash`），没有上传端点；R-13 仍“待互审”（字段名、≤5MB、jpg/png/webp）。
- **影响**：AC-E-06（上传安全）与 TD-K-05/K-09 无法直接执行；图片去重只能验证 `imageHash` 透传。
- **处理**：`--upload-endpoint` / `IT_IMAGE_UPLOAD_ENDPOINT`（默认空）。未配置时 `tests/security/test_upload_security.py`、`TC-P1-22` 全部 skip，原因文案指向本文件。
- **建议决策**：`POST /wardrobe-items/{id}/image`（multipart，字段 `file`）或在创建接口支持 multipart。决定后写回 §7.2 再放开用例。

## #2 进入 COOLING_DOWN 的触发方式未定义（实现已补齐 `/cooling`，契约待回写）

- **现象**：§7.2 有 `similar`、`persuasion`、`decision`、`defer`，但没有“进入冷静期”的显式端点；§7.3 只冻结状态枚举。
- **现状**：ChargeUP 后端已提供 `POST /purchase-intents/{id}/cooling` 并在 OpenAPI/README 声明；冻结文档尚未回写（契约漂移 B-03）。
- **处理**：`ensure_cooling()` **优先调用 `/cooling`**；不存在时回退 `persuasion → similar`；仍无法进入才 skip。
- **建议决策**：三方评审后把 `/cooling` 写回 §7.2（含 409 语义与 48h 起算点），并同步前端。
- **测试影响**：此前 10 条冷却/状态机用例跳过，现已全部执行（见 `tests/p2/test_cooling_period.py`、`test_state_machine.py`）。

## #3 无可控时钟，48h 边界不可精确断言

- **现象**：到期边界 `47:59:59` / `48:00:00` 需要服务端时间可注入；当前只能断言“≈ now+48h（±5min）”。
- **影响**：TD-H-05 的临界点、到期提醒无法自动化。
- **处理**：`--clock-endpoint` / `IT_CLOCK_ENDPOINT`。未配置时边界用例 skip；常规 48h/延期断言仍执行。
- **建议决策**：仅测试环境提供 `POST /test/clock`（`X-Test-Token` 保护），生产关闭。

## #4 ReviewPort 无对外端点

- **现象**：AC-D-04 要求 Persuasion/Review 物理隔离，但 §7.2 没有 review 端点。
- **影响**：只能做“反向证明”（不存在 review 路径、劝阻拒绝交易 id）。
- **处理**：`NON_CONTRACT_PATHS` 中列出 `/review`、`/transactions/{id}/review` 等，断言 404/405；“劝阻接口不接受 transactionId”作为走私反例。
- **建议决策**：维持“Review 不对外”，在契约中点明“复盘仅由导入触发”。

## #5 AI 故障注入未定义

- **现象**：TD-J-04/J-05 要求“超时 8s”“DeepSeek 返回 5xx / 非法 JSON”时降级。
- **影响**：真实故障难以复现；只能验证“未配置密钥时 degraded=true”与耗时上限。
- **处理**：`IT_AI_KEY_CONFIGURED` 控制期望；故障注入留待后端提供 `DEEPSEEK_BASE_URL` 指向黑洞地址或测试用 mock provider。
- **建议决策**：在 README 记录“测试环境可用 `DEEPSEEK_BASE_URL=http://127.0.0.1:9/` 模拟超时”。

## 契约缺口对结论的影响

| 缺口 | 未解决时能得出的结论 | 不能得出的结论 |
| --- | --- | --- |
| #1 上传 | 哈希透传、去重字段语义 | 上传安全（类型/大小/穿越）无法判定 |
| #2 冷却入口 | CREATED 拒绝决策/延期 | 完整合法流转链无法自动化（只能手工） |
| #3 时钟 | 48h≈、延期≈ | 47:59:59/48:00:00 精确边界 |
| #4 Review | 不存在对外 review、劝阻拒收交易 | ReviewPort 内部行为 |
| #5 故障注入 | 未配置密钥降级、耗时不超限 | 真实超时/异常响应的降级路径 |

> 报告口径：上述项在汇总中必须标注为**未验证**，不得计为通过。