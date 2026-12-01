# 项目面试速览

这份文档是给明天面试用的快速熟悉版。当前主链路以 `FastAPI + LangGraph + PostgreSQL + Qdrant + Next.js` 为主，老版只读模板和 `SQLite` 叙述都不要当成当前主实现。

## 一句话介绍

这是一个面向出行客服场景的多智能体系统：

- 主助手负责识别意图和路由
- 航班、酒店、租车、行程分别由子助手处理
- FAQ 和业务数据走向量检索
- 改签、取消、重试这类敏感操作会先进入审批

## 你先记住的核心文件

- `backend/app/api/main.py`：HTTP 入口，登录、会话、聊天、订单、飞书审批都在这里
- `backend/app/agents/graph.py`：LangGraph 编排核心
- `backend/app/services/chat_service.py`：Web 请求和图执行之间的桥
- `backend/app/services/order_service.py`：订单创建、修改、取消、重试
- `backend/app/db/user_data_manager.py`：会话、待审批动作、操作日志的 PostgreSQL 存储
- `backend/app/scripts/build_vector_index.py`：把 FAQ 和业务数据写入 Qdrant
- `frontend/app/page.tsx`：新版工作台前端

## 系统怎么跑

1. 前端登录，拿到 `auth_token`
2. 后端根据 Cookie 找到当前 `session_id`
3. 前端发 `/chat`
4. `process_user_message()` 调用 LangGraph
5. 先做用户信息注入和护栏检查
6. 主助手决定自己回答、调用工具，还是转给子助手
7. 敏感节点前触发 `interrupt_before`
8. Web 侧把动作存成 `pending_action`
9. 用户在前端或飞书里批准/拒绝
10. 最终结果写回聊天记录、操作日志和订单表

## 架构分工

### 1. Web 层

`backend/app/api/main.py` 提供这些接口：

- `POST /auth/register`
- `POST /auth/login`
- `POST /auth/logout`
- `GET /auth/me`
- `GET /session`
- `GET /sessions`
- `POST /sessions`
- `POST /sessions/{session_id}/activate`
- `POST /chat`
- `GET /pending-action`
- `POST /approve-action`
- `POST /reject-action`
- `GET /operation-log`
- `GET /orders`
- `GET /orders/{order_id}`
- `POST /orders/{order_id}/cancel-request`
- `POST /orders/{order_id}/update-request`
- `POST /orders/{order_id}/retry-request`
- `GET /feishu/config-status`
- `POST /feishu/events`
- `POST /feishu/approvals/{instance_code}/sync`

### 2. Agent 层

`backend/app/agents/graph.py` 里做了三件事：

- `fetch_user_info`：把当前用户的航班信息注入上下文
- `guardrail_check`：先拦截越狱和无关输入
- `primary_assistant` + 子助手：按业务域分流

其中敏感工具节点会在启用审批时中断，等用户确认后再继续。

### 3. 数据层

- PostgreSQL：真实业务数据、会话、审批、日志、订单
- Qdrant：FAQ 和业务索引的语义召回
- `MemorySaver`：LangGraph 的短期运行态记忆

## 订单和审批

这部分是面试很容易被问的。

- 订单不是前端自己拼出来的，而是后端 `order_service.py` 负责
- 航班、酒店、租车、行程订单都落 PostgreSQL
- 敏感操作先变成 `pending_action`
- 前端审批和飞书审批共用同一条待处理动作
- `claim_pending_action()` 保证不会重复批准

你可以直接这样说：

> 我们把“模型建议执行”和“真正落库执行”分开了。模型先给出动作，系统再通过审批层确认，最后才进入订单写入和供应商调用。

## 向量检索怎么分

- FAQ 文档走知识库检索
- 酒店、航班、租车、行程也会建立向量索引，方便自然语言召回候选项
- 用户订单、确认号、状态这种精确信息，还是直接查 PostgreSQL

一句话版：

> PostgreSQL 负责真数据和写操作，Qdrant 负责自然语言友好的召回。

## 前端长什么样

新版前端在 `frontend/app/page.tsx`，是一个工作台式界面：

- 左侧：会话、用户信息、订单、上下文、工具日志
- 右侧：对话窗口
- 弹层：订单详情、待审批动作

它不是单纯聊天页，而是一个能看上下文和执行轨迹的控制台。

## 飞书审批怎么接

- `/feishu/config-status` 用来检查当前配置是否齐全
- `/feishu/events` 接飞书回调
- `/feishu/approvals/{instance_code}/sync` 用来手动同步审批状态

实际使用时，飞书长连接事件和 Web 里的待审批动作会对齐到同一套数据。

## 面试时最稳的 6 句话

1. 这是一个面向出行客服场景的多智能体系统。
2. 主助手负责路由，子助手负责具体业务域。
3. PostgreSQL 存真实业务数据，Qdrant 做语义检索。
4. 敏感操作不会直接执行，会先进入审批。
5. Web 层只负责会话、状态和接口编排，核心逻辑在 Agent 层。
6. 新版前端是工作台，不是纯聊天页。

## 高频问答

**为什么不用一个大模型直接回答？**

因为不同任务的权限、数据源和执行风险不一样。拆成主助手加子助手后，路由更清晰，审批也更容易做。

**为什么同时用 PostgreSQL 和 Qdrant？**

一个负责正确性和事务，一个负责召回和搜索体验，职责不一样。

**为什么还要 `MemorySaver`？**

它用来保留当前图的短期状态，但不替代业务数据库里的会话和日志。

**审批失败怎么办？**

待审批动作会被标记为失败或拒绝，并写入操作日志，前端还能看到完整状态。

**订单为什么要单独做 `order_service.py`？**

因为订单是强业务逻辑：创建、幂等、确认、取消、重试、状态历史，不能散在工具里。

## 你今晚可以优先看的文件

- `README.md`
- `backend/app/api/main.py`
- `backend/app/agents/graph.py`
- `backend/app/services/chat_service.py`
- `backend/app/services/order_service.py`
- `backend/app/db/user_data_manager.py`
- `frontend/app/page.tsx`

