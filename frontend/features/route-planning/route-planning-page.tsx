"use client";

import { Form } from "../../components/form";
import { Card } from "antd";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowDownUp, ArrowRight, Bike, BusFront, CarFront, ChevronDown, Clock3, Footprints, MapPin, Route, Search } from "lucide-react";
import { Notice, Spinner } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import { PlaceInput } from "./place-input";
import { displayCost, displayDistance, displayDuration, routeModes, type PointInputState, type RouteMode, type RouteResult } from "./route-data";
import "./route-planning.css";

const RouteMap = dynamic(() => import("./route-map"), { ssr: false, loading: () => <div className="route-map-placeholder panel"><Spinner label="正在准备地图" /></div> });
const modeIcons = { driving: CarFront, transit: BusFront, walking: Footprints, bicycling: Bike };

export function RoutePlanningPage() {
  const [origin, setOrigin] = useState<PointInputState>({ query: "", place: null });
  const [destination, setDestination] = useState<PointInputState>({ query: "", place: null });
  const [mode, setMode] = useState<RouteMode>("driving");
  const [result, setResult] = useState<RouteResult | null>(null);
  const [selected, setSelected] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const generation = useRef(0);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => { generation.current++; request.current?.abort(); }, []);
  function invalidate() {
    generation.current++; request.current?.abort();
    setResult(null); setSelected(0); setLoading(false); setError("");
  }
  async function plan(nextMode = mode) {
    if (!origin.place || !destination.place) return;
    invalidate();
    if (origin.place.id === destination.place.id) { setError("出发地和目的地相同，请重新选择。"); return; }
    const current = generation.current;
    const controller = new AbortController();
    request.current = controller;
    const timer = window.setTimeout(() => controller.abort("timeout"), 40000);
    setLoading(true);
    try {
      const data = await api<RouteResult>("/route-planning/routes", { method: "POST", signal: controller.signal,
        body: JSON.stringify({ origin_id: origin.place.id, destination_id: destination.place.id, mode: nextMode }) });
      if (!controller.signal.aborted && generation.current === current) { setResult(data); setSelected(0); }
    } catch (error) {
      if (generation.current === current && (!controller.signal.aborted || controller.signal.reason === "timeout"))
        setError(controller.signal.reason === "timeout" ? "路线查询超时，请稍后重试。" : errorMessage(error));
    } finally {
      window.clearTimeout(timer);
      if (generation.current === current) setLoading(false);
    }
  }
  function submit(event: FormEvent) { event.preventDefault(); void plan(); }
  const route = result?.routes[selected] ?? null;
  const selectedLabel = routeModes.find(item => item.value === mode)?.label;
  return (
    <div className="content-page route-planning-page">
      <div className="route-planning-layout">
        <div className="panel route-planning-sidebar">
          <Form className="route-search-panel" onSubmit={submit} aria-label="路线查询">
            <h2><Route size={20} aria-hidden="true" />规划你的路线</h2>
            <div className="route-mode-options" role="group" aria-label="出行方式">
              {routeModes.map(item => { const Icon = modeIcons[item.value]; return <button key={item.value} type="button" aria-pressed={mode === item.value}
                className={mode === item.value ? "is-selected" : ""} onClick={() => {
                  if (mode === item.value) return;
                  setMode(item.value);
                  if (origin.place && destination.place) void plan(item.value); else invalidate();
                }}><Icon size={20} aria-hidden="true" /><span>{item.label}</span></button>; })}
            </div>
            <div className="route-point-inputs">
              <PlaceInput label="出发地" value={origin} onChange={value => { invalidate(); setOrigin(value); }} />
              <button type="button" className="button icon-button route-swap-button" aria-label="交换起终点" title="交换起终点"
                onClick={() => { invalidate(); setOrigin(destination); setDestination(origin); }}><ArrowDownUp size={17} aria-hidden="true" /></button>
              <PlaceInput label="目的地" value={destination} onChange={value => { invalidate(); setDestination(value); }} />
            </div>
            <p className="route-search-helper">输入地点名称后，请从候选列表中选择。</p>
            <button className="button primary route-submit" type="submit" disabled={!origin.place || !destination.place || loading}>
              {loading ? <Spinner label="正在规划路线" /> : <><Search size={17} aria-hidden="true" />开始规划</>}
            </button>
          </Form>
          <div aria-live="polite" aria-atomic="true" className="sr-only">{loading ? "正在查询路线" : result ? `已找到 ${result.routes.length} 个${selectedLabel}方案` : ""}</div>
          <section className="route-results-panel" aria-label="路线方案">
            <div className="route-results-heading"><h2>路线方案{result && result.routes.length > 0 && <span>{result.routes.length}</span>}</h2>{result && result.routes.length > 0 && <small>预计耗时仅供参考</small>}</div>
            <div className="route-results-content" role="region" aria-label="路线方案列表" tabIndex={0}>
              {error && <Notice>{error}</Notice>}
              {loading && <div className="route-results-empty"><Spinner label="正在寻找合适的路线" /><p>正在查询距离、耗时和详细指引…</p></div>}
              {!loading && !result && !error && <div className="route-results-empty"><span className="route-empty-icon"><MapPin size={20} aria-hidden="true" /></span><h3>选择起终点并开始规划</h3><p>路线方案、预计耗时和分步指引将在这里显示。</p></div>}
              {!loading && result && !result.routes.length && <div className="route-results-empty"><Route size={24} aria-hidden="true" /><h3>暂未找到可用路线</h3><p>这两个地点之间暂无{selectedLabel}方案，请更换出行方式或调整起终点。</p></div>}
              {!loading && result && result.routes.length > 0 && <div className="route-results">
                {result.routes.map((item, index) => <Card className={`route-result-card${selected === index ? " is-selected" : ""}`} styles={{ body: { padding: 0 } }} key={item.id}>
                  <button type="button" className="route-result-select" aria-pressed={selected === index} onClick={() => setSelected(index)} aria-label={`选择${item.label}`}>
                    <span className="route-result-label">{item.label}{index === 0 && <small>首选方案</small>}</span>
                    <span className="route-result-metrics"><strong><Clock3 size={17} aria-hidden="true" />{displayDuration(item.duration)}</strong><span>{displayDistance(item.distance)}</span></span>
                    {result.mode === "transit" && <span className="route-transit-summary">{item.transfer_count !== null && <span>{item.transfer_count ? `换乘 ${item.transfer_count} 次` : "无需换乘"}</span>}{item.walking_distance !== null && <span>步行 {displayDistance(item.walking_distance)}</span>}{item.cost !== null && <span>票价参考 {displayCost(item.cost)}</span>}</span>}
                    {result.mode === "driving" && item.cost !== null && <span className="route-transit-summary">过路费参考 {displayCost(item.cost)}</span>}
                  </button>
                  {selected === index && <div className="route-result-details">
                    <p className="route-result-endpoints"><span title={result.origin.address}>{result.origin.name}</span><ArrowRight size={14} aria-hidden="true" /><span title={result.destination.address}>{result.destination.name}</span></p>
                    <details key={item.id}><summary>分步指引 <span>{item.steps.length} 步<ChevronDown size={15} aria-hidden="true" /></span></summary>
                      <ol className="route-step-list">{item.steps.map((step, stepIndex) => { const Icon = modeIcons[step.type]; return <li key={stepIndex}>
                        <span className="route-step-icon"><Icon size={15} aria-hidden="true" /></span><div>{step.line_name && <strong>{step.line_name}</strong>}<p>{step.instruction}</p><small>{displayDistance(step.distance)}{step.duration !== null ? ` · ${displayDuration(step.duration)}` : ""}{step.stops !== null ? ` · ${step.stops} 站` : ""}</small></div>
                      </li>; })}</ol>
                    </details>
                  </div>}
                </Card>)}
                <p className="route-data-attribution">路线数据由高德地图提供，实际通行请以现场情况为准。</p>
              </div>}
            </div>
          </section>
        </div>
        <RouteMap route={route} origin={result?.origin ?? null} destination={result?.destination ?? null} />
      </div>
    </div>
  );
}
