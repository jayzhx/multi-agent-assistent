"use client";

import { Children, isValidElement, useEffect, useId, useRef, useState, type OptionHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";
import { Select as AntSelect, type RefSelectProps } from "antd";

type SelectProps = Omit<SelectHTMLAttributes<HTMLSelectElement>, "multiple" | "size"> & {
  filterable?: boolean;
  prefixIcon?: ReactNode;
  readOnly?: boolean;
};

export function Select({ children, value, defaultValue, onChange, onInvalid, id, className = "", disabled, required, readOnly,
  filterable = false, prefixIcon, ...props }: SelectProps) {
  const generatedId = useId();
  const controlId = id ?? generatedId;
  const options = Children.toArray(children).flatMap(child => {
    if (!isValidElement<OptionHTMLAttributes<HTMLOptionElement>>(child) || child.type !== "option") return [];
    const label = child.props.label ?? Children.toArray(child.props.children).join("");
    return [{ value: String(child.props.value ?? label), label, disabled: !!child.props.disabled }];
  });
  const requestedDefault = String(defaultValue ?? options[0]?.value ?? "");
  const initialValue = options.some(option => option.value === requestedDefault) ? requestedDefault : options[0]?.value ?? "";
  const [internalValue, setInternalValue] = useState(initialValue);
  const [invalid, setInvalid] = useState(false);
  const selectedValue = value === undefined ? internalValue : String(value);
  const selectedOption = options.find(option => option.value === selectedValue);
  const placeholder = selectedValue === "" && (!!selectedOption?.disabled || !!required);
  const nativeRef = useRef<HTMLSelectElement>(null);
  const selectRef = useRef<RefSelectProps>(null);

  useEffect(() => {
    if (value === undefined && options.length && !selectedOption) setInternalValue(initialValue);
  }, [value, children, initialValue, selectedOption]);

  useEffect(() => {
    const form = nativeRef.current?.form;
    const reset = (event: Event) => queueMicrotask(() => {
      if (!event.defaultPrevented) { setInternalValue(initialValue); setInvalid(false); }
    });
    form?.addEventListener("reset", reset);
    return () => form?.removeEventListener("reset", reset);
  }, [initialValue]);

  return <span className="ui-select">
    <AntSelect id={controlId} ref={selectRef} className={`app-select ${className}`}
      value={placeholder ? undefined : selectedValue} placeholder={selectedOption?.label ?? "请选择"}
      options={options.filter(option => !(option.disabled && option.value === ""))}
      prefix={prefixIcon} showSearch={filterable ? { optionFilterProp: "label" } : false}
      disabled={disabled} open={readOnly ? false : undefined}
      status={props["aria-invalid"] || invalid ? "error" : undefined}
      aria-label={props["aria-label"]} aria-labelledby={props["aria-labelledby"]}
      aria-describedby={props["aria-describedby"]} aria-invalid={props["aria-invalid"] || invalid || undefined}
      aria-required={required || undefined} aria-readonly={readOnly || undefined}
      onChange={next => {
        const native = nativeRef.current;
        if (!native || native.matches(":disabled") || readOnly) return;
        // 触发真实 change 事件，兼容原有筛选、草稿恢复与 FormData。
        native.value = next;
        native.dispatchEvent(new Event("change", { bubbles: true }));
      }} />
    <select {...props} id={`${controlId}-native`} ref={nativeRef} className="ui-select-native" aria-hidden="true" tabIndex={-1}
      disabled={disabled} required={required} value={selectedValue}
      onChange={event => { setInternalValue(event.currentTarget.value); setInvalid(false); onChange?.(event); }}
      onInvalid={event => { onInvalid?.(event); event.preventDefault(); setInvalid(true); selectRef.current?.focus(); }}>
      {children}
    </select>
  </span>;
}
