# ChargeUP 后端集成验收测试报告

> 依据《集成-验收项与测试数据清单》《记账系统（SRS）》《后端-前端-集成开发计划分工》第 12–21 天，对 `ChargeUP-main/backend` 逐项验收。
> 结论：**有条件不通过** —— 44 项中 28 项通过、7 项部分通过、1 项不通过、8 项未验证/未实现；产品缺陷 2 项（均为一般），另有 4 项契约/观察项。

| 项目 | 内容 |
| --- | --- |
| 文档编号 | LG-CU-BE-ACC-001 |
| 版本 / 日期 | v1.0 / 2026-12-08 |
| 被测对象 | `ChargeUP-main/backend`（P0 记账 + P1 物品档案 + P2 购买意图） |
| 契约基线 | 《页面清单-用户流程-线框》§7（2026-11-28 冻结版） |
| 测试资产 | `integration-test-day13-21`（P0 冒烟 + P1/P2 + 安全 + UI + E2E）、`ChargeUP-main/backend/tests`（160 条）、补充探测脚本 |
| 运行环境 | Windows / Python 3.13.7 / FastAPI 0.165 / SQLAlchemy 2.0.59 / uvicorn 0.56 / SQLite（服务端口 18101、鉴权实例 18102） |
| 未执行环境 | 无 Docker daemon、无 PostgreSQL 16 实例 |

---

## 1 测试范围与方法

### 1.1 范围

- **纳入**：验收清单 44 项（AC-A/B/C/D/E/F）中属于后端的全部条目；P0 回归、P1 物品档案、P2 购买意图、安全底线、性能与架构门禁。
- **排除**：前端页面/交互与 UI 走查（AC-F-02~05、AC-A-09 前端侧）、真实浏览器 OCR 流程（AC-E-07 前端侧）、P0 全量历史缺陷复现脚本（见根目录既有《P0 集成验收测试报告》）。

### 1.2  可执行性

- 静态 OpenAPI `api/openapi.yaml` 与运行时 `/openapi.json` 路径数一致：**35 条**（含 P1/P2 与 `/purchase-intents/{id}/cooling`）。
- 数据库迁移存在 `0001`~`0005`；本次以 SQLite `CREATE_SCHEMA_ON_STARTUP` 建表运行，**未在 PostgreSQL 16 执行 alembic 迁移**。
- Dockerfile / docker-compose 存在；本机无 Docker daemon，**未实测一键启动**。

---

## 2 契约基线说明（重要）

本次仍以 2026-11-28 冻结的《页面清单》§7 为验收基线。发现 2 处契约漂移，需三方确认后回写契约或改实现：

| 漂移点 | 冻结契约 | 实际实现 | 处理 |
| --- | --- | --- | --- |
| 错误详情结构 | §7.4 `ApiError.details?: {field,reason}[]`（数组） | `details: {requestId, errors:[{loc,type,msg}]}`（对象） | 判为产品缺陷 B-01；前端已做双格式兼容，但契约文档未更新 |
| 进入冷静期 | §7.2 未定义入口 | 新增 `POST /purchase-intents/{id}/cooling`，且已在 OpenAPI/README 说明 | 判为契约扩展 B-04：**需回写 §7.2**，否则测试包与前端无法按契约发现该端点 |

其余新增字段（`remainingSeconds`、`expired`、`netBalance`）为无害超集，不判缺陷。

---

## 3 验收结果总览

| 结论 | 数量 | 编号 |
| --- | --- | --- |
| 通过 | 28 | A-02/04/06/07/08；B-01~05、B-06~08；C-02、C-04；D-01、D-03~05、D-07；E-01~05；F-01、F-06、F-07 |
| 部分通过 | 7 | A-01、A-05、C-01、D-02、D-06、E-07、F-09 |
| 不通过 | 1 | A-03 |
| 未验证 / 未实现 / 不适用 | 8 | A-09、C-03、E-06、F-02、F-03、F-04、F-05、F-08 |

---

## 4 逐项验收结果（44 项）

> 「证据」列均为本次实测；「—」表示当前无法验证，原因见 §9。

### 4.1 接口契约（AC-A）

