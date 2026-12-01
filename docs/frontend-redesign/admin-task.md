# 管理页面独立实现任务

工作目录 F:/develop/myProject/multi-agent-assistent。先阅读本文件及 2026-11-30-design.md 中 5.5 和 backend-integration.md 管理接口。用户已确认设计并要求实施，不再询问确认。

仅编辑 frontend/app/admin/** 和 frontend/features/admin/**。不要修改 globals.css、components、lib、认证或其他路径；不要提交、清理或重置文件；不要派子代理。中文注释、英文变量。不要升级或新增依赖。

实现独立 /admin/layout.tsx 与 /admin/page.tsx，八个模块可用 app/admin/[module]/page.tsx（Next.js 15 异步 params）。模块路径 knowledge/users/orders/tools/mcp/agents/settings/audit，未知模块 notFound。共享顶层 RootLayout 会注入认证 Provider，但管理布局独立不使用用户壳。管理预览不要求普通登录，也不声称有管理员鉴权，显著“待接入管理 API · 界面预览”。无数据、无假指标、无假凭据或假在线状态；所有服务端写操作和测试执行禁用并说明原因。

布局桌面深蓝侧栏 248px、白色内容，移动端原生 details 或 button 收起导航。八模块分业务与内容、能力与集成、系统治理三组，有返回用户工作台的 Link。

父任务会提供共享 CSS 类：button（可附 primary/secondary/danger/small/icon-button）、panel、page-header（page-title/page-description）、eyebrow、badge（warning/success/danger/neutral）、field（label/input/select/textarea）、field-row、notice（warning/error/success）、empty-state、table-wrap、data-table、tabs、tab（active）、toolbar、section-heading、muted、stack、split-grid。全局 input/select/textarea 会有样式。CSS tokens：--bg --surface --surface-muted --sidebar --text --muted --primary --primary-soft --line --success --warning --danger --radius --shadow。管理 CSS 在 features/admin/admin.css 自行定义 admin-*，可附加专用类。共享 UI 可不用 import，直接语义 HTML 与 Lucide。

实现八个模块的完整业务页面结构，避免只有一种通用空白模板：
- knowledge：知识库/文档/检索测试/智能体绑定标签；库搜索、空列表、文件选择、解析索引状态列、重试禁用、检索问题与 top_k 草稿、结果空态。
- users：搜索/状态/角色筛选，列表空态，详情编辑草稿（账号、启停、角色）与关联订单区；不能假选中用户。草稿明确“配置结构预览”，不代表实际用户。
- orders：订单号/用户/类型/状态/日期筛选，空列表；业务明细、状态历史、变更申请、供应商执行详情区。
- tools：内置/MCP 标签，工具说明、参数 JSON Schema、智能体绑定、审批策略、测试参数 JSON、日志结构。无任意代码执行功能。
- mcp：服务列表空态，新增连接表单结构：名称/协议/URL/鉴权/凭据/启用，连接测试发现同步禁用，状态未知。
- agents：主/子助手分类、列表空态、名称/提示词/模型/知识库/工具绑定草稿。
- settings：模型服务/飞书审批/集成配置标签；URL/model/凭据，飞书 app_id/approval_code 等；密码字段空，不预填假脱敏值。
- audit：时间/操作者/类别/对象/结果筛选，列表和详情空态。

搜索/筛选/标签切换可本地操作，表单必填与格式校验可以“检查草稿”按钮触发，仅反馈本地字段校验，不伪造保存。有草稿时 beforeunload 和站内切换给予未保存提示，避免每次筛选提示；敏感凭据只内存不 localStorage。可用原生 dialog 确认离开或 window.confirm，优先语义可访问。所有控件 label，图标 aria-hidden，焦点由全局处理。长文本与窄屏无页面溢出。

任务完成后只对你的代码做 self-review，npx tsc --noEmit 如有父任务文件暂时未完成需区分；返回具体文件、验证、缺口。完整报告写入 docs/frontend-redesign/admin-report.md。不要运行 build，父任务统一执行。
