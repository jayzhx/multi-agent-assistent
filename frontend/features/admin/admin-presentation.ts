type AdminStatus = { label: string; tone: "success" | "warning" | "danger" | "neutral" };

const statuses: Record<string, AdminStatus> = {
  active: { label: "已启用", tone: "success" },
  connected: { label: "连接正常", tone: "success" },
  completed: { label: "已完成", tone: "success" },
  success: { label: "成功", tone: "success" },
  succeeded: { label: "成功", tone: "success" },
  disabled: { label: "已停用", tone: "neutral" },
  disconnected: { label: "未连接", tone: "neutral" },
  pending: { label: "待处理", tone: "warning" },
  processing: { label: "处理中", tone: "warning" },
  connecting: { label: "连接中", tone: "warning" },
  not_checked: { label: "尚未检查", tone: "neutral" },
  unknown: { label: "未知", tone: "neutral" },
  failed: { label: "失败", tone: "danger" },
  error: { label: "错误", tone: "danger" },
};

export function adminStatus(value: unknown): AdminStatus {
  if (typeof value === "boolean") return { label: value ? "已启用" : "已停用", tone: value ? "success" : "neutral" };
  if (value === undefined || value === null || value === "") return { label: "—", tone: "neutral" };
  const label = String(value);
  return Object.hasOwn(statuses, label) ? statuses[label] : { label, tone: "neutral" };
}
