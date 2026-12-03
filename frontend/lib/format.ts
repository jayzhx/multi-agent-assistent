export const orderTypeLabels: Record<string, string> = {
  flight: "国内航班",
  hotel: "酒店住宿",
  car: "租车服务",
};
export const statusLabels: Record<string, string> = {
  1: "待审批",
  2: "预订中",
  3: "已确认",
  4: "已取消",
  5: "处理失败",
  pending: "待处理",
  processing: "处理中",
  confirmed: "已确认",
  cancelled: "已取消",
  failed: "处理失败",
  succeeded: "已完成",
  approved: "已批准",
  rejected: "已拒绝",
};
export function statusLabel(status: string | number) {
  return statusLabels[status] ?? "未知状态";
}
export function adminCellLabel(item: Record<string, unknown>, key: string): unknown {
  const value = item[key];
  if (key === "roles") return value === 1 ? "管理员" : value === 2 ? "普通用户" : value;
  if (key === "status" && typeof value === "number") {
    if (item.order_type) return statusLabel(value);
    if (item.username) return value === 1 ? "已启用" : value === 2 ? "已停用" : value;
  }
  return value;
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
export function money(amount: number): string {
  return new Intl.NumberFormat("zh-CN", {
    style: "currency",
    currency: "CNY",
  }).format(amount);
}
export function textValue(value: unknown): string {
  if (value === undefined || value === null || value === "") return "暂未提供";
  return Array.isArray(value) ? value.map(String).join("、") : String(value);
}

export function orderDetailRows(order: { order_type: string; detail: Record<string, unknown> | null }): [string, string][] {
  const detail = order.detail ?? {};
  if (order.order_type === "flight") return [
    ["航线", `${textValue(detail.departure_airport)} → ${textValue(detail.arrival_airport)}`],
    ["航班号", textValue(detail.flight_no)],
    ["起飞时间", dateTime(detail.departure_at)],
    ["到达时间", dateTime(detail.arrival_at)],
    ["乘机人", textValue(detail.passenger_name)],
    ["联系电话", textValue(detail.passenger_phone)],
    ["乘客编号", textValue(detail.passenger_no)],
    ["座位号", textValue(detail.seat_no)],
    ["票务状态", textValue(detail.ticket_status)],
  ];
  if (order.order_type === "hotel") return [
    ["酒店", textValue(detail.hotel_name)],
    ["房型", textValue(detail.room_type)],
    ["入住日期", textValue(detail.checkin_date)],
    ["退房日期", textValue(detail.checkout_date)],
    ["房间数", textValue(detail.room_count)],
    ["成人人数", textValue(detail.adult_count)],
    ["儿童人数", textValue(detail.child_count)],
    ["入住人", textValue(detail.guest_names)],
    ["特殊要求", textValue(detail.special_requests)],
  ];
  return [
    ["车辆", textValue(detail.product_name)],
    ["驾驶人", textValue(detail.driver_name)],
    ["驾驶人电话", textValue(detail.driver_phone)],
    ["取车地点", textValue(detail.pickup_location)],
    ["还车地点", textValue(detail.return_location)],
    ["取车时间", dateTime(detail.pickup_at)],
    ["还车时间", dateTime(detail.return_at)],
    ["租用天数", textValue(detail.day_counts)],
  ];
}
