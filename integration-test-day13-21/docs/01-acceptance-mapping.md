# 验收项 ↔ 用例映射

> 唯一要求：每个 P1/P2 验收项至少 1 条用例（`tests/selftest/test_mapping.py` 自动校验）。
> 用例编号 `TC-*` 在 docstring 首行，可全局检索：`grep -r "\[TC-P2-" tests/`。

## AC-C（P1 消费档案）

| 验收项 | 标准要点 | 用例 | 数据 |
| --- | --- | --- | --- |
| AC-C-01 物品建档 | 名称/价格/购买时间/分类/图片；哈希去重；时间线 | `TC-P1C-01..04`（契约）、`TC-P1-01..08`（CRUD/软删）、`TC-P1-09`（零价策略）、`TC-P1-20..22`（哈希/上传去重）、`TC-E2E-10` | `data/wardrobe_items.json` |
| AC-C-02 日均成本 | `price / max(1, daysSince)`；首穿缺失兜底；整数分 | `TC-P1-10..15`、`TC-P1C-01` | 用例内按 `today` 生成首穿日期 |
| AC-C-03 即时反馈 | 随机文案；关闭不影响主流程 | `TC-P1-35..36`（开关与主流程；文案属人工项） | `data/module_switch.json` |
| AC-C-04 模块禁用 | P1 关闭后接口不可用，P0 不受影响 | `TC-P1-30..33`、`TC-P2C-06`（settings DTO） | `data/module_switch.json` |

## AC-D（P2 购买意图与干预）

| 验收项 | 标准要点 | 用例 | 数据 |
| --- | --- | --- | --- |
| AC-D-01 意图预录 | 名称/图片/价格；初始 CREATED | `TC-P2C-01..03`、`TC-P2-01..06`、`TC-P2C-07`、`TC-E2E-20` | `data/intents.json` |
| AC-D-02 相似检测 | 元数据粗筛 + CLIP 精排；同款不同色可检出；不误报；空档案不报错 | `TC-P2C-04`、`TC-P2-30..34`、`TC-E2E-20` | `data/similarity_cases.json` |
| AC-D-03 冷静期与决策 | 48h 默认；合法/非法流转；不可逆；延期仅一次；放弃可统计 | `TC-P2-10..15`、`TC-P2-20..23`、`TC-P2C-08`、`TC-E2E-20` | `data/intents.json` + 相对时间 |
| AC-D-04 端口隔离 | Persuasion 仅收意图；Review 仅收交易；错传拒识 | `TC-P2-50..53` | `data/ai_cases.json`（port_isolation_cases） |
| AC-D-05 超时降级 | 8s 内返回模板；不阻塞不报错 | `TC-P2-45..46` | `data/ai_cases.json` |
| AC-D-06 人设与工时 | 人设语气区分；时薪换算；未设时薪不含工时 | `TC-P2C-05`、`TC-P2-40..43` | `data/ai_cases.json`、`data/persona`（内嵌） |
| AC-D-07 模块禁用 | P2 关闭后接口不可用，P0/P1 不受影响 | `TC-P2-60..62` | `data/module_switch.json` |

## AC-E（安全底线）

| 验收项 | 标准要点 | 用例 | 数据 |
| --- | --- | --- | --- |
| AC-E-06 上传安全 | 类型/大小校验；哈希去重；不落可执行文件；路径穿越 | `TC-SEC-01..06`、`TC-P1-22` | `data/upload_cases.json` |
| AC-E-07 截图 OCR 本地隔离 | 浏览器本地处理；不上传服务端；失败兜底 | `TC-UI-01..04`（契约侧+静态扫描） | `data/ocr_cases.json` |

## AC-F / 其他

| 验收项 | 用例 |
| --- | --- |
| AC-F-09 端到端回归 | `TC-E2E-01..03`（P0 冒烟）、`TC-E2E-10`（P1）、`TC-E2E-20`（P2）、`TC-SELF-40..43`（用例质量门禁） |
| AC-A-01/03/05/06/07/08（契约基础） | `TC-P1C-*`、`TC-P2C-*`、`TC-ERR-01..03`（错误包裹/结构/状态码）、`TC-SELF-01..25` |
| AC-E-01 软删除底线 | `TC-P1-07..08`、`TC-SEC-10..12`、`TC-P0-*` 冒烟 |
| AC-E-03 密钥保护 | `TC-SEC-20..23` |

## 覆盖自检

```bash
pytest tests/selftest/test_mapping.py -q      # 覆盖率/编号唯一性/文档规范
grep -r "AC-D-0" tests --include=*.py         # 抽查引用
```