| 编号 | 验收项 | 结论 | 证据 |
| --- | --- | --- | --- |
| AC-A-01 | OpenAPI 完整性 | 部分通过 | 35 路径、DTO/枚举齐全，静态与运行时一致；**错误响应未建模**（除默认 422 外无 404/405/409 与统一 `{code,message,details}` schema） |
| AC-A-02 | RESTful + JSON | 通过 | 列表/详情 `application/json`；创建 201；导入 multipart；删除 204 |
| AC-A-03 | 统一响应包与错误结构 | **不通过** | 分页 `{items,page,pageSize,total}` 统一；错误体 `{code,message,details}` 但 **details 为对象而非契约数组**（B-01） |
| AC-A-04 | 状态码与错误码映射 | 通过 | 404 NOT_FOUND / 405 HARD_DELETE_FORBIDDEN / 409 INVALID_STATE_TRANSITION、MODULE_DISABLED / 422 VALIDATION_ERROR 实测 |
| AC-A-05 | 字段命名与枚举 | 部分通过 | 响应 lowerCamelCase，`requestId` 已修正；非法枚举 422；**details 结构仍不符契约**（与 A-03 同源） |
| AC-A-06 | 金额整数分 | 通过 | `amount=12.34`、`true`、`"100"` 均 422（`int_type`）；响应金额均为 int |
| AC-A-07 | 时间契约 | 通过 | `occurredAt` 带 `+08:00`；日期输入返回当日 08:00+08:00；可空时间规则正常 |
| AC-A-08 | 分页/排序/筛选 | 通过 | 默认 `pageSize=20`；101 → 422；非法 sort → 422；非法 month → 422；筛选/排序生效 |
| AC-A-09 | Mock 与真实接口可替换 | 未验证 | 前端职责，本次未接入前端；后端契约差异见 §2 |

### 4.2 P0 核心记账（AC-B）

| 编号 | 验收项 | 结论 | 证据 |
| --- | --- | --- | --- |
| AC-B-01 | 账单导入与解析 | 通过 | 支付宝 32 行 created=32/failed=0/skippedHeaderRows=23/71ms；微信 54/0/17/363ms；乱码文件 4 入库+1 拒识（原因「编码异常」）；公式注入样本落库为 `'=cmd…`（已转义） |
| AC-B-02 | 幂等去重 | 通过 | 重复导入支付宝：created=0、duplicated=32、库内仍 86 条 |
| AC-B-03 | 资金流向清洗 | 通过 | 方向与平台完全一致：支付宝 支出25/收入0/转账7；微信 支出45/收入6/中性3；无关「工资-退款」不再配对（2027-01 支出/收入各 1000） |
| AC-B-04 | 分类引擎 | 通过 | 「星巴克（国贸店）」→ 餐饮/`BUILTIN`；未知商户 → `null` + `uncategorized` 并进入收件箱；priority=1 规则胜 priority=5 |
| AC-B-05 | 统计与图表 | 通过 | 后端：2026-10 支出 41550 分与平台一致；2026-11 支出 169463 = 平台 170753 − 退款净额 1290；分类合计=总支出、tone 稳定 |
| AC-B-06 | 高额线与预算预警 | 通过 | 7999 无事件；8000 → WARN(0.8,actual=8000)；10000 → WARN+ALERT；15000 仍 2 条不重复；阈值快照正确 |
| AC-B-07 | 快捷录入与列表 | 通过 | 创建 201、字段回显、金额 int；分页/筛选/排序/关键字均正常 |
| AC-B-08 | 交易编辑 | 通过 | PATCH 金额/备注成功；改 direction 成功；软删后 PATCH → 404 |

### 4.3 P1 消费档案（AC-C）

| 编号 | 验收项 | 结论 | 证据 |
| --- | --- | --- | --- |
| AC-C-01 | 物品建档 | 部分通过 | CRUD、时间线（「购入/首次穿着」）、`imageHash` 透传均通过；**图片按哈希去重存储未实现/不可验证**（无上传端点，`imageUrl` 恒 null）（U-01/U-02） |
| AC-C-02 | 日均成本 | 通过 | `69900/330 → 212`；首穿缺失 `daysSince=1`、`dailyCost=price`；修改首穿后重算（`211`）；整数分；同日 `max(1,0)` 兜底 |
| AC-C-03 | 即时正向反馈 | 未验证 | 无反馈接口；仅验证「关闭 feedback 后记账仍 201、开关持久化」；随机文案属前端（U-04） |
| AC-C-04 | 模块禁用开关 | 通过 | `modules.wardrobe=false` → 列表/建档 409 MODULE_DISABLED；P0 接口仍 200；开启后恢复 |

