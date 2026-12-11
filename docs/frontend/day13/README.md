# 第 13 天 · 前端：物品档案列表、录入与图片上传

对应分工表第 13 天前端列：**「实现物品档案列表、录入和图片上传界面」**
（W11/W12、流程 F9；完成判定：**哈希去重提示、日均成本正确**）。
P1 从这一天开始，接口严格按《页面清单-用户流程-线框.docx》§7.2 / §7.4 的契约实现。

## 一、交付范围

| 页面 | 路由 | 对应线框 | 说明 |
| --- | --- | --- | --- |
| P11 衣橱物品列表 | `/wardrobe` | W11 | 卡片网格、日均成本视觉重心、按购入时间 / 日均成本 / 分类排序、名称搜索、洞察 Top3、分页、三态（骨架 / 未建档 / 错误） |
| P12 物品建档 | `/wardrobe/new` | W12 | 左表单右预览、图片只在浏览器算 SHA-256、哈希命中提示「复用已有存储」、首穿留空按 1 天兜底、日均成本实时预览、鼓励文案（可关闭） |

P13 物品详情与时间线（`/wardrobe/[id]`）按分工表属于**第 14 天**，本次未实现；
`GET/PATCH/DELETE /wardrobe-items/{id}` 的客户端函数与类型已按契约备好，供第 14 天直接调用。

## 二、接口契约（严格对齐文档 §7.2）

| 方法 | 路径 | 本次使用 | 关键约定 |
| --- | --- | --- | --- |
| GET | `/api/v1/wardrobe-items` | ✅ | `sort=purchasedAt｜dailyCost｜category`（`-` 前缀降序）、`q`、`page`、`pageSize`；返回 `Page<WardrobeItem>` |
| POST | `/api/v1/wardrobe-items` | ✅ | body：`name, price, purchasedAt, categoryId, firstWornAt?, imageHash?`；返回 `WardrobeItem`（201） |
| GET | `/api/v1/wardrobe-items/{id}` | 预留 P13 | 含 `dailyCost, daysSince, wornTimeline` |
| PATCH | `/api/v1/wardrobe-items/{id}` | 预留 P13 | 同上字段；图片变更需重新哈希 |
| DELETE | `/api/v1/wardrobe-items/{id}` | 预留 P13 | 软删除，写 `deletedAt`，返回 204 |

类型（§7.4）落地在 `web/lib/api/types.ts` 的 `WardrobeItem`：

```ts
{ id, name, price, purchasedAt, firstWornAt, categoryId, imageHash,
  dailyCost, daysSince, deletedAt }
```

- 金额一律整数「分」，`dailyCost = price / max(1, daysSince(firstWornAt))`。
- 后端返回的 `imageUrl` / `wornTimeline` 是扩展字段，前端按可选字段接收，不参与 P11/P12 逻辑。

## 三、关键实现

### 1. 日均成本只有一套口径（`web/lib/wardrobe.ts`）

- `daysSince()`：首穿为空 → 1；首穿为未来日期 → 1（不报错，§F9 降级）。
- `dailyCostCents()`：复刻后端整数写法 `(price + days // 2) // days`，避免前端用浮点后出现「预览 ¥43.30 / 列表 ¥43.29」。
- `previewDailyCost()` 同时给出天数与日均成本，建档页与列表页共用。
- 单测：`web/tests/wardrobe.test.ts`（9 条，含 0 元、未来日期、跨月跨年）。

### 2. 图片：只上传哈希，不上传原图

- 浏览器 `crypto.subtle.digest("SHA-256")` 本地算哈希，接口只收 `imageHash`（§F9 第 2 步）。
- 上传后与已加载物品比对哈希：命中则提示「命中已有图片：将复用「X」的存储，不重复占用空间」。
- 哈希算不出来时降级为不带 `imageHash` 保存，表单不被阻塞。
- 限制：仅图片类型、单张 ≤ 5MB。

### 3. P1 模块开关（§9.2 Q9）

- `GET /settings` 的 `modules.wardrobe`：
  - 侧栏「消费档案」分组整块隐藏；
  - 直接访问 `/wardrobe`、`/wardrobe/new` 时渲染 403 兜底卡（去设置 / 回仪表盘）。
- 设置接口读取失败时 **fail-open**（按开启处理），避免设置故障把功能藏起来。

### 4. 与真实后端 / 开发桩双跑

- 真实后端：`NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000/api/v1`（当前 `web/.env.local` 已配）。
- 开发桩：`app/api/dev/wardrobe-items`、`[id]`、`settings` 已补齐，`NEXT_PUBLIC_API_BASE` 留空即可离线演示（内置 3 件示例物品）。

## 四、验收对照（第 13 天完成判定）

| 判定项 | 结论 | 证据 |
| --- | --- | --- |
| 日均成本正确 | ✅ | 前后端同口径整数运算；9 条单测覆盖 0 元 / 未来日期 / 跨月跨年 |
| 哈希去重提示 | ✅ | 上传即本地算 SHA-256，命中已有物品时提示「复用已有存储」 |
| 首穿为空不报错 | ✅ | `daysSince` 兜底 1，预览与保存均不报错 |
| 三态齐全 | ✅ | 6 张卡片骨架 / 未建档插画 + 「记录第一件物品」/ 错误卡 + 重试 |
| 排序与搜索 | ✅ | 购入时间、日均成本、分类三档；名称搜索回车或按钮触发 |
| P1 关闭不影响 P0 | ✅ | 入口隐藏 + 路由兜底，P0 页面无改动 |

## 五、变更文件

| 文件 | 变更 |
| --- | --- |
| `web/lib/api/types.ts` | 新增 `WardrobeItem` / `NewWardrobeItemInput` / `WardrobeQuery` / `UserSettings` / `Modules` |
| `web/lib/api/client.ts` | 新增 `listWardrobeItems` / `createWardrobeItem` / `getWardrobeItem` / `updateWardrobeItem` / `deleteWardrobeItem` / `getSettings` |
| `web/lib/wardrobe.ts` | 新增：天数、日均成本、首穿校验、鼓励文案（纯函数） |
| `web/lib/modules.ts` | 新增：模块开关缓存与 `useModules` |
| `web/components/module-gate.tsx` | 新增：模块关闭兜底卡 |
| `web/components/wardrobe/wardrobe-view.tsx` | 新增：P11 列表 |
| `web/components/wardrobe/wardrobe-create-view.tsx` | 新增：P12 建档 |
| `web/app/wardrobe/page.tsx` | 占位页 → P11 |
| `web/app/wardrobe/new/page.tsx` | 新增：P12 |
| `web/app/api/dev/wardrobe-items/*`、`settings` | 新增开发桩 |
| `web/lib/nav.ts`、`web/components/side-nav.tsx` | 入口按模块开关隐藏 |
| `web/tests/wardrobe.test.ts` | 新增 9 条单测 |

## 六、遗留（第 14 天）

1. P13 详情页与穿着时间线（`wornTimeline` 已由后端返回）。
2. 编辑 / 软删除入口（`PATCH`、`DELETE` 客户端函数已就绪）。
3. 详情页的「404 记录不存在」与编辑校验状态。