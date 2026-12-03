# 宽聊天与可收起出行辅助栏

> 后续调整：完整面板结构、展开比例和阅读宽度以 [2026-12-03-chat-pane.md](2026-12-03-chat-pane.md) 为准；本文保留为首版实现记录。

日期：2026-12-02。按用户确认的布局及两张展开、收起参考图实施。

## 实际改动

- 取消消息区与输入框原有的 880px 居中宽度限制，两者共同铺满左侧主栏；输入区留在消息区下方，消息独立滚动。
- 页面右上角保留同一个 PanelRight 图标按钮。桌面展开时辅助栏占 320px，收起时整个列消失，宽度归还聊天；按钮位置不随开关改变。
- 桌面首次默认展开，本次浏览器会话记住用户的开关选择。屏幕小于 1100px 时通过同一按钮打开原生对话框，不压缩聊天；支持 Esc、关闭按钮与焦点恢复。
- 右栏展示当前会话待确认摘要、当前账户最近三笔订单、默认折叠的执行记录。待确认入口继续跳转到原确认页面，不增加直接批准或执行操作。
- 最近订单使用既有 GET /orders?page=1&page_size=3。后端已有 created_time DESC、id DESC 排序。辅助栏展开时读取并在页面可见时每 20 秒刷新，收起后卸载、停止轮询并取消未完成请求。
- 订单刷新失败保留上次成功结果并明确提示；首次加载失败显示错误，空数据展示真实空状态。

## 修改范围

- frontend/features/chat/chat-panel-provider.tsx：独立的界面开关与响应式状态。
- frontend/features/chat/travel-sidebar.tsx：待确认摘要和最近订单，复用原 ExecutionLog。
- frontend/features/chat/chat-layout.css：分栏、宽聊天与窄屏辅助对话框。
- frontend/app/(workspace)/layout.tsx：接入界面状态和样式。
- frontend/components/workspace-shell.tsx：固定右上角开关。
- frontend/features/chat/chat-workspace.tsx：布局编排、移出输入框下的执行记录。
- frontend/app/globals.css：移除消息与输入的居中限宽。

没有修改后端或原有流式业务状态。以下文件与本轮开始前的校验值一致：response-flow.tsx、message-content.tsx、workspace-provider.tsx、execution-log.tsx、lib/api.ts。原处理流程 CSS 片段和关键渲染属性通过比对。

## 验证

- 先在旧版运行新增浏览器检查，确认因缺少侧栏开关失败。
- 修改后浏览器检查通过：宽度归还、开关位置、草稿保留、刷新后的桌面开关记忆、确认摘要、最近三笔订单、错误和空状态、折叠日志、流式请求期间切换。
- 在 1660px 桌面、1024px、768px、375px 检查页面与辅助栏，验证无页面级横向溢出、窄屏对话框边界、Esc 关闭和焦点恢复。
- npm test：18 项通过，含现有流式回归检查。
- npm run typecheck：通过。
- 生产构建：通过。使用同一份源码在 output/chat-panel-build-20261202 内独立构建，避免覆盖现有 3000 端口开发服务的缓存；隔离生产服务上的同一组浏览器检查也通过。

浏览器使用受控接口响应，不代表本轮重新联调了真实下单、审批或数据库。测试数据没有写入应用业务代码或数据库。

本地截图及检查脚本位于项目既有忽略目录 output/playwright：chat-panel-open.png、chat-panel-closed.png、chat-panel-mobile-open.png、chat-panel-mobile-closed.png、chat-panel-check.cjs。