### 4.4 P2 购买意图（AC-D）

| 编号 | 验收项 | 结论 | 证据 |
| --- | --- | --- | --- |
| AC-D-01 | 意图预录 | 通过 | 201，`status=CREATED`、`decision=null`、`deferredOnce=false`、`coolingEndsAt=null`；列表按 status 过滤、分页正常；非法价格 422 |
| AC-D-02 | 相似度检测 | 部分通过 | 元数据（名称字符二元组 Jaccard + 价格）可用：同款不同色检出、不同商品返回 []；**CLIP 精排/可替换模拟未实现**，仅覆盖元数据粗筛（U-03） |
| AC-D-03 | 冷静期与决策 | 通过 | `/cooling` → `COOLING_DOWN`，`coolingEndsAt = createdAt + 48h`；重复 cooling 409；defer 再 +48h、`deferredOnce=true`；二次 defer 409；BOUGHT 后再次决策 409；ABANDONED 可在 DECIDED 列表/详情追溯 |
| AC-D-04 | AI 端口物理隔离 | 通过 | `/transactions/{id}/persuasion` → 404；`/review` → 404；劝阻仅按意图 id 工作；夹带 `transactionId` 被忽略（契约未要求拒识，见 B-06） |
| AC-D-05 | AI 超时降级 | 通过 | 无密钥环境 200 + `degraded=true` + 模板文案；耗时 < 1s（`-m slow` 2/2 通过）；响应不含密钥 |
| AC-D-06 | 人设与工时 | 部分通过 | 未设时薪 `workHours=null`；设 5000 分/时后 `workHours=26.0`（129900/5000=25.98，四舍五入）；两种人设模板文案不同；**响应缺 `persona` 字段**（B-02） |
| AC-D-07 | 模块禁用开关 | 通过 | `modules.intents=false` → 列表/创建 409；P0/P1 不受影响；开启后恢复 |

### 4.5 安全与数据底线（AC-E）

| 编号 | 验收项 | 结论 | 证据 |
| --- | --- | --- | --- |
| AC-E-01 | 软删除/硬删拦截 | 通过 | P0：DELETE 204 → 详情 404 → `includeDeleted=true` 可审计 → restore 200；`?hard=true` → 405 HARD_DELETE_FORBIDDEN；P1 删除为软删除（`?hard=true` 被忽略仍软删，见 B-05） |
| AC-E-02 | 金额整数分零浮点 | 通过 | 浮点/布尔/字符串金额全部 422；响应与统计均为整数分 |
| AC-E-03 | 密钥保护 | 通过 | OpenAPI/响应/前端源码扫描未见 `sk-`；`API_TOKEN` 实例：无令牌 401、正确令牌 200、`/docs` 与 `/openapi.json` 无令牌 401、有令牌 200 |
| AC-E-04 | CSV 日志/明细脱敏 | 通过 | 28 位单号在导入失败明细中掩码为 `2026*********************4569` |
| AC-E-05 | 输入校验与注入防护 | 通过 | `q="' OR 1=1 --"` → 0 条；`%` → 0 条；`_` → 8 条（按字面量）；公式注入已前置单引号 |
| AC-E-06 | 文件上传安全 | **未实现 / 未验证** | 无上传端点（R-13 未冻结）；`imageHash` 仅为字符串字段，无法校验类型/大小/路径穿越（U-01） |
| AC-E-07 | 截图 OCR 本地隔离 | 部分通过 | 服务端无 `/ocr` 路径；`/imports/screenshot-candidates` 拒绝二进制（422）、接受 JSON rows；**浏览器本地识别与失败兜底未执行**（前端项） |

### 4.6 非功能与门禁（AC-F）

