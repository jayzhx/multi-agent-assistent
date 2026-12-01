# 前端重设计代码审阅

依据 2026-11-30 设计稿，对前端实际文件与后端现有接口进行静态核对。以下复现条件来自源码控制流和 Cookie 行为，未进行浏览器运行或业务写入。

## P1

### 会话轮询的旧响应能把当前会话 Cookie 写回旧值

初始处于会话 A。延迟一次轮询的 `GET /session` 响应，在它返回前创建会话 B 或点击已有会话 B。切换接口先写入 B 的 Cookie，页面也切到 B。随后旧 `GET /session` 的响应会再次设置 Cookie，将它恢复为 A。`generation` 只能丢弃旧响应的 React 状态更新。切换结束时发起的刷新也会因旧轮询在途而提前返回。用户此时从 B 发出的聊天请求会按 A 的 Cookie 执行，返回的回答随后显示在 B 的界面。需要在同一标签页中串行化会写会话 Cookie 的请求。 [工作台刷新和版本校验](../../frontend/features/chat/workspace-provider.tsx#L36) · [切换和新建](../../frontend/features/chat/workspace-provider.tsx#L70) · [后端会话读取响应](../../backend/app/api/main.py#L251) · [后端读取 Cookie](../../backend/app/api/main.py#L171)

### 订单申请在同一标签页切换会话后会提交到新会话

在 A 中打开一个可变更的订单并提交申请，延迟预检 `GET /pending-action`。用浏览器返回到助手并选中会话 B，再让 A 的预检返回。订单详情只设置了页面私有的 `busy`，路由切换后工作台可以正常切换会话和发送消息。预检之后运行的订单 POST 按当前 Cookie 将申请写入 B。若 B 已产生待确认操作，保存申请时还会将 B 原有的待确认或处理中动作标记为取消。订单申请应与聊天、会话切换和审批共用工作台的操作锁。 [订单提交](../../frontend/features/orders/order-detail.tsx#L32) · [工作台操作锁](../../frontend/features/chat/workspace-provider.tsx#L70) · [后端订单申请](../../backend/app/api/main.py#L437) · [后端保存待确认操作](../../backend/app/db/user_data_manager.py#L209)

## P2

### 审批失败的提示被后续状态刷新清除

让批准或拒绝 POST 返回 500，同时保留后续读取接口正常。审批捕获错误后立即刷新，刷新成功会无条件清空同一个 `error`，所以错误一闪而过，用户很难知道自己的决定提交失败。切换会话失败也经过同一条路径。聊天失败的核对提示与失败消息则会被随后成功的可见轮询清除，即使失败的消息从未进入服务端历史。操作错误和后台刷新错误需要独立生命周期。 [刷新成功提交](../../frontend/features/chat/workspace-provider.tsx#L43) · [操作提交和失败处理](../../frontend/features/chat/workspace-provider.tsx#L70)

### 待确认请求失败时页面仍宣称当前没有操作

直接进入 `/actions`，让会话读取成功，并让 `/pending-action` 或 `/operation-log` 返回 500。并行调用使用 `Promise.all`，因此任何一项失败都会跳过待确认状态更新。首次加载时 `pending` 初值为 `null`，页面会同时提示请求失败和“当前没有待确认操作”。即使 `/pending-action` 成功返回待确认对象，执行记录失败也足以触发该结果。需要区分读取失败、有效空状态，并分别更新各项读取结果。 [并行刷新](../../frontend/features/chat/workspace-provider.tsx#L48) · [待确认页空状态](../../frontend/features/actions/actions-page.tsx#L10)

### 较晚返回的认证恢复请求会覆盖刚登录的用户

开发环境启用 React Strict Mode。在 `/login` 初次挂载时让两个 `/auth/me` 请求都取得未登录响应，先放行第二个使表单出现。完成登录后再放行第一个。恢复请求仍会执行 `setUser(null)`，工作台因此退回登录页。成功登录时设置的 Cookie 会让重新加载页面后恢复账号。认证恢复需要忽略过期请求，包括被下一次恢复、登录或退出取代的请求。 [开发环境 Strict Mode](../../frontend/next.config.ts#L4) · [认证恢复](../../frontend/features/auth/auth-provider.tsx#L13) · [登录成功处理](../../frontend/features/auth/auth-form.tsx#L19) · [登录重定向](../../frontend/components/workspace-shell.tsx#L16)

### 直接打开改签助手链接会丢失订单提示词

登录后从已确认航班订单的“让助手协助改签”链接在新标签页打开助手。提示词在助手挂载时被读入草稿，随即从 URL 移除。初始会话读取返回后，`sessionId` 从空值变为真实编号，清空草稿的 effect 会删掉订单提示词。首次初始化会话时应保留链接带入的草稿。 [订单改签入口](../../frontend/features/orders/order-detail.tsx#L53) · [草稿初始化和重置](../../frontend/features/chat/chat-workspace.tsx#L23)

### 用户执行记录会展示原始工具参数

执行一次有参数的查询或敏感操作，在助手或待确认页展开“查看执行记录”及“技术详情”。技术详情完整展示工具日志的标题与内容。服务端把工具参数逐项拼入日志内容，因此用户展开会看到内部字段和值。设计稿允许收起的技术详情，并明确要求用户端省略无助于决策的工具参数。可以保留对应的中文业务事件和时间。 [执行记录技术详情](../../frontend/features/chat/execution-log.tsx#L7) · [后端工具日志字段](../../backend/app/services/chat_service.py#L89)

### 浏览器返回会绕过管理草稿的退出提示

从管理概览通过页面内链接进入系统配置，编辑本地草稿后点击浏览器后退，或者按 Alt+左方向键。此导航由 Next.js App Router 的 `popstate` 路径处理。当前提示只接入了 `Link.onNavigate` 和整页卸载的 `beforeunload`，模块因此可以在同文档历史导航时卸载，丢弃组件中的草稿。 [管理导航拦截](../../frontend/features/admin/admin-shell.tsx#L33) · [文档卸载提示](../../frontend/features/admin/admin-shell.tsx#L64) · [已安装的 Next.js 路由实现](../../frontend/node_modules/next/dist/client/components/app-router.js#L339)

## 管理模块接入边界

八个管理模块可直达。管理壳显示“待接入管理 API · 界面预览”，模块使用本地筛选、校验与草稿状态。服务端写入、测试和调用操作使用禁用按钮并说明触发条件。管理组件未发起管理请求或复用个人订单数据，未把普通登录身份解释为管理员授权。 [管理壳](../../frontend/features/admin/admin-shell.tsx#L133) · [模块路由](../../frontend/app/admin/[module]/page.tsx) · [管理组件的禁用操作和草稿表单](../../frontend/features/admin/admin-ui.tsx#L168)

## 修复复审

复审覆盖上述改动和相邻的竞态。前端 `npm test` 共 7 项通过。独立 Node 模拟复现了下述队列阻塞。页面表现与浏览器历史导航基于当前源码和规范核对。

- 两处 P1 的原复现路径已关闭。会话 Cookie 请求按顺序执行，旧会话 GET 要先完成，切换才会写新 Cookie。订单预检和提交使用工作台共享锁，用户在同一工作台路由之间切换无法绕过该锁。 [API 请求排序](../../frontend/lib/api.ts#L24) · [会话切换](../../frontend/features/chat/workspace-provider.tsx#L185) · [订单申请共享锁](../../frontend/features/chat/workspace-provider.tsx#L282)
- 已关闭审批和切换错误被成功刷新清除的路径。待确认状态也区分首次读取失败和返回空数据。只要并行请求全部结算，日志失败不会丢弃已成功读取的待确认结果。 [刷新与操作错误](../../frontend/features/chat/workspace-provider.tsx#L79) · [待确认状态渲染](../../frontend/features/actions/actions-page.tsx#L35)
- 认证恢复检查版本号，登录或退出后旧恢复请求无法覆盖身份。改签链接的草稿保留到初始会话准备完成。执行记录界面已改用中文事件类型和说明，不渲染原始日志标题或内容。 [认证版本校验](../../frontend/features/auth/auth-provider.tsx#L29) · [初始草稿](../../frontend/features/chat/chat-workspace.tsx#L67) · [执行记录](../../frontend/features/chat/execution-log.tsx#L18)

### P2 非必要的后台读取阻塞会话操作和退出

延迟 `GET /operation-log` 的结果。在请求完成前，调用会话切换、批准或退出，后台日志读取会挡住这些请求。Node 模拟中，执行日志在途时，批准和退出都没有进入 `fetch`，放行日志以后才发出。`/operation-log` 不写 Cookie，但被纳入认证和会话请求共用的队列。工作台操作也等待整个刷新，待确认动作即使先返回也要等待 `allSettled` 中最慢的接口。将 Cookie 写入的等待范围收窄到实际改写 Cookie 的请求，并避免日志延迟影响审批或退出。 [API 请求队列](../../frontend/lib/api.ts#L24) · [待确认和日志读取](../../frontend/features/chat/workspace-provider.tsx#L111) · [审批等待刷新](../../frontend/features/chat/workspace-provider.tsx#L257) · [日志接口](../../backend/app/api/main.py#L389)

### P2 聊天失败标记仍会被后台轮询移除

让 `POST /chat` 在后端写入历史前失败。聊天会显示失败消息、提示并恢复草稿。下一次成功的后台刷新用服务端历史替换整组消息，刚发生的失败轮次随即消失。持久的顶部提示仍在，失败轮次的内容需要靠草稿回看。若要保留设计稿中的失败消息标记，刷新时应保留服务端历史尚未确认的本地失败轮次。 [刷新替换消息](../../frontend/features/chat/workspace-provider.tsx#L103) · [失败消息](../../frontend/features/chat/workspace-provider.tsx#L236) · [草稿恢复](../../frontend/features/chat/chat-workspace.tsx#L100)

### 管理草稿的历史导航提示仍受浏览器限制

支持 Navigation API 且允许取消的历史遍历会显示退出提示。浏览器缺少该 API 时，原来的同文档返回路径仍会绕过提示。HTML 标准也允许连续尝试历史返回时把事件标记为不可取消。当前代码会跳过这类事件，用户可能丢失草稿。 [管理页历史导航监听](../../frontend/features/admin/admin-shell.tsx#L64) · [HTML 标准对遍历事件取消的约束](https://html.spec.whatwg.org/multipage/nav-history-apis.html#navigate-event-traverse-can-be-canceled)

## 2026-11-30 接续验证

- API 队列已收窄到会写会话或认证 Cookie 的请求；8 项 API 测试全部通过，其中包含慢日志不阻塞退出的回归。待确认内容在其请求完成时独立更新。
- 本次浏览器模拟聊天失败后触发后台刷新，失败消息、草稿和错误提示仍保留；用户主动核对刷新时才重新以服务端历史为准。
- 管理布局已有内存草稿恢复，缺少 Navigation API 时可在管理模块后退/前进后恢复。该路径的 MCP 条件字段恢复缺陷已本次修复：先初始化鉴权方式，再回填字段；回填时禁止写回半成品草稿，防止 Strict Mode 重复恢复覆盖字段。
- MCP 草稿回归在修复前失败，修复后开发与生产模式均通过。当前 Chromium 的站内链接及可取消历史后退也已验证取消离开后保留草稿。
- 浏览器历史拦截仍受能力及策略限制；内存草稿不跨刷新或整个管理布局卸载保留。此边界已记录在交付说明，不声称实现跨浏览器通用路由阻塞或持久草稿。
- 本次 `npm test`、`npm run typecheck`、`npm run build` 均通过。响应式、键盘、模拟异常和真实接口的详细证据见 [delivery.md](delivery.md)。
