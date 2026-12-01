export type AuthUser = {
  id: number;
  username: string;
  passenger_id: string;
  created_at: string;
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
  updated_at: string;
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
};
export type PendingAction = {
  timestamp: number;
  approval_summary?: string;
  approval_details?: ApprovalDetail[];
  tool_calls: { id: string; name: string; args: Record<string, unknown> }[];
};
export type PendingPayload = {
  pending_action: PendingAction | null;
  enabled?: boolean;
  message?: string;
};
export type OrderType = "flight" | "hotel" | "car" | "trip";
export type Order = {
  id: number;
  order_no: string;
  order_type: OrderType;
  total_amount_minor: number;
  currency: string;
  status: string;
  supplier_confirmation_no?: string | null;
  service_start_at?: string | null;
  service_end_at?: string | null;
  created_at: string;
};
export type OrderDetail = Order & {
  supplier_name: string;
  updated_at: string;
  confirmed_at?: string;
  cancelled_at?: string;
  detail: Record<string, unknown> | null;
  segments: Record<string, unknown>[];
  passengers: Record<string, unknown>[];
  status_history: {
    from_status: string;
    to_status: string;
    reason: string;
    operator_type: string;
    created_at: string;
  }[];
  supplier_attempts: {
    operation: string;
    status: string;
    error_message?: string;
    created_at: string;
    completed_at?: string;
  }[];
};
export type PaginationData = { total: number; page: number; page_size: number };
export type OrderListPayload = { orders: Order[]; pagination: PaginationData };
export type OrderActionPayload = {
  pending_action: PendingAction;
  action_id: number;
  feishu_instance_code?: string | null;
};
