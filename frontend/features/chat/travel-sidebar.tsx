"use client";

import { useEffect, useId, useRef, type FormEvent } from "react";
import { CalendarDays, MapPin, RefreshCw, Route, Sparkles, UsersRound, Wallet } from "lucide-react";
import { Notice, Spinner } from "../../components/ui";
import { validateTravelDraft, type TravelDraft } from "../travel-planning/travel-data";
import type { TravelPlanner } from "../travel-planning/use-travel-planner";
import { TravelPlanResult } from "../travel-planning/travel-plan-result";
import "../route-planning/route-planning.css";
import "../travel-planning/travel-planning.css";

export function TravelSidebar({ showHeading = true, planner }: { showHeading?: boolean; planner: TravelPlanner }) {
  const id = useId();
  const form = useRef<HTMLFormElement>(null);
  const container = useRef<HTMLElement>(null);
  useEffect(() => {
    container.current?.scrollTo({ top: 0 });
    if (!planner.editing && planner.result) container.current?.querySelector<HTMLElement>(".trip-result-title")?.focus({ preventScroll: true });
  }, [planner.editing, planner.result]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const firstInvalid = Object.keys(validateTravelDraft(planner.draft, planner.cities).errors)[0];
    await planner.generate();
    // 仅提交失败时定位错误，编辑字段时不抢夺用户焦点。
    if (firstInvalid) form.current?.querySelector<HTMLElement>(`[id="${id}-${firstInvalid}"]`)?.focus();
  }
  function fieldError(name: keyof TravelDraft) {
    return planner.errors[name] ? <small className="trip-field-error" id={`${id}-${name}-error`}>{planner.errors[name]}</small> : null;
  }
  const unavailable = planner.citiesLoading || !!planner.citiesError || !planner.cities.length;
  return <aside className="travel-sidebar trip-sidebar" aria-label="出行辅助" ref={container}>
    {showHeading && <header className="travel-sidebar-heading"><h2>出行辅助</h2></header>}
    {planner.editing ? <>
      <header className="trip-intro"><span className="trip-intro-icon"><Route size={21} aria-hidden="true" /></span><div><h3>旅行方案推荐</h3><p>填好出行信息，安排一程好风景</p></div></header>
      <p className="trip-scope"><MapPin size={14} aria-hidden="true" />目的地来自知识库 · 出发地不限</p>
      {planner.citiesLoading && <div className="trip-status"><Spinner label="正在读取知识库城市" /></div>}
      {planner.citiesError && <Notice>{planner.citiesError}<button type="button" className="text-button" onClick={planner.reloadCities}><RefreshCw size={13} aria-hidden="true" />重新读取城市</button></Notice>}
      {!planner.citiesLoading && !planner.citiesError && !planner.cities.length && <Notice kind="info">知识库暂无可用城市，请先上传并完成城市攻略索引。<button type="button" className="text-button" onClick={planner.reloadCities}>刷新城市列表</button></Notice>}
      <form className="trip-form" ref={form} onSubmit={submit} noValidate aria-busy={planner.loading}>
        <fieldset disabled={planner.loading || unavailable}>
          <div className="trip-city-fields">
            <div className="trip-field"><label htmlFor={`${id}-origin`}>出发地</label>
              <span className="trip-input-wrap"><MapPin size={16} aria-hidden="true" /><input id={`${id}-origin`} value={planner.draft.origin} autoComplete="address-level2" placeholder="填写任意出发城市，例如长沙" required maxLength={100}
                aria-invalid={!!planner.errors.origin} aria-describedby={`${id}-origin-hint${planner.errors.origin ? ` ${id}-origin-error` : ""}`}
                onChange={event => planner.change("origin", event.target.value)} /></span>
              <small id={`${id}-origin-hint`} className="trip-field-hint">支持任意出发城市，不受知识库范围限制</small>{fieldError("origin")}
            </div>
            <div className="trip-field"><label htmlFor={`${id}-destination`}>目的地</label>
              <span className="trip-input-wrap"><MapPin size={16} aria-hidden="true" /><select id={`${id}-destination`} value={planner.draft.destination} required
                aria-invalid={!!planner.errors.destination} aria-describedby={planner.errors.destination ? `${id}-destination-error` : undefined}
                onChange={event => planner.change("destination", event.target.value)}>
                <option value="" disabled>请选择目的地城市</option>{planner.cities.map(city => <option key={city} value={city}>{city}</option>)}
              </select></span>{fieldError("destination")}
            </div>
          </div>
          <div className="trip-number-fields">
            <div className="trip-field"><label htmlFor={`${id}-days`}>游玩天数</label><span className="trip-input-wrap"><CalendarDays size={16} aria-hidden="true" /><input id={`${id}-days`} type="number" min={1} max={14} step={1} required inputMode="numeric" value={planner.draft.days} aria-invalid={!!planner.errors.days} aria-describedby={planner.errors.days ? `${id}-days-error` : undefined} onChange={event => planner.change("days", event.target.value)} /><span>天</span></span>{fieldError("days")}</div>
            <div className="trip-field"><label htmlFor={`${id}-traveler_count`}>出行人数</label><span className="trip-input-wrap"><UsersRound size={16} aria-hidden="true" /><input id={`${id}-traveler_count`} type="number" min={1} max={99} step={1} required inputMode="numeric" value={planner.draft.traveler_count} aria-invalid={!!planner.errors.traveler_count} aria-describedby={planner.errors.traveler_count ? `${id}-traveler_count-error` : undefined} onChange={event => planner.change("traveler_count", event.target.value)} /><span>人</span></span>{fieldError("traveler_count")}</div>
          </div>
          <div className="trip-field"><label htmlFor={`${id}-budget`}>总预算</label><span className="trip-input-wrap"><Wallet size={16} aria-hidden="true" /><input id={`${id}-budget`} type="number" min="0.01" step="any" required inputMode="decimal" placeholder="例如 3000" value={planner.draft.budget} aria-invalid={!!planner.errors.budget} aria-describedby={`${id}-budget-hint${planner.errors.budget ? ` ${id}-budget-error` : ""}`} onChange={event => planner.change("budget", event.target.value)} /><span>元</span></span><small id={`${id}-budget-hint`} className="trip-field-hint">全员整趟总预算，人民币</small>{fieldError("budget")}</div>
        </fieldset>
        {planner.error && <Notice>{planner.error}</Notice>}
        <div className="trip-form-actions"><button className="button primary trip-generate" type="submit" aria-label={planner.loading ? "正在生成旅行方案" : undefined} disabled={planner.loading || unavailable}>
          {planner.loading ? <Spinner label="正在生成旅行方案" /> : <><Sparkles size={17} aria-hidden="true" />{planner.error ? "重试生成方案" : "生成旅行方案"}</>}
        </button>{planner.result && !planner.loading && <button className="text-button" type="button" onClick={() => planner.setEditing(false)}>返回已有方案</button>}</div>
        {planner.loading && <p className="trip-loading-hint" role="status">正在结合知识库与高德景点安排每日行程，可能需要 1～3 分钟。收起侧栏后仍会继续生成。</p>}
      </form>
      <div className="trip-form-note"><strong>一份方案，安排整趟旅程</strong><p>每日景点 · 交通路线 · 餐饮住宿建议 · 预算拆分</p><small>未指定日期，行程以“第 N 天”展示，费用均为估算。</small></div>
    </> : planner.result && <TravelPlanResult plan={planner.result} onEdit={() => planner.setEditing(true)} />}
  </aside>;
}
