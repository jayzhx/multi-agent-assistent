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

管理员后台入口：`http://localhost:3001/admin`。管理员业务代码位于 `backend/app/admin`，首次启动使用统一 PostgreSQL 脚本初始化当前结构并注册现有工具、智能体和环境中的模型配置。使用已有账号登录；通过本地命令授权：

```powershell
.\.venv\Scripts\python.exe -m backend.app.admin.bootstrap --username 你的用户名
```

完整管理接口与联调记录见 [docs/admin-integration.md](docs/admin-integration.md)。

知识库文档上传后会自动解析、分块并同步至共享 Qdrant 集合 `knowledge_documents`（可用 `QDRANT_KNOWLEDGE_COLLECTION` 修改）。各城市通过文档元数据 `city` 和稳定的 `knowledge_id` 隔离，无需为每个城市创建集合，名称只用于展示。上传时填写城市，旧文档可在管理页面“保存城市并重建”，也支持重建整个知识库；删除文档和知识库会同步删除对应向量。已有数据库升级脚本为 `backend/app/migrations/002_knowledge_vectors.sql`。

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
- `GET /orders/{order_id}`：读取当前用户的公共订单及航班、酒店或租车明细。
- `POST /orders/{order_id}/cancel-request`：创建取消审批。
- `POST /orders/{order_id}/update-request`：创建改期或改签审批。
- `POST /orders/{order_id}/retry-request`：保留兼容入口，当前缺少供应商能力，返回不支持重试。

## 当前数据库约定

运行时以 PostgreSQL 的 `travel` schema 为准，共 16 张业务表。统一初始化脚本为 `backend/app/migrations/init_postgresql.sql`；`admin/schema.sql` 不再创建旧版管理表。旧 SQLite 和历史迁移脚本仅供参考，不用于当前库初始化。

- 用户：`password` 保存密码哈希，`status` 为 1 启用、2 禁用，`roles` 为 1 管理员、2 普通用户。新注册账号显式启用；数据库默认禁用保持不变。工具内部用户标识由用户编号派生，不再依赖用户表的乘机人字段。
- 产品和订单金额：`products.price`、`orders.total_amount`、明细 `unit_price/total_amount` 均直接保存元。改价不覆盖已有订单的单价快照。
- 订单：仅支持 `flight/hotel/car`，状态 1 待审批、2 预订中、3 已确认、4 已取消、5 失败。同一次审批重复执行复用请求标识；重新购买使用新的请求标识。
- 本地航班订单确认不代表出票，真实票务状态以 `flight_orders.ticket_status` 为准；已出票订单需在实际出票渠道办理改签、退票。
- 配置和知识库：`config_resources`、`knowledge_doc`、`knowledge_chunks`；运行与审计日志统一为 `operation_log`，审计快照存入 `details`。
- 时间：统一使用 `created_time/updated_time/confirmed_time/cancelled_time/resolved_time`，服务起止时间保留 `service_start_at/service_end_at`。

当前数据库已移除供应商、行程产品、订单状态历史和供应商执行记录表，因此不创建这些旧表，也不生成供应商确认号。行程助手保留咨询入口，暂不支持行程预订。

## 回归验证

后端测试通过临时数据库隔离业务数据，结束后自动清理；执行账号需要创建数据库权限：

```powershell
.\.venv\Scripts\python.exe -m backend.app.scripts.run_tests
```

也可在命令后指定测试模块，例如 `backend.app.tests.test_order_flow`。不要直接在现有业务库运行会创建、修改数据的集成测试。

前端在 `frontend` 下执行 `npm run typecheck`、`npm test` 和 `npm run build`。
