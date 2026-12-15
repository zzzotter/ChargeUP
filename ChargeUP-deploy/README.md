# ChargeUP 联调与交付部署包

本目录提供两种把前后端接起来的方式：

1. **开发联调**（本机两个进程，最快看到效果，已实测）；
2. **单机交付**（docker compose：PostgreSQL + API + Web + 反向代理，同源访问，无需处理 CORS）。

> 目标拓扑（交付态）：
>
> ```
> 浏览器 ── http://<host>:8080 ──> Caddy ──┬── /api/*  ──> api:8000 (FastAPI)
>                                        └── 其余    ──> web:3000 (Next.js)
> ```
>
> 前端构建时写入 `NEXT_PUBLIC_API_BASE=/api/v1`，与页面同源，因此不需要 CORS，也不需要在前端保存后端地址。

---

## 0. 前置条件

| 依赖 | 版本 | 用途 |
| --- | --- | --- |
| Docker Desktop / Docker Engine + Compose v2 | 24+ | 交付态一键启动 |
| Python | 3.12 / 3.13 | 后端本地开发（生产用镜像内 3.13） |
| Node.js | 24.x | 前端本地开发/构建 |
| pnpm | 11.x | 前端包管理 |

---

## 1. 开发联调（已验证，两条命令）

### 1.1 后端（终端 A）

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt

copy .env.example .env
# 编辑 .env：至少改 POSTGRES_PASSWORD，并同步 DATABASE_URL
# 二选一：
#   A. 用 Docker 只起数据库：docker compose up -d db
#   B. 本机无 Docker：把 DATABASE_URL 改为 SQLite，并开启建表
#      DATABASE_URL=sqlite+pysqlite:///./dev.db
#      CREATE_SCHEMA_ON_STARTUP=true

alembic upgrade head        # SQLite 演示模式可跳过，改用 CREATE_SCHEMA_ON_STARTUP=true
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

验证：

```powershell
curl http://127.0.0.1:8000/api/v1/health
curl http://127.0.0.1:8000/api/v1/transactions?page=1&pageSize=1
```

### 1.2 前端（终端 B）

```powershell
cd web
pnpm install
copy .env.example .env.local
# 写入（注意必须带 /api/v1，且后端 CORS 默认只放行 3000 端口）
# NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000/api/v1
pnpm dev
```

打开 <http://127.0.0.1:3000>。

**关键约束**

- `NEXT_PUBLIC_*` 是**构建期**变量：改完 `.env.local` 必须重启 `pnpm dev`；生产必须重新 `pnpm build`。
- 后端默认 `CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000`。前端端口必须是 **3000**；若换端口，同步改后端 `CORS_ORIGINS` 并重启后端，否则页面只会显示“网络异常”。
- 若后端设置了 `API_TOKEN`，前端当前**不会自动带 Bearer 头**（`lib/api/client.ts` 只发 Content-Type）。本地联调请保持 `API_TOKEN=` 为空；需要鉴权时走 §3.4 的反向代理注入。

### 1.3 首次联调验证清单

- [ ] 仪表盘空态正常，`/settings`、`/wardrobe`、`/intents` 可打开
- [ ] `/import` 上传支付宝 CSV + 微信 XLSX，导入历史出现两条记录
- [ ] 账本切换月份能看到流水，详情可改备注并保存
- [ ] 衣橱建档 → 列表出现日均成本；上传同图提示“复用已有存储”
- [ ] 意图新建 → 进入冷静期 → 延期 → 买下，状态变为已决策
- [ ] 设置模块开关（当前需调后端接口）关闭 P1 后，导航隐藏、直达 URL 显示 403

---

## 2. 单机交付（docker compose）

### 2.0 一键启动（Windows，推荐给非开发用户）

1. 安装并启动 **Docker Desktop**（只需一次）；
2. 双击 `ChargeUP-deploy\start.bat`；
3. 首次会生成 `.env` 并打开记事本，把 `POSTGRES_PASSWORD` 改成自己的强密码，保存后再次双击；
4. 等待首次构建（3–8 分钟），浏览器自动打开 <http://127.0.0.1:8080>；
5. 停止：双击 `stop.bat`（数据保留）。

> 只有本机能访问（默认绑定 `127.0.0.1`）。要分享给别人，见 §7。

### 2.1 手动启动

```bash
cd ChargeUP-deploy
cp .env.example .env
# 必改：POSTGRES_PASSWORD（强密码）
# 可选：DEEPSEEK_API_KEY（不填则 AI 劝阻走模板降级）
docker compose up -d --build
```

首次启动顺序：`db` 健康 → `api` 执行 `alembic upgrade head` → `web` 构建 → `caddy` 监听 **8080**。

打开 <http://127.0.0.1:8080>。

### 2.2 验证

