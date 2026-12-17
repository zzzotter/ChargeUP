# ledger-guard 后端（P0 记账 + P1 物品档案 + P2 购买意图）

对应开发计划 **第 1–21 天后端任务**的完整交付：P0 联调缺陷修复、P1/P2 后端接口、
数据库迁移、OpenAPI 静态契约、Docker Compose 与验收测试。所有端点、字段、枚举与状态机
均按《页面清单-用户流程-线框.docx》§7 约定实现。

## 交付范围与计划对照

| 天 | 计划任务 | 落地位置 |
|---|---|---|
| 1 | 梳理实体、状态和 API 草案 | `app/domain/entities.py`、`app/domain/enums.py`、`/docs` OpenAPI |
| 2 | 初始化 FastAPI、数据库连接与迁移 | `app/main.py`、`app/infrastructure/db.py`、`alembic/` |
| 3 | 交易/分类/规则模型；整数分、软删除 | `app/infrastructure/models.py`、`alembic/versions/0001_*` |
| 4 | 快捷录入与交易列表 API | `POST /transactions`、`GET /transactions` |
| 5 | 交易 API 完成 + OpenAPI 草案 | `PATCH/DELETE /transactions/{id}`、自动生成的 Swagger、静态草案 `../api/openapi.yaml` |
| 6 | 导入写入、幂等去重 | `POST /imports/csv`、`(source, external_id)` 唯一约束 |
| 7 | 分类规则匹配、待分类收件箱 | `app/domain/services/categorization.py`、`GET /transactions/inbox` |
| 8 | 退款关联与转账排除 | `app/domain/services/refunds.py`、统计口径 |
| 9 | 月度统计 API | `GET /stats/summary`、`GET /stats/monthly`、`GET /stats/categories` |
| 10 | 预算双阈值与预警事件 | `app/domain/services/budget.py`、`/budget`、`/alerts` |
| 11 | 软删除、日志脱敏、领域层依赖检查 | `deleted_at`、`app/domain/redaction.py`、`tools/domain_purity.py` |
| 12 | 修复 P0 联调问题 + 补充 OpenAPI | 资金流向优先级、退款配对收紧、GBK 单坏字节容错、规则 priority 升序、公式注入转义、金额严格整数、`requestId`、`skippedHeaderRows`、`netBalance` |
| 13 | P1 物品档案 API + 图片哈希去重 | `app/application/wardrobe.py`、`/wardrobe-items`、`wardrobe_items.image_hash` 复用存储地址 |
| 14 | 日均成本与缺省处理 | `daily_cost_cents = price / max(1, daysSince)`；未填首次穿着按 1 天 |
| 15 | P2 购买意图模型与状态流转 | `PurchaseIntent`、`/purchase-intents`、CREATED → COOLING_DOWN → DECIDED |
| 16 | 冷静期、到期提醒与决策 API | `/cooling`、`/defer`（仅一次）、`/decision`、`remainingSeconds/expired` |
| 17 | 相似度元数据粗筛 | 名称字符二元组 Jaccard + 价格接近度，`/similar` |
| 18 | DeepSeek 服务端调用与降级 | `app/application/ai.py`，8 秒超时、无密钥/异常返回模板 `degraded=true` |
| 19 | 约束复核与安全检查 | 模块关闭 409、软删除、密钥不回显、金额/URL 长度校验、提示词注入隔离 |
| 20 | 修复缺陷 + Docker Compose | `Dockerfile`、db + api 一键编排、启动说明 |
| 21 | 部署/迁移/OpenAPI 验证 | `alembic/versions/0005_*`、静态 `../api/openapi.yaml`、全量 pytest |

## 架构（六边形）

```
app/
  domain/        纯领域：实体、枚举、金额、分类/退款/统计/预算/账单解析（CSV+XLSX，禁止 import 框架）
  application/   用例编排：只依赖 domain 端口
  infrastructure/ SQLAlchemy 模型、仓储、工作单元、播种、日志脱敏
  interfaces/    FastAPI 路由、Pydantic DTO、统一错误处理
alembic/         数据库迁移
tools/           领域层依赖检查等开发期工具
tests/           单元 + API 测试与坏账单 fixture
```

依赖方向：`interfaces -> application -> domain`，`infrastructure` 实现 `domain/ports`。

## 快速开始

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements-dev.txt

# 1) 配置：复制 .env.example 为 .env（应用与 compose 都会加载；已导出的环境变量优先）
copy .env.example .env
# 修改其中的 POSTGRES_PASSWORD，并同步修改 DATABASE_URL

