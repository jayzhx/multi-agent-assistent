"use client";

import { Form, Input, TextArea } from "../../components/form";
import { Card, Checkbox } from "antd";

import { Archive, Search } from "lucide-react";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type InputHTMLAttributes,
  type KeyboardEvent,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { useAdminCanLeave, useAdminDraft, useAdminDraftMemory } from "./admin-shell";
import { Dialog } from "../../components/ui";
import { Select } from "../../components/select";

export function AdminDrawer({ open, title, onClose, children }: {
  open: boolean; title: string; onClose: () => void; children: ReactNode;
}) {
  const canLeave = useAdminCanLeave();
  if (!open) return null;
  return <Dialog open title={title} className="admin-drawer" onClose={() => {
    if (canLeave()) onClose();
  }}>{children}</Dialog>;
}

export function Panel({
  title,
  description,
  actions,
  children,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <Card className="admin-panel" role="region" aria-labelledby={id} styles={{ body: { display: "grid", gap: 20 } }}>
      <header className="admin-panel-heading">
        <div>
          <h2 className="section-heading" id={id}>
            {title}
          </h2>
          {description && <p className="muted">{description}</p>}
        </div>
        {actions && <div className="admin-panel-actions">{actions}</div>}
      </header>
      {children}
    </Card>
  );
}

