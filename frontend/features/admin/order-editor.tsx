"use client";

import { InputNumber } from "antd";
import { Plus, TriangleAlert, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Form, FormItem, Input, TextArea } from "../../components/form";
import { Dialog, StatusBadge } from "../../components/ui";
import { api } from "../../lib/api";
import { money, orderDetailRows } from "../../lib/format";
import { useAdminDraft } from "./admin-shell";
import { JsonDetail, useAdminAction, type AdminItem } from "./admin-data";

function bookingPeople(item: AdminItem) {
  const detail = (item.detail ?? {}) as Record<string, unknown>;
  const snapshot = (item.booking_snapshot ?? {}) as Record<string, unknown>;
  const value = item.order_type === "hotel" ? detail.guest_names : detail.passengers;
  const names = Array.isArray(value) && value.length ? value : [detail.passenger_name ?? ""];
  const phones = Array.isArray(snapshot.passenger_phones) ? snapshot.passenger_phones : [];
  return names.map((name, index) => ({ id: index, name: String(name), phone: String(phones[index] ?? "") }));
}

const editableLabels = new Set(["乘机人", "乘车人", "联系电话", "入住日期", "退房日期", "房间数", "成人人数", "儿童人数", "入住人", "特殊要求", "驾驶人", "驾驶人电话", "取车地点", "还车地点", "取车时间", "还车时间"]);

