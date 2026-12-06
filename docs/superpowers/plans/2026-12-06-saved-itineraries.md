# Saved Itineraries Implementation Plan

> **For agentic workers:** Implement the independent backend and frontend tasks against the fixed contracts below, following test-first development; the controller integrates and verifies the actual database and UI. Do not commit or modify another task's files.

**Goal:** 实现主动保存推荐方案与独立的“我的行程”列表和详情页。

**Architecture:** 生成接口保持只生成，单独的认证接口将完整方案快照写入 PostgreSQL。现有聊天生成组件增加底部保存选择，独立的 Next.js 路由复用结果组件读取保存快照。

**Tech Stack:** FastAPI / Pydantic / psycopg / PostgreSQL; Next.js 15 / React 19 / TypeScript; unittest and node:test.

**Spec:** `docs/superpowers/specs/2026-12-06-saved-itineraries.md`

## Global Constraints

- 注释使用中文，变量名使用英文，尽量最小化修改。
- 不引入新依赖；复用现有认证、数据库连接、UI 和方案组件。
- 生成不自动保存；“我的行程”只展示当前登录账号主动保存的快照。
- “我的行程”的列表和详情不显示出行辅助栏及其工具条。
- 已保存的快照不能因重新生成或保存重试而被覆盖。
- 所有任务在现有 `codex/saved-itineraries` 功能分支操作，不改分支、不提交、不回滚其他任务。

## Task 1: PostgreSQL 持久化与认证接口

**Files:**
- Create: `backend/app/migrations/004_saved_travel_plans.sql`
- Create: `backend/app/db/saved_travel_plans.py`
- Create: `backend/app/tests/test_saved_travel_plans.py`
- Modify: `backend/app/schemas/travel_planning.py`
- Modify: `backend/app/api/travel_planning.py`
- Modify: `backend/app/migrations/init_postgresql.sql`
- Modify: `backend/app/scripts/setup_database.py`
- Modify: `backend/app/tests/test_database_schema.py`

**Interfaces:** 直接按 Spec 的三个 `/travel-planning/saved-plans` 接口实现。list 的分页字段使用项目现有 `page/page_size/total` 约定，价格 `total` 返回 JSON number。完整 plan 保留全部路线、地点、来源信息。

- [x] 先写真实 PostgreSQL 和 TestClient 测试：仅保存后出现在列表、同 key 重试不重复、同 key 不覆盖快照、不同用户列表与详情隔离、未登录拒绝、非法快照拒绝。
- [x] 运行 `PYTHONUTF8=1 .venv/Scripts/python.exe -m unittest backend.app.tests.test_saved_travel_plans`，记录缺少实现时的失败。
- [x] 实现最小 schema、参数化 SQL 和路由；保存表只做新增，依赖认证获取 user_id；列表仅投影摘要，详情读取完整快照。
- [x] 补齐初始数据库脚本、增量迁移和核心表校验。用户已授权直接建表，可以执行且只执行新建表的幂等迁移，不运行可能更新订单的全量初始化脚本。
- [x] 测试只创建并清理自身测试账号与数据，不改变已有业务数据；执行新增测试、现有生成测试和数据库 schema 测试。
- [x] 写 `output/saved-itineraries/backend-report.md`，包括 RED/GREEN 命令和结果、文件列表、DDL 执行及元数据验证、注意事项。

测试行为示例：

```python
def test_generation_is_not_automatically_saved(self):
    self.assertEqual(self.client.get('/travel-planning/saved-plans').json()['plans'], [])

def test_other_user_cannot_read_saved_snapshot(self):
    saved = self.save_plan_as_owner()
    response = self.other_client.get(f"/travel-planning/saved-plans/{saved['id']}")
    self.assertEqual(response.status_code, 404)
```

## Task 2: 保存选择、导航与独立列表/详情

**Files:**
- Modify: `frontend/components/workspace-shell.tsx`
- Modify: `frontend/features/travel-planning/travel-data.ts`
- Modify: `frontend/features/travel-planning/use-travel-planner.ts`
- Modify: `frontend/features/travel-planning/travel-plan-result.tsx`
- Modify: `frontend/features/travel-planning/travel-planning.css`
- Modify: `frontend/features/chat/travel-sidebar.tsx`
- Create: `frontend/features/travel-planning/itinerary-list.tsx`
- Create: `frontend/features/travel-planning/itinerary-detail.tsx`
- Create: `frontend/features/travel-planning/itineraries.css`
- Create: `frontend/app/(workspace)/itineraries/page.tsx`
- Create: `frontend/app/(workspace)/itineraries/[id]/page.tsx`
- Add focused behavior tests under `frontend/tests/` when meaningful.

**Interfaces:** 使用 Spec 的 API。每份新生成方案持有新的 UUID save_key；保存重试复用同一 key；成功后显示已保存状态与“查看我的行程”，不重复保存。认证/会话切换和旧异步响应不得把新方案标为已保存。

- [x] 先对新增状态/数据边界或真实 UI 行为写失败测试，避免通过源码字符串断言 UI。
- [x] 在导航增加 `/itineraries`，复用当前只对 `/travel` 挂载辅助栏的布局规则，不向其他页面引入 TravelSidebar。
- [x] 在推荐结果最底部增加保存选择：未保存、暂不保存、保存中、失败可重试、已保存状态。默认和重新生成后都是未保存。
- [x] 结果组件的 onEdit 改为可选，保存详情复用组件但不显示“修改条件/方案已生成”。列表分页、空态、错误重试、加载状态使用现有组件；详情有返回链接。
- [x] 不使用 localStorage 代替数据库，也不改变生成请求的行为和地图结果。
- [x] 检查实际 API 代理是否允许新增路径；运行 `npm test`、`npm run typecheck`、`npm run build`。
- [x] 写 `output/saved-itineraries/frontend-report.md`，包含 RED/GREEN 命令及输出、文件列表、浏览器验收要点。

## Task 3: 集成与验收

- [x] 核对代码与 SQL 约定，读取实际数据库列、唯一索引、用户外键，确认新表已创建。
- [x] 执行两侧相关测试、类型检查和构建；原有生成与路线行为不回退。
- [x] 用隔离浏览器和专用测试账号验证：生成不入列表、暂不保存不入列表、保存后可刷新回看、已保存详情为独立主区域、第二账号不可访问。
- [x] 不为验收调用收费模型；浏览器可替换生成响应，实际保存/列表/详情使用真实服务和数据库。清理仅本次创建的测试数据。
- [x] 独立代码审查后处理实质问题，确认工作区差异与用户需求对应。向用户报告实现和数据库验证结果，不自动部署或发送消息。
