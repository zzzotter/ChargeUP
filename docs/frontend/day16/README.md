# 第 16 天 · 前端：冷静期倒计时与决策操作

对应分工表第 16 天前端列：**「实现冷静期倒计时与决策操作」**
（W15、F11；完成判定：**48h 默认、延期一次、决策不可逆**）。
接口按《页面清单-用户流程-线框.docx》§7.2 / §7.3 实现。

## 一、交付范围

| 页面 | 路由 | 说明 |
| --- | --- | --- |
| P16 意图详情与决策 | `/intents/[id]` | 顶部秒级倒计时（视觉焦点）+ 买下 / 放弃 / 延期三分支 + 不可逆确认 + 409 非法流转兜底 |

列表页同步调整：意图名称可点进详情；「冷静中」显示「查看」、「待决策」显示「去决策」。
到期提醒仍只在站内展示（列表「待决策」页签 + 详情横幅），不依赖系统推送。

## 二、接口契约（§7.2）

| 方法 | 路径 | 本次使用 | 行为 |
| --- | --- | --- | --- |
| GET | `/purchase-intents/{id}` | ✅ | 详情，含 `coolingEndsAt`、`remainingSeconds`、`expired`、`decision`、`deferredOnce` |
| POST | `/purchase-intents/{id}/decision` | ✅ | body `{decision: BOUGHT｜ABANDONED｜DEFERRED}`；非法流转 409 |
| POST | `/purchase-intents/{id}/defer` | ✅ | 延期 48h；仅 `COOLING_DOWN`，二次延期 409 |
| POST | `/purchase-intents/{id}/cooling` | ✅ | `CREATED → COOLING_DOWN`（详情页也提供入口） |

### 与后端状态机逐条对齐（`domain/entities.py`）

| 动作 | 前置条件 | 结果 |
| --- | --- | --- |
| 进入冷静期 | `status = CREATED` | `COOLING_DOWN`，`coolingEndsAt = now + 48h` |
| 买下 / 放弃 | `status = COOLING_DOWN` | `DECIDED` + `decision` |
| 延期 | `COOLING_DOWN` 且 `!deferredOnce` | `coolingEndsAt = max(now, 原截止) + 48h`，状态仍 `COOLING_DOWN` |
| 重复决策 | 已 `DECIDED` | 409 `INVALID_STATE_TRANSITION` |
| 未进冷静期就决策 | `CREATED` | 409 |

前端 `canDecide` / `canDefer` 与上表同源，单测覆盖三种状态 × 延期标记。

## 三、关键实现

### 1. 秒级倒计时（`components/intents/countdown.tsx`）

- 独立组件 + 1 秒 `setInterval`，只重绘自身，**不阻塞页面其它交互**。
- 首帧渲染 `--:--:--`，挂载后才读时钟，避免 SSR 与浏览器时间差造成水合告警。
- 到期自动回调一次 `onExpire` → 详情页重新拉取（`expired` 由服务端计算，避免本地时钟漂移）。
- 展示：`HH:MM:SS`，超过一天时补充「还剩 N 天」；到期显示「冷静期已结束，可以做决定了」。

### 2. 决策区（`components/intents/intent-detail-view.tsx`）

- 三个分支按钮：**买下**（珊瑚）/ **放弃**（薄荷）/ **延期 48 小时**（丁香）。
- 买下与放弃需二次确认「该决策不可撤销」；延期不需要确认，但按钮在 `deferredOnce` 后禁用并提示「已延期过，不能再延」。
- 决策成功：就地更新状态并给出结果文案；**放弃**额外展示「省下 ¥N」。
- **买下不自动记账**（Q9.2 Q6）：结果卡提供「去快捷填写记一笔」链接，由用户确认后落库。
- 409 冲突：提示服务端文案并自动重新拉取，保证与服务端状态一致。
- 404：落到「意图不存在」错误卡，可重试或返回列表。
- 三态：详情骨架（倒计时 + 左右卡）/ 错误卡 / 决策失败提示。

### 3. 状态呈现

- 详情页四态标签：待开始 / 冷静中 / 冷静期已结束 / 已决策。
- 进度条按 `createdAt → coolingEndsAt` 计算已过比例（挂载后计算，规避水合差异）。
- 延期后 `coolingEndsAt` 后移，倒计时与进度条随之更新。

## 四、验收对照（第 16 天完成判定）

| 判定项 | 结论 | 证据 |
| --- | --- | --- |
| 48 小时默认 | ✅ | 进入冷静期后 `remainingSeconds = 172800`；页面倒计时同步 |
| 延期一次 | ✅ | 二次延期被禁用；后端二次调用返回 409 已实测 |
| 决策不可逆 | ✅ | 二次确认文案 + 已决策后不再出现决策按钮；重复决策 409 |
| 倒计时不倒阻塞 | ✅ | 倒计时为独立组件，每秒只更新自身 |
| 站内提醒 | ✅ | 列表「待决策」页签 + 详情到期横幅 |
| 与后端状态一致 | ✅ | 状态机规则逐条对齐并实测 |

## 五、变更文件

| 文件 | 变更 |
| --- | --- |
| `web/lib/api/client.ts` | 新增 `decideIntent` / `deferIntent` |
| `web/lib/intents.ts` | 新增 `canDecide` / `canDefer` / `formatCountdown` / `decisionNextStep` |
| `web/components/intents/countdown.tsx` | 新增：秒级倒计时 |
| `web/components/intents/intent-detail-view.tsx` | 新增：P16 详情与决策 |
| `web/app/intents/[id]/page.tsx` | 新增：详情路由 |
| `web/components/intents/intents-view.tsx` | 名称进详情、行内「查看 / 去决策」、说明文案更新 |
| `web/app/api/dev/purchase-intents/[id]/decision`、`defer` | 新增开发桩 |
| `web/lib/api/dev-store.ts` | 新增决策 / 延期与 409 规则 |
| `web/tests/intents.test.ts` | 新增 3 组单测（决策判定、倒计时格式、下一步提示） |

## 六、遗留（第 17–18 天）

1. 相似匹配列表与日均成本对照（第 17 天，`POST /purchase-intents/{id}/similar`）。
2. AI 劝阻卡、人设切换、工时换算与 8 秒超时降级（第 18 天）。
3. 「买下后预填快捷填写」（Q9.2 Q6 的完整体验）目前只给入口，未做参数预填。
4. 冷静期到期不主动推送（按约定仅站内展示）。