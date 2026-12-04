# 后端优化实施计划

**Goal:** 完成审批恢复图、PostgreSQL 检查点、多轮 RAG 三项优化。
**Architecture:** 保留原图、敏感节点和业务接口，在节点与服务边界局部修改。通过同步连接池及异步线程桥接复用官方 PostgreSQL saver，兼容原同步调用和 SSE。
**Tech Stack:** Python 3.12、LangGraph 0.2、checkpoint-postgres 2.x、psycopg 3、unittest。
**Spec:** `docs/superpowers/specs/2026-12-04-backend-optimization-design.md`，用户已确认实施。

## 约束

中文注释、英文变量名、最小化修改；保留工作区已有改动。当前会话内顺序实施，并完成独立只读代码审查；不创建额外工作树，不提交其他人的改动。开发分支 `codex/backend-optimization`。

## 任务一：持久化检查点

- [x] 新增 `backend/app/tests/test_graph_persistence.py`，使用真实隔离数据库测试图关闭重建后保留消息与敏感中断、不同 thread 隔离以及异步调用；先运行确认失败。
- [x] 新增 `backend/app/db/checkpoints.py`：`PostgresCheckpointer` 延迟建立同步连接池，委托官方 saver，异步接口通过 `asyncio.to_thread` 执行，`close_checkpointers()` 释放池。
- [x] 修改 graph.py 使用新 saver，初始化脚本调用官方 setup，结构验证纳入四张 checkpoint 表；测试运行器清理池后删除临时库。
- [x] 声明并锁定兼容依赖，运行持久化测试。

## 任务二：审批恢复

- [x] 新增 `backend/app/tests/test_graph_approval.py`：用真实小图和可控助手验证暂停零执行、批准一次执行且模型收到真实结果、拒绝无执行、重复批准、新敏感调用、失败和审批期间聊天；先运行确认失败。
- [x] 在 `services/chat_service.py` 删除占位和伪成功补齐逻辑，新增保存中断和恢复函数；原无图审批执行逻辑保留为独立兼容函数。
- [x] 按图检查点与完整 tool_calls 校验审批；拒绝使用 `update_state(..., as_node=node)` 跳过工具节点，批准恢复 `None` 输入。执行结果完成后先结算审批，再继续模型，模型失败保留工具结果。
- [x] 在数据库服务边界增加 PostgreSQL 会话锁，工具节点按调用 ID 生成独立稳定请求标识；过期飞书实例不得批准新动作。
- [x] 运行审批、现有订单、飞书、SSE 和管理员权限测试。

## 任务三：模型驱动检索

- [x] 新增 `backend/app/tests/test_agentic_retrieval.py`，验证两次不同查询、继承城市、未确定城市、最多四次检索、工具停用；先运行确认失败。
- [x] 在 lookup.py 新增 `search_knowledge(query, city, top_k, config)`，复用 search_chunks。通过工具节点注入当前消息并累计 `knowledge_search_count`，新用户回合清零。
- [x] 移除 runtime.py 自动检索，新增系统提示引导模型自主检索与资料指令隔离；各助手默认绑定新工具，catalog 幂等补充旧配置绑定并保留后续解绑。
- [x] 将原自动检索测试迁移为真实检索工具结果验证，保留城市与知识库启用隔离断言。
- [x] 运行检索、管理、SSE 测试。

## 任务四：完整验证与交付

- [x] 运行 `.\.venv\Scripts\python.exe -m backend.app.scripts.run_tests`，确认隔离数据库的全量回归结果。
- [x] 核对真实重建检查点、审批结果回填、城市隔离及多轮查询覆盖；检查差异、依赖锁文件、初始化幂等。
- [x] 更新 README 操作说明、历史状态迁移限制与验证记录；回读修改文件，向用户报告结果。


## 最终验收记录（2026-12-04）

- 全量后端回归：`.\.venv\Scripts\python.exe -m backend.app.scripts.run_tests`，182 项测试通过，用时 379.424 秒，退出码 0。日志：`outputs/backend-optimization-final.log`。
- PostgreSQL 隔离库初始化连续执行两次成功，结构验证覆盖 16 张业务表与 4 张官方检查点表；另一个 Python 进程可读取已保存检查点，重建图后可继续审批。
- 真实酒店订单工具经恢复后的 ToolNode 执行，助手读到实际订单号；重复批准只产生一笔订单。审批拒绝、新敏感调用、执行失败、模型回复失败、过期飞书事件及终态重放均有回归覆盖。
- 多轮不同查询、四次检索上限、审批前后计数、工具停用和配置升级均有覆盖；新目的地没有资料时，不回退检索上一城市。
- Python 编译检查、依赖锁校验、`pip check` 和差异空白检查通过。代码审查发现的稳定请求标识、处理中动作恢复、城市识别及飞书终态重放问题已修复并验证。
- 当前环境已安装检查点依赖，并幂等初始化配置数据库的四张检查点表；未向业务库写入测试订单。外部模型与飞书服务使用测试替身，没有发送真实飞书审批或调用在线模型。
- 运行中的 API 与飞书长连接进程需重启以加载新代码；本次未启动服务。旧内存检查点无法迁移，跨系统写入与本地检查点之间的崩溃仍需按 README 核对实际订单。
- 保留工作区原有改动，成果留在 `codex/backend-optimization` 分支，未提交或推送。
