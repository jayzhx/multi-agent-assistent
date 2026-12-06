"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useAuth } from "../auth/auth-provider";
import { api, errorMessage, streamChat } from "../../lib/api";
import type {
  BookingAction,
  BookingDraft,
  ChatSession,
  FlowStep,
  HistoryItem,
  LogEntry,
  OrderActionPayload,
  PendingAction,
  PendingPayload,
  SessionPayload,
  TravelResultSet,
} from "../../lib/types";

export type Message = {
  role: "user" | "assistant";
  content: string;
  failed?: boolean;
  streaming?: boolean;
  startedAt?: number;
  completedAt?: number;
  steps?: FlowStep[];
  result_sets?: TravelResultSet[];
  booking_drafts?: BookingDraft[];
};
type WorkspaceValue = {
  sessionId: string;
  sessions: ChatSession[];
  messages: Message[];
  pending: PendingAction | null;
  logs: LogEntry[];
  approvalsEnabled: boolean;
  pendingReady: boolean;
  loading: boolean;
  busy: boolean;
  sending: boolean;
  error: string;
  result: string;
  clearError: () => void;
  refresh: (clearError?: boolean) => Promise<void>;
  newSession: () => Promise<void>;
  activate: (id: string) => Promise<void>;
  deleteSession: (id: string) => Promise<boolean>;
  send: (message: string, action?: BookingAction) => Promise<boolean>;
  decide: (decision: "approve" | "reject") => Promise<void>;
  updateBookingDates: (toolIndex: number, startDate: string, endDate: string) => Promise<void>;
  requestOrder: (
    orderId: number,
    kind: "cancel" | "update" | "retry",
    body?: Record<string, unknown>,
  ) => Promise<OrderActionPayload>;
};
const WorkspaceContext = createContext<WorkspaceValue | null>(null);
function buildMessages(history: HistoryItem[]): Message[] {
  return history.flatMap((item) => [
    {
      role: "user" as const,
      content: item.user_message
        .replace("[User approved action]", "我已批准操作")
        .replace("[User rejected action]", "我已拒绝操作"),
    },
    {
      role: "assistant" as const, content: item.ai_response, steps: item.steps,
      result_sets: item.result_sets, booking_drafts: item.booking_drafts,
    },
  ]);
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [sessionId, setSessionId] = useState("");
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [pendingReady, setPendingReady] = useState(false);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [approvalsEnabled, setApprovalsEnabled] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [refreshError, setRefreshError] = useState("");
  const [result, setResult] = useState("");
  const generation = useRef(0);
  const locked = useRef(false);
  const refreshing = useRef<{ version: number; task: Promise<void> } | null>(null);
  const uncertainMessage = useRef(false);
  const mounted = useRef(true);

  const refresh = useCallback(
    async (clearError = false) => {
      if (locked.current || !user) return;
      if (refreshing.current?.version === generation.current) return refreshing.current.task;
      if (locked.current || !mounted.current) return;
      const version = generation.current;
      if (clearError) { setError(""); uncertainMessage.current = false; }
      const task = (async () => {
        try {
          const current = await api<SessionPayload>("/session");
          if (
            version !== generation.current ||
            locked.current ||
            !mounted.current
          )
            return;
          setSessionId(current.session_id);
          setApprovalsEnabled(current.approvals_enabled);
          setMessages((previous) => {
            if (uncertainMessage.current) return previous;
            const next = buildMessages(current.chat_history ?? []).map((message, index) => {
              const prior = previous[index];
              // 刷新同一条回复时保留本轮耗时，历史记录没有时间信息则不补造。
              return message.role === "assistant" && prior?.role === "assistant" && message.content === prior.content && prior.startedAt != null
                ? { ...message, startedAt: prior.startedAt, completedAt: prior.completedAt }
                : message;
            });
            return JSON.stringify(previous) === JSON.stringify(next)
              ? previous
              : next;
          });
          const valid = () => version === generation.current && !locked.current && mounted.current;
          const [sessionList, action, operationLog] = await Promise.allSettled([
            api<{ sessions: ChatSession[] }>("/sessions").then((data) => { if (valid()) setSessions(data.sessions ?? []); }),
            api<PendingPayload>("/pending-action").then((data) => { if (valid()) { setPending(data.pending_action); setPendingReady(true); setLoading(false); if (data.enabled === false) setApprovalsEnabled(false); } }),
            api<{ operation_log: LogEntry[] }>("/operation-log").then((data) => { if (valid()) setLogs(data.operation_log ?? []); }),
          ]);
          if (!valid()) return;
          const failed = [sessionList, action, operationLog].find(
            (item) => item.status === "rejected",
          );
          setRefreshError(
            failed?.status === "rejected"
              ? `部分状态刷新失败，已保留上次读取的内容。${errorMessage(failed.reason)}`
              : "",
          );
        } catch (error) {
          if (version === generation.current && mounted.current)
            setRefreshError(errorMessage(error));
        } finally {
          if (version === generation.current && mounted.current)
            setLoading(false);
        }
      })();
      refreshing.current = { version, task };
      await task;
      if (refreshing.current?.task === task) refreshing.current = null;
    },
    [user],
  );

  useEffect(() => {
    mounted.current = true;
    generation.current += 1;
    setSessionId("");
    setSessions([]);
    setMessages([]);
    setPending(null);
    setPendingReady(false);
    setLogs([]);
    setResult("");
    setError("");
    setRefreshError("");
    uncertainMessage.current = false;
    if (user) {
      setLoading(true);
      void refresh();
    } else setLoading(false);
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void refresh();
    }, 10000);
    const onVisible = () => {
      if (document.visibilityState === "visible") void refresh();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      mounted.current = false;
      generation.current += 1;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [user, refresh]);

  async function switchSession(id?: string) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError("");
    setResult("");
    generation.current += 1;
    try {
      const data = await api<SessionPayload>(
        id ? `/sessions/${encodeURIComponent(id)}/activate` : "/sessions",
        { method: "POST" },
      );
      setSessionId(data.session_id);
      uncertainMessage.current = false;
      setMessages(buildMessages(data.chat_history ?? []));
      setPending(null);
      setPendingReady(false);
      setLogs([]);
      setApprovalsEnabled(data.approvals_enabled);
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      locked.current = false;
      setBusy(false);
      await refresh();
    }
  }

  async function deleteSession(id: string) {
    if (locked.current || !user) return false;
    locked.current = true;
    setBusy(true);
    setError("");
    setResult("");
    generation.current += 1;
    try {
      await api(`/sessions/${encodeURIComponent(id)}`, { method: "DELETE" });
      setSessions((current) => current.filter((session) => session.session_id !== id));
      if (id === sessionId) {
        setSessionId("");
        setMessages([]);
        setPending(null);
        setPendingReady(false);
        setLogs([]);
        uncertainMessage.current = false;
      }
      return true;
    } catch (error) {
      setError(errorMessage(error));
      return false;
    } finally {
      locked.current = false;
      setBusy(false);
      await refresh();
    }
  }

  async function send(message: string, action?: BookingAction) {
    if (locked.current || !message.trim() || !sessionId || (action && (pending || !pendingReady))) return false;
    if (action?.type === "submit") {
      if (!approvalsEnabled) return false;
      setPendingReady(false);
    }
    locked.current = true;
    setBusy(true);
    setSending(true);
    setError("");
    setResult("");
    generation.current += 1;
    const version = generation.current;
    const valid = () => mounted.current && generation.current === version;
    const startedAt = Date.now();
    setMessages((current) => [...current, { role: "user", content: message }, { role: "assistant", content: "", streaming: true, steps: [], startedAt }]);
    const updateReply = (update: (reply: Message) => Message) => {
      if (!valid()) return;
      setMessages((current) => current.map((item, index) => index === current.length - 1 ? update(item) : item));
    };
    let succeeded = false;
    let messageId = "";
    try {
      await streamChat(message, (event) => {
        if (event.type === "delta") {
          const reset = !!event.message_id && event.message_id !== messageId;
          messageId = event.message_id || messageId;
          updateReply((reply) => ({ ...reply, content: (reset ? "" : reply.content) + event.content }));
        } else if (event.type === "step") {
          updateReply((reply) => {
            const steps = [...(reply.steps ?? [])];
            const index = steps.findIndex((step) => step.id === event.id);
            if (index < 0) steps.push(event);
            else steps[index] = event;
            return { ...reply, steps };
          });
        } else if (event.type === "travel_results") {
          updateReply((reply) => ({
            ...reply,
            result_sets: [...(reply.result_sets ?? []).filter((result) => result.search_id !== event.result_set.search_id), event.result_set],
          }));
        } else if (event.type === "booking_draft") {
          updateReply((reply) => ({
            ...reply,
            booking_drafts: [...(reply.booking_drafts ?? []).filter((draft) => draft.draft_id !== event.draft.draft_id), event.draft],
          }));
        } else if (event.type === "done") {
          updateReply((reply) => ({ ...reply, content: event.response, streaming: false, completedAt: Date.now() }));
        }
      }, action);
      succeeded = true;
      uncertainMessage.current = false;
    } catch (error) {
      if (!valid()) return false;
      uncertainMessage.current = true;
      setError(
        `${errorMessage(error)} 如请求已送达，请先刷新会话和订单核对结果，再决定是否重发。`,
      );
      updateReply((reply) => ({
        ...reply,
        content: reply.content || "本次请求未能确认结果。你的问题已保留，请核对后重试。",
        streaming: false, failed: true, completedAt: Date.now(),
        steps: reply.steps?.map((step) => step.status === "running" ? { ...step, status: "failed" } : step),
      }));
    } finally {
      locked.current = false;
      setBusy(false);
      setSending(false);
      if (succeeded || action?.type === "submit") await refresh();
    }
    return succeeded;
  }

  async function decide(decision: "approve" | "reject") {
    if (locked.current || !pending) return;
    locked.current = true;
    setBusy(true);
    setError("");
    setResult("");
    generation.current += 1;
    try {
      const data = await api<{ response: string; enabled?: boolean; pending_action?: PendingAction | null }>(
        decision === "approve" ? "/approve-action" : "/reject-action",
        { method: "POST" },
      );
      if (typeof data.response !== "string")
        throw new Error("未获得有效处理反馈，请刷新后核对状态。");
      if ("pending_action" in data) {
        setPending(data.pending_action ?? null);
        setPendingReady(true);
      }
      setResult(data.response);
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      locked.current = false;
      setBusy(false);
      await refresh();
    }
  }

  async function updateBookingDates(toolIndex: number, startDate: string, endDate: string) {
    if (locked.current || !pending) return;
    locked.current = true;
    setBusy(true);
    setError("");
    setResult("");
    generation.current += 1;
    try {
      const data = await api<{ pending_action: PendingAction; feishu_instance_code: string | null; warning?: string | null }>(
        "/pending-action/booking-dates",
        { method: "POST", body: JSON.stringify({ tool_index: toolIndex, start_date: startDate, end_date: endDate, request_id: pending.request_id }) },
      );
      setPending(data.pending_action);
      setPendingReady(true);
      setResult(data.warning || (data.feishu_instance_code
        ? "日期和金额已更新，新的飞书审批已提交。"
        : "日期和金额已更新，请核对后批准。"),
      );
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      locked.current = false;
      setBusy(false);
      await refresh();
    }
  }

  async function requestOrder(
    orderId: number,
    kind: "cancel" | "update" | "retry",
    body?: Record<string, unknown>,
  ) {
    if (locked.current || !sessionId || !user)
      throw new Error("当前操作正在处理，请稍后再提交。");
    locked.current = true;
    setBusy(true);
    setError("");
    setResult("");
    generation.current += 1;
    try {
      const currentAction = await api<PendingPayload>("/pending-action");
      if (currentAction.pending_action)
        throw new Error("当前会话已有待确认操作，请先处理后再提交新的申请。");
      if (currentAction.enabled === false)
        throw new Error("当前尚未启用敏感操作确认，暂时无法提交申请。");
      const data = await api<OrderActionPayload>(
        `/orders/${orderId}/${kind}-request`,
        { method: "POST", ...(body ? { body: JSON.stringify(body) } : {}) },
      );
      if (!data.pending_action)
        throw new Error("未获得待确认内容，请刷新状态后核对。");
      setPending(data.pending_action);
      setPendingReady(true);
      setResult(
        `已提交待确认申请。${data.feishu_instance_code ? "本次已创建飞书审批实例。" : "请核对业务内容后决定是否执行。"}`,
      );
      return data;
    } catch (error) {
      setError(errorMessage(error));
      throw error;
    } finally {
      locked.current = false;
      setBusy(false);
      await refresh();
    }
  }

  return (
    <WorkspaceContext.Provider
      value={{
        sessionId,
        sessions,
        messages,
        pending,
        logs,
        approvalsEnabled,
        pendingReady,
        loading,
        busy,
        sending,
        error: error || refreshError,
        result,
        clearError: () => {
          setError("");
          setRefreshError("");
        },
        refresh,
        newSession: () => switchSession(),
        activate: switchSession,
        deleteSession,
        send,
        decide,
        updateBookingDates,
        requestOrder,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
}
export function useWorkspace() {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error("工作台上下文未初始化");
  return context;
}
