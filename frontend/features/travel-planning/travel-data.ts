import type { PlaceDetail, PlannedRoute, RouteMode } from "../route-planning/route-data";

export type TravelDraft = { origin: string; destination: string; days: string; traveler_count: string; budget: string };
export type TravelRequest = { origin: string; destination: string; days: number; traveler_count: number; budget: number };
export type TravelErrors = Partial<Record<keyof TravelDraft, string>>;
export type TravelLeg = {
  origin: PlaceDetail; destination: PlaceDetail; mode: RouteMode;
  status: "ready" | "unavailable"; route: PlannedRoute | null; message: string;
};
export type TravelPlan = {
  request: TravelRequest;
  title: string; summary: string; transport: string;
  transport_options: { mode: "flight" | "high_speed_rail"; recommended: boolean; advice: string }[];
  days: {
    day: number; title: string;
    stops: { place: PlaceDetail; visit_minutes: number; note: string }[];
    legs: TravelLeg[]; dining: string; lodging: string;
  }[];
  budget: Record<"intercity" | "local_transport" | "lodging" | "dining" | "tickets" | "reserve" | "total" | "per_person" | "over_budget", number>;
  tips: string[]; sources: string[];
};

export function initialTravelDraft(): TravelDraft {
  return { origin: "", destination: "", days: "3", traveler_count: "2", budget: "" };
}

export function validateTravelDraft(draft: TravelDraft, cities: string[]): { payload: TravelRequest | null; errors: TravelErrors } {
  const errors: TravelErrors = {};
  const origin = draft.origin.trim();
  const destination = draft.destination.trim();
  if (!origin || origin.length > 100) errors.origin = "请填写出发城市，最多 100 个字符。";
  if (!cities.includes(destination)) errors.destination = "请选择知识库已有的目的地城市。";
  const days = Number(draft.days);
  const travelerCount = Number(draft.traveler_count);
  const budget = Number(draft.budget);
  if (!Number.isInteger(days) || days < 1 || days > 14) errors.days = "请填写 1～14 天。";
  if (!Number.isInteger(travelerCount) || travelerCount < 1 || travelerCount > 99) errors.traveler_count = "请填写 1～99 人。";
  if (!Number.isFinite(budget) || budget <= 0) errors.budget = "总预算必须大于零。";
  return { errors, payload: Object.keys(errors).length ? null : { origin, destination, days, traveler_count: travelerCount, budget } };
}
