export const orderTypeLabels: Record<string, string> = {
  flight: "国内航班",
  train: "高铁火车",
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
  let text = String(value);
  // 国内业务中没有时区的日期时间也按北京时间解释。
  if (/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(text) && !/(?:Z|[+-]\d{2}:?\d{2})$/i.test(text))
    text = text.replace(" ", "T") + "+08:00";
  const date = new Date(text);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    hourCycle: "h23",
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
  if (value === undefined || value === null || value === "" || (Array.isArray(value) && value.length === 0)) return "暂未提供";
  return Array.isArray(value) ? value.map(String).join("、") : String(value);
}

function priceValue(value: unknown) {
  return (typeof value === "number" || (typeof value === "string" && value.trim())) && Number.isFinite(Number(value))
    ? money(Number(value))
    : "暂未提供";
}

export function orderSourceLabel(snapshot: unknown) {
  if (!snapshot || typeof snapshot !== "object") return undefined;
  const { source, is_simulated } = snapshot as Record<string, unknown>;
  if (is_simulated === true) return "本地模拟订单";
  if (source === "meituan") return "美团";
}

export function orderDetailRows(order: {
  order_type: string; detail: Record<string, unknown> | null; booking_snapshot?: unknown;
}): [string, string][] {
  const ending: [string, string][] = [];
  const source = orderSourceLabel(order.booking_snapshot);
  if (source) ending.push(["预订方式", source]);
  if (source === "本地模拟订单" && (order.booking_snapshot as Record<string, unknown>).source === "meituan")
    ending.push(["报价来源", "美团"]);
  const detail = order.detail ?? {};
  if (order.order_type === "flight") return [
    ["航线", `${textValue(detail.departure_airport)} → ${textValue(detail.arrival_airport)}`],
    ["航班号", textValue(detail.flight_no)],
    ["起飞时间", dateTime(detail.departure_at)],
    ["到达时间", dateTime(detail.arrival_at)],
    ["乘机人", textValue(Array.isArray(detail.passengers) && detail.passengers.length ? detail.passengers : detail.passenger_name)],
    ["舱位", textValue(detail.cabin_class)],
    ["单价", priceValue(detail.unit_price)],
    ["联系电话", textValue(detail.passenger_phone)],
    ["乘客编号", textValue(detail.passenger_no)],
    ["座位号", textValue(detail.seat_no)],
    ["票务状态", textValue(detail.ticket_status)],
    ...ending,
  ];
  if (order.order_type === "train") return [
    ["车次", textValue(detail.train_no)],
    ["列车类型", textValue(detail.train_type)],
    ["区间", `${textValue(detail.departure_station)} → ${textValue(detail.arrival_station)}`],
    ["发车时间", dateTime(detail.departure_at)],
    ["到站时间", dateTime(detail.arrival_at)],
    ["座席", textValue(detail.seat_type)],
    ["乘车人", textValue(detail.passengers)],
    ["单价", priceValue(detail.unit_price)],
    ["票务状态", textValue(detail.ticket_status)],
    ...ending,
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
    ...ending,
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
    ...ending,
  ];
}
