# PostgreSQL 检查点单表设计

状态：用户已确认实施；代码与数据库切换进度见同目录实施计划。

## 需求与结论

将当前官方 PostgreSQL saver 的四张表收敛为一张检查点表，保留消息、敏感节点中断、审批恢复、节点写入、历史检查点及同步/异步接口。业务审批表、订单表和聊天展示历史不属于本次检查点表合并范围。

单表可以满足本项目需求。四张表是官方实现的存储选择，不是 LangGraph 检查点接口的强制要求。需要实现项目自己的 `BaseCheckpointSaver`，不能只删掉官方附属表后继续调用 `PostgresSaver`。

## 现有四张表的作用

| 表 | 保存内容 | 为什么官方单独存储 |
| --- | --- | --- |
| `checkpoints` | 检查点结构、通道版本、父检查点与元数据 | 定位执行状态及历史版本 |
| `checkpoint_blobs` | 按通道和版本序列化的实际数据，例如消息 | 不同检查点复用未变化的通道数据，减少重复保存 |
| `checkpoint_writes` | 节点已经产生、尚待图继续处理的写入 | 失败恢复时识别已完成任务，保存工具结果和中断信息 |
| `checkpoint_migrations` | 官方建表与升级脚本执行版本 | 支持官方包升级时调整存储结构 |

因此，表可以合并，但节点写入等数据不能省略。

## 方案比较

| 方案 | 优点 | 代价与适用性 |
| --- | --- | --- |
| 每个检查点一行，保存完整状态和节点写入 | 一张表；支持历史状态和原审批检查点校验 | 重复保存完整通道数据；本项目推荐 |
| 每个会话只保存一行最新状态 | 行数少 | 覆盖历史检查点，需要额外处理仍被审批引用的旧版本，不符合最小化修改目标 |
| 保留官方四表 | 沿用官方维护与通道数据复用 | 不符合本次减少表数量的要求 |

选择第一种。一张表允许有多行检查点，不将所有历史塞进一条会话记录。

## 表结构

使用新表 `travel.graph_checkpoints`，避免直接覆盖当前官方 `checkpoints` 的结构。

```sql
CREATE TABLE IF NOT EXISTS travel.graph_checkpoints (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_checkpoint_id TEXT,
    checkpoint_type TEXT,
    checkpoint_data BYTEA,
    metadata JSONB NOT NULL DEFAULT '{}',
    pending_writes JSONB NOT NULL DEFAULT '{}',
    format_version SMALLINT NOT NULL DEFAULT 1,
    created_time TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_time TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id),
    CHECK ((checkpoint_type IS NULL) = (checkpoint_data IS NULL))
);
```

- `thread_id` 隔离会话，`checkpoint_ns` 隔离命名空间，`checkpoint_id` 标识一次检查点；父 ID 保留历史关联。复合主键支持按会话、命名空间获取最新检查点，不额外建立重复索引。
- `checkpoint_data` 保存官方序列化协议产生的完整检查点，包含消息、通道值、通道版本、节点推进状态和检索次数；`checkpoint_type` 保存序列化类型，保证 `AIMessage`、`ToolMessage` 等对象可还原。不能简单对这些对象调用 `json.dumps()`。
- `metadata` 保存 LangGraph 元数据，继续支持过滤查询。
- `pending_writes` 将原节点写入表的数据合并到同一行，按照 `task_id → idx → 写入内容` 组织。内容保留 `channel`、`task_path`、序列化类型和 Base64 数据；`idx` 使用 LangGraph 的普通序号或特殊写入负索引，避免覆盖规则改变。
- `format_version` 仅标记项目载荷格式。表结构升级由项目 SQL 脚本管理，不再创建单独的检查点迁移版本表；它不替代 LangGraph 检查点载荷自身的版本字段。
- 允许载荷暂时为空，以支持节点写入先落库；此类行不作为可读取的正式检查点返回。后续 `put` 补齐载荷，不清空已有写入。

## 保存和恢复规则

### 保存完整检查点

`put` 序列化完整 checkpoint，在一次事务中插入或更新对应行。冲突更新仅修改完整状态、元数据、父 ID 和更新时间，保留已保存的 `pending_writes`。

不再按 `new_versions` 单独写通道数据；该参数保留接口兼容，完整快照已包含相应通道值。继续使用与当前版本兼容的通道版本生成规则。

### 保存节点写入

`put_writes` 先确保目标行存在，再在同一事务中使用 `SELECT ... FOR UPDATE` 锁住该行，合并本次写入后更新。即使以后出现同一检查点的并行节点，也不能用无锁的“读 JSON → 整体覆盖”造成写入丢失。