export function EmptyTable({
  label,
  columns,
  message,
  description,
}: {
  label: string;
  columns: string[];
  message: string;
  description: string;
}) {
  const id = useId();
  return (
    <div className="admin-table-box">
      <div
        className="table-wrap admin-table-wrap"
        tabIndex={0}
        role="region"
        aria-label={label}
      >
        <table
          className="data-table admin-table"
          aria-label={label}
          aria-describedby={id}
        >
          <thead>
            <tr>
              {columns.map((column) => (
                <th scope="col" key={column}>
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody />
        </table>
      </div>
      <div className="empty-state admin-empty-state" id={id}>
        <span>
          <Archive size={22} aria-hidden="true" />
        </span>
        <strong>{message}</strong>
        <p className="muted">{description}</p>
      </div>
    </div>
  );
}

export function DetailBlock({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="admin-detail-block">
      <h3>{title}</h3>
      <p className="muted">{children}</p>
    </section>
  );
}

export function TextField({
  label,
  help,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  help?: string;
  "data-validate"?: string;
}) {
  const id = useId();
  return (
    <div className="field admin-field">
      <label htmlFor={id}>
        {label}
        {props.required && (
          <span className="admin-required" aria-hidden="true">
            {" "}
            *
          </span>
        )}
      </label>
      <Input
        {...props}
        id={id}
        aria-describedby={help ? id + "-help" : undefined}
      />
      {help && (
        <small id={id + "-help"} className="muted">
          {help}
        </small>
      )}
    </div>
  );
}

export function SelectField({
  label,
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & { label: string }) {
  const id = useId();
  return (
    <div className="field admin-field">
      <label htmlFor={id}>
        {label}
        {props.required && (
          <span className="admin-required" aria-hidden="true">
            {" "}
            *
          </span>
        )}
      </label>
      <Select {...props} id={id}>
        {children}
      </Select>
    </div>
  );
}

export function TextAreaField({
  label,
  help,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & {
  label: string;
  help?: string;
  "data-validate"?: string;
}) {
  const id = useId();
  return (
    <div className="field admin-field">
      <label htmlFor={id}>
        {label}
        {props.required && (
          <span className="admin-required" aria-hidden="true">
            {" "}
            *
          </span>
        )}
      </label>
      <TextArea
        {...props}
        id={id}
        aria-describedby={help ? id + "-help" : undefined}
      />
      {help && (
        <small id={id + "-help"} className="muted">
          {help}
        </small>
      )}
    </div>
  );
}

export function CheckField({ label, name }: { label: string; name: string }) {
  return (
    <Checkbox className="admin-checkbox" name={name}>{label}</Checkbox>
  );
}

export function FilterBar({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState("");

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const start = data.get("date_from");
    const end = data.get("date_to");
    if (
      typeof start === "string" &&
      typeof end === "string" &&
      start &&
      end &&
      start > end
    ) {
      const endInput = form.elements.namedItem("date_to");
      if (endInput instanceof HTMLInputElement) {
        endInput.setCustomValidity("结束日期须等于或晚于开始日期。");
        endInput.reportValidity();
      }
      setStatus("请检查日期范围。");
      return;
    }
    setStatus("当前筛选条件已应用到预览。记录查询待接入管理 API。");
  }

  return (
    <Form
      className="admin-filter-form"
      onSubmit={applyFilters}
      onChange={(event) => {
        const endInput = event.currentTarget.elements.namedItem("date_to");
        if (endInput instanceof HTMLInputElement)
          endInput.setCustomValidity("");
        setStatus("");
      }}
      onReset={(event) => {
        const endInput = event.currentTarget.elements.namedItem("date_to");
        if (endInput instanceof HTMLInputElement)
          endInput.setCustomValidity("");
        setStatus("");
      }}
    >
      <div className="admin-filter-fields">{children}</div>
      <div className="toolbar admin-controls">
        <button className="button secondary" type="submit">
          <Search size={16} aria-hidden="true" />
          应用筛选
        </button>
        <button className="button secondary" type="reset">
          清空
        </button>
        <span role="status" className="muted admin-filter-status">
          {status}
        </span>
      </div>
    </Form>
  );
}

export function DisabledActions({
  actions,
  reason,
}: {
  actions: string[];
  reason: string;
}) {
  const id = useId();
  return (
    <div className="admin-disabled-actions">
      <div className="toolbar admin-controls">
        {actions.map((action) => (
          <button
            className="button secondary"
            type="button"
            key={action}
            disabled
            aria-describedby={id}
          >
            {action}
          </button>
        ))}
      </div>
      <p className="muted" id={id}>
        {reason}
      </p>
    </div>
  );
}

function draftFieldError(field: HTMLInputElement | HTMLTextAreaElement) {
  if (field.required && !field.value.trim()) return "请填写此字段。";
  if (
    field.dataset.validate === "http-url" &&
    field.value &&
    !/^https?:\/\//i.test(field.value)
  ) {
    return "请输入以 https:// 或 http:// 开头的 URL。";
  }
  if (field.dataset.validate === "json" && field.value.trim()) {
    try {
      const value: unknown = JSON.parse(field.value);
      if (value && typeof value === "object" && !Array.isArray(value))
        return "";
    } catch {
      return "请输入有效的 JSON 对象。";
    }
    return "请输入 JSON 对象。";
  }
  return "";
}

export function DraftForm({
  children,
  label,
}: {
  children: ReactNode;
  label: string;
}) {
  const id = useId();
  const markDirty = useAdminDraft(id);
  const memory = useAdminDraftMemory();
  const formRef = useRef<HTMLFormElement>(null);
  const restoring = useRef(false);
  const [restored, setRestored] = useState(false);
  const [ready, setReady] = useState(false);
  const [result, setResult] = useState<"valid" | "invalid" | null>(null);
  useEffect(() => {
    const saved = memory.get(label);
    if (saved && formRef.current) {
      // 回填时不写回半成品，避免严格模式再次恢复时覆盖后续字段。
      restoring.current = true;
      for (const field of Array.from(formRef.current.elements)) {
        if (!(field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement || field instanceof HTMLSelectElement)) continue;
        const value = saved[field.name];
        if (value === undefined) continue;
        if (field instanceof HTMLInputElement && field.type === 'checkbox' && typeof value === 'boolean') field.checked = value;
        else if (field instanceof HTMLInputElement && field.type === 'file' && Array.isArray(value)) { const transfer = new DataTransfer(); value.forEach(file => transfer.items.add(file)); field.files = transfer.files; }
        else if (typeof value === 'string') { field.value = value; field.dispatchEvent(new Event('change', { bubbles: true })); }
      }
      restoring.current = false;
      markDirty(); setRestored(true);
    }
    setReady(true);
  }, [label, memory]);

  function checkDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    for (const field of Array.from(form.elements)) {
      if (
        !(
          field instanceof HTMLInputElement ||
          field instanceof HTMLTextAreaElement
        )
      )
        continue;
      if (field.willValidate) field.setCustomValidity(draftFieldError(field));
    }
    setResult(form.reportValidity() ? "valid" : "invalid");
  }

  return (
    <Form
      ref={formRef}
      className="admin-draft-form"
      aria-label={label}
      autoComplete="off"
      noValidate
      onSubmit={checkDraft}
      onInvalid={() => setResult("invalid")}
      onChange={(event) => {
        if (restoring.current) return;
        const field = event.target;
        if (
          field instanceof HTMLInputElement ||
          field instanceof HTMLTextAreaElement
        ) {
          field.setCustomValidity("");
        }
        markDirty();
        const values: Record<string, string | boolean | File[]> = {};
        for (const control of Array.from(event.currentTarget.elements)) {
          if (!(control instanceof HTMLInputElement || control instanceof HTMLTextAreaElement || control instanceof HTMLSelectElement) || !control.name) continue;
          values[control.name] = control instanceof HTMLInputElement && control.type === 'checkbox' ? control.checked : control instanceof HTMLInputElement && control.type === 'file' ? Array.from(control.files ?? []) : control.value;
        }
        memory.set(label, values);
        setResult(null);
      }}
    >
      <div className="admin-form-fields">{children}</div>
      {restored && <p className="muted">已恢复本次页面访问中的未保存草稿，尚未提交到服务端。</p>}
      <div className="toolbar admin-controls">
        <button className="button primary" type="submit" disabled={!ready}>
          检查草稿
        </button>
        <span
          role="status"
          className={result === "invalid" ? "admin-form-error" : "muted"}
        >
          {result === "valid" && "本地字段校验通过，草稿仍未保存。"}
          {result === "invalid" && "请检查必填项和输入格式。"}
        </span>
      </div>
    </Form>
  );
}

export function AdminTabs({
  label,
  items,
  disabled = false,
}: {
  label: string;
  items: { title: string; content: ReactNode }[];
  disabled?: boolean;
}) {
  const id = useId();
  const [active, setActive] = useState(0);
  const canLeave = useAdminCanLeave();

  function onTabKeyDown(
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) {
    let next: number;
    switch (event.key) {
      case "ArrowRight":
        next = (index + 1) % items.length;
        break;
      case "ArrowLeft":
        next = (index - 1 + items.length) % items.length;
        break;
      case "Home":
        next = 0;
        break;
      case "End":
        next = items.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    if (next !== active && !canLeave()) return;
    setActive(next);
    document.getElementById(id + "-tab-" + next)?.focus();
  }

  return (
    <div className="admin-tab-layout">
      <div className="tabs admin-tabs" role="tablist" aria-label={label}>
        {items.map(({ title }, index) => (
          <button
            type="button"
            className={active === index ? "tab active" : "tab"}
            role="tab"
            disabled={disabled}
            key={title}
            id={id + "-tab-" + index}
            aria-selected={active === index}
            aria-controls={id + "-panel-" + index}
            tabIndex={active === index ? 0 : -1}
            onClick={() => { if (index === active || canLeave()) setActive(index); }}
            onKeyDown={(event) => onTabKeyDown(event, index)}
          >
            {title}
          </button>
        ))}
      </div>
      {items.map(({ title, content }, index) => (
        <div
          className="admin-tab-panel"
          role="tabpanel"
          key={title}
          id={id + "-panel-" + index}
          aria-labelledby={id + "-tab-" + index}
          hidden={active !== index}
        >
          {content}
        </div>
      ))}
    </div>
  );
}
