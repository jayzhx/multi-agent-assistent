"use client";

import { useEffect, useRef, useState } from "react";
import { MapPinned, RefreshCw } from "lucide-react";
import { api, errorMessage } from "../../lib/api";
import { Spinner } from "../../components/ui";
import type { PlannedRoute, PlaceDetail } from "./route-data";

interface MapConfig {
  configured: boolean;
  js_api_key: string;
  service_host: string;
}
interface MapOverlay { readonly CLASS_NAME?: string }
interface MapInstance {
  add(overlays: MapOverlay[]): void;
  remove(overlays: MapOverlay[]): void;
  setFitView(overlays: MapOverlay[], immediately?: boolean, padding?: number[]): void;
  setMapStyle(style: string): void;
  destroy(): void;
}
interface AMapSdk {
  Map: new (container: HTMLElement, options: Record<string, unknown>) => MapInstance;
  Marker: new (options: Record<string, unknown>) => MapOverlay;
  Polyline: new (options: Record<string, unknown>) => MapOverlay;
}
type MapWindow = Window & {
  AMap?: AMapSdk;
  _AMapSecurityConfig?: { serviceHost: string };
  __routePlanningAMapReady?: () => void;
};

let sdkPromise: Promise<AMapSdk> | null = null;

function loadMapSdk(config: MapConfig): Promise<AMapSdk> {
  const target = window as MapWindow;
  if (target.AMap?.Map) return Promise.resolve(target.AMap);
  if (sdkPromise) return sdkPromise;
  target._AMapSecurityConfig = { serviceHost: new URL(config.service_host, window.location.origin).href };
  sdkPromise = new Promise<AMapSdk>((resolve, reject) => {
    const script = document.createElement("script");
    let finished = false;
    const timer = window.setTimeout(() => finish(new Error("地图加载超时，请检查网络后重试。")), 20000);
    function finish(error?: Error) {
      if (finished) return;
      finished = true;
      window.clearTimeout(timer);
      delete target.__routePlanningAMapReady;
      script.onerror = null;
      if (error || !target.AMap?.Map) {
        script.remove();
        reject(error ?? new Error("地图未能初始化，请稍后重试。"));
      } else resolve(target.AMap);
    }
    target.__routePlanningAMapReady = () => finish();
    script.async = true;
    script.src = `https://webapi.amap.com/maps?${new URLSearchParams({ v: "2.0", key: config.js_api_key, callback: "__routePlanningAMapReady" })}`;
    script.onerror = () => finish(new Error("地图服务连接失败，请检查网络后重试。"));
    document.head.append(script);
  }).catch(error => { sdkPromise = null; throw error; });
  return sdkPromise;
}

export default function RouteMap({ route, origin, destination }: {
  route: PlannedRoute | null;
  origin: PlaceDetail | null;
  destination: PlaceDetail | null;
}) {
  const container = useRef<HTMLDivElement>(null);
  const instance = useRef<{ map: MapInstance; sdk: AMapSdk; overlays: MapOverlay[] } | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let disposed = false;
    const controller = new AbortController();
    let observer: MutationObserver | undefined;
    setReady(false); setError("");
    async function initialize() {
      try {
        const config = await api<MapConfig>("/route-planning/config", { signal: controller.signal });
        if (!config.configured || !config.js_api_key) throw new Error("地图配置未完成，请联系管理员。路线查询仍可正常使用。");
        const sdk = await loadMapSdk(config);
        if (disposed || !container.current) return;
        const map = new sdk.Map(container.current, { zoom: 4, center: [105, 35], resizeEnable: true, viewMode: "2D" });
        instance.current = { map, sdk, overlays: [] };
        const syncTheme = () => map.setMapStyle(document.documentElement.dataset.theme === "dark" ? "amap://styles/dark" : "amap://styles/normal");
        syncTheme();
        observer = new MutationObserver(syncTheme);
        observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
        setReady(true);
      } catch (error) {
        if (!disposed && !controller.signal.aborted) setError(errorMessage(error));
      }
    }
    void initialize();
    return () => {
      disposed = true; controller.abort(); observer?.disconnect();
      instance.current?.map.destroy(); instance.current = null;
    };
  }, [revision]);
  useEffect(() => {
    const current = instance.current;
    if (!ready || !current) return;
    const { map, sdk } = current;
    map.remove(current.overlays);
    const overlays: MapOverlay[] = [];
    if (origin && destination) {
      overlays.push(new sdk.Marker({ position: origin.location, title: "出发地", label: { content: "起点", direction: "top" } }));
      overlays.push(new sdk.Marker({ position: destination.location, title: "目的地", label: { content: "终点", direction: "top" } }));
    }
    for (const segment of route?.segments ?? []) {
      if (segment.path.length < 2) continue;
      const walking = segment.type === "walking";
      overlays.push(new sdk.Polyline({ path: segment.path, strokeColor: walking ? "#64748b" : "#2563eb", strokeWeight: walking ? 5 : 7,
        strokeOpacity: 0.95, strokeStyle: walking ? "dashed" : "solid", lineJoin: "round", lineCap: "round", showDir: !walking,
        isOutline: true, outlineColor: "#ffffff", borderWeight: 1 }));
    }
    current.overlays = overlays;
    if (overlays.length) { map.add(overlays); map.setFitView(overlays, false, [65, 45, 65, 45]); }
  }, [ready, route, origin, destination]);
  return (
    <section className="route-map-panel panel" aria-label="路线地图">
      <div className="route-map-toolbar"><span><MapPinned size={17} aria-hidden="true" />路线地图</span><small>高德地图</small></div>
      <div className="route-map-canvas" ref={container} aria-label={route ? "当前所选方案的路线地图" : "请先选择起终点并规划路线"} />
      {!ready && !error && <div className="route-map-status"><Spinner label="正在加载地图" /></div>}
      {error && <div className="route-map-status route-map-error" role="alert"><MapPinned size={32} aria-hidden="true" /><strong>地图暂时无法显示</strong><p>{error}</p><button className="button secondary" type="button" onClick={() => setRevision(value => value + 1)}><RefreshCw size={16} aria-hidden="true" />重新加载地图</button></div>}
      {ready && !route && <p className="route-map-hint">选择起终点后，在这里查看路线</p>}
      {ready && route && <div className="route-map-legend"><span><i />出行路线</span><span><i className="is-walking" />步行路段</span></div>}
      {ready && route && !route.segments.some(segment => segment.path.length > 1) && <p className="route-map-hint">该方案暂未提供可绘制的路线，详细指引见方案列表。</p>}
    </section>
  );
}
