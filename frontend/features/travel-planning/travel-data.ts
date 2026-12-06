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
export type SavedTravelPlan = { id: number; created_time: string; plan: TravelPlan };
export type SavedTravelPlanSummary = {
  id: number; title: string; origin: string; destination: string; days: number;
  traveler_count: number; total: number; created_time: string;
};
export type SavedTravelPlanList = {
  plans: SavedTravelPlanSummary[];
  pagination: { page: number; page_size: number; total: number };
};
export type TravelSaveState = {
  status: "idle" | "pending" | "declined" | "saving" | "error" | "saved";
  error: string; savedId: number | null;
};

export function createTravelSaveKey(random: Pick<Crypto, "getRandomValues"> & Partial<Pick<Crypto, "randomUUID">> = globalThis.crypto): string {
  if (typeof random.randomUUID === "function") return random.randomUUID();
  const bytes = random.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function createTravelPlanSaver(
  send: (payload: { save_key: string; plan: TravelPlan }, signal: AbortSignal) => Promise<SavedTravelPlan>,
  onChange: (state: TravelSaveState) => void,
  createKey: () => string = createTravelSaveKey,
) {
  let state: TravelSaveState = { status: "idle", error: "", savedId: null };
  let snapshot: { save_key: string; plan: TravelPlan } | null = null;
  let revision = 0;
  let request: AbortController | null = null;
  function update(status: TravelSaveState["status"], error = "", savedId: number | null = null) {
    state = { status, error, savedId };
    onChange(state);
  }
  function cancel() {
    revision++;
    request?.abort(); request = null;
    if (state.status === "saving") update("pending");
  }
  return {
    getState: () => state,
    setPlan(plan: TravelPlan) {
      cancel();
      // 独立持有接口快照，避免后续生成或外部修改影响保存重试。
      snapshot = { save_key: createKey(), plan: JSON.parse(JSON.stringify(plan)) as TravelPlan };
      update("pending");
    },
    reset() { cancel(); snapshot = null; update("idle"); },
    cancel,
    decline() { if (snapshot && state.status !== "saving" && state.status !== "saved") update("declined"); },
    async save() {
      if (!snapshot || state.status === "saving" || state.status === "saved") return;
      const current = ++revision;
      const controller = new AbortController();
      request = controller;
      update("saving");
      try {
        const saved = await send(snapshot, controller.signal);
        if (current === revision && !controller.signal.aborted) update("saved", "", saved.id);
      } catch (failure) {
        if (current === revision && !controller.signal.aborted)
          update("error", failure instanceof Error ? failure.message : "保存未完成，请重试。");
      } finally {
        if (current === revision) request = null;
      }
    },
  };
}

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
