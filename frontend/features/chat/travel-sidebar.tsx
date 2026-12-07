"use client";

import { useEffect, useId, useRef, type FormEvent } from "react";
import Link from "next/link";
import { Button, Input, InputNumber } from "antd";
import { Form, FormItem } from "../../components/form";
import { CalendarDays, CheckCheck, MapPin, RefreshCw, Route, Save, Sparkles, UsersRound, Wallet } from "lucide-react";
import { Notice, Spinner } from "../../components/ui";
import { Select } from "../../components/select";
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
  const fieldFeedback = (name: keyof TravelDraft) => ({
    validateStatus: planner.errors[name] ? "error" as const : undefined,
    help: planner.errors[name] ? <span id={`${id}-${name}-error`}>{planner.errors[name]}</span> : undefined,
  });
  const unavailable = planner.citiesLoading || !!planner.citiesError || !planner.cities.length;
  return <aside className="travel-sidebar trip-sidebar" aria-label="出行辅助" ref={container}>
    {showHeading && <header className="travel-sidebar-heading"><h2>出行辅助</h2></header>}
    {planner.editing ? <>
      <header className="trip-intro"><span className="trip-intro-icon"><Route size={21} aria-hidden="true" /></span><div><h3>旅行方案推荐</h3></div></header>
      {planner.citiesLoading && <div className="trip-status"><Spinner label="正在读取知识库城市" /></div>}
      {planner.citiesError && <Notice>{planner.citiesError}<button type="button" className="text-button" onClick={planner.reloadCities}><RefreshCw size={13} aria-hidden="true" />重新读取城市</button></Notice>}
      {!planner.citiesLoading && !planner.citiesError && !planner.cities.length && <Notice kind="info">知识库暂无可用城市，请先上传并完成城市攻略索引。<button type="button" className="text-button" onClick={planner.reloadCities}>刷新城市列表</button></Notice>}
      <Form className="trip-form" ref={form} onSubmit={submit} noValidate disabled={planner.loading || unavailable} aria-busy={planner.loading}>
        <fieldset disabled={planner.loading || unavailable}>
          <div className="trip-city-fields">
            <FormItem label="出发地" htmlFor={`${id}-origin`} required {...fieldFeedback("origin")}>
              <Input prefix={<MapPin size={17} aria-hidden="true" />} id={`${id}-origin`} value={planner.draft.origin} autoComplete="address-level2" placeholder="填写出发城市，例如长沙" required maxLength={100}
                aria-invalid={!!planner.errors.origin} aria-describedby={planner.errors.origin ? `${id}-origin-error` : undefined}
                onChange={event => planner.change("origin", event.target.value)} />
            </FormItem>
            <FormItem label="目的地" htmlFor={`${id}-destination`} required {...fieldFeedback("destination")}>
              <Select id={`${id}-destination`} value={planner.draft.destination} required filterable aria-label="目的地" prefixIcon={<MapPin size={16} aria-hidden="true" />} disabled={planner.loading || unavailable}
                aria-invalid={!!planner.errors.destination} aria-describedby={planner.errors.destination ? `${id}-destination-error` : undefined}
                onChange={event => planner.change("destination", event.target.value)}>
                <option value="" disabled>请选择目的地城市</option>{planner.cities.map(city => <option key={city} value={city}>{city}</option>)}
              </Select>
            </FormItem>
          </div>
          <div className="trip-number-fields">
            <FormItem label="游玩天数" htmlFor={`${id}-days`} required {...fieldFeedback("days")}>
              <InputNumber id={`${id}-days`} prefix={<CalendarDays size={17} aria-hidden="true" />} suffix="天" min={1} max={14} step={1} required inputMode="numeric" value={planner.draft.days ? Number(planner.draft.days) : null} aria-invalid={!!planner.errors.days} aria-describedby={planner.errors.days ? `${id}-days-error` : undefined} onChange={value => planner.change("days", value === null ? "" : String(value))} />
            </FormItem>
            <FormItem label="出行人数" htmlFor={`${id}-traveler_count`} required {...fieldFeedback("traveler_count")}>
              <InputNumber id={`${id}-traveler_count`} prefix={<UsersRound size={17} aria-hidden="true" />} suffix="人" min={1} max={99} step={1} required inputMode="numeric" value={planner.draft.traveler_count ? Number(planner.draft.traveler_count) : null} aria-invalid={!!planner.errors.traveler_count} aria-describedby={planner.errors.traveler_count ? `${id}-traveler_count-error` : undefined} onChange={value => planner.change("traveler_count", value === null ? "" : String(value))} />
            </FormItem>
          </div>
          <FormItem label="总预算" htmlFor={`${id}-budget`} required {...fieldFeedback("budget")}>
            <InputNumber id={`${id}-budget`} prefix={<Wallet size={17} aria-hidden="true" />} suffix="元" min={0.01} step={100} required inputMode="decimal" placeholder="例如 3000" value={planner.draft.budget ? Number(planner.draft.budget) : null} aria-invalid={!!planner.errors.budget} aria-describedby={planner.errors.budget ? `${id}-budget-error` : undefined} onChange={value => planner.change("budget", value === null ? "" : String(value))} />
          </FormItem>
        </fieldset>
        {planner.error && <Notice>{planner.error}</Notice>}
        <div className="trip-form-actions"><Button type="primary" htmlType="submit" className="trip-generate" loading={planner.loading} icon={<Sparkles size={17} aria-hidden="true" />} aria-label={planner.loading ? "正在生成旅行方案" : undefined} disabled={unavailable}>
          {planner.error ? "重试生成方案" : "生成旅行方案"}
        </Button>{planner.result && !planner.loading && <Button type="link" onClick={() => planner.setEditing(false)}>返回已有方案</Button>}</div>
        {planner.loading && <p className="trip-loading-hint" role="status">正在结合知识库与高德景点安排每日行程，可能需要 1～3 分钟。收起侧栏后仍会继续生成。</p>}
      </Form>
    </> : planner.result && <>
      <TravelPlanResult plan={planner.result} onEdit={() => planner.setEditing(true)} />
      <section className="trip-save-choice" aria-label="保存旅行方案" aria-busy={planner.saveState.status === "saving"}>
        {planner.saveState.status === "saved" ? <>
          <p className="trip-save-success" role="status"><CheckCheck size={17} aria-hidden="true" />已保存到我的行程</p>
          <Link className="button secondary" href={`/itineraries/${planner.saveState.savedId}`}>查看我的行程</Link>
        </> : <>
          <h3>保存这份旅行方案？</h3>
          <p role="status">{planner.saveState.status === "declined" ? "本次暂不保存，仍可在离开前保存这份方案。" : "保存后可在“我的行程”随时回看完整方案。"}</p>
          {planner.saveState.status === "error" && <Notice>{planner.saveState.error}</Notice>}
          <div className="trip-save-actions">
            <button type="button" className="button secondary" onClick={planner.declineSave} disabled={planner.saveState.status === "saving" || planner.saveState.status === "declined"}>暂不保存</button>
            <button type="button" className="button primary" onClick={() => void planner.save()} disabled={planner.saveState.status === "saving"}>
              {planner.saveState.status === "saving" ? <Spinner label="正在保存方案" /> : <><Save size={16} aria-hidden="true" />{planner.saveState.status === "error" ? "重试保存" : "保存到我的行程"}</>}
            </button>
          </div>
        </>}
      </section>
    </>}
  </aside>;
}
