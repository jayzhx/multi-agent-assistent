# 检查点单表实施计划

**Goal:** 使用 `graph_checkpoints` 替换官方四张检查点表，迁移已有状态后删除旧表。
**Architecture:** 自定义 `BaseCheckpointSaver` 保存完整快照，同一行 JSONB 保存节点写入；事务行锁保护合并，继续复用连接池和异步线程桥接。
**Tech Stack:** Python、LangGraph 0.2、psycopg 3、PostgreSQL、unittest。
**Spec:** `docs/superpowers/specs/2026-12-04-single-table-checkpointer-design.md`，用户已授权实施及删除旧表。

## 约束

中文注释，英文变量名，最小化修改；保留工作区既有改动，不提交或推送。保持当前开发分支，在本会话执行。

- [x] 在 `backend/app/tests/test_single_table_checkpoints.py` 添加真实隔离库测试：先验证只使用单表的目标未实现；覆盖消息对象、历史/命名空间/元数据过滤、写入先到、重复与特殊写入、并发写入、任务派发和旧数据迁移。
- [x] 替换 `backend/app/db/checkpoints.py`，保留公共入口，使用单表及事务行锁；更新直接连接池依赖、锁文件和 README。
- [x] 新增 `backend/app/scripts/migrate_checkpoints.py`：事务锁定旧表、还原通道、保留节点索引/路径、校验迁移状态、成功后明确删除四张表，冲突时回滚。
- [x] 运行单表及原持久化/审批测试；通过后运行完整隔离回归、编译和依赖检查。
- [x] 再次检查运行进程；通过 pg_dump 备份当前库四张旧表；执行迁移并核对最终 16 张业务表加 1 张检查点表，记录备份及迁移数量。
- [x] 更新设计与实施验收记录，报告代码和数据库实际结果。

验证命令：`.\.venv\Scripts\python.exe -m backend.app.scripts.run_tests backend.app.tests.test_single_table_checkpoints`；全量命令：`.\.venv\Scripts\python.exe -m backend.app.scripts.run_tests`。


## 验收记录（2026-12-04）

- 全量回归：197 项测试通过，用时 443.669 秒，退出码 0；日志 `outputs/single-table-full.log`。新增单表及迁移测试 13 项通过，覆盖消息还原、并发写入、特殊索引、命名空间、父任务、事务回滚与旧库启动保护。
- 独立代码审查未发现阻止切换的重要问题；Python 编译、Poetry 锁文件校验、pip check 与差异空白检查通过。旧官方 saver 依赖已从声明、锁文件和当前虚拟环境移除。
- 执行迁移前未检测到运行中的 Python/API 进程；数据库管理客户端连接为空闲。旧库检查点及节点写入均为 0 行，版本表为 10 行。
- 备份：`outputs/checkpoint-backups/checkpoints-20261204-151838-086375.sql`。备份完成后，事务内创建 `graph_checkpoints`，校验成功并删除 `checkpoint_blobs`、`checkpoint_migrations`、`checkpoint_writes`、`checkpoints`。
- 当前配置数据库结构核验通过：16 张业务表加 1 张检查点表，16 张业务表行数与迁移前一致。再次执行迁移返回无旧表、无需变更。迁移日志 `outputs/single-table-migration-result.log`。
- 当前库没有历史图状态需要转换；非空旧图状态、消息和节点写入转换在隔离库测试通过，没有为验证向业务库写入测试订单。
- 本次未启动 API 或飞书长连接。保留工作区已有修改，未提交或推送。