export function AdminOrderEditor({ initialItem, onChanged, onBusyChange }: {
  initialItem: AdminItem; onChanged: () => void; onBusyChange: (busy: boolean) => void;
}) {
  const [item, setItem] = useState(initialItem);
  const [editing, setEditing] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [formVersion, setFormVersion] = useState(0);
  const [people, setPeople] = useState(() => bookingPeople(initialItem));
  const nextPersonId = useRef(people.length);
  const action = useAdminAction();
  const markDirty = useAdminDraft(`订单信息-${item.id}`);
  const formId = useId();
  const detail = (item.detail ?? {}) as Record<string, unknown>;
  const snapshot = (item.booking_snapshot ?? {}) as Record<string, unknown>;
  const train = item.order_type === "train";
  const hotel = item.order_type === "hotel";
  const rolling = hotel && snapshot.source === "rolling";
  const car = item.order_type === "car";
  const personLabel = hotel ? "入住人" : train ? "乘车人" : "乘机人";
  const active = [1, 2, 3].includes(Number(item.status));
  const issued = detail.ticket_status === "issued";
  const canEdit = active && !issued && Boolean(item.detail);
  const readOnly = !editing || action.busy;
  useEffect(() => { onBusyChange(action.busy); return () => onBusyChange(false); }, [action.busy, onBusyChange]);

  function reset(updated = item) {
    setPeople(bookingPeople(updated));
    nextPersonId.current = bookingPeople(updated).length;
    setFormVersion(value => value + 1);
    setEditing(false);
    markDirty(false);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editing || !canEdit) return;
    const form = new FormData(event.currentTarget);
    const payload: Record<string, unknown> = {};
    if (!car) {
      payload[hotel ? "guest_names" : "passengers"] = people.map(person => person.name.trim());
      if (train) payload.passenger_phones = people.map(person => person.phone.trim());
    }
    if (hotel || car) {
      payload.start_date = form.get("start_date");
      payload.end_date = form.get("end_date");
    }
    if (hotel) {
      for (const name of ["room_count", "adult_count", "child_count"]) payload[name] = Number(form.get(name));
      if (rolling) {
        const ages = String(form.get("child_ages") ?? "").trim();
        payload.child_ages = ages ? ages.split(/[、，,\s]+/).map(Number) : [];
      }
      payload.special_requests = form.get("special_requests");
    } else if (car) {
      for (const name of ["driver_name", "driver_phone", "pickup_location", "return_location"]) payload[name] = String(form.get(name) ?? "").trim();
    } else if (!train) payload.passenger_phone = String(form.get("passenger_phone") ?? "").trim();
    await action.run(async () => {
      const result = await api<{ item: AdminItem }>(`/admin/orders/${item.id}`, { method: "PUT", body: JSON.stringify(payload) });
      const updated = { ...item, ...result.item };
      setItem(updated);
      reset(updated);
      onChanged();
    }, "订单修改已保存。");
  }

  return <div className="admin-order-editor stack">
    <div className="admin-order-summary"><StatusBadge status={Number(item.status)} />
      <strong>{item.total_amount != null && Number.isFinite(Number(item.total_amount)) ? money(Number(item.total_amount)) : "金额暂未提供"}</strong>
    </div>
    <dl className="detail-grid">{orderDetailRows({ order_type: String(item.order_type), detail, booking_snapshot: item.booking_snapshot })
      .filter(([label]) => !editableLabels.has(label)).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    <Form key={formVersion} className="admin-order-form stack" aria-label="订单预订信息" onSubmit={submit} aria-busy={action.busy}
      onChange={() => { if (editing) markDirty(); }}>
      <div className="admin-order-form-heading"><h3>预订信息</h3><span className="muted">{editing ? "正在修改原预订信息" : "原订单填写信息"}</span></div>
      {(hotel || car) && <div className="admin-order-fields">
        {([['start_date', hotel ? '入住日期' : '取车日期', hotel ? 'checkin_date' : 'pickup_at'],
          ['end_date', hotel ? '退房日期' : '还车日期', hotel ? 'checkout_date' : 'return_at']] as const).map(([name, label, key]) =>
          <FormItem key={name} label={label} htmlFor={`${formId}-${name}`} required={editing}>
            <Input id={`${formId}-${name}`} type="date" name={name} defaultValue={String(detail[key] ?? "").slice(0, 10)} required readOnly={readOnly} />
          </FormItem>)}
        {hotel && ([['room_count', '房间数', 1], ['adult_count', '成人数', 1], ['child_count', '儿童数', 0]] as const).map(([name, label, min]) =>
          <FormItem key={name} label={`${rolling && name !== "room_count" ? "每间" : ""}${label}`} htmlFor={`${formId}-${name}`} required={editing}>
            <InputNumber id={`${formId}-${name}`} name={name} defaultValue={Number(detail[name] ?? min)} min={min} max={99} precision={0} required readOnly={readOnly} controls={!readOnly} />
          </FormItem>)}
        {rolling && <FormItem label="每间儿童年龄" htmlFor={`${formId}-ages`} extra="每位儿童一个年龄（0～17 岁），用顿号或逗号分隔；无儿童留空。">
          <Input id={`${formId}-ages`} name="child_ages" defaultValue={Array.isArray(snapshot.child_ages) ? snapshot.child_ages.join("、") : ""}
            readOnly={readOnly} placeholder="例如：3、5" />
        </FormItem>}
      </div>}
      {!car && <section className="admin-order-people" aria-label={`${personLabel}信息`}>
        <h4>{personLabel}信息</h4>
        {people.map((person, index) => <div className={`admin-order-person${train ? " with-phone" : ""}`} key={person.id}>
          <FormItem label={`${personLabel}姓名`} htmlFor={`${formId}-person-${person.id}`} required={editing}>
            <Input id={`${formId}-person-${person.id}`} name={hotel ? "guest_names" : "passengers"} aria-label={`第 ${index + 1} 位${personLabel}姓名`}
              value={person.name} required maxLength={100} readOnly={readOnly} placeholder="请输入姓名"
              onChange={event => setPeople(current => current.map(value => value.id === person.id ? { ...value, name: event.target.value } : value))} />
          </FormItem>
          {train && <FormItem label="联系方式" htmlFor={`${formId}-phone-${person.id}`} required={editing}>
            <Input id={`${formId}-phone-${person.id}`} name="passenger_phones" type="tel" aria-label={`第 ${index + 1} 位乘车人联系方式`}
              value={person.phone} required readOnly={readOnly} maxLength={26} placeholder="请输入联系电话"
              pattern="[+]?[0-9][0-9 \(\)\-]{5,23}[0-9]" title="请输入 7～15 位数字的联系电话。"
              onChange={event => setPeople(current => current.map(value => value.id === person.id ? { ...value, phone: event.target.value } : value))} />
          </FormItem>}
          {editing && people.length > 1 && <button className="button secondary icon-button" type="button" disabled={action.busy}
            aria-label={`移除第 ${index + 1} 位${personLabel}`} onClick={() => { setPeople(current => current.filter(value => value.id !== person.id)); markDirty(); }}><X size={16} aria-hidden="true" /></button>}
        </div>)}
        {editing && <button type="button" className="button secondary admin-order-add" disabled={action.busy || people.length >= 99} onClick={() => {
          const id = nextPersonId.current++;
          setPeople(current => [...current, { id, name: "", phone: "" }]); markDirty();
        }}><Plus size={16} aria-hidden="true" />添加{personLabel}</button>}
      </section>}
      {hotel && <FormItem label="特殊要求" htmlFor={`${formId}-special`}><TextArea id={`${formId}-special`} name="special_requests" rows={2} maxLength={2000}
        defaultValue={String(detail.special_requests || snapshot.special_requests || "")} readOnly={readOnly} placeholder="无特殊要求" /></FormItem>}
      {car ? <div className="admin-order-fields">{([['driver_name', '驾驶人', true], ['driver_phone', '驾驶人电话', false],
        ['pickup_location', '取车地点', true], ['return_location', '还车地点', true]] as const).map(([name, label, required]) =>
          <FormItem key={name} label={label} htmlFor={`${formId}-${name}`} required={editing && required}><Input id={`${formId}-${name}`} name={name}
            defaultValue={String(detail[name] ?? "")} required={required} readOnly={readOnly} maxLength={name.endsWith('location') ? 200 : 100} /></FormItem>)}</div>
        : !hotel && !train && <FormItem label="联系电话" htmlFor={`${formId}-contact`}><Input id={`${formId}-contact`} name="passenger_phone" type="tel" maxLength={50}
          defaultValue={String(detail.passenger_phone ?? "")} readOnly={readOnly} /></FormItem>}
      {action.feedback}
      {!active && <p className="muted">{Number(item.status) === 4 ? "订单已取消，预订信息仅供查看。" : "当前订单状态不可修改或取消。"}</p>}
      {issued && <p className="muted">订单已出票，请通过实际出票渠道办理变更或退票。</p>}
      <div className="admin-order-actions">
        {editing ? <><button className="button primary" type="submit" disabled={action.busy}>{action.busy ? "正在保存…" : "保存修改"}</button>
          <button className="button secondary" type="button" disabled={action.busy} onClick={() => reset()}>取消修改</button></>
          : <><button className="button primary" type="button" disabled={!canEdit || action.busy} onClick={event => {
            // 切换为提交按钮前阻止本次点击的默认行为，避免进入编辑时直接保存。
            event.preventDefault(); action.clear(); setEditing(true);
          }}>修改</button>
            <button className="button secondary danger-text" type="button" disabled={!active || issued || action.busy} onClick={() => { action.clear(); setConfirmCancel(true); }}>取消订单</button></>}
      </div>
    </Form>
    <details className="admin-technical-details"><summary>更多订单与变更信息</summary><div className="stack">
      <JsonDetail title="订单信息" value={{ order_no: item.order_no, user: item.user, total_amount: item.total_amount, detail: item.detail }} />
      <JsonDetail title="历史变更申请" value={item.change_requests} />
    </div></details>
    <Dialog open={confirmCancel} title="确认取消订单" className="admin-order-confirm" onClose={() => { if (!action.busy) setConfirmCancel(false); }}>
      <div className="admin-order-cancel-copy"><span className="admin-order-cancel-icon"><TriangleAlert size={24} aria-hidden="true" /></span><div>
        <p>确定取消这笔订单吗？</p><p className="muted">{String(item.order_no)} · {money(Number(item.total_amount))}</p>
        <p className="muted">确认后将直接取消订单，此操作无法撤销。</p>
      </div></div>{action.feedback}
      <div className="card-actions"><button type="button" className="button secondary" disabled={action.busy} onClick={() => setConfirmCancel(false)}>保留订单</button>
        <button type="button" className="button danger" disabled={action.busy} onClick={() => action.run(async () => {
          const result = await api<{ item: AdminItem }>(`/admin/orders/${item.id}/cancel`, { method: "POST" });
          const updated = { ...item, ...result.item };
          setItem(updated); reset(updated); setConfirmCancel(false); onChanged();
        }, "订单已取消。")}>{action.busy ? "正在取消…" : "确认取消"}</button></div>
    </Dialog>
  </div>;
}
