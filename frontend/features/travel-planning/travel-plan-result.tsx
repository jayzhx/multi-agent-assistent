"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import { Card, Tag } from "antd";
import { ArrowLeft, ChevronDown, Clock3, MapPin, Route, Utensils, BedDouble, Wallet, Plane, TrainFront } from "lucide-react";
import { Notice, Spinner } from "../../components/ui";
import { money } from "../../lib/format";
import { displayDistance, displayDuration, routeModes } from "../route-planning/route-data";
import type { TravelLeg, TravelPlan } from "./travel-data";

const RouteMap = dynamic(() => import("../route-planning/route-map"), { ssr: false, loading: () => <Spinner label="正在准备路线地图" /> });
const budgetLabels = { intercity: "往返交通", local_transport: "当地交通", lodging: "住宿", dining: "餐饮", tickets: "景点门票", reserve: "机动费用" } as const;

function LegRoute({ leg, expanded, onToggle }: { leg: TravelLeg; expanded: boolean; onToggle: () => void }) {
  if (!leg.route) return <p className="trip-leg-unavailable"><Route size={14} aria-hidden="true" />{leg.message}</p>;
  return <div className="trip-leg">
    <button type="button" className="trip-leg-toggle" aria-expanded={expanded} onClick={onToggle}>
      <Route size={15} aria-hidden="true" />
      <span><strong>{leg.origin.name} → {leg.destination.name}</strong><small>
        {routeModes.find(mode => mode.value === leg.mode)?.label} · {displayDistance(leg.route.distance)} · {displayDuration(leg.route.duration)}
      </small></span>
      <ChevronDown size={15} className={expanded ? "is-expanded" : ""} aria-hidden="true" />
    </button>
    {expanded && <div className="trip-leg-detail">
      <RouteMap route={leg.route} origin={leg.origin} destination={leg.destination} />
      {leg.route.steps.length > 0 && <ol className="trip-route-steps">{leg.route.steps.map((step, index) => <li key={index}>{step.instruction}</li>)}</ol>}
    </div>}
  </div>;
}

export function TravelPlanResult({ plan, onEdit }: { plan: TravelPlan; onEdit?: () => void }) {
  const [selectedLeg, setSelectedLeg] = useState("");
  return <div className="trip-result">
    {onEdit && <header className="trip-result-header">
      <button type="button" className="text-button" onClick={onEdit}><ArrowLeft size={14} aria-hidden="true" />修改条件</button>
      <span className="trip-generated-label">方案已生成</span>
    </header>}
    <Card className="trip-overview" role="region" aria-label="方案总览">
      <p className="trip-eyebrow">{plan.request.origin} → {plan.request.destination}</p>
      <h3 tabIndex={-1} className="trip-result-title">{plan.title}</h3>
      <div className="trip-facts"><Tag>{plan.request.days} 天</Tag><Tag>{plan.request.traveler_count} 人</Tag><Tag>总预算 {money(plan.request.budget)}</Tag></div>
      <p>{plan.summary}</p>
      <div className="trip-estimate"><span>预计全员总费用<strong>{money(plan.budget.total)}</strong></span><small>约 {money(plan.budget.per_person)} / 人 · 估算</small></div>
    </Card>
    <section className="trip-result-section"><h3><Route size={16} aria-hidden="true" />往返交通建议</h3><p>{plan.transport}</p>
      <div className="trip-transport-options">{(plan.transport_options ?? []).map(option => {
        const Icon = option.mode === "flight" ? Plane : TrainFront;
        return <Card className="trip-transport-option" size="small" key={option.mode}>
          <header><Icon size={16} aria-hidden="true" /><strong>{option.mode === "flight" ? "航班建议" : "高铁建议"}</strong>{option.recommended && <span>优先推荐</span>}</header>
          <small>{plan.request.origin} → {plan.request.destination}</small><p>{option.advice}</p>
        </Card>;
      })}</div>
      {(plan.transport_options?.length ?? 0) > 0 && <p className="trip-transport-note">未指定出发日期，以上为交通方式建议；具体班次、直达或中转可行性、余票和票价请按日期查询。</p>}
    </section>
    <section className="trip-result-section" aria-label="每日行程"><h3><MapPin size={16} aria-hidden="true" />每日行程</h3>
      <div className="trip-days">{plan.days.map((day, dayIndex) => <details className="trip-day" key={day.day} open={dayIndex === 0}>
        <summary><span className="trip-day-number">第 {day.day} 天</span><strong>{day.title}</strong><ChevronDown size={16} aria-hidden="true" /></summary>
        <div className="trip-day-content">
          <ol className="trip-stops">{day.stops.map((stop, index) => {
            const leg = day.legs[index];
            const legId = `${day.day}-${index}`;
            return <li key={`${stop.place.id}-${index}`}>
              <div className="trip-stop-heading"><strong>{stop.place.name}</strong><span><Clock3 size={12} aria-hidden="true" />{stop.visit_minutes} 分钟</span></div>
              <p>{stop.note}</p>
              {stop.place.address && <small className="trip-stop-address">{stop.place.address}</small>}
              {leg && <LegRoute leg={leg} expanded={selectedLeg === legId} onToggle={() => setSelectedLeg(value => value === legId ? "" : legId)} />}
            </li>;
          })}</ol>
          <div className="trip-day-advice"><p><Utensils size={14} aria-hidden="true" /><span><strong>餐饮建议</strong>{day.dining}</span></p><p><BedDouble size={14} aria-hidden="true" /><span><strong>住宿建议</strong>{day.lodging}</span></p></div>
        </div>
      </details>)}</div>
    </section>
    <section className="trip-result-section" aria-label="预算拆分"><h3><Wallet size={16} aria-hidden="true" />预算拆分<span className="trip-section-note">全员整趟 · 估算</span></h3>
      <dl className="trip-budget">{Object.entries(budgetLabels).map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{money(plan.budget[key as keyof typeof budgetLabels])}</dd></div>)}
        <div className="trip-budget-total"><dt>预计合计</dt><dd>{money(plan.budget.total)}</dd></div>
      </dl>
      {plan.budget.over_budget > 0 && <Notice kind="warning">预计超出预算 {money(plan.budget.over_budget)}。建议减少付费景点、调整住宿区域，或提高预算后重新生成。</Notice>}
    </section>
    <section className="trip-result-section trip-tips"><h3>出行提示</h3><ul>{plan.tips.map((tip, index) => <li key={index}>{tip}</li>)}</ul>
      {plan.sources.length > 0 && <p className="trip-source">参考资料：{plan.sources.join("、")} · 景点与路线：高德地图</p>}
    </section>
  </div>;
}