| 编号 | 验收项 | 结论 | 证据 |
| --- | --- | --- | --- |
| AC-F-01 | 导入性能 | 通过 | 1000 条：`durationMs=1225`（SQLite，阈值 3000）；支付宝 71ms、微信 363ms |
| AC-F-02 | 首屏性能 | 不适用 | 前端项，未执行 |
| AC-F-03 | 三态 | 不适用 | 前端项，未执行 |
| AC-F-04 | 响应式 375px | 不适用 | 前端项，未执行 |
| AC-F-05 | 视觉规范/令牌 | 不适用 | 前端项；仅后端分类 `tone` 一致性通过 |
| AC-F-06 | 领域层零依赖 | 通过 | `python scripts/check_domain_purity.py` → 通过 |
| AC-F-07 | 测试先行与坏账单 fixture | 通过 | 自带 160 条全绿；`tests/fixtures` 含支付宝/微信/坏行样本，含退款、转账、¥/千分位、空行标记 |
| AC-F-08 | Docker Compose 一键启动 | 未验证 | 本机无 Docker daemon；Dockerfile/compose 文件存在但未实测（U-07） |
| AC-F-09 | 端到端回归 | 部分通过 | 包内 E2E：P0 冒烟 9/9、P1 主路径 1/1 通过；P2 主路径因包内未接 `/cooling` 跳过，补充探测通过；含前端全链路未执行（U-09） |

---

## 5 P0 关键实测数据

### 5.1 导入与幂等

| 场景 | 结果 |
| --- | --- |
| 支付宝真实账单（32 行） | created=32、failed=0、skippedHeaderRows=23、71ms |
| 微信真实账单（54 行 XLSX） | created=54、failed=0、skippedHeaderRows=17、363ms |
| 重复导入支付宝 | created=0、duplicated=32、库内总数不变 |
| 乱码账单 | created=4、failed=1，失败原因「编码异常」，**不再整单拒识** |
| 1000 条 | created=1000、1225ms |

### 5.2 方向与统计对账

| 来源 | 支出 / 收入 / 转账 | 结论 |
| --- | --- | --- |
| 支付宝 | 25 / 0 / 7 | 与平台自报（25/0/7）一致 |
| 微信 | 45 / 6 / 3 | 与平台自报（45/6/3）一致 |

| 月份 | 平台自报支出 | 后端 totalExpense | 差异 | 说明 |
| --- | --- | --- | --- | --- |
| 2026-10 | 415.50 元 | 415.50 元 | 0 | — |
| 2026-11 | 1707.53 元 | 1694.63 元 | −12.90 | 退款对（12.90）按 SRS 净额剔除，收入同减 12.90 |
| netBalance | — | −41550 / 55437 分 | — | 字段已补齐（契约未要求，属超集） |

### 5.3 上轮缺陷回归（D-01 ~ D-10）

| 缺陷 | 结论 | 证据 |
| --- | --- | --- |
| D-01 零钱充值计支出 | 已修复 | 微信方向 45/6/3 与平台一致；2026-10 支出 41550 正确 |
| D-02 转账关键词覆盖收/支 | 已修复 | 支付宝 25/7/0；「闲鱼转账」计为支出 |
| D-03 退款误配对 | 已修复 | 无关商户「工资退款」不配对，excludedRefund=0 |
| D-04 乱码整单拒识 | 已修复 | 4 入库 + 1 拒识 |
| D-05 priority 语义 | 已修复 | priority=1 胜 priority=5 |
| D-06 CSV 公式注入 | 已修复 | 落库 `'=cmd…`（前置单引号） |
| D-07 浮点/布尔金额 | 已修复 | 422（`int_type`） |
| D-08 错误体结构 | **部分修复** | `requestId` 已 camelCase；details 仍为对象（B-01） |
| D-09 skippedHeaderRows | 已修复 | 23 / 17 |
| D-10 netBalance | 已补齐 | 两月均返回（契约未要求，观察项） |

### 5.4 预算阈值

| 累计/预算 | 期望 | 实测 |
| --- | --- | --- |
| 79.99% | 无 | 0 条 |
| 80% | WARN ×1 | WARN，threshold=0.8，actual=8000 |
| 100% | WARN + ALERT | 2 条 |
| 150% | 不重复 | 仍 2 条 |

---

## 6 P1 实测（物品档案）