普通 `(task_id, idx)` 写入重复提交时保留首次结果；错误、中断、恢复等特殊索引按当前 LangGraph 规则更新。任务路径和索引都必须保留，不能只保存消息正文。

现有 PostgreSQL 会话锁继续串行处理聊天和审批；行锁额外保护 saver 自身的数据合并。保持当前加锁顺序，不在持有行锁时反向申请会话锁。

### 读取与恢复

`get_tuple` 按指定检查点 ID 或最新 ID 读取完整载荷，恢复消息对象、元数据、父配置和节点写入，返回标准 `CheckpointTuple`。`list` 保留命名空间、元数据过滤、历史游标与数量限制。

兼容当前 LangGraph 0.2 的任务派发语义：完整载荷直接保存和恢复 `pending_sends`，不再需要每次读取时重建。迁移旧格式时，若需补齐父检查点的 `TASKS` 派发任务，按 `task_path/task_id/idx` 顺序重建后写入完整载荷。

同步接口直接访问连接池；异步接口沿用 `asyncio.to_thread`。数据库连接、退出清理与 `thread_id` 用法保持现有约定。

### 审批链路

敏感节点前的完整状态、工具调用及检查点 ID 保存到单表；业务待审批动作仍引用相同检查点 ID。批准后恢复原 ToolNode，保存真实工具结果，再返回助手。拒绝、重复批准、新敏感调用和模型失败处理沿用现有服务逻辑。

单表不会把远端工具执行与数据库写入变成一个事务。工具执行后、结果持久化前的进程崩溃仍按现有规则保留待核对状态，不能宣称完全消除重复执行风险。

## 旧数据迁移与切换

1. 停止 API 和飞书长连接等图写入进程，备份当前四张检查点表。
2. 创建新表。读取旧表并使用 LangGraph 序列化协议还原完整检查点，将通道数据合并进载荷；迁移原 ID、命名空间、父 ID 和元数据。原节点写入必须保留原始任务 ID、索引与路径，不能从丢失索引信息的简化结果反推。
3. 在事务内完成迁移，目标表应为空；若已包含不同内容，停止并报告冲突，不能静默覆盖。核对检查点和节点写入数量，并逐项比较解码后的状态、消息、父关系与任务数据。
4. 切换到自定义单表 saver，在业务写入仍停止时验证待审批检查点能正确读取。恢复、重复批准等写入测试在隔离数据库执行，不为迁移验证创建真实订单。
5. 校验通过后，清理四张旧表，再启动新版进程。清理脚本只处理明确列出的四张检查点表，不使用 `CASCADE`；保留备份。最终新增的检查点存储只有 `graph_checkpoints` 一张表。

切换前失败可清理新表并继续使用原四表；新版开始接收写入后，旧表将不再完整，回滚需要从单表反向迁移或恢复到一致备份，不能直接启动旧程序。

## 最小修改范围

- 替换 `backend/app/db/checkpoints.py` 内部实现，保留 `PostgresCheckpointer`、`checkpoint_saver()` 与 `close_checkpointers()` 入口，减少调用方变化。
- 更新建表、结构验证和文档中的检查点表集合为一张；迁移脚本负责旧数据转换和明确的旧表清理。
- 移除对 `langgraph-checkpoint-postgres` 的依赖，直接声明 `psycopg-pool` 并更新锁文件；旧表转换工具直接读取原表及序列化类型，无需安装旧官方 saver。
- 保留审批服务、图路由、多轮检索与前端交互逻辑，只补充验证单表语义所需的测试。

## 验收标准与取舍

- 新初始化库包含 16 张业务表和 1 张检查点表，重复初始化成功。
- 原审批、检索及持久化回归继续通过；单独进程读取、关闭重建图、异步 SSE 恢复均成功。
- 并发节点写入不丢失，重复写入规则正确，写入先于完整状态落库时不会被覆盖；特殊索引与父任务派发均有测试。
- 从旧四表迁移后，审批引用 ID 不变，历史检查点、真实工具消息和节点写入等价；失败不清理原表。
- 完整快照会增加存储和写入量，消息历史较长时尤其明显。减少表数量是结构简化，不保证更省空间或更快；本次不顺带加入历史裁剪策略，避免删除仍被审批或父任务恢复引用的数据。
- 自定义 saver 的框架兼容性由项目维护，后续 LangGraph 升级必须重新执行持久化与恢复回归。
