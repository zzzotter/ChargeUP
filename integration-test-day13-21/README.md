# integration-test · 集成岗自建测试工程（第 13–21 天）

> 目的：把第 13 天之后**不依赖前端/后端交付物**的集成工作提前做完——主要是**测试用例、测试数据、执行与汇总工具**。
> 交付物齐备后，只需配置 `--base-url` / `--web-dir` 即可直接运行，无需改断言。

## 1. 范围与依据

| 依据 | 用途 |
| --- | --- |
| `后端-前端-集成开发计划分工.xlsx` 第 13–21 天「集成」列 | 任务边界：物品建档/图片去重、日均成本边界、状态机、冷静期、相似度、AI 超时与密钥、OCR 隔离、端到端回归、验收汇总 |
| `集成-验收项与测试数据清单.xlsx` | AC-C-01~04、AC-D-01~07、AC-E-06/07、AC-F-01~09；TD-G/H/I/J/K/L 数据要求 |
| `记账系统.docx`（SRS） | F-P1-01~03、F-P2-01~05 与 NFR（8s 降级、48h、整数分、软删除） |
| `docs/frontend/day1/页面清单-用户流程-线框.docx` §7 | **冻结契约**：端点、枚举（§7.3）、TS 类型（§7.4）、错误码（§7.5） |

**不在本工程内**：P0 主体验收（已完成，见根目录两份报告）、前端 UI 像素级走查、真实账单校准（已有独立报告）。

## 2. 目录结构

```
integration-test/
├── conftest.py               # 运行参数、服务探测、数据/目录夹具、模块开关沙箱
├── pyproject.toml            # pytest 配置（markers、testpaths、严格标记）
├── requirements.txt
├── .env.example
├── itlib/                    # 可复用测试库（被测对象之外的“测试基础设施”）
│   ├── contract.py           # 冻结契约常量：枚举、DTO 必填字段、端点、错误码
│   ├── http.py               # 轻量 HTTP 客户端（超时、错误包装、探活）
│   ├── validators.py         # 断言原语：响应包/分页/金额/时间/DTO/错误体
│   └── fixtures.py           # JSON 测试数据装载
├── data/                     # 测试数据（对应 TD-G/H/I/J/K/L）
├── tests/
│   ├── selftest/             # 用例自身的质量门禁（断言原语能失败、映射完整、数据自洽）
│   ├── contracts/            # P1/P2 契约测试（字段、枚举、错误码）
│   ├── p1/                   # 物品建档、日均成本、图片去重、模块开关
│   ├── p2/                   # 意图、状态机、冷静期、相似度、AI 劝阻、端口隔离
│   ├── security/             # 上传安全、硬删、密钥暴露
│   ├── ui/                   # OCR 本地隔离（契约侧 + 前端静态检查）
│   └── e2e/                  # 第 20 天端到端回归（P0 冒烟 + P1/P2 主路径）
├── tools/
│   ├── run_suite.py          # 一键执行（拼参数、生成 junit、打印摘要）
│   └── summarize.py          # junit + AC 映射 → Markdown 验收汇总
└── docs/
    ├── 00-test-plan.md
    ├── 01-acceptance-mapping.md
    ├── 02-data-catalog.md
    ├── 03-contract-gaps.md
    ├── 04-manual-checklists.md
    └── 05-day20-21-regression-plan.md
```

## 3. 运行方式

```bash
cd integration-test
pip install -r requirements.txt

# 只跑“现在就能跑”的自检（无服务、无前端也能全绿）
python -m pytest -m offline

# 服务就绪后（base 含 /api/v1）
python -m pytest --base-url http://127.0.0.1:8000/api/v1 -m p1
python -m pytest --base-url http://127.0.0.1:8000/api/v1 -m "p2 and not slow"
python -m pytest --base-url http://127.0.0.1:8000/api/v1 --web-dir ../web -m "p1 or p2 or security or e2e"

# 含慢用例（AI 8s 超时、1000 条性能）
python -m pytest --base-url ... --run-slow

# 一键 + junit + 汇总
python tools/run_suite.py --base-url http://127.0.0.1:8000/api/v1 --web-dir ../web
python tools/summarize.py --junit reports/junit.xml --out reports/summary.md
```

## 4. 跳过（skip）语义——这是本工程的核心设计

第 13–21 天的用例必须在交付物就绪前后都能“无损存在”，因此统一采用**带原因的运行时跳过**，绝不写 xfail 掩盖失败：

| 条件 | 行为 | 典型原因文案 |
| --- | --- | --- |
| 未配置 `--base-url` 或 `/health` 不通 | `skip` | 服务尚未交付（第 13 天起用例） |
| 端点返回 404/405（该模块未实现） | `skip` | 端点未实现：`POST /purchase-intents/{id}/defer` |
| 未配置 `--web-dir` 或目录不存在 | `skip` | 前端源码未交付 |
| 上传/时钟等契约缺口未配置钩子 | `skip` | 契约缺口：R-13 未定义上传端点，见 docs/03 |
| 慢用例未加 `--run-slow` | `skip` | 慢用例需 `--run-slow` |