| 场景 | 实测 |
| --- | --- |
| 建档（69900 分，首穿 2026-01-12） | 201；`daysSince=330`、`dailyCost=212`（69900/330=211.8，四舍五入） |
| 首穿缺失 | `daysSince=1`、`dailyCost=price`（10 万分→10 万分） |
| 首穿改为 2026-01-11 | `dailyCost` 变为 211，`wornTimeline` 同步 |
| 时间线 | `[{at:购入时间,label:购入},{at:首穿时间,label:首次穿着}]` |
| 同 `imageHash` 两条 | 均 201，`imageHash` 保留；`imageUrl` 均为 null（**无法证明存储复用**） |
| 零元物品 | 允许创建，`dailyCost=0`（契约未禁止；观察项 B-05） |
| 排序 | `sort=-dailyCost` 降序、`sort=dailyCost` 升序均正确 |
| 软删除 | 204 → 列表不可见、详情 404；`?hard=true` 仍 204 软删（观察项） |

---

## 7 P2 实测（购买意图）

| 场景 | 实测 |
| --- | --- |
| 创建 | 201；`CREATED`、`coolingEndsAt=null`、`decision=null`、`deferredOnce=false`；含 `remainingSeconds/expired`（超集） |
| 非法价格 | 0 / 负 / 浮点 / 布尔 / 字符串 → 422 |
| `/cooling` | 200；`coolingEndsAt = createdAt + 48h`（21:44:05 → 后天 21:44:05） |
| 重复 cooling | 409 INVALID_STATE_TRANSITION |
| `defer` | 200；到期 +48h；`deferredOnce=true`；二次 → 409 |
| `decision` | BOUGHT 成功；再次决策 409；ABANDONED 可在 DECIDED 列表与详情追溯 |
| 相似度 | 同款不同色检出；不同商品 [];字段 `{itemId,name,similarity,dailyCost,purchasedAt,categoryId}`；按相似度降序 |
| 劝阻 | 200；`degraded=true`、`text` 非空、`workHours` 规则正确；**响应无 `persona` 字段**（B-02） |
| 工时 | 未设时薪 → null；设 5000 分/时、价 129900 → `26.0`（25.98 四舍五入） |
| 端口隔离 | `POST /transactions/{id}/persuasion` 404；`/review` 404；劝阻夹带 `transactionId` 被忽略（契约未定义，观察） |
| 模块开关 | `intents=false` → 409；P0/P1 不受影响；恢复后 200 |

---

## 8 缺陷与问题清单

### 8.1 产品缺陷（2 项）

| 编号 | 严重度 | 标题 | 影响 | 建议 |
| --- | --- | --- | --- | --- |
| B-01 | 一般 | 错误体 `details` 为对象，不符合冻结契约 §7.4 的 `[{field,reason}]` 数组 | 所有 4xx；前端需双格式兼容；契约与实现长期漂移 | 二选一：① 后端改为 `details:[{field,reason}]`（`requestId` 移入响应头/顶层）；② 三方评审后**回写契约 §7.4**，同步前端类型与测试包 |
| B-02 | 一般 | `PersuasionRead` 缺少契约字段 `persona` | AC-D-06 无法从响应确认所用文案人设；前端只能依赖请求值 | 在 DTO 与 `persuasion_to_read` 中返回 `persona`（未指定时返回默认人设） |

### 8.2 契约扩展 / 策略待冻结（4 项，不计缺陷）

| 编号 | 事项 | 说明 | 建议 |
| --- | --- | --- | --- |
| B-03 | 新增 `POST /purchase-intents/{id}/cooling` | 冻结 §7.2 未列，OpenAPI/README 已声明；测试包已接入，契约仍待回写 | 回写 §7.2（含 409 语义与 48h 起算点） |
| B-04 | `details` 与前端兼容策略 | 前端已同时兼容数组/对象 | 与 B-01 一并冻结，禁止“两端各自适配、文档不动” |
| B-05 | P1 `?hard=true` 被忽略仍软删 | 契约未定义 P1 硬删参数；软删本身符合 AC-E-01 | 明确“P1 不提供硬删”或返回 405 |
| B-06 | 劝阻接口忽略额外字段、零元物品允许 | 契约未要求 `extra=forbid`；P1 零价未被禁止 | 在契约中明确 extra 策略与价格下限 |

