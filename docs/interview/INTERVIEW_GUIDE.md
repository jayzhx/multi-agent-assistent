# 多智能体客服系统面试梳理

## 1. 项目一句话介绍

这是一个基于 `FastAPI + LangGraph + LangChain + Qdrant + SQLite + Next.js` 的多智能体客服系统，核心场景是国内出行服务。

它能做三件主要的事：

1. 处理用户自然语言咨询
2. 在 FAQ 知识库和业务数据库之间做混合检索
3. 将复杂任务路由给专门的子助手，并在敏感写操作前做审批控制

可以把它理解成一个“面向出行场景的多智能体 Agent 工作流系统”，而不是单纯的聊天机器人。

---

## 2. 技术架构总览

### 2.1 技术栈

- 后端 Web：`FastAPI`
- 智能体编排：`LangGraph`
- 大模型调用：`LangChain + ChatOpenAI`
- 向量检索：`Qdrant`
- 结构化业务数据：`SQLite`
- 前端：
  - 旧版：`Jinja2 + chat.html`
  - 新版：`Next.js`
- FAQ 文档解析：`markdown / pdf / docx`
- 定时更新：`APScheduler`

### 2.2 整体分层

整个系统可以分成 5 层：

1. 前端展示层
   - `backend/app/api/app/templates/chat.html`
   - `frontend/`

2. Web 接口层
   - `backend/app/api/main.py`

3. 智能体编排层
   - `backend/app/agents/graph.py`
   - `backend/app/services/chat_service.py`
   - `backend/app/app/services/assistants/`

4. 数据访问与工具层
   - `backend/app/app/services/tools/`
   - `backend/app/app/services/utils.py`

5. 数据与索引层
   - 结构化数据：`SQLite`
   - 语义检索：`Qdrant`
   - FAQ 文档：`docs/faq/`
   - 向量化程序：`backend/app/rag/`
   - FAQ 更新扩展：`backend/app/rag/`

---

## 3. 目录职责梳理

---

## 4. 根目录文件作用

### `pyproject.toml`

项目依赖总入口，定义了：

- `langgraph`
- `langchain-openai`
- `fastapi`
- `uvicorn`
- `qdrant-client`
- `aiohttp`
- `pypdf2`
- `python-docx`
- `gohumanloop`

面试可讲：

> 这个项目后端是 Python 单体服务，AI 编排、向量化、FAQ 扩展和 Web 服务都统一放在同一个仓库中，通过 Poetry 管理依赖。

### `.env`

运行时配置：

- 大模型地址和模型名
- embedding 服务配置
- Qdrant 地址
- SQLite 路径
- 是否开启审批

### `backend/app/scripts/setup_database.py`

用于初始化业务数据库，生成 `travel2.sqlite`，并写入示例数据。当前已被改成深圳场景数据。

主要职责：

- 建库
- 写航班、酒店、租车、行程推荐数据
- 做基础校验

面试可讲：

> 这个脚本相当于业务数据种子脚本，便于本地快速恢复一套可运行的演示环境。

### `backend/app/migrations/init_database.sql`

定义 SQLite 表结构，包括：

- `flights`
- `tickets`
- `ticket_flights`
- `boarding_passes`
- `hotels`
- `car_rentals`
- `trip_recommendations`

### `README.md`

项目启动说明，给出正确的运行顺序：

1. 先向量化
2. 再启动 Web

---

## 5. `backend/app/` 模块

这个目录是系统核心，负责“智能体 + 编排 + 工具 + CLI”。

### 5.1 `backend/app/app/main.py`

这是 CLI 入口，不是 Web 入口。

主要职责：

1. 下载和准备数据库
2. 输出 LangGraph 图结构
3. 创建 `thread_id`
4. 在命令行里循环读取用户输入
5. 调用 `multi_agentic_graph.stream()`
6. 遇到中断时执行审批交互

你可以这样讲：

> 这个文件是最早期的交互入口，用于本地命令行调试整个多智能体链路。真正线上 HTTP 入口是 `backend/app/api/main.py`。

