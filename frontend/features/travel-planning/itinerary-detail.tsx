"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowLeft, CalendarDays, Download, RefreshCw } from "lucide-react";
import { EmptyState, Notice, PageHeader, Spinner } from "../../components/ui";
import { api, ApiError, errorMessage } from "../../lib/api";
import { dateTime } from "../../lib/format";
import { useAuth } from "../auth/auth-provider";
import { TravelPlanResult } from "./travel-plan-result";
import { travelPlanFilename, travelPlanMarkdown } from "./travel-plan-markdown";
import type { SavedTravelPlan } from "./travel-data";
import "../route-planning/route-planning.css";
import "./travel-planning.css";
import "./itineraries.css";

export function ItineraryDetail({ id }: { id: string }) {
  const { user } = useAuth();
  const [data, setData] = useState<SavedTravelPlan | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [missing, setMissing] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setData(null); setError(""); setMissing(false); setLoading(true);
    if (!user?.id) { setLoading(false); return () => controller.abort(); }
    api<SavedTravelPlan>(`/travel-planning/saved-plans/${encodeURIComponent(id)}`, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setData(result); })
      .catch(failure => {
        if (controller.signal.aborted) return;
        if (failure instanceof ApiError && failure.status === 404) setMissing(true);
        else setError(errorMessage(failure));
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [user?.id, id, revision]);

  function exportMarkdown() {
    if (!data) return;
    const url = URL.createObjectURL(new Blob([travelPlanMarkdown(data)], { type: "text/markdown;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = travelPlanFilename(data.plan.title);
    document.body.appendChild(link);
    link.click();
    link.remove();
    // 延后释放，确保浏览器已开始读取下载内容。
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <div className="content-page itinerary-page itinerary-detail-page">
    <Link className="text-button itinerary-back" href="/itineraries"><ArrowLeft size={16} aria-hidden="true" />返回我的行程</Link>
    <PageHeader title="行程详情" description={data ? `保存于 ${dateTime(data.created_time)} · 已保存的方案快照` : "查看已保存的完整旅行方案。"}
      actions={!loading && data && <button type="button" className="button secondary" onClick={exportMarkdown}><Download size={17} aria-hidden="true" />导出为 Markdown</button>} />
    {loading ? <div className="panel loading-panel"><Spinner label="正在读取行程详情" /></div>
      : error ? <section className="panel inset"><Notice>{error}</Notice><button type="button" className="button secondary" onClick={() => setRevision(value => value + 1)}><RefreshCw size={16} aria-hidden="true" />重新读取行程</button></section>
        : missing ? <section className="panel"><EmptyState title="未找到这份行程" description="该行程不存在，或不属于当前登录账号。" icon={<CalendarDays size={30} aria-hidden="true" />} action={<Link className="button primary" href="/itineraries">返回我的行程</Link>} /></section>
          : data && <section className="panel itinerary-detail-panel" aria-label="已保存的行程快照"><TravelPlanResult key={`${user?.id}-${data.id}`} plan={data.plan} /></section>}
  </div>;
}