```powershell
# Windows 默认执行策略可能拦截 .ps1，用 Bypass 运行
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke.ps1 -BaseUrl http://127.0.0.1:8080
```

脚本会检查：web 首页、`/api/v1/health`、分类列表、交易/衣橱/意图列表、设置读取，并验证同源 API 可用。

### 2.3 数据与备份

```bash
docker compose exec db pg_dump -U ledger ledger > backup-$(date +%F).sql
cat backup-2026-12-12.sql | docker compose exec -T db psql -U ledger ledger
docker compose down            # 保留卷
docker compose down -v         # 危险：连数据一起删除
```

迁移：API 容器启动时自动 `alembic upgrade head`；手工执行：

```bash
docker compose exec api alembic upgrade head
```

### 2.4 升级前端/后端

```bash
docker compose build --no-cache api web
docker compose up -d
```

> 前端改动后必须重建 `web` 镜像，否则 `NEXT_PUBLIC_API_BASE` 仍是旧构建值。

---

## 3. 关键配置与常见问题

### 3.1 配置矩阵

| 变量 | 位置 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | backend/.env 或 compose | 交付态由 compose 注入 `postgresql+psycopg://...@db:5432/ledger` |
| `API_PREFIX` | backend | 默认 `/api/v1`，改后同步 Caddyfile 的 `/api/*` 与前端构建值 |
| `CORS_ORIGINS` | backend | 开发态需包含前端源；同源交付态可不依赖 |
| `API_TOKEN` | backend | 留空=免鉴权（仅限回环）；填写后前端需注入 Bearer（§3.4） |
| `ALLOW_INSECURE_BIND` | backend / compose | 容器内 uvicorn 绑定 `0.0.0.0` 所需；compose 默认注入 `1`，非回环暴露须依赖代理层鉴权（§7） |
| `NEXT_PUBLIC_API_BASE` | web 构建期 | 开发：`http://127.0.0.1:8000/api/v1`；交付：`/api/v1` |
| `DEEPSEEK_API_KEY` | backend | 留空则劝阻 `degraded=true` 模板降级 |

### 3.2 页面显示“网络异常，请确认后端已启动”

按顺序排查：

1. 后端是否在跑：`curl http://127.0.0.1:8000/api/v1/health`；
2. 前端端口是否 3000（CORS 白名单）；
3. `.env.local` 是否包含 `/api/v1`，改后是否重启/重构建；
4. 浏览器 Network 面板看请求 URL 与 CORS 报错。

### 3.3 401 Unauthorized

后端设置了 `API_TOKEN`，而前端未带 Bearer。二选一：

- 本地/单机：`API_TOKEN=` 留空，并确保只绑定 `127.0.0.1`；
- 需要鉴权：在 Caddy 里注入请求头（见 §3.4），或给前端 client 增加 token 注入（需改代码）。

### 3.4 在反向代理层注入令牌（可选）

```caddyfile
handle /api/* {
    reverse_proxy api:8000 {
        header_up Authorization "Bearer {$API_TOKEN}"
    }
}
```

配合 compose 给 caddy 注入 `API_TOKEN` 环境变量；前端代码无需改动，但令牌会出现在代理进程环境中。

### 3.5 数据库连接失败

- 密码含特殊字符需 URL 编码；
- `db` 未健康时 `api` 会等待（compose healthcheck）；
- 首次必须执行迁移：`docker compose exec api alembic upgrade head`。

### 3.6 端口冲突

- 8080 被占用：改 compose `proxy.ports` 左侧端口；
- 3000/8000 仅容器内部使用，不暴露到宿主机（如需直连调试，自行加 `127.0.0.1:xxxx:xxxx`）。

---

## 4. 安全基线

1. 默认只绑定回环地址；需要局域网/公网访问时，用 Caddy `basic_auth` + HTTPS 保护整站（见 §7），而不是只依赖 `API_TOKEN`。
2. `.env` 不入库；`POSTGRES_PASSWORD` 使用强密码；`DEEPSEEK_API_KEY` 只放后端。
3. 前端不持有密钥；AI 劝阻由后端调用。
4. 财务记录软删除，无物理删除接口；备份文件按敏感数据管理。

---

## 5. 当前版本的边界（不影响“接起来”，但影响“功能完整”）

| 项 | 状态 | 影响 |
| --- | --- | --- |
| 截图 OCR | 页面标注第 19 天实现 | 截图入账入口不可用，其余导入正常 |
| 图片上传 | 服务端校验 jpg/png/webp（≤5MB）、按内容 SHA-256 去重落盘到 `/data/uploads`，由 Caddy `/uploads/*` 同源提供 | 原图会经 API 落盘（存于 `chargeup_uploads` 卷）；同图复用存储 |
| CLIP 精排 | 后端仅元数据粗筛 | 相似度可用但不含视觉精排 |
| 设置页开关 | 门禁生效，但设置页暂无开关控件 | 需调 `PATCH /settings` 或等前端补齐 |

