export type AuthUser = {
  id: number;
  username: string;
  status: number;
  roles: number;
  created_time: string;
};
export type AuthPayload = { authenticated?: boolean; user?: AuthUser };
export type HistoryItem = {
  timestamp?: string;
  user_message: string;
  ai_response: string;
  steps?: FlowStep[];
};
export type FlowStep = {
  id: string;
  title: string;
  status: "running" | "completed" | "failed" | "waiting";
};
export type ChatStreamEvent =
  | ({ type: "step" } & FlowStep)
  | { type: "delta"; content: string; message_id?: string }
  | { type: "done"; response: string }
  | { type: "error"; message: string };
export type ChatSession = {
  session_id: string;
  title: string;
  message_count: number;
  updated_time: string;
};
export type SessionPayload = {
  session_id: string;
  user?: AuthUser;
  chat_history: HistoryItem[];
  approvals_enabled: boolean;
};
export type LogEntry = {
  type: string;
  title: string;
  content: unknown;
  timestamp: string;
};
export type ApprovalDetail = {
  action_type: string;
  title: string;
  fields: { label: string; value: string }[];
  editable_dates?: {
    start_date: string;
    end_date: string;
    start_label: string;
    end_label: string;
    duration_label: string;
    unit_price: number;
  };
};
export type PendingAction = {
  timestamp: number;
  request_id?: string;
  approval_summary?: string;
  approval_details?: ApprovalDetail[];
  tool_calls: { id: string; name: string; args: Record<string, unknown> }[];
};
export type PendingPayload = {
  pending_action: PendingAction | null;
  enabled?: boolean;
  message?: string;
};
export type OrderType = "flight" | "hotel" | "car";
export type Order = {
  id: number;
  order_no: string;
  order_type: OrderType;
  total_amount: number;
  status: number;
  service_start_at?: string | null;
  service_end_at?: string | null;
  created_time: string;
};
export type OrderDetail = Order & {
  updated_time: string;
  confirmed_time?: string | null;
  cancelled_time?: string | null;
  detail: Record<string, unknown> | null;
};
export type PaginationData = { total: number; page: number; page_size: number };
export type OrderListPayload = { orders: Order[]; pagination: PaginationData };
export type OrderActionPayload = {
  pending_action: PendingAction;
  action_id: number;
  feishu_instance_code?: string | null;
};