### 5.2 `backend/app/core/`

#### `settings.py`

统一读取环境变量，包括：

- `OPENAI_API_KEY`
- `OPENAI_BASE_URL`
- `OPENAI_MODEL`
- `GUARDRAIL_MODEL`
- `ENABLE_APPROVALS`
- `EMBEDDING_*`
- `QDRANT_*`
- `SQLITE_DB_PATH`

#### `logger.py`

统一日志输出配置。

#### `state.py`

定义 LangGraph 的状态结构：

- `messages`
- `user_info`
- `dialog_state`

这是图工作流中的“共享状态容器”。

#### `humanloop_manager.py`

审批开关与审批适配器管理。

核心点：

- `ENABLE_APPROVALS=true` 时启用真实审批适配器
- `ENABLE_APPROVALS=false` 时返回 `NoOpHumanloopAdapter`
- `APPROVAL_DISABLED_MESSAGE` 用于只读模式兜底

面试时可以重点讲：

> 这里做了能力开关设计。审批接口始终存在，但是否真正走审批链路由配置决定，这样便于同一套前后端支持“只读模式”和“审批模式”。

### 5.3 `backend/app/agents/graph.py`

这是整个系统的核心编排文件，是面试必讲模块。

它做了几件关键事：

1. 定义 LangGraph 的 `StateGraph`
2. 增加用户信息读取节点
3. 增加安全护栏节点
4. 定义主助手
5. 定义多个子助手
6. 定义工具路由逻辑
7. 对敏感工具节点配置 `interrupt_before`
8. 用 `MemorySaver` 作为图状态记忆

当前图中主要有这些角色：

- `primary_assistant`
- `flight_booking_assistant`
- `car_rental_assistant`
- `hotel_booking_assistant`
- `excursion_assistant`

这部分可以这样讲：

> 系统不是一个大 Prompt 直接回答，而是被拆成多个专职助手，通过 LangGraph 的节点和条件边进行任务转派与回流。

### 5.4 `backend/app/services/chat_service.py`

这个文件把图编排包装成“Web 可复用的服务层”。

主要职责：

1. 接收 Web 层传入的 `session_data`
2. 调用图工作流处理用户输入
3. 收集 AI 回复
4. 跟踪工具调用
5. 写操作日志
6. 检查是否发生审批中断
7. 在 Web 场景下保存 `pending_action`
8. 处理审批通过 / 拒绝后的工具执行

它是 Web 层和 LangGraph 层之间的桥梁。

面试可以这么概括：

> `chat_service.py` 解决了一个很实际的问题：LangGraph 更偏“流程编排”，而 Web 服务需要更稳定的接口语义、日志和异常恢复，这个文件就是做中间适配。

### 5.5 `backend/app/app/services/assistants/`

这里定义各个助手。

#### `assistant_base.py`

所有助手共享的基础能力。

职责：

- 初始化统一的 LLM
- 封装 `Assistant` 类
- 保证模型如果没有有效输出时能继续重试
- 定义 `CompleteOrEscalate` 工具

重点：

- `extra_body={"enable_thinking": False}` 是兼容当前网关工具调用限制

#### `primary_assistant.py`

主助手，负责：

- 识别用户问题类型
- 判断是自己回答还是委派
- 绑定：
  - `search_flights`
  - `lookup_policy`
  - 多个委派工具 `ToFlightBookingAssistant` 等

你面试时可以说：

> 主助手本身不是做所有事情，而是充当 Router + Coordinator，真正的复杂领域任务会委派给专门助手。

#### `flight_booking_assistant.py`

处理航班改签/取消。

工具分两类：

- 安全工具：查询类
- 敏感工具：改签/取消

#### `hotel_booking_assistant.py`

处理酒店的预订、修改、取消。

#### `car_rental_assistant.py`

处理租车查询与写操作。

#### `excursion_assistant.py`

处理本地游和出行推荐。

#### 其他 assistant

