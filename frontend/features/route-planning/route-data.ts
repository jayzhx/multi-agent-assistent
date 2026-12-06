export type RouteMode = "driving" | "transit" | "walking" | "bicycling";

export const routeModes: { value: RouteMode; label: string }[] = [
  { value: "driving", label: "驾车" },
  { value: "transit", label: "公交／地铁" },
  { value: "walking", label: "步行" },
  { value: "bicycling", label: "骑行" },
];

export interface Place {
  id: string;
  name: string;
  address: string;
  city: string;
}

export interface PlaceDetail extends Place {
  location: [number, number];
}

export interface RouteStep {
  instruction: string;
  distance: number;
  duration: number | null;
  type: RouteMode;
  line_name: string | null;
  stops: number | null;
}

export interface PlannedRoute {
  id: string;
  label: string;
  distance: number;
  duration: number;
  cost: number | null;
  walking_distance: number | null;
  transfer_count: number | null;
  steps: RouteStep[];
  segments: { type: RouteMode; path: [number, number][] }[];
}

export interface RouteResult {
  mode: RouteMode;
  origin: PlaceDetail;
  destination: PlaceDetail;
  routes: PlannedRoute[];
}

export interface PointInputState {
  query: string;
  place: Place | null;
}

export function displayDistance(meters: number | null): string {
  if (meters === null || !Number.isFinite(meters) || meters < 0) return "--";
  return meters < 1000 ? `${Math.round(meters)} 米` : `${Number((meters / 1000).toFixed(1))} 公里`;
}

export function displayDuration(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0) return "--";
  if (seconds < 60) return "不足 1 分钟";
  const minutes = Math.ceil(seconds / 60);
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const rest = minutes % 60;
  return [days ? `${days} 天` : "", hours ? `${hours} 小时` : "", rest ? `${rest} 分钟` : ""].filter(Boolean).join(" ");
}

export function displayCost(cost: number | null): string {
  return cost === null || !Number.isFinite(cost) || cost < 0 ? "暂无费用信息" : `¥${cost.toFixed(2)}`;
}
