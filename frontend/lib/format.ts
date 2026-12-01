export const orderTypeLabels: Record<string, string> = {
  flight: "国内航班",
  hotel: "酒店住宿",
  car: "租车服务",
  trip: "本地游",
};
export const statusLabels: Record<string, string> = {
  pending: "待处理",
  processing: "处理中",
  confirmed: "已确认",
  cancelled: "已取消",
  failed: "处理失败",
  succeeded: "已完成",
  approved: "已批准",
  rejected: "已拒绝",
};
export function statusLabel(status: string) {
  return statusLabels[status] ?? "未知状态";
}
export function dateTime(value: unknown, short = false): string {
  if (!value) return "暂未提供";
  const date = new Date(String(value));
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    ...(short ? {} : { year: "numeric", hour: "2-digit", minute: "2-digit" }),
  });
}
export function money(amount: number, currency: string): string {
  try {
    return new Intl.NumberFormat("zh-CN", {
      style: "currency",
      currency,
    }).format(amount / 100);
  } catch {
    return `${currency} ${(amount / 100).toFixed(2)}`;
  }
}
export function textValue(value: unknown): string {
  if (value === undefined || value === null || value === "") return "暂未提供";
  return Array.isArray(value) ? value.map(String).join("、") : String(value);
}