- `woocommerce_assistant.py`
- `blog_search_assistant.py`
- `form_submission_assistant.py`

这些是扩展方向，说明系统设计时已经预留了更多业务域。

### 5.6 `backend/app/app/services/tools/`

这里是工具层，也是面试高频点。

#### `lookup.py`

FAQ 检索工具：

- `search_faq`
- `lookup_policy`

特点：

- 基于 Qdrant 做向量检索
- 叠加轻量关键词得分，提高命中精度

这个点很值得讲：

> 不是单纯依赖向量相似度，而是做了语义检索 + 关键词重排的混合排序。

#### `flights.py`

非常关键，因为它体现了“数据库直查 + 向量检索 + 写操作审批”三种能力并存。

它包含：

- `fetch_user_flight_information()`：直接查 SQLite，查用户真实订单
- `search_flights()`：查 Qdrant 的 `flights_collection`
- `update_ticket_to_new_flight()`：敏感写操作
- `cancel_ticket()`：敏感写操作

这里可以回答一个常见问题：

> 为什么既有 SQLite，又有 Qdrant？

答案是：

- SQLite 存真数据，负责精确查询和写操作
- Qdrant 存语义索引，负责自然语言搜索候选项

#### `hotels.py / cars.py / excursions.py`

结构类似：

- 搜索走 Qdrant
- 预订、修改、取消走 SQLite

### 5.7 `backend/app/app/services/utils.py`

这是工具和图编排的公共辅助层。

几个关键函数：

- `create_entry_node()`：把主助手的委派上下文注入子助手
- `create_tool_node_with_fallback()`：给工具节点加异常回退
- `flight_info_to_string()`：把结构化航班数据转成模型可读上下文
- `get_qdrant_client()`：统一创建 Qdrant 连接

面试可讲：

> 这类文件的价值在于把 LangGraph 的胶水逻辑抽出来，避免图文件过于臃肿。

### 5.8 `backend/app/app/services/guardrails/guardrail_agents.py`

安全护栏层。

当前做了两类护栏：

1. Jailbreak 检测
2. 业务相关性检测

特点：

- 使用结构化输出
- 复用当前模型
- `temperature=0`
- thinking 关闭，保证兼容和稳定

---

## 6. `backend/app/api/` 模块

这个目录是旧版前端和 Web API 层，负责把智能体系统变成浏览器可访问的服务。

### 6.1 `backend/app/api/main.py`

这是后端 HTTP 入口，面试要和 CLI 入口区分开。

主要职责：

1. 初始化 FastAPI
2. 配置 CORS
3. 管理 session cookie
4. 提供聊天接口 `/chat`
5. 提供审批接口：
   - `/pending-action`
   - `/approve-action`
   - `/reject-action`
6. 提供日志接口 `/operation-log`
7. 提供会话初始化接口 `/session`
8. 兼容旧版 Jinja 页面 `/`

这部分可以这样讲：

> 后端暴露的是一个会话化接口层，前端不直接操心 LangGraph 和工具细节，只通过 REST 接口消费结果和状态。

### 6.2 `backend/app/db/user_data_manager.py`

它不是业务数据库，而是“会话文件存储层”。

主要保存：

- `chat_history`
- `pending_action`
- `user_decision`
- `operation_log`

存储方式是：

- 每个 `session_id` 一个 JSON 文件

这就解释了：

- 为什么刷新页面还能看到历史
- 为什么操作日志是单独保存的

### 6.3 `backend/app/api/app/templates/chat.html`

旧版前端页面，单文件 HTML + JS。

特点：

- 直接调用 `/chat`
- 轮询 `/pending-action`
- 轮询 `/operation-log`

你可以说：

> 这是项目早期的快速验证前端，优点是轻量、上线快；后面我又在 `frontend` 里做了工作台式重构。

---

## 7. `frontend/` 模块

这是新版前端，使用 Next.js 实现。

### `frontend/app/page.tsx`

核心页面。

主要功能：

