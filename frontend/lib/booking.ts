import type { BookingDraft, OrderType } from "./types";

export function parseNames(value: unknown) {
  return String(value ?? "").split(/[\r\n、，,]/).map((name) => name.trim()).filter(Boolean);
}

export function validPassengerPhone(value: string) {
  const phone = value.trim();
  const digits = phone.replace(/\D/g, "").length;
  return /^\+?[0-9][0-9 ()-]{5,23}[0-9]$/.test(phone) && digits >= 7 && digits <= 15;
}

export function latestDraftLocations(messages: { booking_drafts?: BookingDraft[] }[]) {
  const locations = new Map<string, { draft: BookingDraft; messageIndex: number }>();
  messages.forEach((message, messageIndex) => {
    for (const draft of message.booking_drafts ?? []) {
      if ((locations.get(draft.draft_id)?.draft.revision ?? 0) <= draft.revision)
        locations.set(draft.draft_id, { draft, messageIndex });
    }
  });
  return locations;
}

export function sourceHref(value: unknown) {
  if (typeof value !== "string") return undefined;
  try {
    const url = new URL(value);
    if (url.protocol === "http:" || url.protocol === "https:") return url.href;
  } catch {
    return undefined;
  }
}

export function orderUpdateBody(type: OrderType, form: Record<string, unknown>) {
  const draftId = String(form.draft_id ?? "").trim();
  const hasDraft = draftId || String(form.draft_revision ?? "").trim() !== "";
  if (hasDraft) {
    const revision = Number(form.draft_revision);
    if (!draftId || !Number.isSafeInteger(revision) || revision < 1)
      throw new Error("请填写有效的草稿 ID 和版本。");
    return { draft_id: draftId, draft_revision: revision };
  }
  if (type === "flight" || type === "train") {
    const field = type === "train" ? "new_train_id" : "new_flight_id";
    const id = Number(form[field]);
    if (!Number.isSafeInteger(id) || id < 1)
      throw new Error(type === "train" ? "请填写有效的目标火车产品 ID。" : "请填写有效的目标航班产品 ID。");
    const passengers = parseNames(form.passengers);
    return { [field]: id, ...(passengers.length ? { passengers } : {}) };
  }
  const { start_date, end_date } = form;
  if (typeof start_date !== "string" || !start_date || typeof end_date !== "string" || end_date <= start_date)
    throw new Error("请选择有效的开始日期和结束日期，结束日期须晚于开始日期。");
  if (type !== "hotel") return { start_date, end_date };

  const details: Record<string, number | string[]> = {};
  for (const field of ["room_count", "adult_count", "child_count"]) {
    if (form[field] == null || form[field] === "") continue;
    const count = Number(form[field]);
    if (!Number.isInteger(count) || count < (field === "child_count" ? 0 : 1) || count > 99)
      throw new Error("房间数或人数超出有效范围。");
    details[field] = count;
  }
  const guests = parseNames(form.guest_names);
  if (guests.length) details.guest_names = guests;
  return { start_date, end_date, ...details };
}