> 这些是功能缺口，不是联调阻塞项；联调/交付链路本身已按本手册验证。

---

## 6. 文件说明

| 文件 | 作用 |
| --- | --- |
| `start.bat` / `stop.bat` | Windows 一键启动 / 停止（Docker 路径） |
| `docker-compose.yml` | db + api + web + caddy 四服务编排 |
| `web.Dockerfile` | Next.js 多阶段构建（构建期写入 `/api/v1`） |
| `Caddyfile` | 同源反向代理：`/api/*` 与 `/uploads/*` → api，其余 → web |
| `.env.example` | 交付态环境变量模板 |
| `scripts/smoke.ps1` | 启动后冒烟检查 |

> 本部署包已在本机用 Docker Desktop 完整验证：`docker compose up -d --build` 后四容器（db/api/web/proxy）全部 healthy，§2.2 冒烟脚本 7 项全部通过，入口 [http://127.0.0.1:8080](http://127.0.0.1:8080)。首次部署仍建议按 §2.2 跑一次冒烟确认。

---

## 7. 让别人使用

### 7.1 同一局域网（家里/办公室）

1. 在 `ChargeUP-deploy\.env` 增加/修改：

```dotenv
PROXY_BIND=0.0.0.0
PROXY_PORT=8080
```

2. 重启：`docker compose up -d`；
3. 允许 Windows 防火墙放行 8080（专用网络）；
4. 别人访问 `http://<你的电脑IP>:8080`（`ipconfig` 查看 IPv4）。

**必须先加密码**（否则同网段任何人都能看到账本）。在 `Caddyfile` 顶部加 basic_auth：

```caddyfile
:80 {
	basic_auth {
		family <密码哈希>
	}
	encode zstd gzip
	handle /api/* { reverse_proxy api:8000 }
	handle /uploads/* { reverse_proxy api:8000 }
	handle { reverse_proxy web:3000 }
}
```

生成哈希：

```bash
docker compose exec proxy caddy hash-password --plaintext '你的密码'
```

把输出整段替换 `<密码哈希>`，`docker compose restart proxy`。浏览器会弹用户名/密码框（用户名任意，密码对上即可）。

### 7.2 公网/域名（给不在同一网络的人）

推荐一台小型 VPS（2C2G 起）：

1. 安装 Docker + Compose，拉取本项目；
2. 域名 A 记录指向 VPS 公网 IP，放行 80/443；
3. 把 `Caddyfile` 的 `:80` 改为你的域名，Caddy 会自动申请 HTTPS 证书：

```caddyfile
ledger.example.com {
	basic_auth {
		family <密码哈希>
	}
	handle /api/* { reverse_proxy api:8000 }
	handle /uploads/* { reverse_proxy api:8000 }
	handle { reverse_proxy web:3000 }
}
```

4. compose 的 `proxy.ports` 改为 `"80:80"` 与 `"443:443"`；
5. `docker compose up -d --build`，访问 `https://ledger.example.com`。

安全底线：**公网必须 basic_auth + HTTPS**；`API_TOKEN` 可留空（前端不带 Bearer），由代理层做访问控制；定期备份数据库。

### 7.3 最省事的私密分享：Tailscale

1. 你和对方都安装 [Tailscale](https://tailscale.com/) 并登录同一 tailnet；
2. 你的机器保持 `PROXY_BIND=127.0.0.1`，执行 `tailscale serve 8080`（或 `tailscale funnel` 仅在你需要公网时）；
3. 对方用 Tailscale 分配的私有地址访问，无需公网 IP、无需改防火墙。

适合家庭/小团队，安全性高于直接暴露公网。

### 7.4 账号与权限说明

- 本软件是**单人自托管**：没有注册/登录/多用户，数据库里只有一份账本；
- `basic_auth` 是“共用一把钥匙”，拿到密码的人看到的是同一份数据；
- 不要让多个人同时做大量编辑（SQLite 演示模式尤其如此；Docker 交付用 PostgreSQL，冲突风险低但仍是单账本）；
- 如果每个人要独立账本，需要各自部署一套（不同端口/不同目录/不同数据库）。

### 7.5 别人打开后怎么用（首次 5 分钟）

1. 打开网址 → 仪表盘（当月为空是正常的）；
2. 「导入账单」→ 上传支付宝 CSV / 微信 XLSX → 检查导入历史；
3. 「账本」→ 切换月份查看流水；点一行改分类/备注；
4. 「分类与规则」→ 建自己的关键词规则；「预算与预警」→ 设月度预算；
5. 「衣橱物品」→ 记录已买物品，看日均成本；
6. 「购买意图」→ 想买先记录，48 小时冷静期后再决定；
7. 「我的」→ 查看隐私说明与入口（模块开关目前需管理员调接口）。