# 2) 一键启动数据库 + API（自动执行 alembic upgrade head）
docker compose up -d --build

# 或只起数据库、本机跑 API：
docker compose up -d db
alembic upgrade head   # 0001 → 0002 → 0003 → 0004 → 0005（P1/P2 新表）
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- OpenAPI 文档：<http://localhost:8000/docs>；不启动服务也能看的静态草案：`../api/openapi.yaml`（第 5 天交付）
- 静态草案由 `app.openapi()` 导出，接口改动后需重新生成（文件头有命令）
- 健康检查：`GET /api/v1/health`、`GET /api/v1/health/ready`（均免鉴权）

> 本地 Python 3.14 无 `psycopg` 预编译包时，测试可直接用 SQLite 内存库跑通（见 `tests/conftest.py`）。
> 生产按 SRS 使用 Python 3.12/3.13 + PostgreSQL 16。

## 安全

- **鉴权**：在 `.env` 设置 `API_TOKEN` 后，除 `/health*` 外所有接口都要求
  `Authorization: Bearer <token>`（常量时间比较，失败返回 401）；未设置时保持免鉴权模式，
  启动日志会告警，此时**只能绑定 `127.0.0.1`**，不得直接暴露到局域网/公网。
  **启动护栏**：未配置令牌时若检测到 `--host 0.0.0.0`（或 `UVICORN_HOST` 非回环地址）
  会直接拒绝启动；同时会从 uvicorn 启动栈帧读取编程式启动（`uvicorn.run(app, host=...)` /
  `Server(Config(app, host=...))`）的实际绑定地址，避免绕过命令行检查。
  `docker-compose.yml` 仅把端口映射到 `127.0.0.1` 并显式设置 `ALLOW_INSECURE_BIND=1`，
  直接手工启动请保持 `--host 127.0.0.1` 或配置令牌。
- **文档**：配置令牌后 `/docs`、`/redoc`、`/openapi.json` 默认关闭（404）；
  若显式 `DOCS_ENABLED=true`，这些路径同样要求 Bearer 令牌（401）。
- **健康检查**：只返回存活/就绪信息，不暴露鉴权开关；时区同时给出配置值
  `timezone` 与实际生效值 `timezone_effective`、`timezone_fallback`。
- **金额上限**：单笔金额上限 100 亿元（`10^12` 分），超出返回 422；数据库列已升级为 `BIGINT`。
- **全角输入**：金额解析前做 NFKC 归一化，`１２３．４５`、`￥１，２３４．５６` 均可直接录入。
- **错误结构**：所有错误统一为 `{code, message, details}`，校验错误 `details` 为
  `{requestId, errors:[{loc,type,msg}]}`（D-08 对齐前端），401 等鉴权错误为
  `details.requestId` 且与响应头 `X-Request-ID` 一致、可追溯；500 不返回堆栈。
- **数据库与凭据**：compose 的用户名/密码/库名全部来自 `backend/.env`，
  端口映射为 `127.0.0.1:5432:5432`，不会把数据库暴露到局域网。
- **脱敏**：拒识原文、日志中的长单号/手机号会先遮蔽再输出。

## 测试

```bash
pytest                                   # 全部用例
python scripts/check_domain_purity.py    # 领域层依赖门禁
```

测试覆盖：金额分转换与溢出/上限/全角、规则优先级、退款识别（含误配回归）、统计口径、
预算阈值幂等与事件失效/再激活、CSV/XLSX 头部跳过/GBK/空行/缺列/乱码/拒识计数、导入幂等、
显式来源、软删除、LIKE 转义、`.env` 加载、鉴权、文档保护、并发单号/预算冲突、
改方向后分类一致性、统一错误结构与中文文案、上传限额、日志脱敏、领域层纯度；
P0 联调缺陷 D-01~D-10 回归、P1 日均成本/图片哈希复用/软删除/模块开关、
P2 状态机/一次性延期/相似度/无密钥降级。

## API 一览（前缀 `/api/v1`，字段 lowerCamelCase，金额整数分）

