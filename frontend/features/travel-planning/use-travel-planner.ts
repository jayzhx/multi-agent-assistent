"use client";

import { useEffect, useRef, useState } from "react";
import { api, errorMessage } from "../../lib/api";
import { createTravelPlanSaver, initialTravelDraft, validateTravelDraft, type SavedTravelPlan, type TravelDraft, type TravelErrors, type TravelPlan, type TravelSaveState } from "./travel-data";

export function useTravelPlanner(userId: number | undefined, sessionId: string) {
  const [draft, setDraft] = useState(initialTravelDraft);
  const [cities, setCities] = useState<string[]>([]);
  const [citiesLoading, setCitiesLoading] = useState(true);
  const [citiesError, setCitiesError] = useState("");
  const [revision, setRevision] = useState(0);
  const [errors, setErrors] = useState<TravelErrors>({});
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<TravelPlan | null>(null);
  const [editing, updateEditing] = useState(true);
  const [saveState, setSaveState] = useState<TravelSaveState>({ status: "idle", error: "", savedId: null });
  const [saver] = useState(() => createTravelPlanSaver((payload, signal) => api<SavedTravelPlan>("/travel-planning/saved-plans", {
    method: "POST", signal, body: JSON.stringify(payload),
  }), setSaveState));
  const generation = useRef(0);
  const request = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setCities([]); setCitiesError(""); setCitiesLoading(true);
    if (!userId) { setCitiesLoading(false); return () => controller.abort(); }
    api<{ cities: string[] }>("/travel-planning/cities", { signal: controller.signal })
      .then(data => {
        if (!Array.isArray(data.cities) || data.cities.some(city => typeof city !== "string")) throw new Error("城市列表格式异常，请重试。");
        if (!controller.signal.aborted) setCities(data.cities);
      })
      .catch(failure => { if (!controller.signal.aborted) setCitiesError(errorMessage(failure)); })
      .finally(() => { if (!controller.signal.aborted) setCitiesLoading(false); });
    return () => controller.abort();
  }, [userId, revision]);

  useEffect(() => {
    generation.current++;
    request.current?.abort(); request.current = null;
    saver.reset();
    setDraft(initialTravelDraft()); setResult(null); setErrors({}); setError(""); setLoading(false); updateEditing(true);
    return () => { generation.current++; request.current?.abort(); request.current = null; saver.reset(); };
  }, [userId, sessionId, saver]);

  function setEditing(value: boolean) {
    if (value) saver.cancel();
    updateEditing(value);
  }

  function change(field: keyof TravelDraft, value: string) {
    setDraft(previous => ({ ...previous, [field]: value }));
    setErrors(previous => ({ ...previous, [field]: undefined }));
    setError("");
  }

  async function generate() {
    if (request.current || citiesLoading || citiesError || !cities.length) return;
    const validation = validateTravelDraft(draft, cities);
    setErrors(validation.errors);
    if (!validation.payload) return;
    saver.cancel();
    const controller = new AbortController();
    const current = ++generation.current;
    request.current = controller;
    const timer = window.setTimeout(() => controller.abort("timeout"), 225000);
    setLoading(true); setError("");
    try {
      const data = await api<TravelPlan>("/travel-planning/plans", {
        method: "POST", signal: controller.signal, body: JSON.stringify(validation.payload),
      });
      if (generation.current === current && !controller.signal.aborted) { saver.setPlan(data); setResult(data); updateEditing(false); }
    } catch (failure) {
      if (generation.current === current) setError(controller.signal.reason === "timeout" ? "方案生成超时，填写内容已保留，请重试。" : errorMessage(failure));
    } finally {
      window.clearTimeout(timer);
      if (generation.current === current) { request.current = null; setLoading(false); }
    }
  }

  return { draft, change, cities, citiesLoading, citiesError, reloadCities: () => setRevision(value => value + 1),
    errors, error, loading, result, editing, setEditing, generate, saveState,
    save: () => { if (userId && !loading && result) return saver.save(); }, declineSave: () => saver.decline() };
}

export type TravelPlanner = ReturnType<typeof useTravelPlanner>;