- 左侧工作目录
  - 会话概览
  - 当前上下文
  - 会话历史记录
  - 调用工具
- 右侧对话列表
- 审批弹窗
- 直接调用 FastAPI 提供的 `/session`、`/chat` 等接口

### `frontend/app/globals.css`

实现工作台式双栏视觉风格。

面试可讲：

> 我把原来单页 `chat.html` 重构为更像 AI Agent 控制台的双栏布局，让用户能同时看到对话、上下文和工具执行情况。

---

## 8. `backend/app/rag/` 模块

这个目录负责把 FAQ 和业务数据库数据写入 Qdrant。

### 8.1 `backend/app/scripts/build_vector_index.py`

向量化入口。

负责初始化以下集合：

- `faq_collection`
- `flights_collection`
- `hotels_collection`
- `car_rentals_collection`
- `excursions_collection`

### 8.2 `backend/app/rag/vectordb/vectordb.py`

这是向量化系统核心，面试里可以重点讲。

它的职责包括：

1. 连接 Qdrant
2. 按配置决定是否重建 collection
3. 自动探测 embedding 维度
4. 将业务数据或 FAQ 文档格式化成文本
5. 切块
6. 调 embedding API
7. upsert 到 Qdrant
8. 提供搜索接口

这里面体现了几个难点：

#### 难点 1：FAQ 与业务表的统一索引

FAQ 是文档，业务表是结构化记录，两者原始形态不同，但这里统一抽象成“文本块 + embedding + metadata”。

#### 难点 2：混合数据源

- FAQ 来自本地文档或远程默认 FAQ
- 业务数据来自 SQLite

#### 难点 3：长度控制与切块

为了适配 embedding API，对内容做了：

- 文档切块
- 长度截断
- 超长兜底修正

#### 难点 4：索引重建策略

通过 `RECREATE_COLLECTIONS` 控制是重建还是保留旧索引。

### 8.3 `backend/app/rag/app/embeddings/`

#### `embedding_generator.py`

封装 embedding 请求。

#### `local_embedding_generator.py`

支持本地 embedding 模型，便于以后切换成本地方案。

### 8.4 `backend/app/rag/app/core/`

- `settings.py`
- `logger.py`

负责向量化模块独立配置。

---

## 9. `backend/app/rag/` 模块

这是 FAQ 扩展能力层。

### `data_source.py`

管理 FAQ 数据源：

- 读取 `backend/app/rag/faq_config.yaml`
- 扫描目录下匹配文件

### `document_parser.py`

负责解析 FAQ 文件：

- `.md`
- `.pdf`
- `.docx`

### `update_service.py`

定时更新 FAQ 索引。

主要逻辑：

1. 读取数据源
2. 判断文件是否更新
3. 解析文档
4. 切块
5. 更新向量索引

这里可以顺手讲一个现实问题：

> 这个模块代表系统具备“知识库持续更新”的雏形，但目前更新状态记录主要在内存里，若继续工程化，需要改成持久化元数据管理。

---

## 10. `docs/faq/`

这是 FAQ 文档原始数据目录。

当前核心知识库文件是：

- `docs/faq/shenzhen_faq.md`

它配合 `backend/app/rag/faq_config.yaml` 被 `backend/app/rag` 和 `backend/app/rag` 读取，最终写入 `faq_collection`。

---

## 11. 主体业务流程

这是明天面试最应该背熟的一部分。

### 11.1 用户发起一次 Web 对话时

1. 用户在前端输入消息
2. 前端调用 `/chat`
3. `backend/app/api/main.py` 接收请求
4. 通过 `session_id` 获取当前会话数据
5. 调用 `process_user_message()`
6. `chat_service.py` 将请求转成 LangGraph 配置
7. `multi_agentic_graph.stream()` 开始执行图工作流
8. 图先执行：
   - `fetch_user_info`
   - `guardrail_check`
9. 再进入 `primary_assistant`
10. 主助手决定：
   - 自己回答
   - 查询工具
   - 委派给子助手
