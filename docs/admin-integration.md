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
| 文档 | `GET/POST /admin/knowledge/{id}/documents`、`POST /admin/documents/{id}/retry`、`DELETE /admin/documents/{id}` |
| 检索 | `POST /admin/knowledge/{id}/search`，请求 `{ "query": "退款", "top_k": 5 }` |
| 用户 | `GET /admin/users`、`GET/PUT /admin/users/{id}`，详情包含关联订单 |
| 订单 | `GET /admin/orders`、`GET /admin/orders/{id}`、`POST /admin/orders/{id}/cancel-request`、`update-request`、`retry-request` |
| 工具 | `GET /admin/tools`、`GET/PUT /admin/tools/{id}`、`POST /admin/tools/{id}/test`、`GET /admin/tools/{id}/logs` |
| MCP | `GET/POST /admin/mcp`、`GET/PUT/DELETE /admin/mcp/{id}`、`POST /admin/mcp/{id}/test`、`discover`、`sync` |
| 智能体 | `GET /admin/agents`、`GET/PUT /admin/agents/{id}` |
| 系统配置 | `GET/POST /admin/settings`、`GET/PUT /admin/settings/{id}`、`POST /admin/settings/{id}/test` |
| 审计 | `GET /admin/audit`、`GET /admin/audit/{id}` |

列表返回 `{ items, pagination: { total, page, page_size } }`。分页参数为 `page`、`page_size`（最多 100）。知识库支持名称/状态；用户支持用户名/乘客 ID、状态、角色；订单支持订单号、用户、类型、状态和日期；工具支持来源/启用状态；智能体支持类别/启用状态；审计支持日期、操作者、类别、对象、结果。日期范围按北京时间解释，结束日期包含当天。

单个管理对象返回 `{ item }`。PUT 允许部分更新；绑定 ID 为数组。内置工具的参数结构只读，内置工具及智能体由代码注册；MCP 工具由同步发现注册。

文档上传采用原始二进制请求体，文件名通过 `?filename=policy.md` 传递，`Content-Type: application/octet-stream`，最大 20 MB。支持 md/txt/pdf/docx；解析错误会持久化并在页面显示，支持重试和删除。数据库保存原文件、文本块及索引状态。知识库采用 PostgreSQL 文本分块检索，中文关键词兼容匹配；评分不是向量相似度，原有 FAQ 向量检索保留。

## 权限与执行约束

- 复用登录 Cookie；未登录返回 401，普通用户返回 403。停用账号后已有 Cookie 同样失效。
- 管理角色为 `admin`，普通角色为 `user`；不能停用自身或移除自身管理员角色。注册接口不能指定角色。
- 模型、飞书、MCP 和集成凭据使用 Fernet 加密保存，响应不返回凭据原文；密钥字段留空保留原值。集成 JSON 中的敏感字段脱敏后重存也会保留原值。
- 可在 `.env.local` 设置稳定的 `ADMIN_ENCRYPTION_KEY`；未设置时从现有 `WEB_APP_SECRET_KEY` 派生。迁移配置时保留相同加密密钥。
- 订单管理按原用户身份创建审批，使用单独订单会话；不直接改订单状态。相同订单的重复待处理申请返回 409。订单写工具始终审批，管理测试不会执行这些工具。
- 智能体的模型、提示词、知识库和工具绑定在调用时从数据库装配。停用工具会阻止执行；聊天生成的待审批动作执行前重新检查智能体启用与绑定。
- MCP 支持 Streamable HTTP 和 HTTP+SSE，测试与发现只读取工具目录，同步会更新目录、停用已消失的工具。实际工具调用遵循审批策略。`isError` 工具结果按失败处理。
- 配置变更、管理订单操作、审批结果及工具错误记录到审计表，敏感字段脱敏。

环境中的模型与飞书配置仅在首次注册时导入；之后管理页面的数据库配置优先。模型和智能体变更在下一次调用生效。飞书独立长连接进程在启动时读取管理配置，修改应用凭据后需重启该监听进程。外部集成配置提供持久化管理，不自动创建未知第三方的业务适配器。

## 联调与验证

已通过浏览器验证：管理员权限、用户筛选与关联订单、全平台订单详情、知识库新建/上传/检索/删除、只读工具测试、模型配置保存与真实连接测试、智能体配置保存、审计列表与详情。390px 移动视口没有页面横向溢出。临时知识库、文档和测试账号已清理。

MCP 使用本地 HTTP 协议服务验证初始化、发现同步和运行时调用。订单管理使用隔离测试订单验证申请归属、重复申请拦截与非法日期校验；外部飞书创建调用在自动测试中替换，未向真实审批人发送测试申请。实际飞书审批送达和第三方 MCP 连接仍取决于配置的服务与权限。

验证命令：

最终结果：后端 71 项测试通过，前端 8 项测试通过，Next.js 生产构建通过。最终服务的权限、概览和八个模块查询接口均通过同源 HTTP 检查；普通账号登录成功且管理访问返回 403。数据库核对保留原有 10 个用户与 10 笔订单，临时测试账号和知识库均为 0。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend/app/tests
cd frontend
npm test
npm run build
```

截图：`docs/admin-overview-integration.png`、`docs/admin-knowledge-integration.png`、`docs/admin-mobile-integration.png`。