> 完整契约见《页面清单-用户流程-线框.docx》§7。响应中的 `id/categoryId/importId` 均为字符串；
> 路径参数仍用整数。分页统一 `{items,page,pageSize,total}`。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/transactions` | 列表：`month/source/categoryId/direction/q/page/pageSize/sort`；默认 `-occurredAt` |
| POST | `/transactions` | 快捷填写/手动写入：`merchant,amount,direction,occurredAt,categoryId?,note?`；服务端 `source=MANUAL`；可选 `Idempotency-Key` 请求头保证重试幂等 |
| GET | `/transactions/{id}` | 详情（软删除记录需 `includeDeleted=true`） |
| PATCH | `/transactions/{id}` | 编辑；`categoryId: null` 显式清空，`recategorize` 重跑规则，三者互斥 |
| DELETE | `/transactions/{id}` | 软删除返回 204；`hard=true` 一律 405 `HARD_DELETE_FORBIDDEN` |
| POST | `/transactions/{id}/restore` | 从回收恢复 |
| GET | `/transactions/inbox` | 待分类收件箱（不含转账） |
| POST | `/transactions/batch-classify` | 批量归类，可 `createRule.keyword` 同时沉淀用户规则 |
| POST | `/transactions/batch-soft-delete` | 批量软删除（§5.1）：`{ids}` → `{deleted}`，不存在/已删除的 id 不计入，不做物理删除 |
| POST | `/transactions/reclassify` | （扩展）重跑分类规则，单次最多 500 条 |
| POST | `/transactions/duplicates/check` | （扩展）同日同额弱指纹查重，`confidence` HIGH/LOW |
| GET/POST | `/categories` | 分类列表（含 `source/ruleCount`）/ 新建（name,type,color） |
| PATCH/DELETE | `/categories/{id}` | 改名/改色/停用；被交易引用时删除返回 409 `CONFLICT` |
| GET | `/categories/suggest?name=` | 快捷填写分类建议：`categoryId/matchedBy/ruleKeyword` |
| GET/POST | `/category-rules` | 规则列表（用户优先，含 `isActive` 启用状态）/ 新建 |
| PATCH | `/category-rules/{id}` | 启用/停用规则（`{isActive}`）；内置规则可停用但不可删除 |
| DELETE | `/category-rules/{id}` | 删除用户规则；内置规则只读返回 409 |
| POST | `/category-rules/test` | 干跑：命中分类与规则来源（RULE/BUILTIN） |
| POST | `/imports/csv` | 账单导入（CSV / XLSX / XLSM 按文件头自动识别）：幂等去重；返回 `ImportReport`（importId/created/duplicated/failed/durationMs）；文件名做路径剥离与控制字符清理 |
| POST | `/imports/screenshot-candidates` | 截图候选批量入账（source=SCREENSHOT，自动生成 `SCR-*` 单号）；`skipped` 为实际命中重复跳过的行数 |
| GET | `/imports` | 导入历史分页 |
| GET | `/imports/{id}/report` | 导入报告详情 |
| GET | `/stats/summary?month=` | 仪表盘概要：总额法字段 `totalExpense/totalIncome/netBalance`，消费口径 `actualExpense`（实际花费，预算/预警基数）、`refundIncomeCount`（计入总收入的退款笔数，过渡别名 `excludedRefundCount` 同值）、`excludedTransferCount`、`uncategorized/duplicate` |
| GET | `/stats/monthly?months=6&month=` | 月度支出趋势（升序），`month` 为截止月份（默认当月） |
| GET | `/stats/categories?month=` | 分类分布：`categoryId/name/amount/ratio`（仅支出，不扣减退款） |
| GET/PUT | `/budget` | 读取/保存预算；`amount` 整数分，`warnThreshold < alertThreshold`（0~1 小数）；`GET /budget` 任意月份未设置都返回 `{month, amount:null, configured:false, 默认阈值}` |
| GET | `/alerts` | 预警事件分页：`level/period/read/page/pageSize` |
| PATCH | `/alerts/{id}` | 标记已读 |
| GET/PATCH | `/settings` | 时薪（整数分或 null）/ 人设 / 模块开关 / 账期起始日；PATCH 修改起始日时返回 `billingCycleNotice` 提示历史账期会重算 |
| GET/POST | `/wardrobe-items` | P1 列表（`q/categoryId/sort/page/pageSize`）/ 新增；`sort=purchasedAt|dailyCost|category` |
| POST | `/wardrobe-items/image` | 上传物品图片（jpg/jpeg/png/webp，≤5MB）：校验文件魔数、服务端计算 SHA-256、按哈希去重存储，返回 `{imageUrl, imageHash}` |
| GET/PATCH/DELETE | `/wardrobe-items/{id}` | 详情（`dailyCost/daysSince/wornTimeline`）/ 编辑 / 软删除 |
| GET/POST | `/purchase-intents` | P2 列表（`status` 过滤）/ 新增 |
| GET | `/purchase-intents/{id}` | 详情（含 `remainingSeconds/expired`） |
| POST | `/purchase-intents/{id}/cooling` | 进入 48h 冷静期（CREATED → COOLING_DOWN） |
| POST | `/purchase-intents/{id}/defer` | 延期 48h，仅一次，二次 409 |
| POST | `/purchase-intents/{id}/decision` | `BOUGHT/ABANDONED/DEFERRED`；非法流转 409 |
| POST | `/purchase-intents/{id}/similar` | 元数据粗筛相似物品 |
| POST | `/purchase-intents/{id}/persuasion` | AI 劝阻；8s 超时/无密钥时 `degraded=true`；响应始终包含实际采用的 `persona` |

## 关键实现约定

- **整数分**：对外字段 `amount`/`totalExpense`/`actual` 等一律为整数「分」（内部仍以 `*_cents`、`BIGINT` 存储）；
  单笔上限 100 亿元，超限或非整数输入统一 422。
- **时间校验**：领域层 `validate_transaction_time` 统一校验：必须带时区偏移（拒绝 naive 时间），
  年份限定在 `2000 ~ 当前年+1`；手动交易、PATCH、截图候选返回 422，CSV/XLSX 账单导入
  则按行拒识（`INVALID_TIME`，不落库），避免导入绕过范围校验。
- **图片地址**：`imageUrl` 仅接受 `/uploads/...` 站内相对路径（禁止 `..`、反斜杠、控制字符）
  或 `https://` 链接；`javascript:`、`data:`、`http://` 一律 422。
