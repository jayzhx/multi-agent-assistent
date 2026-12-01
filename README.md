# multi-agent-assistent

## 启动说明

1. 确保 PostgreSQL 已启动，并在根目录 `.env.local` 中配置数据库连接参数。
2. 首次启动前初始化并验证 PostgreSQL 表结构：
   `.\.venv\Scripts\python.exe -m backend.app.scripts.setup_database`
   该命令会幂等迁移 `backend/app/data/legacy_user_data` 中的旧会话，已迁移的旧文件保留在 `backend/app/data/legacy_user_data/` 作为备份，运行时不再写入 JSON。
3. 确保 `.env` 中的模型与 Qdrant 配置可用，然后构建核心向量集合：
   `.\.venv\Scripts\python.exe -m backend.app.scripts.build_vector_index`
4. 在仓库根目录启动 API 服务：
   `.\.venv\Scripts\uvicorn.exe backend.app.main:app --host :: --port 8001`
5. 启动 Next 前端：
   `cd frontend`
   `npm install`
   `npm run dev -- --hostname :: --port 3001`
6. 浏览器访问 `http://[your-public-ipv6]:3001`

`backend/app/api` 当前仅保留 FastAPI API、鉴权、会话与审批相关能力；旧模板页面已移除，前端入口为 `frontend`。前端通过同源 `/api` 代理访问 API，公网 IPv4/IPv6 地址变化时不需要修改前端配置；只有 API 端口变化时才需要更新 `frontend/.env.local` 中的 `API_INTERNAL_URL`。

## 管理员后台

管理员后台入口：`http://localhost:3001/admin`。管理员业务代码位于 `backend/app/admin`，首次启动自动建立管理表并注册现有工具、智能体和环境中的模型配置。使用已有账号登录；通过本地命令授权：

```powershell
.\.venv\Scripts\python.exe -m backend.app.admin.bootstrap --username 你的用户名
```

完整管理接口与联调记录见 [docs/admin-integration.md](docs/admin-integration.md)。

## 飞书审批配置

应用凭据放在被 Git 忽略的 `.env.local`。真实创建审批实例前，还需要在飞书审批管理后台创建一个审批定义，并配置：

```text
FEISHU_APPROVAL_CODE=审批定义Code
FEISHU_APPLICANT_USER_ID=审批发起人的飞书User ID
FEISHU_FORM_FIELD_ID=审批定义中文本控件的ID
FEISHU_ENABLED=true
```

推荐使用飞书官方 SDK 长连接接收审批事件，不需要公网回调地址：

```powershell
.\.venv\Scripts\python.exe -m backend.app.integrations.feishu.long_connection
```

在飞书开发者后台的“事件与回调”中选择“使用长连接接收事件”，添加“审批实例状态变更”事件 `approval_instance`，然后发布应用。不要用“审批定义创建/更新”事件替代它；定义事件只表示模板发生变化。监听进程收到 `APPROVED` 或 `REJECTED` 后，会复用 PostgreSQL 中的待审批动作并生成或拒绝订单。

`POST /feishu/events` 仍作为 HTTP 回调兼容入口；只有使用该入口时才需要公网隧道和 `FEISHU_VERIFICATION_TOKEN`。也可以调用 `POST /feishu/approvals/{instance_code}/sync` 主动同步审批状态。

飞书应用至少需要开通审批实例、审批任务相关权限。若希望通过接口查找发起人 User ID，还需要开通通讯录基础信息只读权限并重新发布应用。审批定义建议由管理员在审批后台创建；飞书官方说明通过 API 创建的定义无法停用或删除。

可通过 `GET /feishu/config-status` 检查缺失配置，该接口不会返回应用密钥。

## 订单接口

- `GET /orders`：按 `status`、`order_type`、`page`、`page_size` 筛选分页。
- `GET /orders/{order_id}`：读取当前用户的订单业务明细和状态历史。
- `POST /orders/{order_id}/cancel-request`：创建取消审批。
- `POST /orders/{order_id}/update-request`：创建改期或改签审批。
- `POST /orders/{order_id}/retry-request`：为供应商下单失败的订单创建重试审批。

## 供应商适配器

订单通过供应商代码选择适配器，接口边界位于 `backend/app/integrations/supplier_gateway.py`。当前供应商和产品均由 PostgreSQL 管理，使用 `DB_*` 供应商代码，确认号使用 `DB-*` 前缀。

`products.base_amount_minor` 和 `products.currency` 是价格的唯一来源；价格为 0、产品停用或库存已被其他用户预订时会拒绝下单。每次供应商操作会写入 `supplier_booking_attempts`：

- 下单失败：订单由 `processing` 转为 `failed`，可审批后重试。
- 取消或改期失败：保留订单原状态和原明细。
- 成功：保存真实供应商确认号和响应摘要。
