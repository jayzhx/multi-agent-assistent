"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, CalendarDays, MapPin, UsersRound } from "lucide-react";
import { EmptyState, Notice, Pagination, Spinner } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import { dateTime, money } from "../../lib/format";
import { useAuth } from "../auth/auth-provider";
import type { SavedTravelPlanList } from "./travel-data";
import "./itineraries.css";

export function ItineraryList() {
  const { user } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const requestedPage = Number(params.get("page")) || 1;
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1;
  const [data, setData] = useState<SavedTravelPlanList | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setData(null); setError(""); setLoading(true);
    if (!user?.id) { setLoading(false); return () => controller.abort(); }
    api<SavedTravelPlanList>(`/travel-planning/saved-plans?page=${page}&page_size=10`, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setData(result); })
      .catch(failure => { if (!controller.signal.aborted) setError(errorMessage(failure)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [user?.id, page, revision]);

  return <div className="content-page itinerary-page">
    <div className="itinerary-page-actions"><Link className="button primary" href="/travel">规划新行程<ArrowRight size={17} aria-hidden="true" /></Link></div>
    <section className="panel itinerary-list-panel" aria-label="已保存的旅行方案">
      {error ? <div className="inset"><Notice>{error}</Notice><button type="button" className="button secondary" onClick={() => setRevision(value => value + 1)}>重新读取行程</button></div>
        : loading ? <div className="loading-panel"><Spinner label="正在读取我的行程" /></div>
          : data?.plans.length ? <div className="itinerary-items">{data.plans.map(plan => <Link className="itinerary-item" href={`/itineraries/${plan.id}`} key={plan.id}>
            <span className="itinerary-icon"><CalendarDays size={23} aria-hidden="true" /></span>
            <div className="itinerary-identity"><h2>{plan.title}</h2><div className="itinerary-facts">
              <span><MapPin size={14} aria-hidden="true" />{plan.origin} → {plan.destination}</span>
              <span><CalendarDays size={14} aria-hidden="true" />{plan.days} 天</span><span><UsersRound size={14} aria-hidden="true" />{plan.traveler_count} 人</span>
            </div><small>保存于 {dateTime(plan.created_time)}</small></div>
            <div className="itinerary-amount"><small>预计全员总费用</small><strong>{money(plan.total)}</strong></div><ArrowRight size={18} aria-hidden="true" />
          </Link>)}</div>
            : <EmptyState title="还没有保存的行程" description="在出行服务中生成旅行方案，点击“保存到我的行程”后，就能在这里回看。" icon={<CalendarDays size={30} aria-hidden="true" />} action={<Link className="button primary" href="/travel">去规划行程<ArrowRight size={17} aria-hidden="true" /></Link>} />}
      {!error && !loading && data && <Pagination page={data.pagination.page} pageSize={data.pagination.page_size} total={data.pagination.total} onChange={value => router.push(`/itineraries?page=${value}`, { scroll: false })} />}
    </section>
  </div>;
}
