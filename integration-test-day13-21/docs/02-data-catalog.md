# 测试数据目录（TD-G ~ TD-K）

> 数据与用例分离：新增场景优先加数据；数据文件由 `tests/selftest/test_data.py` 做结构与自洽校验。

## TD-G · P1 物品档案 → `data/wardrobe_items.json`

| 数据编号 | 覆盖点 | 本文件中的样本 |
| --- | --- | --- |
| TD-G-01 正常档案 | 全字段 / 最小字段 | `g01_full`、`g01_minimal` |
| TD-G-02 同图重复上传 | 同 imageHash 两条 | `g02_same_hash_a/b`（`sha256:deadbeef…`） |
| TD-G-03 首穿缺失 | firstWornAt=null | `g03_missing_first_worn` |
| TD-G-04 首穿时长边界 | 当天/1 天/N 天 | 用例内按 `date.today()` 生成（`test_daily_cost.py`） |
| TD-G-05 非法/软删 | 负价/零价/浮点 | `g05_negative_price`、`g05_zero_price`、`g05_float_price` |

## TD-H · P2 意图与冷静期 → `data/intents.json`

| 数据编号 | 覆盖点 | 样本 |
| --- | --- | --- |
| TD-H-01 新建意图 | CREATED、reason 可空 | `h01_valid`、`h01_no_reason` |
| TD-H-02 冷静期默认值 | 48h | 用例内相对时间（`test_cooling_period.py`） |
| TD-H-03 合法流转 | BOUGHT/ABANDONED | 参数化用例 `TC-P2-15` |
| TD-H-04 非法流转 | 0/浮点价格、空名称、非法决策 | `h04_*` |
| TD-H-05 延期与到期 | 延期 +48h、仅一次 | 用例内（`TC-P2-22`、`TC-P2-13`） |
| TD-H-06 拦截统计 | ABANDONED 可统计 | 依赖 `TC-P2-15` 落库数据 |

## TD-I · 相似度 → `data/similarity_cases.json`

| 数据编号 | 覆盖点 | 样本 |
| --- | --- | --- |
| TD-I-01 同款不同色 | 应检出 | `i01_same_item_other_color`（Nike AF1 白/黑） |
| TD-I-02 同品类/不同款 | 不误报 | `i02_same_category_diff_style`、`i02_unrelated` |
| TD-I-03 CLIP 未就绪 | 格式一致 | 阈值 0.78 记录在文件头；断言只校验格式与分数范围 |
| TD-I-04 空档案/无匹配 | 返回 [] | `i04_empty_archive`、`TC-P2-34` |

## TD-J · AI 劝阻/人设/工时 → `data/ai_cases.json`

| 数据编号 | 覆盖点 | 样本 |
| --- | --- | --- |
| TD-J-01 人设样例 | 三种人设与语气标记 | `personas`（DIRECT/GENTLE/RATIONAL） |
| TD-J-02 工时换算 | price/hourlyRate | `workhour_cases`（129900/5000≈25.98h） |
| TD-J-03 未设时薪 | workHours=null | 用例 `TC-P2-40` |
| TD-J-04 超时降级 | ≤8s + degraded | 用例 `TC-P2-45`（slow） |
| TD-J-05 AI 错误响应 | 5xx/非法 JSON 降级 | 依赖故障注入（见 03 契约缺口 #5） |
| TD-J-06 端口隔离反例 | 交易/物品调劝阻 | `port_isolation_cases` + `test_port_isolation.py` |

## TD-K · 安全攻击样本

| 数据编号 | 覆盖点 | 位置 |
| --- | --- | --- |
| TD-K-05 路径穿越 | `../../etc/passwd.png` | `data/upload_cases.json` |
| TD-K-06 密钥探测 | 源码/响应扫描 | `data/ocr_cases` 不含密钥；规则在 `test_key_exposure.py` |
| TD-K-09 超大负载 | >5MB 图片 | `upload_cases`（`k09_oversize`，运行时构造） |
| TD-K-01 硬删请求 | P1/P2 实体 | `test_hard_delete.py` |
| TD-K-02/03/04/07/08 | CSV 公式注入/XSS/SQLi/日志脱敏/非法枚举 | P0 阶段已覆盖（根目录缺陷报告与 P0 验收报告），P1/P2 仅沿用枚举校验 |

## TD-L · 性能基准

P0 导入性能已在 P0 验收中验证（1000 条 ≤3s）。P1/P2 性能（列表、相似度）**不属第 13–19 天集成任务**，如需在第 20 天回归，按 `docs/05` 的「可选性能项」执行，不在默认套件中制造大数据，避免污染测试库。

## 数据维护约定

1. 仅使用虚构数据（商户、单号、金额均为构造值）；
2. 新增样本必须带 `case`/`td` 字段，`test_data.py` 会校验；
3. 不在数据文件中放真实账单、真实姓名与手机号。