11. 若触发敏感工具：
   - 在审批开启时会中断
   - Web 层保存 `pending_action`
12. 最终返回 AI 回复
13. 写入：
   - `chat_history`
   - `operation_log`

### 11.2 搜索类问题的数据流

例如“推荐深圳南山区酒店”：

1. 主助手识别酒店类问题
2. 委派到 `hotel_booking_assistant`
3. 子助手调用 `search_hotels`
4. `search_hotels` 调 Qdrant 的 `hotels_collection`
5. 拿到候选酒店后由模型组织自然语言回复

### 11.3 精确订单查询的数据流

例如“帮我查我的航班”：

1. 图一开始就调用 `fetch_user_flight_information()`
2. 直接查 SQLite
3. 把结果转换成字符串注入主助手 prompt
4. 主助手基于真实订单信息回答

### 11.4 敏感操作的数据流

例如“取消我的机票”：

1. 主助手委派给航班子助手
2. 子助手准备调用 `cancel_ticket`
3. 图在敏感节点前 `interrupt`
4. Web 层检测到 `snapshot.next`
5. 保存待审批动作
6. 前端弹出审批框
7. 用户批准后再调用 `/approve-action`
8. `process_user_decision()` 真正执行工具

---

## 12. 为什么同时用了 SQLite 和 Qdrant

这是高频问题，建议直接背。

### SQLite 的职责

- 存储真实业务数据
- 做精确查询
- 做写操作

比如：

- 查某个用户已有航班
- 改签
- 取消
- 预订

### Qdrant 的职责

- 做自然语言语义检索
- 给大模型提供候选项

比如：

- 推荐酒店
- 搜索航班候选
- 搜索租车
- 搜索 FAQ

### 一句话总结

> SQLite 负责真数据和事务语义，Qdrant 负责自然语言友好的搜索体验。

---

## 13. 这个系统的技术亮点

### 亮点 1：多助手编排，而不是单大模型问答

主助手只做分发和协调，不把所有业务逻辑塞进一个 Prompt。

### 亮点 2：混合检索架构

- FAQ 文档走知识库向量检索
- 业务表也做向量索引
- 同时保留数据库直查能力

### 亮点 3：审批能力开关设计

通过 `ENABLE_APPROVALS` 可以让系统在：

- 审批模式
- 只读演示模式

之间切换。

### 亮点 4：Web 层和 Agent 层解耦

`chat_service.py` 是很好的中间层，把复杂的图编排、日志、审批逻辑从 HTTP 接口中剥离出来。

### 亮点 5：前端从快速验证页升级到工作台式界面

说明这个系统已经从 PoC 往产品化体验推进。

---

## 14. 这个系统的技术难点

### 难点 1：工具调用确认链路

LangGraph / LangChain 工具调用如果没有返回对应的 `ToolMessage`，容易报：

- `tool_calls must be followed by tool messages`

系统里在 `chat_service.py` 做了补发确认消息和错误恢复。

### 难点 2：模型网关兼容性

当前模型不是直连 OpenAI，而是兼容网关，因此：

- 使用 `extra_body={"enable_thinking": False}`
- 避免工具调用和结构化输出不稳定

### 难点 3：向量索引和数据库一致性

数据库更新后，如果 collection 不重建，旧向量可能残留。

例如之前纽约酒店残留问题，本质就是：

- SQLite 更新了
- `hotels_collection` 没清旧数据

### 难点 4：FAQ 数据源和业务数据源异构

FAQ 是文档，酒店/航班是表记录，统一索引和统一检索接口是个设计点。

### 难点 5：会话历史与图状态记忆的区别

系统既有：

- 前端可见的 `chat_history`
- 也有 LangGraph 的 `MemorySaver`

这两者语义不同，很容易混淆。

---

## 15. 系统当前的不足

这部分面试时说出来反而加分。

### 15.1 记忆仍然偏短期

- `chat_history` 落 JSON 文件
- `MemorySaver` 主要是进程内记忆

