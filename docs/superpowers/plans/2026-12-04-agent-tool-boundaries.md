# Agent 职责边界实施计划

> 执行方式：在当前会话按 executing-plans 流程逐项实施，保留工作区已有修改。

**Goal:** 主助手提供 FAQ、订单和当前会话待审批只读查询，四个业务子助手处理领域业务并按需检索旅游资料。

**Architecture:** 保留现有 FastAPI 与 LangGraph 主业务图。主助手默认绑定四个只读工具和四个委派工具；待审批期间使用独立、无检查点写入的主助手只读调用，不恢复原业务图。后台配置、模型绑定和工具执行共同遵守相同角色限制。

**Tech Stack:** Python、FastAPI、LangChain、LangGraph、PostgreSQL、Qdrant、Next.js。

**Spec:** 本会话中用户确认的目标架构及“就按这套系统架构进行实现”的实施授权。

## 约束

- 注释使用中文，变量名使用英文，尽量按最小化去修改。
- 主助手只读工具为 search_faq、fetch_user_orders、fetch_order_detail、fetch_pending_action。
- 主助手委派工具为 ToFlightBookingAssistant、ToHotelBookingAssistant、ToBookCarRental、ToBookExcursion。
- search_knowledge 只允许四个业务子助手调用；查询待审批不能批准、拒绝或执行业务。
- 待审批查询限定服务端身份指定的当前用户、当前会话，不接受模型提供的用户或会话编号。
- 子助手保留已有订单读取能力；行程助手只咨询，不暴露不可用的行程产品写入工具。
- 保留管理员自定义提示词、模型、启停设置和后续主动解绑；一次性升级旧默认绑定。
- 测试只在自动创建和清理的隔离数据库中运行，不修改现有业务库或在线向量集合。

## Task 1：主助手工具与后台角色边界

**Files:** 新增 core/agent_policy.py、agents/tools/approvals.py、tests/test_primary_architecture.py；修改主助手、工具导出、admin/catalog.py、admin/runtime.py、admin/routes.py。

**Interfaces:** fetch_pending_action(*, config) 返回当前会话待审批或处理中操作的公开摘要；assistant_runnable(..., read_only=False) 控制本次模型可见工具；tool_node(..., read_only=False) 在执行前检查角色和只读白名单。

- [x] 添加默认工具、后台越界绑定、运行时越界调用、当前会话审批隔离测试。
- [x] 运行 `.venv/Scripts/python.exe -m backend.app.scripts.run_tests backend.app.tests.test_primary_architecture`，确认新增行为尚未实现。
- [x] 用共享角色规则约束模型绑定和执行；注册只读审批工具；一次性迁移旧主助手配置并维护双向绑定。
- [x] 重跑同一测试模块，确认工具和权限行为正确。

## Task 2：待审批期间的只读查询

**Files:** 新增 services/readonly_chat.py、tests/test_pending_queries.py；修改 services/chat_service.py、tests/test_graph_approval.py。

**Interfaces:** process_readonly_query(session_data, user_message, emit=None) 使用四个只读工具回答问题，返回文本，不调用业务图 invoke/update_state，不改变待审批记录。

- [x] 测试挂起酒店操作时查询审批摘要、订单和 FAQ 后，检查点、原动作和订单均不变化。
- [x] 测试模型尝试委派、写入、批准或重复工具调用时被拒绝或受到轮数限制。
- [x] 在当前会话锁内选择只读路径；查询使用独立消息上下文和有限工具循环，沿用输入护栏。
- [x] 测试原 Web 与飞书批准、拒绝、重启恢复和重复审批仍只处理对应的原业务。

## Task 3：入口、子助手与已有测试适配

**Files:** 修改 agents/graph.py、guardrails/guardrail_agents.py、航班/酒店/租车/行程助手及相关检索测试。

- [x] 测试主图入口不再无条件读取航班数据，旅游检索仍由子助手读取结果后按需继续，保持四次上限。
- [x] 保留兼容节点名称，入口仅初始化上下文；航班信息通过航班助手的只读工具按需读取。
- [x] 允许系统使用、FAQ、订单和审批咨询通过相关性检查；同步各子助手的查询委派说明。
- [x] 将旧“主助手检索旅游资料”的测试迁移到酒店等业务助手，保留城市隔离、停用、检索预算测试。

## Task 4：回归与文档

**Files:** 更新 README.md、docs/admin-integration.md、docs/faq/travel_faq.md 中与本次架构相关的说明。

- [x] 运行完整隔离后端测试：`.venv/Scripts/python.exe -m backend.app.scripts.run_tests`。
- [x] 检查 FAQ 文档仍可解析，确认数据源只选择 travel_faq.md。
- [x] 执行 `git diff --check` 并审阅本次变更，核对原有改动未被覆盖。
- [x] 记录通过的验证和需要重启、同步索引的部署事项，不宣称在线服务已重启或在线索引已更新。

## 独立审查后的补强

- 行程助手改为明确的咨询工具白名单，禁止通过其他业务写入或 MCP 工具绕过限制。
- 主助手与行程助手的异常写入在生成审批前拒绝，旧敏感节点仅保留检查点兼容。
- 当前会话存在待审批时，在读取原业务检查点前分流，损坏的检查点不阻断只读查询。
- 审批摘要使用非锁定产品查询；详情不可用时保留当前用户自己的审批编号与状态。
- 一次性规范四个查询工具的历史审批策略，保证管理页面与运行时一致。
- 补充七个回归场景覆盖上述问题，逐项验证修改前失败，再定向回归受影响的九个测试模块。


## 验证结果

- 完整后端隔离回归：214 项通过。
- 独立审查补强后，对九个受影响模块定向回归：108 项通过，包含新增边界场景。
- 前端测试：26 项通过；TypeScript 类型检查通过。
- travel_faq.md：56 组问答解析通过，FAQ 数据源只选择该文件。
- 最终变更空白检查通过。
- 定向回归曾在测试加载期间遇到数据库连接中断；只读连接检查恢复后重跑该轮定向验证并通过。
- 未主动重启在线服务或同步线上 FAQ 向量索引；部署时重启后端使旧配置一次性升级，并同步 FAQ 索引。
