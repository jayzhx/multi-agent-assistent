# 管理后台接口与联调说明

管理员入口：<http://localhost:3001/admin>。已为现有账号 `jayzhx` 授予 `admin` 角色，密码不变。

## 实现位置

- `backend/app/admin`：路由、校验、持久化、审计、文档索引、MCP、运行时配置和管理员授权命令。
- `frontend/features/admin`：沿用原有管理布局，接入真实列表、筛选、详情、表单和操作反馈。
- 现有认证、图执行、审批和飞书监听仅增加管理能力的接入点。

API 继续通过前端同源 `/api` 代理访问。下表路径为后端路径，浏览器请求需加 `/api` 前缀。

## 接口清单

| 模块 | 接口 |
| --- | --- |
| 权限与概览 | `GET /admin/me`、`GET /admin/overview` |
| 知识库 | `GET/POST /admin/knowledge`、`GET/PUT/DELETE /admin/knowledge/{id}` |
| 产品导入 | `POST /admin/products/import?filename=products.xlsx&dry_run=true`；二进制上传，默认只预校验，显式 `dry_run=false` 后整批入库；详见 [产品导入设计](product-import.md) |
| 文档 | `GET/POST /admin/knowledge/{id}/documents`、`GET /admin/documents/{id}`、`POST /admin/documents/{id}/retry`、`DELETE /admin/documents/{id}` |
| 检索 | `POST /admin/knowledge/{id}/search`，请求 `{ "query": "景点推荐", "top_k": 5, "city": "上海" }` |
| 重建 | `POST /admin/knowledge/{id}/rebuild`，重新解析该库全部原文件并重建向量，返回各文档状态及 `success` |
| 用户 | `GET /admin/users`、`GET/PUT /admin/users/{id}`，详情包含关联订单 |
| 订单 | `GET /admin/orders`、`GET /admin/orders/{id}`、`POST /admin/orders/{id}/cancel-request`、`update-request`、`retry-request` |
| 工具 | `GET /admin/tools`、`GET/PUT /admin/tools/{id}`、`POST /admin/tools/{id}/test`、`GET /admin/tools/{id}/logs` |
| MCP | `GET/POST /admin/mcp`、`GET/PUT/DELETE /admin/mcp/{id}`、`POST /admin/mcp/{id}/test`、`discover`、`sync` |
| 智能体 | `GET /admin/agents`、`GET/PUT /admin/agents/{id}` |
| 系统配置 | `GET/POST /admin/settings`、`GET/PUT /admin/settings/{id}`、`POST /admin/settings/{id}/test` |
| 审计 | `GET /admin/audit`、`GET /admin/audit/{id}` |

列表返回 `{ items, pagination: { total, page, page_size } }`。分页参数为 `page`、`page_size`（最多 100）。知识库支持名称/状态；用户支持用户名/乘客 ID、状态、角色；订单支持订单号、用户、类型、状态和日期；工具支持来源/启用状态；智能体支持类别/启用状态；审计支持日期、操作者、类别、对象、结果。日期范围按北京时间解释，结束日期包含当天。

单个管理对象返回 `{ item }`。PUT 允许部分更新；绑定 ID 为数组。内置工具的参数结构只读，内置工具及智能体由代码注册；MCP 工具由同步发现注册。

知识库详情包含 `document_count`、`indexed_count`、`failed_count`、`chunk_count` 统计。文档详情返回 `{ item, chunks, pagination }`，`chunks` 包含按 `chunk_index` 排序的正文，支持 `page`、`page_size` 分页，不返回原始文件二进制。检索问题会先去除首尾空白，纯空白问题返回 422。

知识库管理页通过弹窗新建及查看详情，详情内保留配置、文档和检索测试栏目；支持分块预览，上传、重建和删除后同步刷新文档数，保留列表筛选。旅游资料知识库供四个业务子助手共享，主助手改为查询独立的系统 FAQ；知识库及智能体页面均无需配置旅游知识库绑定。处理文件时禁用关闭和栏目切换，关闭或切换栏目时沿用未保存草稿确认。

文档上传采用原始二进制请求体，文件名和城市通过 `?filename=guide.md&city=上海` 传递，`Content-Type: application/octet-stream`，最大 20 MB。支持 md/txt/pdf/docx。PostgreSQL 保存原文件、城市、文本块及解析/向量索引状态；解析与向量化错误分别持久化，失败文档不会进入检索。`POST /admin/documents/{id}/retry?city=上海` 可补充或修正城市并重建单份文档；不传 `city` 保留原值，传空字符串清空。

上传文档使用一个共享 Qdrant collection，默认 `knowledge_documents`，可通过 `QDRANT_KNOWLEDGE_COLLECTION` 配置；原有 FAQ、航班、酒店、租车集合保持独立。向量 payload 包含稳定的 `knowledge_id`、`document_id`、`city`、`chunk_index` 和正文，名称从 PostgreSQL 读取展示，不作为集合名或隔离键。上传和重建会同步替换对应文档的向量，重建不清空共享集合；删除文档或知识库会先删除其向量，向量删除失败返回 503 并保留数据库记录以便重试。

检索返回 `index_type: "qdrant"`，评分为向量相似度。业务子助手检索范围为全部已启用知识库中索引成功的同城文档，不受历史 `agent_ids` / `knowledge_base_ids` 绑定限制；数据库兼容保留这些字段，无需迁移或重建已有旅游资料索引。优先从本次用户问题中匹配已录入资料的城市名，本次未提及城市时沿用最近一次提及城市的用户问题，提及多个城市时检索这些城市；无法确定城市时不进行跨城检索。返回前回查数据库，排除陈旧向量。管理端检索测试仍限定当前知识库，`city` 可选，留空时识别本次问题中的城市。城市名不会从文件名自动推断；未填写城市的文档不参与智能体的同城检索。城市名称请统一填写，例如均使用“上海”。

