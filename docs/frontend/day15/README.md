# 第 15 天 · 前端：购买意图录入、列表与状态展示

对应分工表第 15 天前端列：**「实现意图录入、列表和状态展示」**
（W13/W14、F10；完成判定：**状态枚举与后端一致**）。
接口按《页面清单-用户流程-线框.docx》§7.2 / §7.3 / §7.4 实现。

## 一、交付范围

| 页面 | 路由 | 对应线框 | 说明 |
| --- | --- | --- | --- |
| P14 购买意图列表 | `/intents` | W13 | 三张统计卡（拦截率 / 平均冷静时长 / 到期提醒）、状态分组筛选、行内状态与剩余时间、决策结果与「省下 ¥N」、空/骨架/错误态 |
| P15 新建意图 | `/intents/new` | W14 | 名称、价格、图片地址、商品链接、理由；保存后初始 `CREATED`；右栏给「这笔钱的分量」与后续三步引导 |

第 16 天的冷静期倒计时与决策操作（买下 / 放弃 / 延期）**未实现**；
第 17 天的相似匹配列表与意图详情**未实现**。本次只把状态「展示」做完整。

## 二、接口契约（文档 §7.2）

| 方法 | 路径 | 本次使用 | 关键约定 |
| --- | --- | --- | --- |
| GET | `/api/v1/purchase-intents` | ✅ | `status` 过滤 + `page` / `pageSize`，返回 `Page<PurchaseIntent>` |
| POST | `/api/v1/purchase-intents` | ✅ | `itemName, price, imageUrl?, link?, reason?`；初始状态 `CREATED` |
| POST | `/api/v1/purchase-intents/{id}/cooling` | ✅ | `CREATED → COOLING_DOWN`，48 小时；契约表未单列，后端已补齐闭环（F10 第 5 步） |

### 状态枚举（§7.3，已冻结）

```ts
type IntentStatus = "CREATED" | "COOLING_DOWN" | "DECIDED";
type Decision    = "BOUGHT" | "ABANDONED" | "DEFERRED";
```

前端 `lib/api/types.ts` 与后端 `app/domain/enums.py` 逐字一致；单测断言分组与文案映射。

### 分组是派生的，不新增状态

| 页签 | 判定 | 说明 |
| --- | --- | --- |
| 待开始 | `status = CREATED` | 刚录入，还没进冷静期 |
| 冷静中 | `COOLING_DOWN` 且未到期 | 倒计时由后端 `remainingSeconds` 给出 |
| 待决策 | `COOLING_DOWN` 且 `expired = true` | 冷静期结束、尚未决策 |
| 已决策 | `status = DECIDED` | 显示买下 / 放弃 / 延期结果 |

> 文档 W13 的分组是「冷静中 / 待决策 / 已决策」；`CREATED` 是状态机的入口，
> 不并入任何一组，单独作为「待开始」页签展示，避免把未开始的意图误标成冷静中。

## 三、关键实现

### 1. 统计口径（`lib/intents.ts`，纯函数 + 单测）

- **拦截率** = 放弃数 ÷ 已决策数（无已决策记录时为 0）。
- **平均冷静时长** = 有 `coolingEndsAt` 的意图 `(coolingEndsAt − createdAt)` 均值；
  默认 48 小时，延期一次为 96 小时。契约没有 `decidedAt`，因此按「计划窗口」计算并在页面标注。
- **到期提醒数** = 「待决策」组数量（`expired = true`）。
- **省下金额** = 所有 `ABANDONED` 意图的价格之和，行内与顶部汇总各展示一次。

### 2. 列表页（`components/intents/intents-view.tsx`）

- 一次拉取 `pageSize=100`（个人量级），四个页签在客户端分组；`total` 超过 100 时提示。
- 行内：名称、状态标签、延期标记、记录日期、冷静截止时间、价格、剩余时间、
  决策结果（放弃行显示「省下 ¥N」）。
- 「待开始」行提供**进入冷静期**按钮（F10 第 5 步）；失败按统一错误提示。
- 三态：三卡 + 列表骨架 / 「还没有想买的东西」空态 / 错误卡 + 重试。
- P2 模块关闭时整块隐藏，直连路由显示 403 兜底（`modules.intents`）。

### 3. 录入页（`components/intents/intent-create-view.tsx`）

- 字段与后端一致：`itemName` 必填、`price` > 0 且整数分、`imageUrl` / `link` ≤ 1024、`reason` ≤ 2000。
- 图片只做地址录入（契约是 `imageUrl`，没有二进制上传端点）。
- 右栏：「如果买下 = ¥X，相当于每天 ¥Y（按 48h 折算）」+ 后续三步说明（冷静 → 劝阻 → 决策）。
- 保存成功回列表；初始 `CREATED`，由列表行内按钮进入冷静期。

## 四、验收对照（第 15 天完成判定）

| 判定项 | 结论 | 证据 |
| --- | --- | --- |
| 意图录入 | ✅ | 表单校验与后端 422 字段级错误映射 |
| 意图列表 | ✅ | 分组页签 + 三张统计卡 + 行内信息 |
| 状态展示 | ✅ | 三枚举显示；「待决策」由 expired 派生 |
| 状态枚举与后端一致 | ✅ | 类型逐字对齐 + 9 条纯函数单测 |
| 模块开关 | ✅ | 入口隐藏 + 403 兜底 |
| 未越界到第 16 天 | ✅ | 无倒计时刷新、无决策按钮；页面显式标注后续实现 |

## 五、变更文件

| 文件 | 变更 |
| --- | --- |
| `web/lib/api/types.ts` | 新增 `IntentStatus` / `Decision` / `PurchaseIntent` / `NewPurchaseIntentInput` / `IntentQuery` |
| `web/lib/api/client.ts` | 新增 `listPurchaseIntents` / `createPurchaseIntent` / `getPurchaseIntent` / `startIntentCooling` |
| `web/lib/intents.ts` | 新增：分组、拦截率、平均冷静时长、到期数、省下金额、剩余时间文案 |
| `web/components/intents/intents-view.tsx` | 新增：P14 列表 |
| `web/components/intents/intent-create-view.tsx` | 新增：P15 录入 |
| `web/app/intents/page.tsx` | 占位页 → P14 |
| `web/app/intents/new/page.tsx` | 新增 |
| `web/app/api/dev/purchase-intents/**` | 新增开发桩（GET/POST/详情/进入冷静期） |
| `web/lib/api/dev-store.ts` | 新增意图存储与四条示例数据 |
| `web/tests/intents.test.ts` | 新增 9 条单测 |

## 六、遗留（第 16–17 天）

1. 冷静期**秒级倒计时**与到期刷新（第 16 天）。
2. 决策三选一（买下 / 放弃 / 延期一次）与 409 非法流转提示（第 16 天）。
3. 意图详情页 `/intents/[id]`、相似匹配列表与日均成本对照（第 17 天）。
4. AI 劝阻卡、人设切换、工时换算（第 18 天）。