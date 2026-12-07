"use client";

import { useId, useRef, useState, type FormEvent } from "react";
import { Button, Card, Descriptions, Form, Input, InputNumber, Tag } from "antd";
import { Hotel, Plane, Plus, TrainFront, X } from "lucide-react";
import { parseNames, sourceHref, validPassengerPhone } from "../../lib/booking";
import { dateTime, money, orderTypeLabels } from "../../lib/format";
import type { BookingAction, BookingDetails, BookingDraft, TravelCandidate, TravelResultSet } from "../../lib/types";

type SendAction = (message: string, action: BookingAction) => Promise<boolean>;
const priceBasis = { per_person: "每人", per_room_night: "每间每晚", per_room_stay: "每间全程" };
const countFields = [
  { name: "room_count", label: "房间数", min: 1 },
  { name: "adult_count", label: "成人数", min: 1 },
  { name: "child_count", label: "儿童数", min: 0 },
] as const;
const missingLabels: Record<string, string> = {
  passengers: "乘客姓名", passenger_phones: "乘车人联系方式", guest_names: "入住人姓名", checkin_date: "入住日期",
  checkout_date: "退房日期", room_count: "房间数", adult_count: "成人数", child_count: "儿童数",
};
const queryTime = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});

function detailText(value: unknown): string {
  return typeof value === "string" || typeof value === "number" ? String(value) : "";
}

function amountText(value: string | null) {
  return value?.trim() && Number.isFinite(Number(value)) && Number(value) > 0 ? money(Number(value)) : "";
}

function SourceLink({ url, source }: { url: string; source?: TravelResultSet["source"] }) {
  const href = sourceHref(url);
  return href ? <a href={href} target="_blank" rel="noopener noreferrer">{source === "rolling" ? "Rolling" : "美团"}来源</a> : null;
}

function OfferDetails({ type, details }: { type: TravelCandidate["product_type"]; details: Record<string, unknown> }) {
  const fields = type === "hotel"
    ? [
        ["酒店", details.hotel_name], ["位置", details.location], ["房型", details.room_type],
        ["套餐", details.rate_plan], ["入住", details.checkin_date], ["退房", details.checkout_date],
        ["餐食", details.meal], ["取消规则", details.cancel_policy],
      ]
    : [
        [type === "flight" ? "航班号" : "车次", type === "flight" ? details.flight_no : details.train_no],
        [type === "flight" ? "舱位" : "座席", type === "flight" ? details.cabin_class : details.seat_type],
        ["出发", type === "flight" ? details.departure_airport : details.departure_station],
        ["到达", type === "flight" ? details.arrival_airport : details.arrival_station],
        ["出发时间", details.scheduled_departure ? dateTime(details.scheduled_departure) : ""],
        ["到达时间", details.scheduled_arrival ? dateTime(details.scheduled_arrival) : ""],
      ];
  return <Descriptions className="travel-booking-details" layout="horizontal" column={{ xs: 1, sm: 2 }} colon={false}
    items={fields.filter(([, value]) => detailText(value)).map(([label, value]) => ({ key: String(label), label: String(label), children: detailText(value) }))} />;
}

