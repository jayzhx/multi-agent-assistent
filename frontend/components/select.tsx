"use client";

import { Children, isValidElement, useEffect, useId, useRef, useState, type ChangeEvent, type OptionHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";
import { Select as SelectPrimitive } from "@base-ui/react/select";
import { Combobox } from "@base-ui/react/combobox";
import { Check, ChevronDown, Search } from "lucide-react";

type SelectOption = { value: string; label: string; disabled: boolean };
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
  const selectedValue = value === undefined ? internalValue : String(value);
  const selectedOption = options.find(option => option.value === selectedValue);
  const placeholder = selectedValue === "" && (!!selectedOption?.disabled || !!required);
  const label = selectedOption?.label || "请选择";
  const items = options.filter(option => !(option.disabled && option.value === ""));
  const nativeRef = useRef<HTMLSelectElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [portalContainer, setPortalContainer] = useState<HTMLElement | null>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [invalid, setInvalid] = useState(false);

  useEffect(() => {
    // 异步加载或移除选项后，未受控字段与原生 select 一样回退到有效值。
    if (value === undefined && options.length && !selectedOption) setInternalValue(initialValue);
  }, [value, children, initialValue, selectedOption]);

  useEffect(() => {
    // 原生对话框外的元素不可交互，浮层须放入当前对话框。
    setPortalContainer(triggerRef.current?.closest("dialog") ?? null);
    const form = nativeRef.current?.form;
    const reset = (event: Event) => {
      queueMicrotask(() => {
        if (event.defaultPrevented) return;
        setInternalValue(initialValue);
        setInvalid(false);
        setOpen(false);
      });
    };
    form?.addEventListener("reset", reset);
    return () => form?.removeEventListener("reset", reset);
  }, [initialValue]);

  function change(nextValue: string) {
    const native = nativeRef.current;
    if (!native || native.matches(":disabled") || readOnly) return;
    // 保留真实 change 事件，兼容 FormData、后台草稿恢复和父表单监听。
    native.value = nextValue;
    native.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function handleChange(event: ChangeEvent<HTMLSelectElement>) {
    setInternalValue(event.currentTarget.value);
    setInvalid(false);
    onChange?.(event);
  }

  const triggerProps = {
    id: controlId,
    ref: triggerRef,
    className: `ui-select-trigger ${className}`,
    "aria-label": props["aria-label"],
    "aria-labelledby": props["aria-labelledby"],
    "aria-describedby": props["aria-describedby"],
    "aria-invalid": props["aria-invalid"] || invalid || undefined,
    "aria-required": required || undefined,
    "aria-readonly": readOnly || undefined,
  };
  const triggerContent = <>
    {prefixIcon && <span className="ui-select-prefix">{prefixIcon}</span>}
    <span className={`ui-select-value${placeholder ? " is-placeholder" : ""}`}>{label}</span>
    <ChevronDown className={`ui-select-chevron${open ? " is-open" : ""}`} size={16} aria-hidden="true" />
  </>;

  return <span className="ui-select">
    {filterable ? <Combobox.Root<SelectOption> items={items} value={placeholder ? null : selectedOption ?? null}
      itemToStringLabel={option => option.label} isItemEqualToValue={(option, selected) => option.value === selected.value}
      onValueChange={option => change(option?.value ?? "")} disabled={disabled} readOnly={readOnly}
      open={open} onOpenChange={next => { setOpen(next); if (next) setQuery(""); }}
      inputValue={query} onInputValueChange={setQuery}>
      <Combobox.Trigger {...triggerProps} role="combobox">{triggerContent}</Combobox.Trigger>
      <Combobox.Portal container={portalContainer ?? undefined}>
        <Combobox.Positioner className="ui-select-positioner" sideOffset={8} align="start" collisionPadding={12}>
          <Combobox.Popup className="ui-select-popup">
            <div className="ui-select-search"><Search size={15} aria-hidden="true" /><Combobox.Input aria-label={`搜索${props["aria-label"] ?? "选项"}`} placeholder="输入关键词搜索" autoComplete="off" /></div>
            <Combobox.Empty className="ui-select-empty">未找到匹配选项</Combobox.Empty>
            <Combobox.List className="ui-select-list">
              {(option: SelectOption) => <Combobox.Item className="ui-select-option" key={option.value} value={option} disabled={option.disabled}>
                <span>{option.label}</span><Combobox.ItemIndicator className="ui-select-check"><Check size={15} aria-hidden="true" /></Combobox.ItemIndicator>
              </Combobox.Item>}
            </Combobox.List>
          </Combobox.Popup>
        </Combobox.Positioner>
      </Combobox.Portal>
    </Combobox.Root> : <SelectPrimitive.Root<string> items={items} value={placeholder ? null : selectedValue}
      onValueChange={next => change(next ?? "")} disabled={disabled} readOnly={readOnly} open={open} onOpenChange={setOpen}>
      <SelectPrimitive.Trigger {...triggerProps}>{triggerContent}</SelectPrimitive.Trigger>
      <SelectPrimitive.Portal container={portalContainer ?? undefined}>
        <SelectPrimitive.Positioner className="ui-select-positioner" sideOffset={8} align="start" collisionPadding={12} alignItemWithTrigger={false}>
          <SelectPrimitive.Popup className="ui-select-popup">
            <SelectPrimitive.List className="ui-select-list">
              {items.map(option => <SelectPrimitive.Item className="ui-select-option" key={option.value} value={option.value} disabled={option.disabled}>
                <SelectPrimitive.ItemText>{option.label}</SelectPrimitive.ItemText><SelectPrimitive.ItemIndicator className="ui-select-check"><Check size={15} aria-hidden="true" /></SelectPrimitive.ItemIndicator>
              </SelectPrimitive.Item>)}
            </SelectPrimitive.List>
          </SelectPrimitive.Popup>
        </SelectPrimitive.Positioner>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>}
    <select {...props} id={`${controlId}-native`} ref={nativeRef} className="ui-select-native" aria-hidden="true" tabIndex={-1}
      disabled={disabled} required={required} value={selectedValue} onChange={handleChange}
      onInvalid={event => { onInvalid?.(event); event.preventDefault(); setInvalid(true); triggerRef.current?.focus(); }}>
      {children}
    </select>
  </span>;
}
