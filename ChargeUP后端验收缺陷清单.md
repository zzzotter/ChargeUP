# ChargeUP 后端验收缺陷与问题清单

> 配套文档：《ChargeUP 后端集成验收测试报告》（LG-CU-BE-ACC-001）
> 范围：`ChargeUP-main/backend`（P0+P1+P2）；日期：2026-12-08；环境：SQLite + Python 3.13。

## 1 汇总

| 类别 | 数量 | 编号 | 是否阻断放行 |
| --- | --- | --- | --- |
| 产品缺陷 | 2 | B-01、B-02 | 是（B-01 使 AC-A-03 不通过） |
| 契约扩展/策略待冻结 | 4 | B-03 ~ B-06 | 部分（需回写契约） |
| 未实现/未验证 | 9 | U-01 ~ U-09 | AC-E-06 属阻断项 |

---

## 2 产品缺陷

### B-01 错误体 `details` 结构不符合冻结契约

| 项 | 内容 |
| --- | --- |
| 严重度 | 一般 |
| 关联验收项 | AC-A-03（不通过）、AC-A-05（部分通过） |
| 契约依据 | 《页面清单》§7.4 `ApiError.details?: {field,reason}[]`（数组） |
| 实际行为 | 所有错误返回 `details: {requestId, errors:[{loc,type,msg}]}`（对象） |
| 复现 | `POST /transactions {"amount":0,...}` → 422，`details` 为对象；`GET /transactions/999999` → `details.requestId` |
| 影响 | 前端需双格式兼容；契约与实现长期漂移；测试包结构断言失败 1 条 |
| 证据 | `probe.json.error_422`（details 为对象）、`it2-final.xml::test_validation_error_details_is_contract_array` |
| 建议 | 二选一：① 后端输出 `[{field,reason}]`，`requestId` 放响应头/顶层；② 三方评审回写 §7.4，并同步前端类型、测试包 |
| 责任方 | 后端（若选②则三方共同） |
| 复测 | 任取 3 个 422/404/409 响应，`details` 结构与冻结契约一致 |

### B-02 `PersuasionRead` 缺少 `persona` 字段

| 项 | 内容 |
| --- | --- |
| 严重度 | 一般 |
| 关联验收项 | AC-D-06（部分通过） |
| 契约依据 | §7.4 `Persuasion{ text, persona, degraded, workHours }` |
| 实际行为 | 响应仅 `{text, degraded, workHours}`；`persona` 缺失 |
| 复现 | `POST /purchase-intents/{id}/persuasion {"persona":"DIRECT"}` → 200，响应无 `persona` |
| 影响 | 前端无法确认实际生效人设；AC-D-06「人设切换后文案语气区分」缺少可追溯字段 |
| 证据 | `it2-final.xml::test_persuasion_returns_contract_dto`；`probe.json.persuasion` |
| 建议 | DTO 增加 `persona: Persona`；`persuasion_to_read` 回填请求人设（未指定时回默认值） |
| 责任方 | 后端 |
| 复测 | 三种人设各调一次，响应 `persona` 与请求一致 |

---

## 3 契约扩展 / 策略待冻结

| 编号 | 事项 | 现状 | 建议 | 责任方 |
| --- | --- | --- | --- | --- |
| B-03 | 新增 `POST /purchase-intents/{id}/cooling` | OpenAPI/README 已声明；冻结 §7.2 未列；测试包已接入 | 回写 §7.2（含 409 与 48h 起算点） | 三方 |
| B-04 | 错误双格式兼容策略 | 前端同时兼容数组/对象，契约仍写数组 | 与 B-01 一并冻结，禁止“两端适配、文档不动” | 三方 |
| B-05 | P1 `DELETE ?hard=true` 被忽略仍软删 | 软删符合 AC-E-01；`hard` 参数无定义 | 明确「P1 不提供硬删」或返回 405 | 后端 |
| B-06 | 劝阻忽略额外字段；P1 允许零价 | 契约未定义 `extra=forbid` 与价格下限 | 明确 extra 策略与 `price>0` 是否强制 | 三方 |

---

## 4 未实现 / 未验证（留空标注）

| 编号 | 项 | 状态 | 原因 | 备注 |
| --- | --- | --- | --- | --- |
| U-01 | 图片上传与上传安全（AC-E-06） | 未实现 | 契约 R-13 未冻结；无上传端点 | 阻断 AC-E-06 |
| U-02 | 图片哈希去重存储（AC-C-01） | 无法验证 | `imageUrl` 恒 null | 需上传/存储地址 |
| U-03 | CLIP 精排或模拟（AC-D-02） | 未实现 | 仅元数据粗筛 | 契约允许“可替换接口+模拟”，未提供 |
| U-04 | 随机鼓励文案（AC-C-03） | 未验证 | 前端能力 | 后端仅验证开关 |
| U-05 | Mock 一致性（AC-A-09） | 未验证 | 前端职责 | 未接前端 |
| U-06 | AC-F-02/03/04/05 | 不适用 | 前端项 | — |
| U-07 | Docker Compose（AC-F-08） | 未验证 | 无 Docker daemon | 静态文件存在 |
| U-08 | PostgreSQL 16 迁移 | 未验证 | 本次 SQLite | alembic 0001~0005 存在 |
| U-09 | 含前端 E2E（AC-F-09） | 未执行 | 仅后端 API 级 | — |