主助手默认绑定 `search_faq`、`fetch_user_orders`、`fetch_order_detail`、`fetch_pending_action`，四个业务委派工具由代码保留。系统 FAQ 数据源为 `docs/faq/travel_faq.md`，与上传的旅游资料索引分开维护。后台从智能体或工具两个入口都不能给主助手绑定旅游检索、产品搜索、写入或其他超出职责的工具；行程助手不能绑定当前不可用的行程产品查询和写入工具。四个通用只读工具不触发审批，管理端也不能将其审批策略改为需要批准。

`fetch_pending_action` 只读当前用户当前会话的待审批或处理中记录，并返回脱敏业务摘要。摘要补充信息使用无锁查询；产品停用、价格缺失或关联订单不可读取时，仍返回自己的审批编号和状态，并以 `details_available: false` 标明详情暂不可用。审批挂起期间聊天先分流到独立只读路径，不读取或恢复原业务检查点；仅 Web 或飞书明确的批准/拒绝操作进入原审批恢复流程。后端启动的一次性配置升级保留自定义提示词、模型和启停设置，后续仍尊重合法工具的主动解绑与停用。

行程助手采用明确的咨询白名单：`search_knowledge`、`fetch_user_orders`、`fetch_order_detail` 和 `CompleteOrEscalate`。主助手及行程助手异常发出写入工具调用时，先由只读工具节点返回职责错误，不创建待审批动作或飞书实例；保留旧敏感节点名称仅用于已有检查点兼容。一次性升级也会把四个通用查询工具的历史审批策略规范为 `never`。

已有数据库可执行 `backend/app/migrations/002_knowledge_vectors.sql` 添加城市字段；统一初始化脚本也包含该幂等升级。历史 PostgreSQL 文档需要通过单文档重试或整库重建补充向量。向量使用 `.env`/`.env.local` 中的 `EMBEDDING_*`、`QDRANT_*` 配置；可用 `KNOWLEDGE_EMBEDDING_MODEL` 单独指定上传知识库的文本向量模型，留空时复用 `EMBEDDING_MODEL`，无需修改原有 FAQ 和商品集合的模型。首次上传自动创建文档集合与元数据索引，无需手工为城市创建 collection。集合投入使用后请保持向量模型不变；更换模型时应使用新的 `QDRANT_KNOWLEDGE_COLLECTION` 并重建全部文档，避免混用向量空间。

## 权限与执行约束

- 复用登录 Cookie；未登录返回 401，普通用户返回 403。停用账号后已有 Cookie 同样失效。
- 管理角色为 `admin`，普通角色为 `user`；不能停用自身或移除自身管理员角色。注册接口不能指定角色。
- 模型、飞书、MCP 和集成凭据使用 Fernet 加密保存，响应不返回凭据原文；密钥字段留空保留原值。集成 JSON 中的敏感字段脱敏后重存也会保留原值。
- 可在 `.env.local` 设置稳定的 `ADMIN_ENCRYPTION_KEY`；未设置时从现有 `WEB_APP_SECRET_KEY` 派生。迁移配置时保留相同加密密钥。
- 订单管理按原用户身份创建审批，使用单独订单会话；不直接改订单状态。相同订单的重复待处理申请返回 409。订单写工具始终审批，管理测试不会执行这些工具。
- 智能体的模型、提示词和工具绑定在调用时从数据库装配；知识库按城市共享检索，各业务助手通过自身提示词使用相关资料。停用工具会阻止执行；聊天生成的待审批动作执行前重新检查智能体启用与工具绑定。
- MCP 支持 Streamable HTTP 和 HTTP+SSE，测试与发现只读取工具目录，同步会更新目录、停用已消失的工具。实际工具调用遵循审批策略。`isError` 工具结果按失败处理。
- 配置变更、管理订单操作、审批结果及工具错误记录到审计表，敏感字段脱敏。

环境中的模型与飞书配置仅在首次注册时导入；之后管理页面的数据库配置优先。模型和智能体变更在下一次调用生效。飞书独立长连接进程在启动时读取管理配置，修改应用凭据后需重启该监听进程。外部集成配置提供持久化管理，不自动创建未知第三方的业务适配器。

## 联调与验证

已通过浏览器验证：管理员权限、用户筛选与关联订单、全平台订单详情、知识库新建/上传/检索/删除、只读工具测试、模型配置保存与真实连接测试、智能体配置保存、审计列表与详情。390px 移动视口没有页面横向溢出。临时知识库、文档和测试账号已清理。

MCP 使用本地 HTTP 协议服务验证初始化、发现同步和运行时调用。订单管理使用隔离测试订单验证申请归属、重复申请拦截与非法日期校验；外部飞书创建调用在自动测试中替换，未向真实审批人发送测试申请。实际飞书审批送达和第三方 MCP 连接仍取决于配置的服务与权限。

验证命令：

此前联调结果：后端 71 项测试通过，前端 8 项测试通过，Next.js 生产构建通过。最终服务的权限、概览和八个模块查询接口均通过同源 HTTP 检查；普通账号登录成功且管理访问返回 403。数据库核对保留原有 10 个用户与 10 笔订单，临时测试账号和知识库均为 0。

```powershell
.\.venv\Scripts\python.exe -m backend.app.scripts.run_tests
cd frontend
npm run typecheck
npm test
npm run build
```

截图：`docs/admin-overview-integration.png`、`docs/admin-knowledge-integration.png`、`docs/admin-mobile-integration.png`。