- **幂等创建**：`POST /transactions` 支持可选 `Idempotency-Key` 请求头（≤128 字符）；
  同键同内容重放返回原交易，同键但金额/方向/时间/商户/备注不同返回 409 `CONFLICT`；
  若该幂等键对应的交易已被软删除，重放同样返回 409 `CONFLICT`（不会假成功）；
  不传该头时保持原行为（每次新建）。
- **软删除**：`deletedAt` 表达删除；默认查询过滤，`includeDeleted=true` 可审计；无物理删除接口。
- **幂等导入**：`(source, external_id)` 唯一；软删除记录仍占单号，重复导入不会复活旧流水（如需恢复应走显式接口）。
- **分类优先级**：用户规则 > 内置词库 > `null`；未命中进入收件箱。规则与分类类型（收入/支出）匹配后才参与；
  停用规则（`isActive=false`）不参与自动归类/建议/干跑，重启幂等播种不会恢复或重复插入；
  显式指定的分类同样必须与收支方向一致，否则 422。
- **统计口径（总额法 + 实际花费）**：排除 `TRANSFER`；全部 `EXPENSE` 计入总支出（不扣回退款），
  全部 `INCOME` 计入总收入（含已关联退款，`refundIncomeCount` 统计其笔数，过渡别名
  `excludedRefundCount` 同值）；分类分布与月度趋势复用同一总支出口径。退款配对仍用于
  标记来源（`refund_of_transaction_id`），但不再从统计中剔除。
  `actualExpense` 为消费口径：每笔支出减去归集到它的全部实际退款（跨账期退款仍冲减原单账期，
  累计以原单金额为上限，转账与工资等普通收入不计）；预算进度与预警统一使用 `actualExpense`，
  `netBalance` 仅保留为现金流口径。
- **资金流向**：`收/支` 显式值优先；仅当其为空或 `/` 时才按交易类型兜底，
  「零钱充值/零钱提现/账户存取」判为 `TRANSFER`（D-01/D-02）。
- **预算阈值**：库内以基点（bps）存储，`8000=80%`；API 对外暴露 0~1 小数（`warnThreshold`/`alertThreshold`）。
  **不再回填 4200 元占位预算**：任意月份未设置时 `GET /budget`（无论是否显式传 `month`）都返回
  `{month, amount: null, configured: false, warnThreshold: 默认值, alertThreshold: 默认值}`，
  前端据此展示「未设置预算」引导。
  事件表 `(period, level)` 唯一；实际花费回落后写入 `revoked_at`，再次越线时清除标记重新激活并重置已读，
  因此不会重复插入事件。`/alerts` 返回 `threshold`（事件创建时阈值快照）与 `read` 状态。
  跨账期退款会同时复核被退款原单所在账期的预警事件。