export function TravelResults({ result, blocked, now, onAction, onRefine }: {
  result: TravelResultSet; blocked: boolean; now: number; onAction: SendAction; onRefine: (prompt: string) => void;
}) {
  const expired = Date.parse(result.expires_at) <= now;
  const queriedAt = Date.parse(result.queried_at);
  const [loadingCandidate, setLoadingCandidate] = useState("");
  const provider = result.source === "rolling" ? "Rolling" : "美团";
  return <section className="travel-booking-section" aria-label={`${provider}${orderTypeLabels[result.product_type]}查询结果`}>
    <h3>{provider}{orderTypeLabels[result.product_type]}查询结果</h3>
    {Number.isFinite(queriedAt) && <p className="muted">查询时间（北京时间） <time dateTime={result.queried_at}>{queryTime.format(queriedAt)}</time></p>}
    {expired && <p className="muted">报价已过期，请重新查询。</p>}
    {!result.candidates.length && <p className="muted">暂无候选，可以补充查询条件后重试。</p>}
    {result.candidates.map((candidate) => {
      const lookupRooms = candidate.product_type === "hotel" && !detailText(candidate.details.room_type);
      const amount = amountText(candidate.price);
      const canSelect = lookupRooms || (candidate.bookable && !!amount);
      const title = candidate.title;
      const Icon = candidate.product_type === "hotel" ? Hotel : candidate.product_type === "flight" ? Plane : TrainFront;
      const details = candidate.details;
      const heading = candidate.product_type === "hotel" ? detailText(details.hotel_name) || title
        : [detailText(details.train_no ?? details.flight_no),
          [details.departure_station ?? details.departure_airport, details.arrival_station ?? details.arrival_airport].map(detailText).filter(Boolean).join(" → ")].filter(Boolean).join(" · ") || title;
      return <Card className="travel-offer" role="article" key={candidate.candidate_id} aria-label={title}
        title={<div className="travel-offer-heading"><span className="travel-offer-icon"><Icon size={21} aria-hidden="true" /></span><h4>{heading}</h4></div>}
        extra={<Tag color="blue">{detailText(details.room_type ?? details.seat_type ?? details.cabin_class) || orderTypeLabels[candidate.product_type]}</Tag>}>
        <OfferDetails type={candidate.product_type} details={candidate.details} />
        {candidate.quote_notice && <p className="muted">{candidate.quote_notice}</p>}
        {!!candidate.blocking_reasons.length && <ul className="travel-booking-reasons muted">
          {candidate.blocking_reasons.map((reason, index) => <li key={index}>{reason}</li>)}
        </ul>}
        <div className="travel-offer-footer">
          <div className="travel-offer-price">{amount ? <><strong>{amount}</strong><span> / {priceBasis[candidate.price_basis]}</span></> : <strong>暂无明确报价</strong>}
            {!amount && candidate.raw_price ? <small>{candidate.raw_price}</small> : null}</div>
          <div className="travel-booking-actions"><SourceLink url={candidate.source_url} source={candidate.source ?? result.source} />
          {canSelect && !expired ? <Button type="primary" disabled={blocked || !!loadingCandidate} loading={loadingCandidate === candidate.candidate_id} onClick={async () => {
            setLoadingCandidate(candidate.candidate_id);
            try {
              await onAction(lookupRooms ? `查看 ${title} 的房型` : `选择 ${title}`, {
                type: "select", search_id: result.search_id, candidate_id: candidate.candidate_id,
              });
            } finally { setLoadingCandidate(""); }
          }}>{lookupRooms ? "查看房型" : "选择预订"}</Button>
            : <Button disabled={blocked}
              onClick={() => onRefine(`请重新查询「${title}」的最新报价，我补充的条件是：`)}>补充查询条件</Button>}
          </div>
        </div>
      </Card>;
    })}
  </section>;
}

