import type { BookingAction, ChatStreamEvent } from "./types";

export const LOGIN_EXPIRED_MESSAGE = "登录已过期，请重新登录";

export class ApiError extends Error {
  status: number;
  details?: unknown;
  constructor(message: string, status = 0, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.details = details;
  }
}

function readableError(value: unknown): string {
  if (typeof value === "string") return value;
  if (Array.isArray(value))
    return value
      .map((item) => readableError(item))
      .filter(Boolean)
      .join("；");
  if (value && typeof value === "object") {
    const error = value as Record<string, unknown>;
    return readableError(error.message ?? error.msg ?? "");
  }
  return "";
}

let sessionQueue: Promise<unknown> = Promise.resolve();

export function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  // 当前后端通过 Cookie 选择会话，相关请求按顺序执行，防止旧响应写回旧 Cookie。
  const sessionBound =
    path === '/session' || path.startsWith('/auth/') ||
    (options.method === 'DELETE' && path.startsWith('/sessions/')) ||
    (options.method === 'POST' && /^\/(sessions(?:\/|$)|chat$|approve-action$|reject-action$|pending-action\/booking-dates$|orders\/[^/]+\/[^/]+-request$)/.test(path));
  if (!sessionBound) return fetchApi<T>(path, options);
  const request = sessionQueue.then(() => fetchApi<T>(path, options));
  sessionQueue = request.catch(() => undefined);
  return request;
}

export function streamChat(message: string, onEvent: (event: ChatStreamEvent) => void, action?: BookingAction): Promise<void> {
  // 整段流占用会话队列，防止回复途中其他请求切换 Cookie。
  const request = sessionQueue.then(() => fetchApi<void>("/chat/stream", {
    method: "POST", body: JSON.stringify({ message, booking_action: action }),
    headers: { Accept: "text/event-stream" },
  }, onEvent));
  sessionQueue = request.catch(() => undefined);
  return request;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function hasStrings(record: Record<string, unknown>, keys: string[]) {
  return keys.every((key) => typeof record[key] === "string");
}

function isTextList(value: unknown) {
  return Array.isArray(value) && value.every((entry) => typeof entry === "string");
}

function isProduct(value: unknown) {
  return value === "flight" || value === "train" || value === "hotel";
}

function validTravelResult(value: unknown) {
  return isRecord(value) && hasStrings(value, ["search_id", "queried_at", "expires_at", "raw_text"]) &&
    (value.source === "meituan" || value.source === "rolling") && isProduct(value.product_type) && isRecord(value.query) &&
    Array.isArray(value.candidates) && value.candidates.every((candidate) =>
      isRecord(candidate) && hasStrings(candidate, ["candidate_id", "title", "source_url", "raw_price"]) &&
      candidate.product_type === value.product_type &&
      ["per_person", "per_room_night", "per_room_stay"].some((basis) => basis === candidate.price_basis) &&
      (candidate.price === null || typeof candidate.price === "string") && typeof candidate.bookable === "boolean" &&
      isTextList(candidate.blocking_reasons) && isRecord(candidate.details));
}

function validBookingDraft(value: unknown) {
  return isRecord(value) && hasStrings(value, ["draft_id", "search_id", "candidate_id", "title", "source_url", "expires_at"]) &&
    isProduct(value.product_type) && typeof value.revision === "number" && Number.isInteger(value.revision) && value.revision >= 1 &&
    (value.product_id === null || typeof value.product_id === "number") &&
    (value.total_amount === null || typeof value.total_amount === "string") &&
    typeof value.ready === "boolean" && (value.submitted === undefined || typeof value.submitted === "boolean") &&
    isTextList(value.missing_fields) && isRecord(value.details);
}

async function readChatStream(response: Response, onEvent: (event: ChatStreamEvent) => void) {
  if (!response.body || !response.headers.get("content-type")?.includes("text/event-stream"))
    throw new ApiError("未获得有效的流式回复，请刷新会话核对结果。");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let boundary: RegExpExecArray | null;
      while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
        const frame = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        const data = frame.split(/\r?\n/).filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trimStart()).join("\n");
        if (!data) continue;
        const event = JSON.parse(data) as ChatStreamEvent;
        if (event.type === "error") throw new ApiError(event.message);
        if ((event.type === "delta" && typeof event.content !== "string") ||
            (event.type === "done" && typeof event.response !== "string") ||
            (event.type === "step" && (typeof event.id !== "string" || typeof event.title !== "string" || !["running", "completed", "failed", "waiting"].includes(event.status))) ||
            (event.type === "travel_results" && !validTravelResult(event.result_set)) ||
            (event.type === "booking_draft" && !validBookingDraft(event.draft)))
          throw new ApiError("流式回复格式异常，请刷新会话核对结果。");
        onEvent(event);
        if (event.type === "done") return;
      }
      if (done) throw new ApiError("回复连接已中断，请刷新会话核对结果。");
    }
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError("回复连接已中断，请刷新会话核对结果。");
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

async function fetchApi<T>(path: string, options: RequestInit, onEvent?: (event: ChatStreamEvent) => void): Promise<T> {
  // 只读请求可安全超时；业务写入不自动中断或重发，避免重复预订。
  const timeout = !options.method || options.method === 'GET' ? AbortSignal.timeout(15000) : null;
  const signal = timeout ? (options.signal ? AbortSignal.any([options.signal, timeout]) : timeout) : options.signal;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...options,
      signal,
      credentials: "include",
      cache: "no-store",
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...options.headers,
      },
    });
  } catch (error) {
    if (timeout?.aborted && !options.signal?.aborted) throw new ApiError('读取服务超时，请稍后刷新状态。');
    if (error instanceof Error && error.name === "AbortError") throw error;
    throw new ApiError("暂时无法连接服务，请检查网络后重试。");
  }
  if (
    response.status === 401 &&
    path !== "/auth/login" &&
    path !== "/auth/register"
  ) {
    if (typeof window !== "undefined" && !path.startsWith("/auth/")) {
      window.dispatchEvent(new Event("travel:unauthorized"));
    }
    throw new ApiError(LOGIN_EXPIRED_MESSAGE, response.status);
  }
  if (onEvent && response.ok) {
    await readChatStream(response, onEvent);
    return undefined as T;
  }
  let data: Record<string, unknown>;
  try {
    data = await response.json();
  } catch {
    if (timeout?.aborted) throw new ApiError('读取服务超时，请稍后刷新状态。', response.status);
    throw new ApiError("服务暂时不可用，请稍后重试。", response.status);
  }
  if (!data || typeof data !== "object" || Array.isArray(data))
    throw new ApiError("服务返回了无法识别的数据，请重试。", response.status);
  if (!response.ok || data.error) {
    throw new ApiError(
      readableError(data.error ?? data.detail) ||
        `请求未完成（${response.status}），请重试。`,
      response.status,
      data.detail ?? data.error,
    );
  }
  return data as T;
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "请求未完成，请稍后重试。";
}