- **并发写入**：`(source, external_id)` 预检查只是优化，真正兜底是唯一约束；
  `IntegrityError` 在用例层转为 409。预算 `upsert` 先查后写可能撞唯一约束，
  用保存点捕获后重读再更新，并发 PUT 全部 200、以最后一次为准。
- **方向变更**：PATCH 改 `direction` 时会校验并清空不兼容分类（转账一律无分类），
  避免「收入挂支出分类」导致统计与分类分布对不上。
- **账单解析**：CSV（utf-8/gb18030）与 XLSX（openpyxl，含数字金额/日期单元格）共用表头自适应识别
  （不写死 24/16 行）；单行异常只拒识该行；`failed` 为真实总数，
  `failures` 明细最多 50 条；显式 `source` 优先于内容探测；旧版 `.xls` 提示另存为 `.xlsx`/`.csv`。
- **导入文件名**：服务端只取 basename、去除控制字符并截断到 255 字符（保留扩展名），
  防止超长文件名与路径穿越写入导入记录或日志。
- **截图候选**：`skipped` 统计实际命中重复而被跳过的行数，请求中不存在或未冲突的 `skippedClientIds`
  不会虚增跳过数。
- **账期起始日变更**：PATCH `/settings` 修改 `billingCycleStartDay` 时响应附带
  `billingCycleNotice`，提示历史流水、统计、趋势与预算归属会按新起始日重新划分，
  且已生成的预警事件不会自动重算。
- **上传统计**：先看 `Content-Length` 快速拒绝，再按 256KB 分块读取，超限立即中断。
- **脱敏**：拒识原文与日志都会遮蔽 11 位以上数字/长单号后再输出。

## P1 / P2 实现约定

- **模块开关**：`settings.modules.wardrobe/intents` 关闭后，直连对应路由返回
  `409 MODULE_DISABLED`，前端据此跳 403 页；列表入口由前端隐藏。
- **日均成本**：`dailyCost = price / max(1, daysSince)`，四舍五入到整数分；
  未填首次穿着日期时 `daysSince=1`；价格为 0 允许保存，日均成本为 0。
- **图片去重**：前端调用 `POST /wardrobe-items/image` 上传原图；服务端校验扩展名、大小
  （默认 ≤5MB）与文件魔数（PNG/JPEG/WEBP，伪造内容返回 422），计算 SHA-256 并以哈希命名存储，
  同内容两次上传返回同一 `imageUrl` 与 `imageHash`，不重复占用磁盘。
- **劝阻响应 `persona`**：`POST /purchase-intents/{id}/persuasion` 在成功与所有降级分支
  （无密钥/并发满/异常）都返回实际采用的 `persona`（未指定时取设置中的默认人设）。
- **状态机**：`CREATED → COOLING_DOWN → DECIDED`；`DEFERRED` 只能延期一次；
  直接决策、重复决策、二次延期均返回 `409 INVALID_STATE_TRANSITION`。
- **AI 劝阻**：密钥只读 `DEEPSEEK_API_KEY`；超时（默认 8s）、网络错误、无密钥都降级为
  本地模板并返回 `degraded=true`，不阻断用户决策；响应与日志都不回显密钥。
- **相似度**：当前用名称二元组 Jaccard + 价格接近度做元数据粗筛，后续可替换为 CLIP 向量精排。

## 未决事项（UNSPECIFIED 默认决策）

1. 同一 `(source, external_id)` 的软删除记录再次导入时跳过（不复活），避免历史流水被意外改写。
2. 总额法下退款对不再从统计中剔除：原始支出保留在总支出，退款金额计入总收入，
   跨月退款同样按各自发生月份计入，`refundIncomeCount` 记录计入收入的退款笔数。
3. 截图 OCR 在浏览器本地完成（前端职责），后端只接收已确认的候选流水并做弱指纹查重。
4. 无法证明是退款的收入（商户不同且无退款语义）按普通收入计入 `income_cents`；
   如需人工确认，后续可扩展「疑似退款待确认」列表，而不是自动从统计中剔除。
5. 单机自托管且未配置 `API_TOKEN` 时，接口按设计不鉴权；启动护栏会拒绝非回环绑定，
   如需在容器内监听 `0.0.0.0` 需显式设置 `ALLOW_INSECURE_BIND=1`（compose 已仅在宿主机映射
   `127.0.0.1`，并默认注入该变量）。部署到局域网/公网前必须配置令牌。