export function BookingDraftForm({ draft, blocked, approvalsEnabled, now, onAction, onRefine }: {
  draft: BookingDraft; blocked: boolean; approvalsEnabled: boolean; now: number; onAction: SendAction;
  onRefine: (prompt: string) => void;
}) {
  const [dirty, setDirty] = useState(false);
  const [running, setRunning] = useState<"update_draft" | "submit" | null>(null);
  const [error, setError] = useState("");
  const hotel = draft.product_type === "hotel";
  const rolling = draft.source === "rolling";
  const train = draft.product_type === "train";
  const formId = useId();
  const namesField = hotel ? "guest_names" : "passengers";
  const personLabel = hotel ? "入住人" : train ? "乘车人" : "乘机人";
  const [passengers, setPassengers] = useState(() => {
    const names = Array.isArray(draft.details[namesField]) && draft.details[namesField].length ? draft.details[namesField] : [""];
    const phones = Array.isArray(draft.details.passenger_phones) ? draft.details.passenger_phones : [];
    return names.map((name, index) => ({ id: index, name: detailText(name), phone: detailText(phones[index]), focus: false }));
  });
  const nextPassengerId = useRef(passengers.length);
  const expired = Date.parse(draft.expires_at) <= now;
  const total = amountText(draft.total_amount);
  const disabled = blocked || !!running || expired || draft.submitted;
  const contactsReady = passengers.every(person => person.name.trim() && (!train || validPassengerPhone(person.phone)));
  const canSubmit = approvalsEnabled && draft.ready && !!total && !dirty && contactsReady && !disabled;
  const revision = { draft_id: draft.draft_id, revision: draft.revision };

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled) return;
    const form = new FormData(event.currentTarget);
    const people = passengers.map(person => person.name.trim());
    if (!people.length || people.length > 99 || people.some(name => !name || name.length > 100)) {
      setError("请填写有效姓名，最多 99 位，每个姓名不超过 100 个字符。");
      return;
    }
    const details: BookingDetails = { [namesField]: people };
    if (train) {
      if (!contactsReady) {
        setError("请为每位乘车人填写姓名和有效联系电话。");
        return;
      }
      details.passenger_phones = passengers.map(person => person.phone.trim());
    }
    if (hotel) {
      const checkin = String(form.get("checkin_date"));
      const checkout = String(form.get("checkout_date"));
      if (checkout <= checkin) {
        setError("退房日期必须晚于入住日期。");
        return;
      }
      details.checkin_date = checkin;
      details.checkout_date = checkout;
      for (const { name } of countFields) details[name] = Number(form.get(name));
      if (rolling) {
        const ages = parseNames(form.get("child_ages")).map(Number);
        if (ages.length !== details.child_count || ages.some(age => !Number.isInteger(age) || age < 0 || age > 17)) {
          setError("请填写每间房每位儿童的年龄（0～17 岁），人数为 0 时留空。");
          return;
        }
        details.child_ages = ages;
      }
    }
    setRunning("update_draft");
    setError("");
    try {
      await onAction("保存预订信息", { type: "update_draft", ...revision, details });
    } finally { setRunning(null); }
  }

  async function submit() {
    if (!canSubmit) return;
    setRunning("submit");
    setError("");
    try {
      await onAction(`确认 ${draft.title}，提交审批`, { type: "submit", ...revision });
    } finally { setRunning(null); }
  }

  function reselectRoom() {
    const { hotel_name, checkin_date, checkout_date, room_count, adult_count, child_count } = draft.details;
    const stay = checkin_date && checkout_date ? `${checkin_date}入住，${checkout_date}退房，` : "";
    onRefine(`请重新查询「${hotel_name || draft.title}」的房型套餐，${stay}${room_count ?? 1}间房、${rolling ? "每间" : ""}${adult_count ?? 1}位成人、${child_count ?? 0}位儿童。想换的房型是：`);
  }

  return <Card className="travel-booking-section travel-draft" role="region" aria-label={`${draft.title}的预订草稿`}
    title={<h3>{draft.title} · 预订草稿</h3>}>
    <OfferDetails type={draft.product_type} details={draft.details} />
    {draft.product_id != null && <p className="muted">产品 ID {draft.product_id} · 草稿 {draft.draft_id} · 版本 {draft.revision}</p>}
    <SourceLink url={draft.source_url} source={draft.source} />
    {draft.quote_notice && <p className="muted">{draft.quote_notice}</p>}
    {hotel && !draft.submitted && <div className="travel-booking-actions">
      <button className="button secondary" type="button" disabled={blocked || !!running} onClick={reselectRoom}>重新选择房型</button>
    </div>}
    {draft.submitted ? <p role="status">草稿已提交审批。</p> : expired ? <p className="muted">报价已过期，请重新查询后选择。</p> : <>
      <Form component={false} layout="vertical" disabled={disabled}><form className="travel-booking-form app-form" onSubmit={save} onChange={() => { setDirty(true); setError(""); }} aria-busy={running === "update_draft"}>
        <fieldset className="travel-booking-fields" disabled={disabled}>
          {hotel && <div className="travel-stay" role="group" aria-label="入住信息">
            <div className="travel-passenger-heading"><strong>入住信息</strong><small>{rolling ? "入住人数按每间房填写" : "请核对日期与入住人数"}</small></div>
            <div className="travel-stay-fields">
              <label className="travel-booking-field"><span>入住日期：</span><Input name="checkin_date" type="date" required defaultValue={detailText(draft.details.checkin_date)} /></label>
              <label className="travel-booking-field"><span>退房日期：</span><Input name="checkout_date" type="date" required defaultValue={detailText(draft.details.checkout_date)} /></label>
              {countFields.map(({ name, label, min }) => {
                const title = `${rolling && name !== "room_count" ? "每间" : ""}${label}`;
                return <div className="travel-booking-field" key={name}>
                  <label htmlFor={`${formId}-${name}`}>{title}：</label>
                  <InputNumber id={`${formId}-${name}`} name={name} min={min} max={99} step={1} required disabled={disabled}
                    defaultValue={Number(draft.details[name] ?? min)} onChange={() => { setDirty(true); setError(""); }} />
                </div>;
              })}
              {rolling && <label className="travel-booking-field"><span>每间儿童年龄：</span>
                <Input name="child_ages" placeholder="例如：3、5；无儿童留空"
                  defaultValue={Array.isArray(draft.details.child_ages) ? draft.details.child_ages.join("、") : ""} />
              </label>}
            </div>
          </div>}
          <div className="travel-passengers" role="group" aria-label={`${personLabel}信息`}>
            <div className="travel-passenger-heading"><strong>{personLabel}信息</strong><small>{train ? "姓名和联系方式均为必填" : "请填写与有效证件一致的姓名"}</small></div>
            {passengers.map((person, index) => <div className={`travel-passenger-row${train ? "" : " names-only"}`} key={person.id}>
              <label className="travel-passenger-field">
                <span><span className="required-mark" aria-hidden="true">*</span> 姓名：</span>
                <Input name={namesField} aria-label={`第 ${index + 1} 位${personLabel}姓名`} placeholder="请输入姓名" required maxLength={100}
                  autoComplete="name" autoFocus={person.focus} value={person.name}
                  onChange={event => setPassengers(current => current.map(item => item.id === person.id ? { ...item, name: event.target.value } : item))} />
              </label>
              {train && <label className="travel-passenger-field">
                <span><span className="required-mark" aria-hidden="true">*</span> 联系方式：</span>
                <Input name="passenger_phones" type="tel" aria-label={`第 ${index + 1} 位乘车人联系方式`} placeholder="请输入联系电话" required maxLength={26}
                  autoComplete="tel" pattern="[+]?[0-9][0-9 \(\)\-]{5,23}[0-9]" title="请输入 7～15 位数字的联系电话，可包含国际区号、空格或短横线。"
                  value={person.phone} onChange={event => setPassengers(current => current.map(item => item.id === person.id ? { ...item, phone: event.target.value } : item))} />
              </label>}
              {passengers.length > 1 ? <button className="travel-passenger-remove" type="button" aria-label={`移除第 ${index + 1} 位${personLabel}`} onClick={() => {
                setPassengers(current => current.filter(item => item.id !== person.id)); setDirty(true); setError("");
              }}><X size={16} aria-hidden="true" /></button> : <span aria-hidden="true" />}
            </div>)}
            <button className="travel-passenger-add" type="button" disabled={passengers.length >= 99} onClick={() => {
              const id = nextPassengerId.current++;
              setPassengers(current => [...current, { id, name: "", phone: "", focus: true }]); setDirty(true); setError("");
            }}><Plus size={17} aria-hidden="true" />添加{personLabel}</button>
          </div>
        </fieldset>
        {error && <p className="notice error" role="alert">{error}</p>}
        <div className="travel-booking-actions">
          <button className="button secondary" type="submit" disabled={disabled}>{running === "update_draft" ? "正在保存…" : "保存预订信息"}</button>
        </div>
      </form></Form>
      {running === "update_draft" && <p className="muted" role="status">正在重新核对{rolling ? "Rolling" : "美团"}报价，请稍候。</p>}
      {draft.missing_fields.length > 0 && <p className="muted">待补充：{draft.missing_fields.map(field => missingLabels[field] ?? field).join("、")}</p>}
      <div className="travel-booking-actions">
        <p><strong>{total && !dirty ? `订单总额 ${total}` : dirty ? "保存后重新确认总额" : "总额待确认"}</strong></p>
        <button className="button primary" type="button" disabled={!canSubmit} onClick={submit}>
          {running === "submit" ? "正在提交…" : "确认总额并提交审批"}
        </button>
      </div>
    </>}
  </Card>;
}
