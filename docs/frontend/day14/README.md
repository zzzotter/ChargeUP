# 第 14 天 · 前端：物品时间线、日均成本与反馈文案

对应分工表第 14 天前端列：**「展示物品时间线、日均成本及反馈文案」**
（P13、F9；完成判定：**首穿缺失兜底，反馈可一键关闭**）。
接口继续严格沿用《页面清单-用户流程-线框.docx》§7.2 / §7.4。

## 一、交付范围

| 页面 | 路由 | 说明 |
| --- | --- | --- |
| P13 物品详情与时间线 | `/wardrobe/[id]` | 详情 + 穿着时间线 + 编辑 + 软删除；交互沿用 P03「详情抽屉」模式（不单独出线框） |
| 反馈文案（跨页） | `/wardrobe`、`/wardrobe/new`、`/wardrobe/[id]` | 保存后展示「日均成本 + 鼓励语」，支持一键关闭并记住选择 |

P13 的三态：**详情骨架 / 记录不存在 404 卡 / 编辑字段校验**；
补充状态：**首穿日期为空时日均成本按 1 天兜底**（不报错）。

## 二、接口契约（文档 §7.2）

| 方法 | 路径 | 本次使用 | 关键约定 |
| --- | --- | --- | --- |
| GET | `/api/v1/wardrobe-items/{id}` | ✅ 详情 | 含 `dailyCost`、`daysSince`、`wornTimeline` |
| PATCH | `/api/v1/wardrobe-items/{id}` | ✅ 编辑 | 同建档字段；清空首穿/分类用 `clearFirstWorn`、`clearCategory`（与赋值互斥） |
| DELETE | `/api/v1/wardrobe-items/{id}` | ✅ 软删除 | 写 `deletedAt`，返回 204；前端只提供「移入回收」 |

`wornTimeline` 元素为 `{ at, label }`，当前后端给出「购入」「首次穿着」两个节点；
页面按时间升序渲染，首穿缺失时追加「首次穿着待填写」占位节点。

## 三、关键实现

### 1. P13 详情页（`components/wardrobe/wardrobe-detail-view.tsx`）

- **日均成本**沿用 `lib/wardrobe.ts` 的同一口径，右侧薄荷绿卡显示「价格 ÷ 天数」。
- **穿着时间线**：竖向节点，购买节点带金额；首穿为空时额外渲染虚线占位节点。
- **编辑**：名称 / 价格 / 分类 / 购入日期 / 首穿日期；保存成功后用返回的对象重新水合，
  并提示「日均成本按今天重算为 ¥X」。
- **软删除**：二次确认后 `DELETE`，成功回列表；文案统一为「移入回收（软删除）」。
- **404**：接口 404 / 网络失败都落到同一张错误卡「物品不存在或已移入回收」，带重试与返回。

### 2. 反馈文案（`lib/feedback.ts` + `components/wardrobe/feedback-banner.tsx`）

- 总开关：`GET /settings` 的 `modules.feedback`（P17 设置页的三类开关之一）；关闭则整块不渲染。
- 一键关闭：点右上角 × 即关闭，并把选择写入 `localStorage`（键 `ledger-guard.feedback-dismissed`），
  之后不再打扰；个人自托管，不上报服务端。
- 展示位置：
  - 建档页右栏（W12「建档即看到日均成本 + 鼓励文案」）；
  - 保存后回到列表的横幅（F9 第 5 步：显示该物品的日均成本与鼓励语）；
  - 详情页日均成本卡下方的一句提示（按首穿是否缺失给不同文案）。
- SSR 一致性：`localStorage` 只在 `useEffect` 里读，避免水合前后闪烁/告警。

### 3. 建档 → 列表的反馈闭环

保存成功后跳转 `/wardrobe?saved=<id>`，列表页据此取一次该物品并展示横幅；
关闭横幅时 `router.replace("/wardrobe")` 清掉查询参数，刷新后不重复出现。

### 4. 列表卡片可进入详情

卡片整块包 `<Link href="/wardrobe/{id}">`，保留 hover 上浮；`/wardrobe/new` 作为静态段优先于 `[id]`。

## 四、验收对照（第 14 天完成判定）

| 判定项 | 结论 | 证据 |
| --- | --- | --- |
| 展示物品时间线 | ✅ | 购入 / 首次穿着节点 + 缺失占位节点 |
| 展示日均成本 | ✅ | 详情卡与列表同一公式，编辑后即时重算 |
| 反馈文案 | ✅ | 建档页、保存后横幅、详情页三处；受 `modules.feedback` 控制 |
| 反馈可一键关闭 | ✅ | × 关闭并写 localStorage，之后不再出现 |
| 首穿缺失兜底 | ✅ | `daysSince` 兜底 1，详情/列表/预览均不报错；单测覆盖 |
| 三态齐全 | ✅ | 详情骨架 / 404 卡 / 编辑字段内联校验 |

## 五、变更文件

| 文件 | 变更 |
| --- | --- |
| `web/lib/feedback.ts` | 新增：反馈开关、关闭状态持久化 |
| `web/components/wardrobe/feedback-banner.tsx` | 新增：保存后反馈横幅 |
| `web/components/wardrobe/wardrobe-detail-view.tsx` | 新增：P13 详情/时间线/编辑/软删除 |
| `web/app/wardrobe/[id]/page.tsx` | 新增：详情路由 |
| `web/app/wardrobe/page.tsx` | 加 Suspense 边界（`?saved=` 需要 `useSearchParams`） |
| `web/components/wardrobe/wardrobe-view.tsx` | 卡片进入详情、保存后反馈横幅、一键关闭 |
| `web/components/wardrobe/wardrobe-create-view.tsx` | 反馈开关接入、保存后带 `?saved=` 返回列表 |
| `web/tests/feedback.test.ts` | 新增 4 条单测 |

## 六、遗留

1. 穿着次数（多次穿着记录）尚未有后端字段；当前时间线只有购入与首穿两个节点，
   页面已留扩展位置。
2. `/settings` 仍是占位页，`modules.feedback` 等开关暂只能通过 `PATCH /settings` 调整。
3. 图片仍只以哈希参与接口，详情页展示的是哈希摘要而非图片（契约无二进制存储端点）。