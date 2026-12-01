# 出行工作台前端实施计划

> 执行方式：当前会话实施，共享基础完成后独立实现管理页面，最后进行整体代码审阅与浏览器验证。

目标：交付真实对接用户接口、管理能力明确待接入的可维护 Next.js 前端。

设计依据：2026-11-30-design.md。技术约束：Next.js 15、React 19、TypeScript、Lucide、Fetch、同源 /api、HttpOnly Cookie；中文注释、英文变量，不新增组件体系，不修改后端和数据库。

## Task 1：共享基础与认证

- [x] lib/types.ts 定义真实 DTO；lib/api.ts 统一错误、422 和 401；lib/format.ts 规范中文状态、日期与金额。
- [x] tests/api.test.mjs 先验证错误响应与 Cookie 请求行为，再实现 API 封装；使用 Node 内置测试，不安装测试框架。
- [x] components/ui.tsx 提供状态、标题、分页和原生 dialog；features/auth 提供认证恢复、登录、注册、退出。
- [x] app/layout.tsx 注入认证，components/workspace-shell.tsx 提供用户布局，globals.css 提供全局 tokens 与响应式。

## Task 2：用户真实业务

- [x] features/chat/workspace-provider.tsx 统一当前会话、历史、待确认、日志和请求锁；切换时丢弃旧请求，轮询清理并避免重叠。
- [x] features/chat/chat-workspace.tsx 提供聊天、示例、会话列表、非流式等待反馈、错误草稿恢复；app/page.tsx 只保留路由入口。
- [x] features/actions/actions-page.tsx 与 pending-card.tsx 对接批准拒绝，只展示后端真实结果，刷新会话/订单状态。
- [x] features/orders 提供筛选分页、详情、状态时间线和变更申请；路由 /orders、/orders/[id]；保留航班编号的折叠入口与助手协助改签。

## Task 3：管理页面（独立子任务）

- [x] app/admin/layout.tsx、page.tsx、[module]/page.tsx 和 features/admin/* 实现独立导航与八模块。
- [x] 共享 components/ui.tsx；管理专用样式 features/admin/admin.css；不得改动共享文件。
- [x] 仅内存草稿、搜索筛选/标签/表单结构，未接入写操作禁用；无假数据、假数量、假成功或凭据。
- [x] 范围与接口见 backend-integration.md；八模块均可直达。

## Task 4：验证与交付

- [x] node --test tests/api.test.mjs、npx tsc --noEmit、npm run build。
- [x] 浏览器验证登录注册/恢复/退出、会话创建切换、聊天、订单、当前会话审批；可写操作仅测试账号和测试业务。
- [x] 浏览器验证 375/768/1440px、导航、长内容、原生弹窗焦点、减少动画和错误状态。
- [x] 最后代码审阅、修复有证据的问题，记录真实联调与模拟异常验证的区别。
- [x] 更新 delivery.md，提供启动命令、预览地址与后端缺口。

## 决策记录

- 在现有迁移工作区原位实施：新工作树不会带上未跟踪的 frontend/backend，用户已指定这份实际代码；仅改动前端和本次文档。
- 不新增依赖：既有 React、Lucide、原生 HTML dialog 和 CSS 足以实现本轮；保持最小依赖面。
- 不自动提交迁移文件，也不清理已有测试浏览器输出。
