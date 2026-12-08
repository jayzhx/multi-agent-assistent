export const auditModules: [string, string][] = [
  ["users", "账号与权限"], ["products", "产品管理"], ["orders", "订单管理"], ["pending_actions", "审批管理"],
  ["agents", "智能体管理"], ["knowledge", "知识库管理"], ["documents", "知识库文档"], ["tools", "工具管理"],
  ["mcp", "MCP 服务"], ["settings", "系统配置"], ["sessions", "会话管理"], ["travel_plans", "旅行方案"], ["routes", "路线规划"],
  ["assistant_calls", "助手调用"],
];

const operationLabels: Record<string, string> = {
  create: "创建", update: "更新", delete: "删除", update_user: "修改用户权限与状态",
  login: "登录系统", logout: "退出登录", register: "注册账号", update_profile: "修改个人信息", change_password: "修改密码",
  create_session: "创建会话", activate_session: "切换会话", delete_session: "删除会话",
  approve: "批准操作", reject: "拒绝操作", booking_dates: "调整预订日期",
  update_request: "申请修改订单", cancel_request: "申请取消订单", retry_request: "申请重试预订",
  update_order: "修改订单", cancel_order: "取消订单", import_products: "批量导入产品", validate_import: "预校验产品导入",
  upload_document: "上传文档", index_document: "建立文档索引", delete_document: "删除文档",
  rebuild: "重建知识库索引", retry: "重新处理文档", search: "测试知识库检索",
  test: "测试连接", test_connection: "测试连接", test_tool: "测试工具", discover: "发现 MCP 工具", sync: "同步 MCP 工具",
  sync_tools: "同步 MCP 工具", sync_approval: "同步飞书审批", generate_plan: "生成旅行方案", save_plan: "保存旅行方案",
  plan_route: "规划出行路线", runtime_error: "系统执行异常", invoke_tool: "执行业务工具", bootstrap_admin: "初始化管理员",
  chat: "与助手对话", invoke_assistant: "调用助手", search_places: "搜索路线地点",
};

const assistantLabels: Record<string, string> = { primary_assistant: "主助手", update_flight: "交通助手", book_hotel: "酒店助手",
  book_car_rental: "租车助手", book_excursion: "行程助手" };

type AuditItem = { id: string | number; [key: string]: unknown };
export type AuditRange = { date_from: string; date_to: string };

export function auditDateRange(days: number | null, now = new Date()): AuditRange {
  if (days === null) return { date_from: "", date_to: "" };
  // 从北京时间的日历日计算范围，不依赖浏览器所在时区。
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(now);
  const part = (type: string) => parts.find(item => item.type === type)!.value;
  const end = `${part("year")}-${part("month")}-${part("day")}`;
  const start = new Date(end + "T00:00:00Z");
  start.setUTCDate(start.getUTCDate() - days + 1);
  return { date_from: start.toISOString().slice(0, 10), date_to: end };
}

export function auditRangeError(range: AuditRange): string {
  return range.date_from && range.date_to && range.date_from > range.date_to ? "开始日期不能晚于结束日期。" : "";
}

export function auditTime(value: unknown): string {
  if (!value) return "—";
  let text = String(value);
  if (/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(text) && !/(?:Z|[+-]\d{2}:?\d{2})$/i.test(text)) text = text.replace(" ", "T") + "+08:00";
  const date = new Date(text);
  if (Number.isNaN(date.getTime())) return text;
  return date.toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hourCycle: "h23", year: "numeric", month: "2-digit",
    day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function auditRow(item: AuditItem) {
  const details = item.details as Record<string, unknown> | undefined;
  const actorName = item.actor_name || details?.actor_name;
  const actorId = item.actor_id;
  const action = String(item.action ?? "");
  const assistantIds = Array.isArray(details?.assistant_ids) ? details.assistant_ids : details?.agent_id ? [details.agent_id] : [];
  const assistantLabel = assistantIds.map(id => assistantLabels[String(id).replace(/^agent-/, "")] ?? String(id)).join(" → ");
  const toolNames = Array.isArray(details?.tool_calls) ? details.tool_calls.map(call => String((call as Record<string, unknown>).name ?? "")) : [];
  let operationLabel = item.title && item.title !== action ? String(item.title) : operationLabels[action] ?? action;
  if (action === "chat" && assistantLabel) operationLabel += ` · ${assistantLabel}`;
  if (action === "chat" && toolNames.length) operationLabel += ` · ${toolNames.join("、")}`;
  if (action === "invoke_tool" && item.target_id) operationLabel = `${operationLabels[action] ?? action} · ${item.target_id}`;
  return { ...item,
    time_label: auditTime(item.created_time),
    actor_label: actorName ? `${actorName}${actorId ? `（ID: ${actorId}）` : ""}` : actorId ? `已删除用户（ID: ${actorId}）` : "系统",
    module_label: auditModules.find(([value]) => value === item.target_type)?.[1] ?? String(item.target_type || "系统"),
    operation_label: operationLabel,
    assistant_label: assistantLabel,
  };
}