真正的长期记忆体系还没有完全产品化。

### 15.2 向量索引一致性仍需更强约束

当前 upsert 点 ID 使用 UUID，容易在未重建 collection 时残留旧数据。

### 15.3 FAQ 更新服务偏雏形

`backend/app/rag/update_service.py` 中部分状态仍在内存里，不适合复杂生产环境。

### 15.4 审批执行器是简化版

`process_user_decision()` 对工具执行做了硬编码分支，后续可抽象成更统一的执行层。

### 15.5 测试体系不完整

当前更偏演示和快速迭代，自动化测试仍有补强空间。

---

## 16. 明天面试时的推荐讲法

可以按这个顺序讲：

### 第一段：项目定位

> 这是一个面向国内出行服务场景的多智能体客服系统，底层使用 LangGraph 做智能体编排，FastAPI 做 Web 接口，Qdrant 做语义检索，SQLite 存业务真数据。

### 第二段：系统不是单 Agent，而是多助手协同

> 主助手只做意图识别、路由和协调，具体的航班改签、酒店预订、租车和行程推荐分别交给不同子助手处理。

### 第三段：检索设计

> 系统同时用了结构化数据库和向量数据库。数据库负责精确查询和写操作，向量库负责自然语言搜索候选项，这是一个典型的混合检索架构。

### 第四段：审批机制

> 对敏感写操作，图会在工具执行前中断，前端收到待审批动作后再由用户批准或拒绝，这样可以避免模型直接执行高风险写操作。

### 第五段：工程化点

> 我们还拆了 FAQ 更新链路、向量化入口、会话文件存储和新版 Next.js 工作台前端，逐步从 PoC 往产品形态演进。

---

## 17. 高频面试问题与回答

### Q1：为什么不用一个大模型直接回答？

答：

因为系统里有多个业务域，而且不同任务的工具权限不同。把所有逻辑塞进一个 Agent 容易 Prompt 失控，也不利于审批和权限边界。多助手编排更清晰，也更利于后续扩展。

### Q2：为什么要同时用 SQLite 和 Qdrant？

答：

SQLite 用于真实业务数据和写操作；Qdrant 用于自然语言语义搜索。前者保证正确性，后者提升检索体验。

### Q3：为什么还要 FAQ 知识库？

答：

因为很多问题是政策类、规则类，不是订单类问题。FAQ 更适合做知识库检索，再由模型组织答案。

### Q4：为什么审批接口存在，但还要 `ENABLE_APPROVALS` 开关？

答：

接口存在是为了统一前后端协议；开关决定的是审批能力是否启用。这样同一套代码可同时支持“只读模式”和“审批模式”。

### Q5：为什么有些查询直接查数据库，有些要查向量库？

答：

用户自己的订单信息需要精确查数据库；而“推荐酒店”“找附近景点”这类自然语言搜索更适合先走向量召回。

### Q6：系统的主要风险点是什么？

答：

主要是：

- 工具调用确认链路复杂
- 向量索引与数据库的一致性
- 模型网关兼容性
- 审批执行逻辑当前偏硬编码

---

## 18. 你今晚最该背的 5 句话

1. 这是一个 `FastAPI + LangGraph + Qdrant + SQLite` 的多智能体客服系统。
2. 主助手负责路由，子助手负责领域执行，敏感操作通过图中断走审批。
3. SQLite 存真数据，Qdrant 做语义索引，两者不是替代关系，而是分工协作。
4. FAQ 是知识库检索，航班/酒店/租车/行程是业务数据检索。
5. 新版前端使用 Next.js 做成了工作台式界面，左侧展示上下文与工具，右侧展示对话。

---

## 19. 建议你的临场表达方式

不要上来就讲文件名，先讲：

1. 业务目标
2. 架构分层
3. 主链路
4. 关键难点
5. 你做过的改动

然后如果面试官继续追问，再落到目录和具体文件。

这样会显得你不是“背代码”，而是真的理解了系统设计。