**失败（fail）只用于“契约已明确、服务已声明实现、但行为不符”**——这才是真正要拦的。

## 5. 质量设计（为什么这套用例可信）

1. **断言原语自检**：`tests/selftest/test_validators.py` 用「好/坏」双向样本证明每个校验器既能通过也能失败，避免“永远为真”的假测试。
2. **契约常量集中**：枚举、DTO 字段、错误码全部取自冻结契约 §7.3/§7.4，不散落在各用例里；契约变更只改一处。
3. **数据与用例分离**：`data/*.json` 对应 TD-G/H/I/J/K/L，用例只做逻辑，数据可复用、可扩充。
4. **映射可核查**：每个用例 docstring 首行标注 `[TC-xxx]` 与 `AC-*`；`tests/selftest/test_mapping.py` 强制要求 AC-C/AC-D/AC-E-06/07 每项至少被一个用例覆盖。
5. **隔离与清理**：写操作用唯一后缀（`IT-<8hex>`）建实体，`yield` 后删除；`settings` 用快照/恢复夹具，防止模块开关污染后续用例。
6. **时间不写死**：48h、8s 全部用“相对当前时间/耗时”断言并带容差，避免跨日/跨月失败。
7. **金额只用整数分**：`assert_money` 拒绝 `float`/`bool`，复现 SRS「零浮点」底线。
8. **离线可跑**：`pytest -m offline` 在无任何交付物时全绿，CI 可先接入。

## 6. 与后续测试工作的衔接

- 第 13–19 天：随模块交付，逐个去掉 skip（`--base-url` 一配即可），失败即缺陷，登记到缺陷清单。
- 第 20 天：`pytest -m e2e` 跑验收清单回归；`tools/summarize.py` 直接产出“通过/失败/跳过 + 遗留项”表。
- 第 21 天：用 `docs/05-day20-21-regression-plan.md` 的模板汇总，P0 必须全绿，P1/P2 标注完成范围。

## 7. 已知契约缺口（会影响用例的强断言）

详见 `docs/03-contract-gaps.md`，当前 5 处，均已用“可配置钩子 + 明确 skip 原因”处理，不阻塞交付：

1. 图片上传端点未定义（R-13）：默认探测 `/wardrobe-items/images`，可用 `--upload-endpoint` 覆盖；
2. 进入 `COOLING_DOWN` 的触发器未定义：实现已提供 `/cooling`，`ensure_cooling` 优先调用，其次回退 persuasion/similar（契约仍待回写）；
3. 无可控时钟：48h/到期边界的“恰好 47:59:59 / 48:00:00”需后端提供测试时钟接口（`--clock-endpoint`）；
4. `ReviewPort` 无对外端点：端口隔离只能从 `PersuasionPort` 侧与“无 review 端点”反向验证；
5. AI 故障注入未定义：超时/5xx 降级需后端支持 `DEEPSEEK_BASE_URL` 指向黑洞地址或测试用 mock provider。

> 2026-12-08 对测试包做过一次系统性修订（隔离结构断言、修正日期/排序/相似样本、接入 `/cooling` 等），
> 详见 `docs/06-harness-changelog.md`；修订后基线见 §9。

## 8. 约定

- 金额单位：分（int）；时间：ISO 8601 带偏移。
- 分页：`page` 从 1 开始，`pageSize` 默认 20、上限 100。
- 错误体：`{code, message, details?}`，`details` 为 `[{field, reason}]`（冻结契约 §7.4）。
- 结构级断言单点化：`details` 等“契约形状”只在 `tests/contracts/test_error_contract.py` 严格断言，
  其余用例验证状态码/业务码/字段定位，避免一处偏差污染全部行为用例。
- 所有测试不得依赖执行顺序；`pytest -p no:randomly` 下随机顺序也应稳定。

## 9. 当前基线（2026-12-08，对接 ChargeUP 后端后）

| 场景 | 结果 | 说明 |
| --- | --- | --- |
| 用例总数 | **161**（另有 slow 2） | 离线 49 + 契约/功能/安全/UI/E2E 112 |
| 离线自检 `-m offline` | 49 通过 / 0 失败 | 无需任何交付物 |
| 对接 ChargeUP 后端 | **150 通过 / 2 失败 / 9 跳过** | 失败均为后端契约缺陷（错误结构、劝阻缺 persona），非测试包问题 |
| 慢用例 `-m slow --run-slow` | 2 通过 / 0 失败 | 8s 降级与耗时上限 |
| 与后端联调副作用 | 无 | 测试库为临时 SQLite，工作区仅只读引用 |

> 9 条跳过全部来自“上传端点未实现（R-13）”，**不计为通过**；测试包自身缺陷已修复，见 `docs/06-harness-changelog.md`。