### 8.3 未实现 / 阻塞项（不判缺陷）

见 §9。

---

## 9 未完成与未验证项（按要求留空）

| 编号 | 项 | 状态 | 原因 |
| --- | --- | --- | --- |
| U-01 | 图片上传接口与上传安全（AC-E-06） | **未实现** | 契约 R-13 未冻结上传端点；后端仅有 `imageHash/imageUrl` 字段 |
| U-02 | 图片按哈希去重存储（AC-C-01 部分） | **无法验证** | 无上传与存储地址返回（`imageUrl` 恒 null） |
| U-03 | CLIP 精排或可替换模拟（AC-D-02 部分） | **未实现** | 仅元数据粗筛；未见 CLIP 适配器或 `mocked` 标记 |
| U-04 | 随机鼓励文案（AC-C-03） | **未验证** | 前端展示能力，后端无对应接口 |
| U-05 | Mock 与真实接口一致性（AC-A-09） | **未验证** | 前端职责，本次未接入前端 |
| U-06 | 前端 UI 项 AC-F-02/03/04/05 | **不适用** | 非后端交付范围 |
| U-07 | Docker Compose 一键启动（AC-F-08） | **未验证** | 本机无 Docker daemon |
| U-08 | PostgreSQL 16 + alembic 0005 实跑 | **未验证** | 本次 SQLite；迁移文件存在但未在 PG 执行 |
| U-09 | 含前端全链路 E2E（AC-F-09 部分） | **未执行** | 仅后端 API 级 E2E |

---

## 10 结论与放行建议

1. **P0 质量显著提升**：上轮 10 项缺陷中 9 项完全修复（D-08 部分），真实账单方向与平台完全一致，乱码/注入/严格金额/头部行数/净结余均验证通过；160 条自带测试全绿。
2. **P1/P2 主体可用**：冷静期 48h、延期一次性、决策不可逆、模块开关、端口隔离、工时换算均有实测证据。
3. **阻断点**：
   - B-01（错误结构）导致 AC-A-03 不通过、AC-A-05 部分通过，且契约与实现漂移；
   - B-02（`persona` 缺失）使 AC-D-06 无法完整验收；
   - AC-E-06 上传安全整项未实现，AC-C-01 图片去重不可验证。
4. **建议放行条件**：
   - 修复 B-01/B-02，或三方正式回写契约（含 `/cooling`）并同步前端与测试包；
   - 明确上传端点方案（R-13）与 CLIP 降级方案；
   - 在 PostgreSQL 16 与 Docker 环境复跑本报告 §5–§7 的探测；
   - 测试包已修订并复跑（见 `docs/06-harness-changelog.md`），后续新增失败应直接归因后端。

---

## 附录 A 复现方式

```bash
# 1) 后端自证
cd ChargeUP-main/backend && pytest            # 160 passed

# 2) 启动（SQLite 演示）
set DATABASE_URL=sqlite+pysqlite:///<tmp>/app.db
set CREATE_SCHEMA_ON_STARTUP=true
python -m uvicorn app.main:app --port 18101

# 3) 既有测试包（原样）
cd integration-test-day13-21
python -m pytest --base-url http://127.0.0.1:18101/api/v1 --web-dir ../ChargeUP-main/web

# 4) 领域层门禁
python ChargeUP-main/backend/scripts/check_domain_purity.py
```

## 附录 B 证据文件（本次运行，位于系统临时目录）

- `backend-junit.xml`：160 条后端测试结果
- `it2-final.xml`：**测试包修订后**全量运行（161 条：150/2/9）
- `it2-slow.xml`：慢用例修订后（2 条，全部通过）
- `it-live.xml` / `it-corrected.xml`：修订前原样运行与诊断复跑（保留用于归因追溯）
- `probe.json` / `probe2.json` / `probe3.json`：补充探测原始响应

## 附录 C 限制

1. 数据库为 SQLite，未覆盖 PostgreSQL 的类型/并发/迁移差异；
2. 未执行 Docker 与 docker compose；
3. 未接入前端，AC-A-09 与 AC-F-02~05 不判定；
4. 真实账单仅在本地只读使用，未入库到仓库。